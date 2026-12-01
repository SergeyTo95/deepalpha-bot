"""Account-bound invitations, shared discussions and owned project chat links."""
import asyncio
from base64 import urlsafe_b64encode
from contextlib import closing
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from uuid import UUID

from aiohttp import web

from desktop.mission_schema import MissionError, require
from velia_desktop_routes import AuthenticationUnavailable

LOG = logging.getLogger(__name__)
ID = re.compile(r"[a-f0-9]{32}\Z")
TOKEN = re.compile(r"([a-f0-9]{32})\.([A-Za-z0-9_-]{43})\Z")
TTL = 7 * 86400
ROOM_LIMIT = 100
MESSAGE_LIMIT = 300


def uid(value):
    require(isinstance(value, str) and len(value) == 36, "collab_invalid")
    require(str(UUID(value)) == value, "collab_invalid")
    return value


def clean(value, size, *, blank=False):
    require(isinstance(value, str) and len(value) <= size and "\0" not in value, "collab_invalid")
    value = value.strip()
    require(value or blank, "collab_invalid")
    return value


def history(rows):
    require(isinstance(rows, list) and len(rows) <= 200, "collab_invalid")
    result, size = [], 0
    for row in reversed(rows):
        if not isinstance(row, dict) or row.get("role") not in {"user", "assistant"}:
            continue
        if not isinstance(row.get("content"), str) or row.get("status") in {"pending", "error"}:
            continue
        content = row["content"][:12000].strip()
        size += len(content.encode())
        if len(result) >= 80 or size > 140000:
            break
        if content:
            result.append({"role": row["role"], "content": content})
    return list(reversed(result))


