"""Single-recipient project checks, with server-verified Google sign-in evidence."""
import asyncio
from base64 import b64decode, urlsafe_b64encode
from contextlib import closing
import hashlib
import hmac
from io import BytesIO
import json
import logging
import re
import secrets
import time
from uuid import UUID, uuid5

from aiohttp import web
from PIL import Image, UnidentifiedImageError

from desktop.auth_admission import AuthAdmission
from desktop.mission_schema import MissionError, require, text
from velia_desktop_routes import AuthenticationUnavailable

COOKIE = "__Host-velia-project-check"
SECRET = re.compile(r"[A-Za-z0-9_-]{43}\Z")
CHECK_ID = re.compile(r"[a-f0-9]{32}\Z")
LINK = re.compile(r"([a-f0-9]{32})\.([A-Za-z0-9_-]{43})\Z")
LIFETIME = 7 * 86400
MAX_IMAGE = 1_000_000
LOG = logging.getLogger(__name__)


def screenshot(value):
    if not value:
        return None
    require(isinstance(value, str) and len(value) <= (MAX_IMAGE + 2) // 3 * 4, "check_image_invalid")
    try:
        image_bytes = b64decode(value, validate=True)
        require(len(image_bytes) <= MAX_IMAGE, "check_image_invalid")
        with Image.open(BytesIO(image_bytes), formats=["PNG", "JPEG", "WEBP"]) as source:
            require(source.width * source.height <= 12_000_000, "check_image_invalid")
            source.thumbnail((1600, 1600))
            output = BytesIO()
            source.convert("RGB").save(output, "JPEG", quality=85, optimize=True)
            raw = output.getvalue()
            require(len(raw) <= MAX_IMAGE, "check_image_invalid")
            return raw
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise MissionError("check_image_invalid") from None


class ProjectChecks:
    def __init__(self, workspace, origin, *, clock=time.time):
        self.db, self.origin, self.clock = workspace, origin, clock
        self.key = hmac.digest(workspace.secret, b"velia-project-checks-v1", "sha256")

    def initialize(self):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_project_checks (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, project_id TEXT NOT NULL,
                created_at BIGINT NOT NULL, notice_id TEXT UNIQUE, unread INTEGER NOT NULL DEFAULT 0,
                encrypted TEXT NOT NULL, attachment TEXT
            )""")
            cur.execute("CREATE INDEX IF NOT EXISTS velia_project_check_owner ON velia_project_checks(owner, project_id, created_at)")
            conn.commit()

    def hash(self, kind, value):
        return hmac.new(self.key, (kind + ":" + value).encode(), hashlib.sha256).hexdigest()

    def token(self, id):
        mac = hmac.digest(self.key, ("link:" + id).encode(), "sha256")
        return id + "." + urlsafe_b64encode(mac).decode().rstrip("=")

    def link_id(self, token):
        match = LINK.fullmatch(token) if isinstance(token, str) else None
        require(match and hmac.compare_digest(token, self.token(match[1])), "check_not_found", 404)
        return match[1]

    def actor(self, request):
        raw = request.cookies.get(COOKIE, "")
        return self.hash("browser", raw) if SECRET.fullmatch(raw) else None

    def encode(self, data):
        return self.db.cipher.encrypt(json.dumps(data, ensure_ascii=False).encode()).decode()

    def decode(self, encrypted):
        return json.loads(self.db.cipher.decrypt(encrypted.encode()))

    def create(self, user, project_id, data, request_id):
        owner = self.db.owner(user)
        id = self.hash("create", owner + ":" + project_id + ":" + request_id)[:32]
        now = int(self.clock())
        record = {"title": "Проверка входа через Google", "instructions": data, "status": "open",
                  "stage": "waiting", "expires_at": now + LIFETIME, "actor": None, "report": None}
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            else:
                # Serialize the per-account limit across the existing gateway replicas.
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(owner[:15], 16),))
            self.db.execute(cur, "SELECT encrypted FROM velia_project_checks WHERE id=?", (id,))
            existing = cur.fetchone()
            if existing:
                saved = self.decode(existing[0])
                require(saved["instructions"] == data, "check_conflict", 409)
                return self.view(id, saved, owner=True)
            self.db.execute(cur, "SELECT COUNT(*) FROM velia_project_checks WHERE owner=?", (owner,))
            require(cur.fetchone()[0] < 100, "check_limit", 409)
            self.db.execute(cur, "INSERT INTO velia_project_checks(id, owner, project_id, created_at, encrypted) VALUES (?,?,?,?,?)",
                            (id, owner, project_id, now, self.encode(record)))
            conn.commit()
        return self.view(id, record, owner=True)

    def view(self, id, record, *, owner=False):
        status = record["status"]
        if status in {"open", "checking"} and record["expires_at"] <= self.clock():
            status = "expired"
        result = {k: record[k] for k in ("title", "instructions", "stage", "expires_at")}
        result.update(id=id, status=status)
        if owner:
            result["report"] = record["report"]
            if status in {"open", "checking"}:
                result["url"] = self.origin + "/check#" + self.token(id)
        return result

    def list(self, user, project_id):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, """SELECT id, encrypted FROM velia_project_checks WHERE owner=? AND project_id=?
                                  ORDER BY created_at DESC, id DESC""", (self.db.owner(user), project_id))
            return [self.view(id, self.decode(blob), owner=True) for id, blob in cur.fetchall()]

    def transaction(self, id, apply, *, owner=None, project_id=None):
        db = self.db
        with closing(db.connect()) as conn, closing(conn.cursor()) as cur:
            if db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            lock = " FOR UPDATE" if db.sqlite_path is None else ""
            db.execute(cur, "SELECT owner, project_id, encrypted FROM velia_project_checks WHERE id=?" + lock, (id,))
            row = cur.fetchone()
            require(row and (owner is None or row[:2] == (owner, project_id)), "check_not_found", 404)
            record = self.decode(row[2])
            before = dict(record)
            result, attachment = apply(record)
            if record != before:
                notice_id = str(uuid5(UUID(hex=id), "check-report")) if record["report"] else None
                if attachment:
                    db.execute(cur, """UPDATE velia_project_checks SET encrypted=?, notice_id=?, unread=1, attachment=?
                                    WHERE id=?""", (self.encode(record), notice_id, db.cipher.encrypt(attachment).decode(), id))
                else:
                    db.execute(cur, """UPDATE velia_project_checks SET encrypted=?, notice_id=?, unread=CASE
                                    WHEN notice_id IS NULL AND CAST(? AS TEXT) IS NOT NULL THEN 1 ELSE unread END WHERE id=?""",
                               (self.encode(record), notice_id, notice_id, id))
            conn.commit()
            return result

    def active(self, record):
        require(record["expires_at"] > self.clock() and record["status"] in {"open", "checking"},
                "check_inactive", 409)

    def claim(self, token, actor, attempt):
        id = self.link_id(token)
        require(actor, "check_browser_required", 409)
        def change(r):
            self.active(r)
            require(not r["actor"] or hmac.compare_digest(r["actor"], actor), "check_taken", 409)
            require(r["stage"] != "returned" or r.get("stage_at", 0) <= self.clock()-120,
                    "check_inactive", 409)
            r.update(status="checking", actor=actor, attempt=self.hash("attempt", attempt),
                     stage="provider", stage_at=int(self.clock()), device=None)
            return id, None
        return self.transaction(id, change)

    def open(self, token, actor, device):
        id = self.link_id(token)
        def read(r):
            require(r["status"] != "revoked", "check_not_found", 404)
            mine = bool(actor and r["actor"] and hmac.compare_digest(r["actor"], actor))
            require(not r["actor"] or mine, "check_taken", 409)
            result = self.view(id, r)
            result["started"] = mine
            result["session_verified"] = bool(mine and device and r.get("device")
                                              and hmac.compare_digest(r["device"], self.hash("device", device)))
            return result, None
        return self.transaction(id, read)

    def callback(self, id, actor, attempt, *, stage, device=None):
        require(isinstance(id, str) and CHECK_ID.fullmatch(id), "check_not_found", 404)
        def apply(r):
            self.active(r)
            require(actor and r["actor"] and hmac.compare_digest(r["actor"], actor)
                    and hmac.compare_digest(r.get("attempt", ""), self.hash("attempt", attempt)),
                    "check_taken", 409)
            expected = "provider" if stage in {"returned", "unavailable"} else "returned"
            require(r["stage"] == expected, "check_inactive", 409)
            r.update(stage=stage, stage_at=int(self.clock()))
            r["device"] = self.hash("device", device) if stage == "signed_in" and device else None
            return None, None
        return self.transaction(id, apply)

    def report(self, token, actor, device, outcome, note, attachment):
        id = self.link_id(token)
        def finish(r):
            require(actor and r["actor"] and hmac.compare_digest(r["actor"], actor), "check_taken", 409)
            if r["status"] in {"passed", "issue"}:
                return self.view(id, r), None
            self.active(r)
            verified = bool(r["stage"] == "signed_in" and device and r.get("device")
                            and hmac.compare_digest(r["device"], self.hash("device", device)))
            require(outcome == "issue" or verified, "check_signin_unverified", 409)
            require(r["stage"] != "returned" or r.get("stage_at", 0) <= self.clock()-120, "check_inactive", 409)
            r["status"] = "passed" if outcome == "passed" else "issue"
            r["report"] = {"outcome": r["status"], "stage": r["stage"], "session_verified": verified,
                           "at": int(self.clock()), "note": note, "screenshot": bool(attachment)}
            return self.view(id, r), attachment
        return self.transaction(id, finish)

    def revoke(self, user, project_id, id):
        def change(r):
            self.active(r)
            r["status"] = "revoked"
            return self.view(id, r, owner=True), None
        return self.transaction(id, change, owner=self.db.owner(user), project_id=project_id)

    def image(self, user, project_id, id):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, "SELECT attachment FROM velia_project_checks WHERE id=? AND owner=? AND project_id=?",
                            (id, self.db.owner(user), project_id))
            row = cur.fetchone()
        require(row and row[0], "check_not_found", 404)
        return self.db.cipher.decrypt(row[0].encode())

    def pulse(self, user):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, """SELECT id, project_id, notice_id, unread, encrypted FROM velia_project_checks
                                  WHERE owner=? AND notice_id IS NOT NULL ORDER BY unread DESC, created_at DESC LIMIT 100""",
                            (self.db.owner(user),))
            notices = []
            for id, project_id, notice_id, unread, blob in cur.fetchall():
                report = self.decode(blob)["report"]
                issue = report["outcome"] == "issue"
                notices.append({"id": notice_id, "item_id": id, "status": "unread" if unread else "read",
                                "kind": "check", "check_issue": issue, "delivery": "off", "at": report["at"],
                                "resource": {"kind":"check", "id": project_id + ":" + id},
                                "title": "Проверка Google: найдена проблема" if issue else "Проверка входа через Google завершена"})
            return notices

    def read_pulse(self, user, id):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, "UPDATE velia_project_checks SET unread=0 WHERE owner=? AND notice_id=?",
                            (self.db.owner(user), id))
            found = cur.rowcount == 1
            conn.commit()
            return found


def setup_project_checks(app, *, store, session_for, same_origin, upstream, json_response):
    admission = AuthAdmission(attempts=30, concurrent=6)

    async def lifecycle(application):
        if store:
            await asyncio.to_thread(store.initialize)
        yield

    app.cleanup_ctx.append(lifecycle)

    def response(value, status=200):
        result = json_response(value, status)
        result.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        return result

    async def owned(request):
        require(store, "check_unavailable", 503)
        session = await session_for(request)
        require(session, "unauthorized", 401)
        project_id = request.match_info["project_id"]
        require(str(UUID(project_id)) == project_id, "check_not_found", 404)
        status, data = await upstream("GET", "/mobile-api/v1/projects/" + project_id, token=session.access)
        require(status == 200 and data.get("ok") is True, "check_not_found", 404 if status == 404 else 503)
        account = hashlib.sha256((store.origin + ":" + str(session.user_id)).encode()).hexdigest()[:24]
        return session, project_id, account

    async def manager(request):
        session, project_id, account = await owned(request)
        id = request.match_info.get("check_id")
        if request.method == "GET":
            if id:
                raw = await asyncio.to_thread(store.image, session.user_id, project_id, id)
                return web.Response(body=raw, content_type="image/jpeg", headers={"Cache-Control":"no-store",
                                    "X-Content-Type-Options":"nosniff", "Cross-Origin-Resource-Policy":"same-origin"})
            rows = await asyncio.to_thread(store.list, session.user_id, project_id)
            return response({"ok":True, "checks":rows, "account":account})
        data = await request.clone(client_max_size=4096).json()
        require(isinstance(data, dict) and data.get("account") == account, "check_account_changed", 403)
        if id:
            item = await asyncio.to_thread(store.revoke, session.user_id, project_id, id)
        else:
            instructions = data.get("instructions", "")
            require(instructions == "" or text(instructions, 600), "check_invalid")
            request_id = data.get("request_id", "")
            require(isinstance(request_id, str) and str(UUID(request_id)) == request_id, "check_invalid")
            item = await asyncio.to_thread(store.create, session.user_id, project_id, instructions.strip(), request_id)
        return response({"ok":True, "check":item, "account":account})

    async def participant(request):
        require(store and admission.admit(request), "check_unavailable", 503)
        async with admission.slots:
            report = request.match_info["action"] == "report"
            data = await request.clone(client_max_size=1_400_000 if report else 2048).json()
            require(isinstance(data, dict), "check_invalid")
            store.link_id(data.get("token"))
            actor = store.actor(request)
            session = await session_for(request)
            device = session.device if session else None
            if report:
                outcome, note = data.get("outcome"), data.get("note", "")
                require(outcome in {"passed", "issue"} and (note == "" or text(note, 900)), "check_invalid")
                require(actor, "check_browser_required", 409)
                await asyncio.to_thread(store.open, data["token"], actor, device)
                image = await asyncio.to_thread(screenshot, data.get("screenshot")) if outcome == "issue" else None
                item = await asyncio.to_thread(store.report, data["token"], actor, device, outcome, note.strip(), image)
                return response({"ok":True, "check":item})
            item = await asyncio.to_thread(store.open, data["token"], actor, device)
            result = response({"ok":True, "check":item, "signed_in":bool(session)})
            if not actor:
                result.set_cookie(COOKIE, secrets.token_urlsafe(32), max_age=LIFETIME, path="/",
                                  secure=True, httponly=True, samesite="Lax")
            return result

    def boundary(handler):
        async def route(request):
            try:
                if request.method != "GET":
                    require(same_origin(request), "invalid_origin", 403)
                return await handler(request)
            except MissionError as exc:
                return response({"ok":False,"error":exc.code}, exc.status)
            except web.HTTPRequestEntityTooLarge:
                return response({"ok":False,"error":"check_image_invalid"}, 413)
            except (ValueError, KeyError, TypeError):
                return response({"ok":False,"error":"check_invalid"}, 400)
            except AuthenticationUnavailable:
                return response({"ok":False,"error":"check_unavailable"}, 503)
            except Exception:
                LOG.error("VELIA_PROJECT_CHECK_REQUEST_FAILED")
                return response({"ok":False,"error":"check_unavailable"}, 503)
        return route

    path = "/web-api/v1/projects/{project_id}/checks"
    app.router.add_get(path, boundary(manager))
    app.router.add_post(path, boundary(manager))
    app.router.add_post(path + r"/{check_id:[a-f0-9]{32}}/revoke", boundary(manager))
    app.router.add_get(path + r"/{check_id:[a-f0-9]{32}}/screenshot", boundary(manager))
    app.router.add_post("/web-api/v1/check/{action:open|report}", boundary(participant))
