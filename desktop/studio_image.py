"""Authenticated text-to-image generation in Studio."""
import asyncio
from contextlib import closing
import logging
import os
import re
import time
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web
from yarl import URL

from desktop.mission_schema import MissionError, require
from desktop.studio_video import AGNES_API, AGNES_MEDIA_HOSTS, DAY, ID, StudioVideoStore, VideoProviderError, video_request
from velia_desktop_routes import AuthenticationUnavailable

MODEL = "agnes-image-2.5-flash"
MODEL_TITLE = "Agnes Image 2.5 Flash"
RESOLUTION = "2K"
FREE_ACCOUNT_LIMIT = 3
PAID_PLANS = frozenset({"plus", "pro", "max"})
PRICE_URL = "https://wiki.agnes-ai.com/en/docs/agnes-image-25-flash.md"
PRICE_RESPONSE_LIMIT = 128 * 1024
PRICE_CHECK_SECONDS = 60
IMAGE_CSP = " ".join(f"https://{host}" for host in AGNES_MEDIA_HOSTS)
MAX_DOWNLOAD_BYTES = 24 * 1024 * 1024
DOWNLOAD_TIMEOUT = ClientTimeout(total=45, connect=6, sock_read=12)
LOG = logging.getLogger(__name__)


class StudioImageStore(StudioVideoStore):
    table = "velia_studio_image_jobs"
    index = "velia_studio_image_created"
    kind = "image"
    lock_id = 5200173267557462102
    count_failed_for_account = False

    def __init__(self, db, *, daily_limit=2000, account_limit=20):
        super().__init__(db, daily_limit=daily_limit, account_limit=account_limit)

    def reserve_for_plan(self, user, id, prompt, plan):
        paid = isinstance(plan, str) and plan in PAID_PLANS
        limit = self.account_limit if paid else min(FREE_ACCOUNT_LIMIT, self.account_limit)
        return self.reserve(user, id, prompt, account_limit=limit)

    def ready_url(self, user, id):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, f"""SELECT data FROM {self.table}
                WHERE owner=? AND id=? AND status='ready' AND created>=?""",
                            (self.db.owner(user), id, int(self.clock()) - DAY))
            row = cur.fetchone()
        return image_url(self.decode(row[0]).get("url")) if row else None


def image_url(value):
    if not isinstance(value, str) or len(value) > 8192 or any(
            c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    try:
        parts = urlsplit(value)
        if (parts.scheme == "https" and parts.hostname in AGNES_MEDIA_HOSTS
                and "@" not in parts.netloc and parts.port in {None, 443} and not parts.fragment
                and parts.path.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))):
            return value
    except ValueError:
        pass
    return None


