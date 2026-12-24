"""Isolated Desktop and optional Web preview using VELIA device authentication.

Account data stays with the fixed identity authority. Optional guest access
uses the existing preview database only for persistent quota counters. The Web
adapter uses encrypted, HttpOnly cookies; authority cookies are ignored.
Only a fixed identity authority receives account tokens; model keys stay here.
"""
import velia_free_models as free_models
import asyncio
from dataclasses import dataclass
from velia_code_quality import spec_guidance

import json
import logging
import os
import re
import time
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, TCPConnector, TraceConfig, web
from velia_desktop_routes import (AuthenticationUnavailable, setup_velia_desktop_routes,
                                 account_allowed as allowed, public_access_enabled)
from desktop.web_routes import prepare_web_payload, public_web_stream, setup_web_routes, WEB_CHAT, WEB_MODEL, WEB_SESSION
from desktop.admin_proxy import setup_owner_admin_proxy
from desktop.auth_admission import AuthAdmission
from velia_quantum_provider import MODEL_ID as QUANTUM_ID

MAX_AUTH_BODY = 16 * 1024
MAX_AUTH_RESPONSE = 64 * 1024
MAX_AGENT_RESPONSE = 1024 * 1024
MAX_TAKEOVER_RESPONSE = 5 * 1024 * 1024
CLIENT = web.AppKey("identity_client", ClientSession)
READY = web.AppKey("identity_ready", bool)
ACCESS = re.compile(r"va_[A-Za-z0-9_-]{16,256}\Z")
REFRESH = re.compile(r"vr_[A-Za-z0-9_-]{16,256}\Z")


def voice_authority_trace():
    trace=TraceConfig()

    def capture(key):
        async def event(_session, context, _params):
            timing=context.trace_request_ctx
            if isinstance(timing,dict):
                timing[key]=time.monotonic()
        return event

    trace.on_connection_queued_start.append(capture("queue_started"))
    trace.on_connection_queued_end.append(capture("queue_finished"))
    trace.on_connection_create_start.append(capture("connect_started"))
    trace.on_connection_create_end.append(capture("connect_finished"))
    trace.on_connection_reuseconn.append(capture("reused"))
    return trace


def https_origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("Identity and browser addresses must be HTTPS origins")
    return value.rstrip("/")


def internal_agent_origin(value):
    parsed = urlsplit(value)
    private_http = parsed.scheme == "http" and (
        parsed.hostname == "127.0.0.1" or parsed.hostname == "localhost"
        or (parsed.hostname or "").endswith(".railway.internal")
    )
    if ((parsed.scheme != "https" and not private_http) or not parsed.hostname
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment):
        raise ValueError("Browser Agent must use HTTPS or a Railway-private HTTP origin")
    return value.rstrip("/")


@dataclass(frozen=True)
class GatewayConfig:
    auth_origin: str
    browser_origin: str
    admin_origin: str = ""
    agent_origin: str = ""

    @classmethod
    def from_env(cls):
        auth_origin = https_origin(os.environ["VELIA_DESKTOP_AUTH_ORIGIN"])
        admin_raw = str(os.getenv("VELIA_DESKTOP_ADMIN_ORIGIN", "") or "").strip()
        agent_raw = str(os.getenv("VELIA_AGENT_CORE_BROWSER_ORIGIN", "") or "").strip()
        return cls(
            auth_origin,
            https_origin(os.environ["VELIA_DESKTOP_BROWSER_ORIGIN"]),
            https_origin(admin_raw) if admin_raw else auth_origin,
            internal_agent_origin(agent_raw) if agent_raw else "",
        )


def json_response(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store",
        "Pragma": "no-cache", "X-Content-Type-Options": "nosniff"})