class Collaboration:
    def __init__(self, db, origin, *, clock=time.time):
        self.db, self.origin, self.clock = db, origin, clock
        self.key = hmac.digest(db.secret, b"velia-collaboration-v1", "sha256")

    def initialize(self):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_shared_rooms (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
                updated BIGINT NOT NULL, invite_id TEXT UNIQUE, title TEXT NOT NULL, encrypted TEXT NOT NULL,
                UNIQUE(owner, kind, source)
            )""")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_shared_members (
                room TEXT NOT NULL, account TEXT NOT NULL, PRIMARY KEY(room, account)
            )""")
            cur.execute("CREATE INDEX IF NOT EXISTS velia_shared_members_account ON velia_shared_members(account)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_project_chat_links (
                owner TEXT NOT NULL, project TEXT NOT NULL, chat TEXT NOT NULL, created BIGINT NOT NULL,
                encrypted TEXT NOT NULL, PRIMARY KEY(owner, project, chat)
            )""")
            conn.commit()

    def mac(self, kind, value):
        return hmac.digest(self.key, (kind + ":" + value).encode(), "sha256")

    def encode(self, value):
        return self.db.cipher.encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()

    def decode(self, value):
        return json.loads(self.db.cipher.decrypt(value.encode()))

    def token(self, value):
        return value + "." + urlsafe_b64encode(self.mac("invite", value)).decode().rstrip("=")

    @staticmethod
    def revision(blob):
        return hashlib.sha256(blob.encode()).hexdigest()[:24]

    def invite_id(self, token):
        match = TOKEN.fullmatch(token) if isinstance(token, str) else None
        require(match and hmac.compare_digest(token, self.token(match[1])), "collab_invite_invalid", 404)
        return match[1]

    def link(self, user, project, chat, *, data=None, remove=False):
        owner = self.db.owner(user)
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if remove:
                self.db.execute(cur, "DELETE FROM velia_project_chat_links WHERE owner=? AND project=? AND chat=?", (owner, project, chat))
            else:
                if self.db.sqlite_path is not None:
                    cur.execute("BEGIN IMMEDIATE")
                else:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(owner[:15], 16),))
                self.db.execute(cur, "SELECT 1 FROM velia_project_chat_links WHERE owner=? AND project=? AND chat=?", (owner, project, chat))
                if not cur.fetchone():
                    self.db.execute(cur, "SELECT COUNT(*) FROM velia_project_chat_links WHERE owner=? AND project=?", (owner, project))
                    require(cur.fetchone()[0] < 100, "collab_limit", 409)
                self.db.execute(cur, """INSERT INTO velia_project_chat_links(owner,project,chat,created,encrypted)
                    VALUES (?,?,?,?,?) ON CONFLICT(owner,project,chat) DO UPDATE SET encrypted=excluded.encrypted""",
                                (owner, project, chat, int(self.clock()), self.encode(data)))
            conn.commit()

    def links(self, user, project):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, """SELECT chat, encrypted FROM velia_project_chat_links
                WHERE owner=? AND project=? ORDER BY created DESC, chat""", (self.db.owner(user), project))
            return [{"id": id, **self.decode(value)} for id, value in cur.fetchall()]

    def create(self, user, kind, source, title, about, messages):
        owner = self.db.owner(user)
        id = self.mac("room", owner + kind + source).hex()[:32]
        now = int(self.clock())
        value = {"title": title, "about": about, "history": messages, "chats": {}, "discussion": [], "people": {}, "invite": None}
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            else:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(owner[:15], 16),))
            self.db.execute(cur, "SELECT id FROM velia_shared_rooms WHERE id=?", (id,))
            if cur.fetchone():
                return id
            self.db.execute(cur, "SELECT COUNT(*) FROM velia_shared_rooms WHERE owner=?", (owner,))
            require(cur.fetchone()[0] < ROOM_LIMIT, "collab_limit", 409)
            self.db.execute(cur, """INSERT INTO velia_shared_rooms(id,owner,kind,source,updated,title,encrypted)
                                  VALUES(?,?,?,?,?,?,?)""", (id, owner, kind, source, now, self.encode({"title":title}), self.encode(value)))
            conn.commit()
        return id

    def view(self, id, kind, source, data, owner, *, detail=True):
        info = {"id": id, "kind": kind, "title": data["title"], "owner": owner}
        if detail:
            chats = list(data["chats"].values()) if owner else [
                {"title": item["title"], "history": item["history"]} for item in data["chats"].values()
            ]
            info.update(about=data["about"], history=data["history"], discussion=data["discussion"], chats=chats)
        if detail and owner:
            info["source"] = source
            info["people"] = list(data["people"].values())
            invite = data["invite"]
            if invite and not invite.get("claimed") and invite["expires"] > self.clock():
                info["invite"] = {"url": self.origin + "/#join=" + self.token(invite["id"]), "expires": invite["expires"]}
        return info

    def list(self, user):
        actor = self.db.owner(user)
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, """SELECT id,owner,kind,source,title FROM (
                    SELECT id,owner,kind,source,title,updated FROM velia_shared_rooms WHERE owner=?
                    UNION ALL
                    SELECT r.id,r.owner,r.kind,r.source,r.title,r.updated
                    FROM velia_shared_members m JOIN velia_shared_rooms r ON r.id=m.room WHERE m.account=?
                ) AS visible ORDER BY updated DESC,id LIMIT 200""", (actor, actor))
            return [self.view(id, kind, source, self.decode(blob), owner == actor, detail=False)
                    for id, owner, kind, source, blob in cur.fetchall()]

    def action(self, user, name, action, *, id=None, token=None, data=None):
        actor = self.db.owner(user)
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if action not in {"view", "preview"} and self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            lock = " FOR UPDATE" if action not in {"view", "preview"} and self.db.sqlite_path is None else ""
            if action in {"join", "preview"}:
                invitation = self.invite_id(token)
                self.db.execute(cur, "SELECT id,owner,kind,source,encrypted FROM velia_shared_rooms WHERE invite_id=?" + lock, (invitation,))
            else:
                self.db.execute(cur, "SELECT id,owner,kind,source,encrypted FROM velia_shared_rooms WHERE id=?" + lock, (id,))
            row = cur.fetchone()
            require(row, "collab_invite_invalid" if action in {"join", "preview"} else "collab_not_found", 404)
            id, owner, kind, source, blob = row
            value = self.decode(blob)
            is_owner = owner == actor
            # Membership is checked in the same locked transaction as every mutation.
            member = value["people"].get(actor)
            if action == "view":
                require(is_owner or member, "collab_not_found", 404)
                revision = self.revision(blob)
                if data == revision:
                    return {"unchanged": True}
                return {**self.view(id, kind, source, value, is_owner), "revision": revision}
            if action in {"join", "preview"}:
                invite = value["invite"]
                require(invite and invite["expires"] > self.clock(), "collab_invite_invalid", 404)
                if invite.get("claimed"):
                    require(member and invite["claimed"] == actor, "collab_invite_invalid", 404)
                    return self.view(id, kind, source, value, False, detail=action == "join")
                if action == "preview":
                    return self.view(id, kind, source, value, is_owner, detail=False)
                if not is_owner and not member:
                    require(len(value["people"]) < 20, "collab_limit", 409)
                    value["people"][actor] = {"id": secrets.token_hex(16), "name": name}
                    self.db.execute(cur, "INSERT INTO velia_shared_members(room,account) VALUES (?,?) ON CONFLICT DO NOTHING", (id, actor))
                if not is_owner:
                    invite["claimed"] = actor
            elif action == "say":
                require(is_owner or member, "collab_not_found", 404)
                request_id, message = data
                message_id = self.mac("message", actor + request_id).hex()[:32]
                old = next((row for row in value["discussion"] if row["id"] == message_id), None)
                if old:
                    require(old["text"] == message, "collab_conflict", 409)
                    return self.view(id, kind, source, value, is_owner)
                require(len(value["discussion"]) < MESSAGE_LIMIT, "collab_limit", 409)
                value["discussion"].append({"id": message_id, "name": name, "owner": is_owner,
                                             "text": message, "at": int(self.clock())})
            else:
                require(is_owner, "collab_not_found", 404)
                if action == "invite":
                    value["invite"] = {"id": secrets.token_hex(16), "expires": int(self.clock()) + TTL}
                elif action == "cancel-invite":
                    value["invite"] = None
                elif action == "remove":
                    for key, person in value["people"].items():
                        if person["id"] == data:
                            self.db.execute(cur, "DELETE FROM velia_shared_members WHERE room=? AND account=?", (id, key))
                            del value["people"][key]
                            break
                elif action == "publish":
                    require(kind == "project", "collab_invalid")
                    require(data["id"] in value["chats"] or len(value["chats"]) < 12, "collab_limit", 409)
                    value["chats"][data["id"]] = data
                elif action == "unpublish":
                    require(kind == "project", "collab_invalid")
                    value["chats"].pop(data, None)
            encrypted = self.encode(value)
            require(len(encrypted) <= 1_600_000, "collab_limit", 409)
            invite_id = value["invite"]["id"] if value["invite"] else None
            self.db.execute(cur, "UPDATE velia_shared_rooms SET updated=?, invite_id=?, encrypted=? WHERE id=?",
                            (int(self.clock()), invite_id, encrypted, id))
            conn.commit()
            return self.view(id, kind, source, value, is_owner)


def setup_collaboration(app, *, store, session_for, same_origin, upstream, json_response):
    async def lifecycle(application):
        if store:
            await asyncio.to_thread(store.initialize)
        yield

    app.cleanup_ctx.append(lifecycle)

    async def project(session, id):
        status, value = await upstream("GET", "/mobile-api/v1/projects/" + id, token=session.access)
        require(status == 200 and value.get("ok") is True, "collab_not_found", 404 if status in {401,403,404} else 503)
        return value["project"]["passport"]

    async def chat_history(session, id, data):
        remote = data.get("remote")
        require(type(remote) is bool, "collab_invalid")
        if remote:
            status, value = await upstream("GET", "/mobile-api/v1/conversations/" + id + "/messages?limit=200", token=session.access)
            require(status == 200 and value.get("ok") is True, "collab_not_found", 404 if status in {401,403,404} else 503)
            return history(value.get("messages"))
        return history(data.get("history", []))

    async def execute(request, session, data):
        user = session.user_id
        name = str(getattr(session, "name", "") or "Участник")[:120]
        method = request.method
        route = request.match_info.route.name
        id = request.match_info.get("room_id")
        if route in {"collab-rooms", "collab-create"}:
            if method == "GET":
                return {"rooms": await asyncio.to_thread(store.list, user)}
            kind, source = data.get("kind"), uid(data.get("source"))
            require(kind in {"project", "chat"}, "collab_invalid")
            if kind == "project":
                info = await project(session, source)
                title, about, messages = clean(info["title"], 160), clean(info.get("goal", ""), 2400, blank=True), []
            else:
                title, about = clean(data.get("title"), 160), ""
                messages = await chat_history(session, source, data)
                require(messages, "collab_empty_chat", 409)
            room_id = await asyncio.to_thread(store.create, user, kind, source, title, about, messages)
            return {"id": room_id}
        if route == "collab-join":
            action = "preview" if data.get("preview") is True else "join"
            value = await asyncio.to_thread(store.action, user, name, action, token=data.get("token"))
            return {"room": value}
        if route in {"collab-links", "collab-link-write"}:
            project_id = uid(request.match_info["project_id"])
            await project(session, project_id)
            if method == "GET":
                return {"links": await asyncio.to_thread(store.links, user, project_id)}
            chat_id = uid(data.get("chat"))
            remove = data.get("remove") is True
            link = None
            if not remove:
                title, remote = clean(data.get("title"), 160), data.get("remote")
                require(type(remote) is bool, "collab_invalid")
                if remote:
                    await chat_history(session, chat_id, data)
                link = {"title": title, "remote": remote}
            await asyncio.to_thread(store.link, user, project_id, chat_id, data=link, remove=remove)
            return {}
        action = request.match_info.get("action", "view")
        payload = request.query.get("revision", "") if action == "view" else None
        if action == "say":
            payload = (uid(data.get("request_id")), clean(data.get("text"), 3000))
        if action in {"publish", "unpublish"}:
            own = await asyncio.to_thread(store.action, user, name, "view", id=id)
            require(own["owner"] and own["kind"] == "project", "collab_not_found", 404)
            chat_id = uid(data.get("chat"))
            if action == "publish":
                linked = await asyncio.to_thread(store.links, user, own["source"])
                item = next((item for item in linked if item["id"] == chat_id), None)
                require(item, "collab_not_found", 404)
                messages = await chat_history(session, chat_id, {**data, "remote": item["remote"]})
                require(messages, "collab_empty_chat", 409)
                payload = {"id": chat_id, "title": item["title"], "history":messages}
            else:
                payload = chat_id
        if action == "remove":
            payload = data.get("member")
            require(isinstance(payload, str) and ID.fullmatch(payload), "collab_invalid")
        return {"room": await asyncio.to_thread(store.action, user, name, action, id=id, data=payload)}

    async def handle(request):
        def respond(value, status=200):
            response = json_response(value, status)
            response.headers["Cache-Control"] = "no-store"
            return response
        try:
            require(store, "collab_unavailable", 503)
            require(request.method == "GET" or same_origin(request), "invalid_origin", 403)
            session = await session_for(request)
            require(session, "unauthorized", 401)
            account = hashlib.sha256((store.origin + ":" + str(session.user_id)).encode()).hexdigest()[:24]
            data = {}
            if request.method != "GET":
                data = await request.clone(client_max_size=420000).json()
                require(isinstance(data, dict) and data.get("account") == account, "collab_account_changed", 403)
            result = await execute(request, session, data)
            return respond({"ok":True, "account":account, **result})
        except MissionError as exc:
            return respond({"ok":False, "error":exc.code}, exc.status)
        except web.HTTPRequestEntityTooLarge:
            return respond({"ok":False, "error":"collab_limit"}, 413)
        except (ValueError, TypeError, KeyError):
            return respond({"ok":False, "error":"collab_invalid"}, 400)
        except AuthenticationUnavailable:
            return respond({"ok":False, "error":"collab_unavailable"}, 503)
        except Exception:
            LOG.error("VELIA_COLLABORATION_FAILED")
            return respond({"ok":False, "error":"collab_unavailable"}, 503)

    base = "/web-api/v1/collaboration"
    app.router.add_route("GET", base + "/rooms", handle, name="collab-rooms")
    app.router.add_route("POST", base + "/rooms", handle, name="collab-create")
    app.router.add_post(base + "/join", handle, name="collab-join")
    app.router.add_get(base + r"/rooms/{room_id:[a-f0-9]{32}}", handle)
    app.router.add_post(base + r"/rooms/{room_id:[a-f0-9]{32}}/{action:invite|cancel-invite|say|remove|publish|unpublish}", handle)
    app.router.add_route("GET", base + "/projects/{project_id}/chats", handle, name="collab-links")
    app.router.add_route("POST", base + "/projects/{project_id}/chats", handle, name="collab-link-write")