async def download_image(request, client, url, id):
    async with client.get(URL(url, encoded=True), allow_redirects=False, auto_decompress=False,
                          headers={"Accept-Encoding": "identity"}, timeout=DOWNLOAD_TIMEOUT) as source:
        length = source.content_length
        require(source.status == 200 and source.headers.get("Content-Encoding", "identity") == "identity"
                and (length is None or 12 <= length <= MAX_DOWNLOAD_BYTES), "image_file_unavailable", 502)
        beginning = await source.content.readexactly(12)
        if beginning.startswith(b"\x89PNG\r\n\x1a\n"):
            mime, extension = "image/png", "png"
        elif beginning.startswith(b"\xff\xd8\xff"):
            mime, extension = "image/jpeg", "jpg"
        elif beginning.startswith(b"RIFF") and beginning[8:12] == b"WEBP":
            mime, extension = "image/webp", "webp"
        else:
            raise MissionError("image_file_unavailable", 502)

        response = web.StreamResponse(headers={
            "Content-Type": mime,
            "Content-Disposition": f'attachment; filename="velia-image-{id[:8]}.{extension}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
        if length is not None:
            response.content_length = length
        await response.prepare(request)
        try:
            await response.write(beginning)
            total = len(beginning)
            async for chunk in source.content.iter_chunked(65536):
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Image download exceeds size limit")
                await response.write(chunk)
            await response.write_eof()
        except (ClientError, TimeoutError, ValueError, OSError):
            # Interrupt the response so a partial transfer isn't saved as a complete file.
            if request.transport is not None:
                request.transport.close()
        return response


def image_offer_is_free(markdown):
    if f"# {MODEL_TITLE}" not in markdown.splitlines():
        return False
    parts = re.split(r"^## Pricing[ \t]*$", markdown, flags=re.MULTILINE)
    if len(parts) != 2:
        return False
    section = re.split(r"^## ", parts[1], maxsplit=1, flags=re.MULTILINE)[0]
    rows = [[cell.strip() for cell in row.strip().strip("|").split("|")]
            for row in section.splitlines() if row.strip().startswith("|")]
    if not rows or rows[0] != ["Billing item", "List price", "Angel User Trial Price"]:
        return False
    prices = [row[2].strip("*` ") for row in rows
              if len(row) == 3 and row[0] == f"{RESOLUTION} output image"]
    return len(prices) == 1 and prices[0] in {"$0", "$0.00"}


class AgnesImagePromotion:
    def __init__(self, client):
        self.client = client
        self.paywall = False
        self.free = False
        self.check_after = 0
        self.lock = asyncio.Lock()

    def disable_for_billing(self):
        self.paywall = True

    async def available(self):
        if self.paywall:
            return False
        async with self.lock:
            if not self.paywall and time.monotonic() >= self.check_after:
                was_free = self.free
                self.free = False
                try:
                    async with self.client.get(PRICE_URL, allow_redirects=False,
                            headers={"Accept": "text/markdown", "Cache-Control": "no-cache"},
                            timeout=ClientTimeout(total=6, connect=3)) as response:
                        if response.status == 200:
                            body = bytearray()
                            async for chunk in response.content.iter_chunked(8192):
                                body.extend(chunk)
                                if len(body) > PRICE_RESPONSE_LIMIT:
                                    raise ValueError("Price document exceeds size limit")
                            self.free = image_offer_is_free(body.decode("utf-8"))
                except (ClientError, TimeoutError, ValueError, OSError):
                    pass
                self.check_after = time.monotonic() + PRICE_CHECK_SECONDS
                if was_free != self.free or not self.free:
                    LOG.info("VELIA_STUDIO_IMAGE_TRIAL confirmed_free=%s", self.free)
            return self.free and not self.paywall


class AgnesImage:
    def __init__(self, client, key):
        self.client = client
        self.headers = {"Authorization": "Bearer " + key}

    async def generate(self, prompt):
        output = await video_request(self.client, "POST", AGNES_API + "/v1/images/generations", self.headers,
                                     json={"model": MODEL, "size": RESOLUTION, "ratio": "1:1", "prompt": prompt})
        rows = output.get("data")
        raw = rows[0].get("url") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        url = image_url(raw)
        if not url:
            LOG.warning("VELIA_STUDIO_IMAGE_MISSING_RESULT")
            raise MissionError("image_file_unavailable", 502)
        return url


def setup_studio_image(app, *, store, session_for, same_origin, json_response, plan_for=None,
                       provider=None, promotion=None, allow_generation=True):
    key = (os.getenv("VELIA_AGNES_IMAGE_API_KEY") or os.getenv("VELIA_AGNES_VIDEO_API_KEY", "")).strip()
    pending = set()
    download_client = None

    async def lifecycle(_app):
        nonlocal provider, promotion, download_client
        await asyncio.to_thread(store.initialize)
        async with ClientSession(timeout=ClientTimeout(total=75, connect=6), cookie_jar=DummyCookieJar()) as client:
            if allow_generation and provider is None and key:
                provider = AgnesImage(client, key)
                promotion = AgnesImagePromotion(client)
            download_client = client
            yield
            tasks = tuple(pending)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    if store is not None:
        app.cleanup_ctx.append(lifecycle)

    async def generation_available():
        return allow_generation and provider is not None and (promotion is None or await promotion.available())

    async def generate(user, id, prompt):
        try:
            require(await generation_available(), "image_maintenance", 503)
            result = {"status": "ready", "url": await provider.generate(prompt)}
        except VideoProviderError as exc:
            LOG.warning("VELIA_STUDIO_IMAGE_UPSTREAM status=%d", exc.http_status)
            error = exc.code.replace("video_", "image_", 1)
            if exc.http_status == 402:
                if promotion is not None:
                    promotion.disable_for_billing()
                error = "image_maintenance"
            result = {"status": "failed", "error": error, "provider_status": exc.http_status}
        except MissionError as exc:
            result = {"status": "failed", "error": exc.code}
        except (ClientError, TimeoutError, ValueError, TypeError):
            result = {"status": "failed", "error": "image_generation_failed"}
        try:
            await asyncio.to_thread(store.update, user, id, "submitting", result)
        except Exception:
            LOG.error("VELIA_STUDIO_IMAGE_RESULT_NOT_STORED")

    async def route(request):
        try:
            require(request.method == "GET" or same_origin(request), "invalid_origin", 403)
            session = await session_for(request)
            require(session, "unauthorized", 401)
            require(store is not None, "image_maintenance", 503)
            if request.method == "POST":
                payload = await request.clone(client_max_size=8000).json()
                require(isinstance(payload, dict) and set(payload) == {"id", "prompt"}, "image_invalid")
                id, prompt = payload["id"], payload["prompt"]
                require(isinstance(id, str) and re.fullmatch(ID, id), "image_invalid")
                require(isinstance(prompt, str) and 3 <= len(prompt.strip()) <= 1000 and "\0" not in prompt, "image_invalid")
                require(await generation_available(), "image_maintenance", 503)
                plan = await plan_for(session) if plan_for is not None else "free"
                if await asyncio.to_thread(store.reserve_for_plan, session.user_id, id, prompt.strip(), plan):
                    task = asyncio.create_task(generate(session.user_id, id, prompt.strip()))
                    pending.add(task)
                    task.add_done_callback(pending.discard)
            return json_response({"ok": True, "maintenance": not await generation_available(),
                                  "jobs": await asyncio.to_thread(store.recent, session.user_id)})
        except MissionError as exc:
            return json_response({"ok": False, "error": exc.code}, exc.status)
        except (ValueError, TypeError, web.HTTPRequestEntityTooLarge):
            return json_response({"ok": False, "error": "image_invalid"}, 400)
        except AuthenticationUnavailable:
            return json_response({"ok": False, "error": "image_unavailable"}, 503)

    async def download(request):
        try:
            session = await session_for(request)
            require(session, "unauthorized", 401)
            require(store is not None, "image_unavailable", 503)
            id = request.match_info["id"]
            require(re.fullmatch(ID, id), "image_file_unavailable", 404)
            url = await asyncio.to_thread(store.ready_url, session.user_id, id)
            require(url, "image_file_unavailable", 404)
            return await download_image(request, download_client, url, id)
        except MissionError as exc:
            return json_response({"ok": False, "error": exc.code}, exc.status)
        except AuthenticationUnavailable:
            return json_response({"ok": False, "error": "image_unavailable"}, 503)
        except (ClientError, TimeoutError, OSError, ValueError, asyncio.IncompleteReadError):
            return json_response({"ok": False, "error": "image_file_unavailable"}, 502)

    app.router.add_get("/web-api/v1/studio-image", route)
    app.router.add_post("/web-api/v1/studio-image", route)
    app.router.add_get("/web-api/v1/studio-image/{id}/download", download, allow_head=False)
    return store is not None