def valid_session(data):
    return (isinstance(data, dict) and data.get("ok") is True
            and isinstance(data.get("access_token"), str) and ACCESS.fullmatch(data["access_token"])
            and isinstance(data.get("refresh_token"), str) and REFRESH.fullmatch(data["refresh_token"])
            and type(data.get("access_expires_in")) is int
            and 1 <= data["access_expires_in"] <= 86400)


def create_app(config=None, *, check_identity=True, web_origin=None, guest_store=None, web_search=None):
    config = config or GatewayConfig.from_env()
    app = web.Application(client_max_size=MAX_AUTH_BODY)
    exchanges = AuthAdmission(attempts=60, concurrent=4)
    refreshes = AuthAdmission(attempts=60, concurrent=4)
    if web_search is not None or os.getenv("VELIA_WEB_SEARCH_ENABLED") == "true":
        import asyncio
        from desktop.guest_store import GuestStore
        from desktop.web_search import WebSearch
        store = guest_store or GuestStore(os.environ["VELIA_WEB_GUEST_DATABASE_URL"])
        web_search = web_search or WebSearch(store=store)
        async def search_lifecycle(application):
            await asyncio.to_thread(web_search.store.initialize_search)
            yield
        app.cleanup_ctx.append(search_lifecycle)

    async def upstream(method, path, *, token=None, data=None, idempotency_key=None):
        headers = {"User-Agent": "VELIA-Desktop-Gateway/0.2"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        billing = path.startswith("/mobile-api/v1/economy/creem/")
        game_export = path == "/mobile-api/v1/developer/github/game-export"
        try:
            async with app[CLIENT].request(method, config.auth_origin + path, headers=headers,
                    json=data, allow_redirects=False,
                    timeout=ClientTimeout(total=360, sock_read=300) if any(x in path for x in ('/generate', '/literature', '/synthesize', '/runs', '/research')) else ClientTimeout(total=45 if path=='/v1/search' else 160 if path.startswith('/v1/voice/') else 150 if path in ('/v1/chat/completions','/v1/vision/analyze') else 120 if game_export else 90 if path.startswith('/mobile-api/v1/economy/creem-test/') or path=='/mobile-api/v1/economy/creem/upgrade-plus' else 45 if path=='/mobile-api/v1/economy/creem/checkout' else 25)) as response:
                body = bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    body.extend(chunk)
                    limit = 6 * 1024 * 1024 if path=='/v1/voice/speech' else MAX_AUTH_RESPONSE if path.startswith('/mobile-api/v1/auth/') else (8 * 1024 * 1024 if re.fullmatch(r'/mobile-api/v1/notebook/materials/[a-f0-9-]{36}', path) else 2 * 1024 * 1024)
                    if len(body) > limit:
                        raise AuthenticationUnavailable()
                try:
                    result = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    if billing:
                        logging.getLogger(__name__).warning('Creem relay rejected non-JSON response status=%s', response.status)
                        return 503, {'ok': False, 'error': 'billing_upstream_invalid_response'}
                    raise
                if not isinstance(result, dict) or response.status not in {200, 201, 202, 400, 401, 402, 403, 404, 408, 409, 411, 413, 415, 422, 429, 500, 502, 503, 504}:
                    raise AuthenticationUnavailable()
                return response.status, result
        except (ClientError, TimeoutError, ValueError, OSError) as exc:
            raise AuthenticationUnavailable() from exc

    async def binary_upstream(request, path, token):
        headers = {'Authorization': 'Bearer ' + token}
        if re.fullmatch(r'/mobile-api/v1/conversations/[A-Za-z0-9_-]{1,128}/attachments', path):
            mode = request.headers.get('X-Velia-Chat-Mode')
            if mode is None:
                return json_response({'ok': False, 'error': 'selected_model_files_unavailable'}, 409)
            if mode is not None:
                if mode not in {'pro', 'flash', 'quantum'}:
                    return json_response({'ok': False, 'error': 'invalid_chat_mode'}, 400)
                permission = await authorize_model(token, 'velia-' + mode, files=True)
                if permission:
                    return json_response({'ok': False, 'error': permission[0]}, permission[1])
                headers['X-Velia-Chat-Mode'] = mode
                analysis=request.headers.get('X-Velia-Image-Analysis','auto')
                if analysis not in {'auto','visual','ocr','detail'}:
                    return json_response({'ok':False,'error':'invalid_image_analysis_mode'},400)
                if analysis!='auto':headers['X-Velia-Image-Analysis']=analysis
                if mode in {'flash', 'quantum'}:
                    # A capability read and upload may hit different rolling replicas.
                    # Old backends have no such route, so they cannot run legacy vision.
                    path += '/selected'
        if request.headers.get('Idempotency-Key'):
            key = request.headers['Idempotency-Key']
            if not re.fullmatch(r'[A-Za-z0-9:_-]{8,128}', key):
                return json_response({'ok': False, 'error': 'invalid_request'}, 400)
            headers['Idempotency-Key'] = key
        body = None
        if request.method != 'GET':
            body = bytearray()
            async for chunk in request.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 16 * 1024 * 1024:
                    raise web.HTTPRequestEntityTooLarge(max_size=16 * 1024 * 1024, actual_size=len(body))
            headers['Content-Type'] = request.headers.get('Content-Type', 'application/octet-stream')
            if request.method == 'PUT':
                digest = request.headers.get('X-Velia-Chunk-SHA256', '')
                if not re.fullmatch('[a-f0-9]{64}', digest):
                    return json_response({'ok': False, 'error': 'invalid_medical_chunk_hash'}, 400)
                headers['X-Velia-Chunk-SHA256'] = digest
        try:
            async with app[CLIENT].request(request.method, config.auth_origin + path,
                    headers=headers, data=body, allow_redirects=False,
                    timeout=ClientTimeout(total=180, sock_read=120)) as response:
                if path.endswith('/attachments/selected') and response.status == 404:
                    return json_response({'ok': False, 'error': 'selected_model_files_unavailable'}, 503)
                if request.method != 'GET' or response.status != 200:
                    raw = await response.content.read(65537)
                    if len(raw) > 65536 or response.status not in {200, 201, 202, 400, 401, 403, 404, 409, 411, 413, 415, 422, 429, 500, 502, 503}:
                        raise AuthenticationUnavailable()
                    from desktop.feature_routes import safe_result
                    return json_response(safe_result(json.loads(raw)), response.status)
                mime = response.headers.get('Content-Type', '').split(';')[0]
                if mime not in {'image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'audio/wav', 'audio/mpeg', 'audio/ogg', 'audio/x-wav'}:
                    raise AuthenticationUnavailable()
                output = web.StreamResponse(headers={'Content-Type': mime, 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
                await output.prepare(request)
                total = 0
                async for chunk in response.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > 128 * 1024 * 1024:
                        raise AuthenticationUnavailable()
                    await output.write(chunk)
                await output.write_eof()
                return output
        except (ClientError, TimeoutError, ValueError, OSError) as exc:
            raise AuthenticationUnavailable() from exc

    async def authenticate(token):
        if not isinstance(token, str) or not ACCESS.fullmatch(token):
            return None
        status, result = await upstream("GET", "/mobile-api/v1/me", token=token)
        if status in {401, 403}:
            return None
        user = result.get("user")
        if (status != 200 or result.get("ok") is not True or not isinstance(user, dict)
                or type(user.get("id")) is not int or user["id"] <= 0):
            raise AuthenticationUnavailable()
        features = result.get("features") if isinstance(result.get("features"), dict) else {}
        return {"user_id": user["id"], "language": user.get("language", ""), "name": str(user.get("first_name") or "Аккаунт VELIA")[:120],
            "selected_model_inputs": features.get("chat_selected_model_inputs") is True,
            "owner_console": features.get("owner_console") is True,
            "plan_access": features.get("plan_access") if isinstance(features.get("plan_access"),dict) else None,
            "quantum": features.get("chat_quantum") is True,
            "free_api": features.get("chat_free_api_tiers") is True,
            "background_tasks": features.get("chat_background_tasks") is True,
            "background_agent": features.get("chat_background_agent") is True,
            "quantum_native_tools": features.get("chat_quantum_native_tools") is True,
            "quantum_attachments": features.get("chat_quantum_attachments") is True}

    async def account_balance(token):
        status, result = await upstream("GET", "/mobile-api/v1/economy/me", token=token)
        credits = result.get("account", {}).get("credits") if isinstance(result.get("account"), dict) else None
        if status != 200 or result.get("ok") is not True or type(credits) is not int:
            raise AuthenticationUnavailable()
        return max(0, credits)

    async def authorize_model(token, model, *, files=False):
        if model in {QUANTUM_ID,"velia-pro"} or files and model == "velia-flash":
            identity = await authenticate(token)
            if model in {QUANTUM_ID,"velia-pro"}:
                rights=(identity or {}).get("plan_access") or {}
                if rights.get("enforced") is True and (rights.get("actions") or {}).get("premium_models") is not True:
                    return ("plan_upgrade_required",403) if rights.get("authoritative") else ("plan_access_unavailable",503)
            if files and (not identity or not identity.get("selected_model_inputs")):
                return "selected_model_files_unavailable", 503
            if model == QUANTUM_ID and (not identity or not identity.get("quantum")):
                return "quantum_unavailable", 503
        if model == "velia-pro":
            if await account_balance(token) <= 0:
                return "pro_tokens_required", 402
        return None

    async def upstream_stream(path, *, token, data, agentix_attempt=None, voice_timing=None):
        if agentix_attempt is not None:
            # Fixed authority route. Do not forward caller-controlled URLs, cookies or headers.
            if path != "/v1/chat/completions":
                raise AuthenticationUnavailable()
            timeout=ClientTimeout(total=150,sock_read=120)
            async with app[CLIENT].post(config.auth_origin+path,json=data,
                    headers={"Authorization":"Bearer "+token,"Idempotency-Key":agentix_attempt,
                        "User-Agent":"VELIA-Agentix/1.0","Accept":"text/event-stream"},
                    timeout=timeout,allow_redirects=False) as response:
                if response.status==200 and response.content_type=="text/event-stream":
                    yield (200,None)
                    total=0
                    async for piece in response.content.iter_chunked(8192):
                        total+=len(piece)
                        if total>4*1024*1024:
                            raise AuthenticationUnavailable()
                        yield piece
                else:
                    body=bytearray()
                    async for piece in response.content.iter_chunked(4096):
                        body.extend(piece)
                        if len(body)>16384:
                            raise AuthenticationUnavailable()
                    value=json.loads(body)
                    if not isinstance(value,dict) or response.status not in {400,401,402,403,404,409,413,415,429,500,502,503,504}:
                        raise AuthenticationUnavailable()
                    yield (response.status,value)
                return
        timeout = ClientTimeout(total=360, sock_read=300)
        if voice_timing is not None:
            voice_timing["started"]=time.monotonic()
        async with app[CLIENT].post(config.auth_origin + path, json=data,
                headers={"Authorization": "Bearer " + token, "User-Agent": "VELIA-Web/0.3"},
                timeout=timeout, allow_redirects=False, trace_request_ctx=voice_timing) as response:
            if voice_timing is not None:
                voice_timing["headers"]=time.monotonic()
            if response.status != 200 or "text/event-stream" not in response.headers.get("Content-Type", ""):
                raise AuthenticationUnavailable()
            async for chunk in response.content.iter_chunked(65536):
                yield chunk

    async def browser_agent_run(user_id, session_id, prompt, *, paid=False):
        if os.getenv("VELIA_BROWSER_AGENT_ENABLED", "").lower() not in {"true", "1", "yes", "on"}:
            return 503, {"ok": False, "error": "browser_agent_disabled"}
        secret = str(os.getenv("VELIA_AGENT_CORE_INTERNAL_KEY", "") or "").strip()
        if not config.agent_origin or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secret):
            return 503, {"ok": False, "error": "browser_agent_unavailable"}
        if not isinstance(session_id, str) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", session_id):
            return 400, {"ok": False, "error": "invalid_browser_task"}
        if not isinstance(prompt, str) or not prompt.strip():
            return 400, {"ok": False, "error": "invalid_browser_task"}
        # Browser Agent is limited to web interactions, not software project design.
        # Guard old/cached frontends even when they still have AGENT ON selected.
        if prompt.lstrip().startswith("VELIA / AGENTIX BUSINESS BUILDER — запрос на проект"):
            return 409, {"ok": False, "error": "agentix_project_requires_chat"}
        task_prompt = spec_guidance('browser')+'\nORIGINAL_TASK:\n'+prompt
        task_body = json.dumps({"prompt": task_prompt}, ensure_ascii=False).encode('utf-8')
        if len(task_prompt.encode('utf-8')) > 12000 or len(task_body) > 16000:
            return 400, {"ok": False, "error": "invalid_browser_task"}
        headers = {
            "Authorization": "Bearer " + secret,
            "User-Agent": "VELIA-Web-Browser-Agent/0.2",
            "X-Velia-User": str(user_id),
            "X-Velia-Session": session_id,
            "X-Velia-Agent-Plan": "paid" if paid else "free",
        }
        # Railway can wake a private service on the first connection. Do not
        # fail the user's task during that short cold-start window.
        ready = False
        for _ in range(30):
            try:
                async with app[CLIENT].get(
                        config.agent_origin + "/health",
                        allow_redirects=False,
                        timeout=ClientTimeout(total=3, sock_read=2)) as health:
                    if health.status == 200:
                        ready = True
                        break
            except (ClientError, TimeoutError, OSError):
                pass
            await asyncio.sleep(1)
        if not ready:
            return 503, {"ok": False, "error": "browser_agent_unavailable"}
        try:
            async with app[CLIENT].post(
                    config.agent_origin + "/v1/run",
                    data=task_body,
                    headers={**headers,'Content-Type':'application/json'},
                    allow_redirects=False,
                    timeout=ClientTimeout(total=460, sock_read=450)) as response:
                body = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    body.extend(chunk)
                    if len(body) > MAX_AGENT_RESPONSE:
                        return 502, {"ok": False, "error": "browser_agent_invalid_response"}
                try:
                    result = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    return 502, {"ok": False, "error": "browser_agent_invalid_response"}
                if not isinstance(result, dict):
                    return 502, {"ok": False, "error": "browser_agent_invalid_response"}
                if response.status == 200 and result.get("ok") is True:
                    return 200, {
                        "ok": True,
                        "text": str(result.get("text") or "")[:128000],
                        "model": "velia-flash",
                        "session_id": str(result.get("session_id") or "")[:160],
                        "tool_count": int(result.get("tool_count") or 0),
                        "session_reused": result.get("session_reused") is True,
                        "user_action_required": (
                            result.get("user_action_required")
                            if result.get("user_action_required") in {
                                "credentials", "otp", "passkey", "captcha", "device_approval"
                            }
                            else None
                        ),
                    }
                code = str(result.get("error") or "browser_agent_failed")
                if response.status in {402,403,409,503} and code in {"daily_budget_exhausted","insufficient_credits","plan_upgrade_required","credit_meter_unavailable","operation_conflict"}:
                    return response.status,{"ok":False,"error":code}

                if response.status == 503 and code in {"browser_storage_capacity", "browser_profile_capacity"}:
                    return 503, {"ok": False, "error": code}
                if response.status == 429:
                    return 429, {"ok": False, "error": "browser_agent_busy"}
                if response.status == 502 and code == "browser_agent_failed":
                    return 502, {"ok": False, "error": "browser_agent_failed"}
                if response.status == 504:
                    return 504, {"ok": False, "error": "browser_agent_timeout"}
                if response.status == 400:
                    return 400, {"ok": False, "error": "invalid_browser_task"}
                return 503, {"ok": False, "error": "browser_agent_unavailable"}
        except (ClientError, TimeoutError, OSError):
            return 503, {"ok": False, "error": "browser_agent_unavailable"}

    async def browser_takeover(user_id, session_id, action=None):
        if os.getenv("VELIA_BROWSER_AGENT_ENABLED", "").lower() not in {"true", "1", "yes", "on"}:
            return 503, {"ok": False, "error": "browser_agent_disabled"}
        secret = str(os.getenv("VELIA_AGENT_CORE_INTERNAL_KEY", "") or "").strip()
        if not config.agent_origin or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secret):
            return 503, {"ok": False, "error": "browser_agent_unavailable"}
        if not isinstance(session_id, str) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", session_id):
            return 400, {"ok": False, "error": "invalid_browser_task"}
        headers = {
            "Authorization": "Bearer " + secret,
            "User-Agent": "VELIA-Web-Browser-Takeover/0.1",
            "X-Velia-User": str(user_id),
            "X-Velia-Session": session_id,
        }
        path = "/v1/takeover/action" if action is not None else "/v1/takeover/state"
        method = "POST" if action is not None else "GET"
        try:
            async with app[CLIENT].request(
                    method,
                    config.agent_origin + path,
                    json=action if action is not None else None,
                    headers=headers,
                    allow_redirects=False,
                    timeout=ClientTimeout(total=15, sock_read=12)) as response:
                body = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    body.extend(chunk)
                    if len(body) > MAX_TAKEOVER_RESPONSE:
                        return 502, {"ok": False, "error": "browser_takeover_invalid_response"}
                try:
                    result = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    return 502, {"ok": False, "error": "browser_takeover_invalid_response"}
                if response.status != 200 or not isinstance(result, dict) or result.get("ok") is not True:
                    code = str(result.get("error") or "browser_takeover_unavailable") if isinstance(result, dict) else "browser_takeover_unavailable"
                    if response.status in {400, 404, 409}:
                        return response.status, {"ok": False, "error": code}
                    return 503, {"ok": False, "error": "browser_takeover_unavailable"}
                if action is not None and action.get("action") == "finish":
                    if result.get("finished") is not True:
                        return 502, {"ok": False, "error": "browser_takeover_invalid_response"}
                    return 200, {"ok": True, "finished": True}
                viewport = result.get("viewport")
                image = result.get("image")
                kind = result.get("kind")
                if (
                    kind not in {"credentials", "otp", "passkey", "captcha", "device_approval"}
                    or not isinstance(image, str) or not image or len(image) > 4 * 1024 * 1024
                    or not isinstance(viewport, dict)
                    or type(viewport.get("width")) is not int or type(viewport.get("height")) is not int
                    or not 1 <= viewport["width"] <= 10000 or not 1 <= viewport["height"] <= 10000
                ):
                    return 502, {"ok": False, "error": "browser_takeover_invalid_response"}
                return 200, {
                    "ok": True,
                    "kind": kind,
                    "expires_in": max(0, min(600, int(result.get("expires_in") or 0))),
                    "image": image,
                    "viewport": viewport,
                    "url": str(result.get("url") or "")[:4096],
                    "title": str(result.get("title") or "")[:1024],
                }
        except (ClientError, TimeoutError, OSError):
            return 503, {"ok": False, "error": "browser_takeover_unavailable"}

    async def lifecycle(application):
        async with ClientSession(timeout=ClientTimeout(total=15, sock_read=10),
                                 connector=TCPConnector(limit=16), cookie_jar=DummyCookieJar(),
                                 trace_configs=[voice_authority_trace()]) as client:
            application[CLIENT] = client
            application[READY] = False
            if check_identity:
                status, result = await upstream("GET", "/mobile-api/v1/health")
                if status != 200 or result.get("ok") is not True or result.get("enabled") is not True:
                    raise RuntimeError("VELIA device authentication is unavailable")
            application[READY] = True
            yield
    app.cleanup_ctx.append(lifecycle)

    async def health(request):
        ready = (app[READY] and bool(os.getenv("KIMI_API_KEY", "").strip())
                 and os.getenv("VELIA_DESKTOP_API_ENABLED", "").lower() in {"true", "1"}
                 and (public_access_enabled()
                      or bool(os.getenv("VELIA_DESKTOP_PREVIEW_USER_IDS", "").strip())))
        return json_response({"ok": ready, "service": "velia-desktop-gateway"}, 200 if ready else 503)

    async def pairing_page(request):
        raise web.HTTPFound(location=config.browser_origin + "/mobile-connect",
                            headers={"Cache-Control": "no-store"})

    async def relay_session(request):
        if os.getenv("VELIA_DESKTOP_API_ENABLED", "").lower() not in {"true", "1"}:
            return json_response({"ok": False, "error": "desktop_api_disabled"}, 503)
        try:
            data = await request.json()
        except web.HTTPRequestEntityTooLarge:
            return json_response({"ok": False, "error": "request_too_large"}, 413)
        except (ValueError, UnicodeDecodeError):
            return json_response({"ok": False, "error": "invalid_json"}, 400)
        exchange = request.path.endswith("/exchange")
        fields = {"pairing_code", "device_id", "device_name"} if exchange else {"refresh_token", "device_id"}
        if not isinstance(data, dict) or set(data) - fields:
            return json_response({"ok": False, "error": "invalid_auth_request"}, 400)
        device = data.get("device_id")
        if not isinstance(device, str) or not re.fullmatch(r"[A-Za-z0-9:_-]{1,128}", device):
            return json_response({"ok": False, "error": "invalid_device_id"}, 400)
        if exchange:
            code, name = data.get("pairing_code"), data.get("device_name", "VELIA Desktop")
            if (not isinstance(code, str) or not re.fullmatch(r"[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{16}", code)
                    or not isinstance(name, str) or not 1 <= len(name) <= 120):
                return json_response({"ok": False, "error": "invalid_pairing_request"}, 400)
        elif not isinstance(data.get("refresh_token"), str) or not REFRESH.fullmatch(data["refresh_token"]):
            return json_response({"ok": False, "error": "invalid_refresh_token"}, 400)
        admissions = exchanges if exchange else refreshes
        if not admissions.admit(request):
            return json_response({"ok": False, "error": "auth_rate_limit"}, 429)
        async with admissions.slots:
            return await complete_auth_relay(request.path, data, exchange=exchange)

    async def complete_auth_relay(path, data, *, exchange):
        try:
            status, result = await upstream("POST", path, data=data)
            if status != 200 or result.get("ok") is not True:
                return json_response({"ok": False, "error": "pairing_failed" if exchange else "refresh_failed"}, 401)
            if not valid_session(result):
                raise AuthenticationUnavailable()
            identity = await authenticate(result["access_token"])
            if not identity or not allowed(identity["user_id"]):
                await upstream("POST", "/mobile-api/v1/auth/logout", token=result["access_token"])
                return json_response({"ok": False, "error": "preview_access_required"}, 403)
            # Return only the device-session protocol, never upstream cookies or headers.
            return json_response({key: result[key] for key in
                ("ok", "access_token", "refresh_token", "access_expires_in")})
        except AuthenticationUnavailable:
            return json_response({"ok": False, "error": "authentication_unavailable"}, 503)

    app.router.add_get("/health", health)
    app.router.add_get("/mobile-connect", pairing_page)
    app.router.add_post("/mobile-api/v1/auth/exchange", relay_session)
    app.router.add_post("/mobile-api/v1/auth/refresh", relay_session)
    def native_quantum_browser(request):
        return bool(request.get(WEB_CHAT) and (free_models.enabled() or getattr(request.get(WEB_SESSION), "quantum_native_tools", False)))
    async def enrich_web(request, payload):
        from desktop.web_search import SEARCH, PREPARED_REPLY, SearchUnavailable
        if request.get(SEARCH):
            if (free_models.enabled() or request.get(WEB_MODEL) == QUANTUM_ID) and native_quantum_browser(request):
                return payload
            if web_search is None:
                raise SearchUnavailable()
            payload = await web_search.enrich(request, payload)
            if request.get(PREPARED_REPLY):
                from desktop.web_routes import prepared_web_response
                return await prepared_web_response(request, request[PREPARED_REPLY])
            return payload
        return payload
    def prepare_browser_payload(request, data):
        return prepare_web_payload(request, data, search_enabled=bool(web_search and web_search.available))
    handlers = setup_velia_desktop_routes(app, authenticate, prepare_payload=prepare_browser_payload,
        filter_stream=public_web_stream, authorize_model=authorize_model, enrich_payload=enrich_web,
        quantum_browser=native_quantum_browser,
        quantum_search=web_search.search if web_search and web_search.available else None)
    from desktop.mission_generation import generate_text
    handlers['generate_background'] = generate_text
    if os.getenv("VELIA_WEB_ENABLED", "").lower() in {"true", "1"}:
        origin = web_origin or https_origin(os.environ["VELIA_WEB_ORIGIN"])
        agent_available = (
            os.getenv("VELIA_BROWSER_AGENT_ENABLED", "").lower() in {"true", "1", "yes", "on"}
            and bool(config.agent_origin)
            and bool(str(os.getenv("VELIA_AGENT_CORE_INTERNAL_KEY", "") or "").strip())
        )
        if agent_available:
            from desktop.background_agent import setup_background_agent
            setup_background_agent(app, browser_agent_run)
        owner_session = setup_web_routes(app, origin=origin, upstream=upstream, authenticate=authenticate,
            allowed=allowed, valid_session=valid_session, json_response=json_response, handlers=handlers,
            account_balance=account_balance, authorize_model=authorize_model, upstream_stream=upstream_stream,
            web_search=web_search, browser_agent_run=browser_agent_run if agent_available else None,
            browser_takeover=browser_takeover if agent_available else None, binary_upstream=binary_upstream,
            game_client_key=CLIENT)
        setup_owner_admin_proxy(app, upstream_origin=config.auth_origin, client_key=CLIENT,
            owner_session=owner_session, origin=origin)
        if os.getenv("VELIA_WEB_GUEST_ENABLED") == "true":
            from desktop.guest_routes import setup_guest_routes
            setup_guest_routes(app, origin=origin, handlers=handlers, json_response=json_response,
                store=guest_store, web_search=web_search)
    else:
        app.router.add_get("/", pairing_page)
    if os.getenv("VELIA_DESKTOP_ADMIN_PROXY_ENABLED", "").lower() in {"true", "1", "yes", "on"}:
        setup_owner_admin_proxy(app, upstream_origin=(config.admin_origin or config.auth_origin), client_key=CLIENT)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    for name in ("velia.model_health", "velia.google", "velia_quantum_transport", "velia_quantum_turn", "desktop.mission_generation", "velia.product", "desktop.account_routes", "desktop.quantum_intent", "desktop.voice_routes", "desktop.voice_transport", "desktop.voice_transcription"):
        logging.getLogger(name).setLevel(logging.INFO)
    web.run_app(create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8080")), access_log=None,
                handler_cancellation=True)
