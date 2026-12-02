"""Free text-to-video pilot, authenticated and metered at the web gateway."""
import asyncio
from contextlib import closing
import json
import logging
import os
import re
import time
from urllib.parse import quote, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web

from desktop.mission_schema import MissionError, require
from velia_desktop_routes import AuthenticationUnavailable

AGNES_API = "https://apihub.agnes-ai.com"
AGNES_MODEL = "agnes-video-2.5-flash"
BIGMODEL_API = "https://open.bigmodel.cn/api/paas/v4"
AGNES_MEDIA_HOSTS = ("platform-outputs.agnes-ai.space", "cos-platform-outputs.agnes-ai.cn")
ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
MEDIA_DOMAINS = ("bigmodel.cn", "chatglm.cn")
WATERMARK_MEDIA_HOST = "maas-watermark-prod-new.cn-wlcb.ufileos.com"
MEDIA_CSP = " ".join([*(f"https://*.{domain}" for domain in MEDIA_DOMAINS),
                      *(f"https://{host}" for host in (WATERMARK_MEDIA_HOST, *AGNES_MEDIA_HOSTS))])
DAY = 86400
MAX_AGE = 20 * 60
POLL_INTERVAL = 15
FINISHED_POLL = -2
LOG = logging.getLogger(__name__)


class VideoProviderError(MissionError):
    def __init__(self, http_status):
        self.http_status = http_status
        if http_status == 429:
            super().__init__("video_provider_limit", 429)
        elif http_status in {400, 422}:
            super().__init__("video_prompt_rejected", 400)
        else:
            super().__init__("video_provider_unavailable", 503)


