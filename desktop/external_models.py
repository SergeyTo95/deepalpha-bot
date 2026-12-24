"""Account-scoped credentials and bounded, user-funded model requests."""
import asyncio
import base64
from contextlib import closing
import hmac
import json
import re
import time

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web
from cryptography.fernet import Fernet

from desktop.auth_admission import AuthAdmission
from desktop import agent_credit_client as billing
from desktop.guest_store import GuestStore
from velia_desktop_routes import AuthenticationUnavailable

OPENROUTER = "https://openrouter.ai/api/v1"
MODEL_ID = "velia-external"
MODEL_PATTERN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*/[a-zA-Z0-9][a-zA-Z0-9_.:-]*")
KEY_PATTERN = re.compile(r"sk-or-v1-[A-Za-z0-9_-]{16,180}")
MAX_CONTEXT = 32000
MAX_MESSAGES = 32
MAX_REPLY_BYTES = 512 * 1024


class ExternalModelError(Exception):
    def __init__(self, code, status):
        super().__init__(code)
        self.status = status


class ExternalModelStore(GuestStore):
    def __init__(self, dsn=None, *, session_key, sqlite_path=None):
        super().__init__(dsn, sqlite_path=sqlite_path)
        secret = session_key.encode()
        self.index_key = hmac.digest(secret, b"velia-external-model-index-v1", "sha256")
        self.cipher = Fernet(base64.urlsafe_b64encode(
            hmac.digest(secret, b"velia-external-model-encryption-v1", "sha256")))

    def initialize(self):
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_external_model_connections (
                account_hash TEXT PRIMARY KEY, model TEXT NOT NULL, encrypted_key TEXT NOT NULL)""")
            conn.commit()

    def account(self, user_id):
        return hmac.digest(self.index_key, str(user_id).encode(), "sha256").hex()

    def status(self, user_id):
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            self.execute(cur, "SELECT model FROM velia_external_model_connections WHERE account_hash = ?",
                         (self.account(user_id),))
            row = cur.fetchone()
        return row[0] if row else None

    def load(self, user_id):
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            self.execute(cur, "SELECT model, encrypted_key FROM velia_external_model_connections WHERE account_hash = ?",
                         (self.account(user_id),))
            row = cur.fetchone()
        return (row[0], self.cipher.decrypt(row[1].encode()).decode()) if row else None

    def save(self, user_id, model, key):
        encrypted = self.cipher.encrypt(key.encode()).decode()
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            self.execute(cur, """INSERT INTO velia_external_model_connections (account_hash, model, encrypted_key)
                VALUES (?, ?, ?) ON CONFLICT (account_hash) DO UPDATE
                SET model = excluded.model, encrypted_key = excluded.encrypted_key""",
                (self.account(user_id), model, encrypted))
            conn.commit()

    def delete(self, user_id):
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            self.execute(cur, "DELETE FROM velia_external_model_connections WHERE account_hash = ?",
                         (self.account(user_id),))
            conn.commit()


def valid_model(model):
    return (isinstance(model, str) and len(model) <= 140
            and not model.lower().startswith("openrouter/") and MODEL_PATTERN.fullmatch(model) is not None)


def checked_input(data):
    if not isinstance(data, dict) or set(data) != {"model", "messages"} or not valid_model(data["model"]):
        raise ExternalModelError("external_model_invalid_request", 400)
    messages = data["messages"]
    if (not isinstance(messages, list) or not 1 <= len(messages) <= MAX_MESSAGES
            or any(not isinstance(item, dict) or set(item) != {"role", "content"}
                   or item["role"] not in ("user", "assistant") or not isinstance(item["content"], str)
                   or not item["content"].strip() for item in messages)
            or messages[-1]["role"] != "user"
            or sum(len(item["content"]) for item in messages) > MAX_CONTEXT):
        raise ExternalModelError("external_model_invalid_request", 400)
    return data["model"], messages


class OpenRouter:
    def __init__(self, client):
        self.client = client
        self.models = {}
        self.expires = 0
        self.lock = asyncio.Lock()

    async def validate_key(self, key):
        async with self.client.get(OPENROUTER + "/key", headers={"Authorization": f"Bearer {key}"},
                                   allow_redirects=False) as response:
            self.check_status(response.status)

    async def model_catalog(self):
        async with self.lock:
            if time.monotonic() < self.expires:
                return self.models
            async with self.client.get(OPENROUTER + "/models", allow_redirects=False) as response:
                self.check_status(response.status)
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > 4 * 1024 * 1024:
                        raise ExternalModelError("external_model_unavailable", 503)
            records = json.loads(raw)["data"]
            self.models = {
                item["id"]: item.get("name")[:160] if isinstance(item.get("name"), str) else item["id"]
                for item in records if isinstance(item, dict) and valid_model(item.get("id"))
                and isinstance(item.get("architecture"), dict)
                and "text" in (item["architecture"].get("input_modalities") or [])
                and "text" in (item["architecture"].get("output_modalities") or [])
            }
            self.expires = time.monotonic() + 300
            return self.models

    def completion(self, key, model, messages):
        return self.client.post(OPENROUTER + "/chat/completions", allow_redirects=False,
                                headers={"Authorization": f"Bearer {key}"},
                                json={"model": model, "messages": messages, "stream": True, "max_tokens": 2048,
                                      "provider": {"require_parameters": True}})

    @staticmethod
    def check_status(status):
        if status == 200:
            return
        if status in (401, 403):
            raise ExternalModelError("external_model_key_rejected", 422)
        if status == 402:
            raise ExternalModelError("external_model_provider_balance", 422)
        if status == 429:
            raise ExternalModelError("external_model_rate_limit", 429)
        if status in (400, 404):
            raise ExternalModelError("external_model_not_supported", 422)
        raise ExternalModelError("external_model_unavailable", 503)


def setup_external_models(app, *, store, session_for, same_origin, json_response, stream_frames, persona):
    """Only the authenticated browser chat can use external credentials."""
    admission = AuthAdmission(attempts=30, concurrent=12)
    owners = set()
    provider = None
    initialized = False
    init_lock = asyncio.Lock()

    if store:
        async def open_provider(_app):
            nonlocal provider
            async with ClientSession(timeout=ClientTimeout(total=75, connect=5, sock_read=25),
                                     cookie_jar=DummyCookieJar(), trust_env=False) as client:
                provider = OpenRouter(client)
                yield

        app.cleanup_ctx.append(open_provider)

    def respond(result, status=200):
        response = json_response(result, status)
        response.headers["Cache-Control"] = "no-store"
        return response

    def error(code, status):
        return respond({"ok": False, "error": code}, status)

    async def database(method, *args):
        nonlocal initialized
        try:
            if not initialized:
                async with init_lock:
                    if not initialized:
                        await asyncio.to_thread(store.initialize)
                        initialized = True
            return await asyncio.to_thread(method, *args)
        except Exception:
            # Database diagnostics may contain credential-bearing connection strings.
            raise ExternalModelError("external_model_unavailable", 503) from None

    async def body(request, limit):
        if (request.content_length or 0) > limit:
            raise ExternalModelError("external_model_invalid_request", 413)
        raw = bytearray()
        async for chunk in request.content.iter_chunked(8192):
            raw.extend(chunk)
            if len(raw) > limit:
                raise ExternalModelError("external_model_invalid_request", 413)
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise ExternalModelError("external_model_invalid_request", 400) from None

    async def stream(request, key, model, messages, meter=None):
        async with provider.completion(key, model, [{"role": "system", "content": persona}, *messages]) as source:
            provider.check_status(source.status)
            if source.content_type != "text/event-stream":
                raise ExternalModelError("external_model_unavailable", 503)
            response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store",
                                                   "X-Accel-Buffering": "no"})
            await response.prepare(request)
            sent = 0
            # Meter only a trustworthy, nonempty terminal completion from the
            # existing sanitizer. Never charge a partial/error/aborted stream.
            active = meter is not None and meter.started
            has_text = finished = False
            try:
                async for chunk in stream_frames(request, source.content):
                    sent += len(chunk)
                    if sent > MAX_REPLY_BYTES:
                        raise ValueError("response too large")
                    if active:
                        if chunk == b"data: [DONE]\n\n":
                            if not has_text or not finished:
                                raise ValueError("incomplete_model_answer")
                            await meter.finish(True)
                            await response.write(chunk)
                            break
                        # stream_frames emits normalized, individual SSE frames.
                        parsed=json.loads(chunk.removeprefix(b"data: ").strip())
                        if parsed.get("error"):
                            raise ValueError("model_error")
                        choice=parsed["choices"][0]
                        content=choice["delta"].get("content")
                        has_text=has_text or isinstance(content,str) and bool(content.strip())
                        reason=choice.get("finish_reason")
                        if reason is not None:
                            if reason not in {"stop","length"}:
                                raise ValueError("incomplete_model_answer")
                            finished=True
                    await response.write(chunk)
                if active and not meter.finished:
                    raise ValueError("incomplete_model_answer")
            except billing.MeterError:
                if request.transport is not None and not request.transport.is_closing():
                    await response.write(b'data: {"error":{"message":"credit_meter_unavailable"}}\n\n')
            except (ClientError, TimeoutError, ValueError, AttributeError, TypeError, KeyError, IndexError, ConnectionError):
                if request.transport is not None and not request.transport.is_closing():
                    await response.write(b'data: {"error":{"message":"external_model_unavailable"}}\n\n')
            await response.write_eof()
            return response

    async def handle(request):
        action = request.match_info["action"]
        if request.method == "POST" and not same_origin(request):
            return error("invalid_origin", 403)
        try:
            session = await session_for(request)
        except AuthenticationUnavailable:
            return error("authentication_unavailable", 503)
        if session is None:
            return error("unauthorized", 401)
        if store is None or provider is None:
            return error("external_model_unavailable", 503)
        owner = session.user_id
        if not admission.admit(request, source=owner) or (request.method == "POST" and owner in owners):
            return error("external_model_rate_limit", 429)
        try:
            async with admission.slots:
                if request.method == "GET":
                    if action == "catalog":
                        models = await provider.model_catalog()
                        return respond({"ok": True, "models": [{"id": key, "name": name} for key, name in models.items()]})
                    return respond({"ok": True, "model": await database(store.status, owner)})
                owners.add(owner)
                try:
                    if action == "disconnect":
                        await database(store.delete, owner)
                        return respond({"ok": True, "model": None})
                    if action == "connect":
                        data = await body(request, 4096)
                        if (not isinstance(data, dict) or set(data) != {"model", "key"} or not valid_model(data["model"])
                                or not isinstance(data["key"], str)
                                or (data["key"] and KEY_PATTERN.fullmatch(data["key"]) is None)):
                            return error("external_model_invalid_connection", 400)
                        key = data["key"]
                        if not key:
                            current = await database(store.load, owner)
                            if current is None:
                                return error("external_model_invalid_connection", 400)
                            key = current[1]
                        if data["model"] not in await provider.model_catalog():
                            return error("external_model_not_supported", 422)
                        await provider.validate_key(key)
                        await database(store.save, owner, data["model"], key)
                        return respond({"ok": True, "model": data["model"]})
                    model, messages = checked_input(await body(request, 144000))
                    credential = await database(store.load, owner)
                    if credential is None or credential[0] != model:
                        return error("external_model_connection_changed", 409)
                    # Only the saved owner credential can reach this point.
                    # Gateway calls the authority even in preview mode; the
                    # authority itself determines the plan, price and enablement.
                    rights=getattr(session,"plan_access",None) or {}
                    meter=billing.ByokAdmission(owner) if billing.enabled() or rights.get("byok_tariff_active") is True or rights.get("byok_meter") is True else None
                    try:
                        if meter is not None:
                            await meter.reserve()
                        return await stream(request, credential[1], model, messages,meter)
                    except billing.MeterError as exc:
                        return error(exc.code,exc.status)
                    finally:
                        if meter is not None and meter.started and not meter.finished:
                            # Release on provider error, cancellation or disconnect.
                            await asyncio.shield(meter.finish(False))
                finally:
                    owners.discard(owner)
        except ExternalModelError as exc:
            return error(str(exc), exc.status)
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError):
            return error("external_model_unavailable", 503)

    app.router.add_get(r"/web-api/v1/external-model/{action:status|catalog}", handle)
    app.router.add_post(r"/web-api/v1/external-model/{action:connect|disconnect|chat}", handle)