def media_url(value, *, agnes=False):
    if not isinstance(value, str) or len(value) > 8192:
        return None
    value = value.strip()
    if any(c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    try:
        parts = urlsplit(value)
        if (parts.scheme in {"http", "https"} and parts.hostname and "@" not in parts.netloc
                and parts.port in {None, 443} and not parts.fragment
                and parts.path.lower().endswith(".mp4")):
            if agnes:
                if parts.scheme == "https" and parts.hostname in AGNES_MEDIA_HOSTS:
                    return value
            elif parts.hostname == WATERMARK_MEDIA_HOST or any(
                    parts.hostname.endswith("." + domain) for domain in MEDIA_DOMAINS):
                return "https:" + value[value.index(":") + 1:]
    except ValueError:
        pass
    return None


async def video_request(client, method, url, headers, **kwargs):
    async with client.request(method, url, headers=headers, allow_redirects=False, **kwargs) as reply:
        if reply.status not in {200, 201, 202}:
            raise VideoProviderError(reply.status)
        data = bytearray()
        async for chunk in reply.content.iter_chunked(8192):
            data.extend(chunk)
            if len(data) > 65536:
                raise ValueError("video provider response too large")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("invalid provider result")
    return value


def video_asset(candidates, result_type, *, agnes=False):
    for candidate in candidates:
        if url := media_url(candidate, agnes=agnes):
            return {"status": "ready", "url": url}
    details = {"entries": len(candidates), "result_type": result_type}
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        try:
            parts = urlsplit(candidate)
            host = parts.hostname
        except ValueError:
            continue
        if host and re.fullmatch(r"[a-z0-9.-]{1,253}", host):
            details.update(host=host, mp4=parts.path.lower().endswith(".mp4"), https=parts.scheme == "https")
            break
    LOG.warning("VELIA_STUDIO_VIDEO_ASSET_UNAVAILABLE %s", details)
    return {"status": "failed", "error": "video_file_unavailable", "asset_status": details}


class AgnesVideo:
    def __init__(self, client, key):
        self.client = client
        self.headers = {"Authorization": "Bearer " + key}
        self._access_lock = asyncio.Lock()
        self._checked_until = 0
        self._access = None

    async def access_status(self):
        async with self._access_lock:
            if time.monotonic() >= self._checked_until:
                try:
                    result = await video_request(self.client, "GET", AGNES_API + "/v1/models", self.headers)
                    models = result.get("data")
                    listed = isinstance(models, list) and any(
                        isinstance(item, dict) and item.get("id") == AGNES_MODEL for item in models)
                    self._access = {"http_status": 200, "model_listed": listed}
                except VideoProviderError as exc:
                    self._access = {"http_status": exc.http_status}
                except (ClientError, TimeoutError, ValueError, TypeError):
                    self._access = {"http_status": None}
                self._checked_until = time.monotonic() + 60
                LOG.info("VELIA_STUDIO_VIDEO_PROVIDER_ACCESS %s", self._access)
            return self._access

    async def submit(self, prompt, _id):
        response = await video_request(self.client, "POST", AGNES_API + "/v1/videos", self.headers, json={
            "model": AGNES_MODEL, "prompt": prompt, "mode": "text", "seconds": "5",
            "size": "720P", "aspect_ratio": "16:9",
        })
        task = response.get("video_id")
        if response.get("error") or not isinstance(task, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,150}", task):
            raise ValueError("invalid video task id")
        return task

    async def status(self, task):
        response = await video_request(self.client, "GET", AGNES_API + "/agnesapi", self.headers,
                                       params={"video_id": task, "model_name": AGNES_MODEL})
        if response.get("status") == "failed":
            return {"status": "failed", "error": "video_generation_failed"}
        if response.get("status") == "completed":
            candidate = response.get("url")
            return video_asset([candidate] if candidate else [], type(candidate).__name__, agnes=True)
        return None


class BigModelVideo:
    def __init__(self, client, key):
        self.client = client
        self.headers = {"Authorization": "Bearer " + key}

    async def status(self, task):
        response = await video_request(self.client, "GET", BIGMODEL_API + "/async-result/" + quote(task, safe=""),
                                       self.headers)
        state = response.get("task_status")
        if state == "FAIL":
            return {"status": "failed", "error": "video_generation_failed"}
        if state == "SUCCESS":
            result = response.get("video_result")
            candidates = [item.get("url") for item in result if isinstance(item, dict)] if isinstance(result, list) else []
            return video_asset(candidates, type(result).__name__)
        return None


class StudioVideoStore:
    table = "velia_studio_video_jobs"
    index = "velia_studio_video_created"
    kind = "video"
    lock_id = 5200173267557462101
    count_failed_for_account = True

    def __init__(self, db, *, clock=time.time, daily_limit=10, account_limit=2):
        self.db, self.clock = db, clock
        self.daily_limit, self.account_limit = daily_limit, account_limit

    def initialize(self):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute(f"""CREATE TABLE IF NOT EXISTS {self.table} (
                owner TEXT NOT NULL, id TEXT NOT NULL, created BIGINT NOT NULL,
                status TEXT NOT NULL, next_poll BIGINT NOT NULL, data TEXT NOT NULL,
                PRIMARY KEY (owner, id)
            )""")
            cur.execute(f"""CREATE INDEX IF NOT EXISTS {self.index}
                           ON {self.table} (created)""")
            conn.commit()

    def encode(self, data):
        return self.db.cipher.encrypt(json.dumps(data, ensure_ascii=False).encode()).decode()

    def decode(self, data):
        return json.loads(self.db.cipher.decrypt(data.encode()))

    def reserve(self, user, id, prompt, *, provider="agnes", account_limit=None):
        owner, now = self.db.owner(user), int(self.clock())
        limit = self.account_limit if account_limit is None else account_limit
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            else:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (self.lock_id,))
            self.db.execute(cur, f"DELETE FROM {self.table} WHERE created < ?", (now - 2 * DAY,))
            self.db.execute(cur, f"SELECT data FROM {self.table} WHERE owner=? AND id=?", (owner, id))
            row = cur.fetchone()
            if row:
                job = self.decode(row[0])
                require(job["prompt"] == prompt, f"{self.kind}_request_conflict", 409)
                return False
            self.db.execute(cur, f"""SELECT COUNT(*), COALESCE(SUM(CASE WHEN owner=? AND
                                    (? OR status='ready' OR (status IN ('submitting','running') AND created>=?))
                                    THEN 1 ELSE 0 END),0) FROM {self.table} WHERE created>=?""",
                            (owner, self.count_failed_for_account, now - MAX_AGE, now // DAY * DAY))
            total, personal = cur.fetchone()
            require(personal < limit, f"{self.kind}_account_limit", 429)
            require(total < self.daily_limit, f"{self.kind}_daily_limit", 429)
            self.db.execute(cur, f"""SELECT 1 FROM {self.table}
                  WHERE owner=? AND created>=? AND status IN ('submitting','running')""", (owner, now - MAX_AGE))
            require(not cur.fetchone(), f"{self.kind}_in_progress", 409)
            job = {"id": id, "prompt": prompt, "status": "submitting", "created": now, "provider": provider}
            self.db.execute(cur, f"INSERT INTO {self.table} VALUES (?,?,?,?,?,?)",
                            (owner, id, now, "submitting", 0, self.encode(job)))
            conn.commit()
            return True

    def update(self, user, id, previous, changes):
        owner, now = self.db.owner(user), int(self.clock())
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, f"SELECT data FROM {self.table} WHERE owner=? AND id=? AND status=?",
                            (owner, id, previous))
            row = cur.fetchone()
            if row:
                job = self.decode(row[0])
                job.update(changes)
                if job["status"] == "ready":
                    job.pop("error", None)
                    job.pop("asset_status", None)
                next_poll = now + POLL_INTERVAL if job["status"] == "running" else FINISHED_POLL
                self.db.execute(cur, f"""UPDATE {self.table} SET status=?, next_poll=?, data=?
                      WHERE owner=? AND id=? AND status=?""",
                    (job["status"], next_poll, self.encode(job), owner, id, previous))
                conn.commit()

    def pollable(self, user):
        owner, now = self.db.owner(user), int(self.clock())
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            # Jobs rejected by the previous URL parser get one new lookup without a generation request.
            self.db.execute(cur, f"""UPDATE {self.table}
                   SET next_poll=CASE WHEN status='running' THEN ? ELSE ? END
                   WHERE owner=? AND created>=? AND next_poll<=?
                   AND (status='running' OR (status='failed' AND next_poll>?)) RETURNING data""",
                            (now + POLL_INTERVAL, FINISHED_POLL, owner, now - DAY, now, FINISHED_POLL))
            rows = cur.fetchall()
            conn.commit()
            jobs = [self.decode(row[0]) for row in rows]
            return [job for job in jobs if job["status"] == "running"
                    or (job.get("error") == "video_file_unavailable" and job.get("task"))]

    def recent(self, user):
        now = int(self.clock())
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, f"""SELECT data FROM {self.table} WHERE owner=? AND created>=?
                                    ORDER BY created DESC, id DESC LIMIT 20""", (self.db.owner(user), now - DAY))
            jobs = [self.decode(row[0]) for row in cur.fetchall()]
        for row in jobs:
            row.pop("task", None)
            row.pop("provider", None)
            if row["status"] == "submitting" and row["created"] < now - MAX_AGE:
                row.update(status="failed", error=f"{self.kind}_result_timeout")
        return jobs


def setup_studio_video(app, *, store, session_for, same_origin, json_response, key=None, provider=None, legacy=None):
    key = os.getenv("VELIA_AGNES_VIDEO_API_KEY", "").strip() if key is None else key.strip()
    enabled = bool(store and (key or provider))
    if enabled:
        async def lifecycle(_app):
            nonlocal provider, legacy
            await asyncio.to_thread(store.initialize)
            if provider:
                yield
                return
            timeout = ClientTimeout(total=12, connect=4)
            async with ClientSession(timeout=timeout, cookie_jar=DummyCookieJar()) as client:
                provider = AgnesVideo(client, key)
                legacy_key = os.getenv("VELIA_BIGMODEL_VIDEO_API_KEY", "").strip()
                if legacy_key:
                    legacy = BigModelVideo(client, legacy_key)
                yield

        app.cleanup_ctx.append(lifecycle)

    async def route(request):
        def respond(value, status=200):
            response = json_response(value, status)
            response.headers["Cache-Control"] = "no-store"
            return response
        try:
            require(request.method == "GET" or same_origin(request), "invalid_origin", 403)
            session = await session_for(request)
            require(session, "unauthorized", 401)
            if not enabled:
                require(request.method == "GET", "video_unavailable", 503)
                return respond({"ok": True, "enabled": False, "jobs": []})
            user = session.user_id
            if request.method == "POST":
                payload = await request.clone(client_max_size=5000).json()
                require(isinstance(payload, dict) and set(payload) == {"id", "prompt"}, "video_invalid")
                id, prompt = payload["id"], payload["prompt"]
                require(isinstance(id, str) and re.fullmatch(ID, id), "video_invalid")
                require(isinstance(prompt, str) and 3 <= len(prompt.strip()) <= 500 and "\0" not in prompt, "video_invalid")
                if await asyncio.to_thread(store.reserve, user, id, prompt.strip()):
                    try:
                        task = await provider.submit(prompt.strip(), id)
                    except VideoProviderError as exc:
                        LOG.warning("VELIA_STUDIO_VIDEO_SUBMISSION_REJECTED status=%d", exc.http_status)
                        await asyncio.to_thread(store.update, user, id, "submitting", {
                            "status": "failed", "error": exc.code, "provider_status": exc.http_status,
                        })
                    except MissionError as exc:
                        await asyncio.to_thread(store.update, user, id, "submitting", {"status": "failed", "error": exc.code})
                    except (ClientError, TimeoutError, ValueError, TypeError):
                        await asyncio.to_thread(store.update, user, id, "submitting",
                                                {"status": "failed", "error": "video_submission_uncertain"})
                    else:
                        await asyncio.to_thread(store.update, user, id, "submitting",
                                                {"status": "running", "task": task})
            else:
                for row in await asyncio.to_thread(store.pollable, user):
                    poller = provider if row.get("provider") == "agnes" else legacy
                    try:
                        result = (await poller.status(row["task"]) if poller else
                                  {"status": "failed", "error": "video_provider_unavailable"})
                    except (MissionError, ClientError, TimeoutError, ValueError, TypeError):
                        result = None
                    if not result and row["created"] < int(store.clock()) - MAX_AGE:
                        result = {"status": "failed", "error": "video_result_timeout"}
                    if result:
                        await asyncio.to_thread(store.update, user, row["id"], row["status"], result)
            jobs = await asyncio.to_thread(store.recent, user)
            response = {"ok": True, "enabled": True, "jobs": jobs}
            if (request.method == "GET" and request.query.get("check_provider") == "1"
                    and isinstance(provider, AgnesVideo)
                    and any(job.get("error") == "video_provider_unavailable" for job in jobs)):
                response["provider_access"] = await provider.access_status()
            return respond(response)
        except MissionError as exc:
            return respond({"ok": False, "error": exc.code}, exc.status)
        except (ValueError, TypeError, web.HTTPRequestEntityTooLarge):
            return respond({"ok": False, "error": "video_invalid"}, 400)
        except AuthenticationUnavailable:
            return respond({"ok": False, "error": "video_unavailable"}, 503)
        except Exception:
            LOG.error("VELIA_STUDIO_VIDEO_REQUEST_FAILED")
            return respond({"ok": False, "error": "video_unavailable"}, 503)

    app.router.add_get("/web-api/v1/studio-video", route)
    app.router.add_post("/web-api/v1/studio-video", route)
    return enabled
