"""Guest Flash only, signed HttpOnly identity and durable server-side trial limit."""
import velia_free_models as free_models
import asyncio
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import time
import os
import re
import secrets
from aiohttp import ClientError, ClientSession, ClientTimeout, web
from cryptography.fernet import Fernet, InvalidToken
from desktop.guest_store import GuestLimitReached, GuestStore, LIMIT
from desktop.web_routes import WEB_CHAT, prepare_web_payload, public_web_stream, prepared_web_response
from velia_quantum_provider import QuantumError
from velia_desktop_routes import FlashContextTooLong, check_flash_context, flash_enabled, flash_endpoint, validate_payload, FLASH_ID

COOKIE = "__Host-velia-guest"
LIFETIME = 365 * 24 * 3600
GUEST = web.RequestKey("velia_guest_cookie", str)


def guest_text_frame(wire):
    for line in wire.splitlines():
        if not line.startswith(b"data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
            choices = event.get("choices") or []
            delta = choices[0].get("delta", {}) if choices else {}
            value = delta.get("content", "")
            if isinstance(value, str) and value.strip():
                return True
        except (ValueError, TypeError, AttributeError):
            continue
    return False


def setup_guest_routes(app, *, origin, handlers, json_response, store=None, web_search=None):
    secret = os.environ["VELIA_WEB_SESSION_KEY"].encode()
    cipher = Fernet(secret)
    store = store or GuestStore(os.environ["VELIA_WEB_GUEST_DATABASE_URL"])

    async def lifecycle(application):
        await asyncio.to_thread(store.initialize)
        yield
    app.cleanup_ctx.append(lifecycle)

    def error(code, status):
        return json_response({"ok": False, "error": code}, status)

    def identity(request):
        value = request.cookies.get(COOKIE, "")
        if not value or len(value) > 1024:
            return None
        try:
            sid = cipher.decrypt(value.encode(), ttl=LIFETIME).decode()
            return sid if re.fullmatch(r"guest:[0-9a-f]{64}", sid) else None
        except (InvalidToken, UnicodeDecodeError, ValueError):
            return None

    def digest(value):
        return hmac.new(secret, ("velia-guest-quota:" + value).encode(), hashlib.sha256).hexdigest()

    def keys(request, sid):
        # Railway's edge sets X-Real-IP. Never trust client-supplied X-Forwarded-For.
        value = request.headers.get("X-Real-IP", "") if os.getenv("VELIA_WEB_GUEST_TRUST_RAILWAY_IP") == "true" else request.remote
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            raise ValueError("invalid_guest_origin") from None
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return (digest(sid), digest("network:" + str(address) + ":" + day))

    async def cookie_header(request, response):
        value = request.get(GUEST)
        if value:
            response.set_cookie(COOKIE, value, max_age=LIFETIME, secure=True, httponly=True, samesite="Lax", path="/")
            response.headers.add("Set-Cookie", response.cookies[COOKIE].OutputString())
    app.on_response_prepare.append(cookie_header)

    async def current(request):
        sid = identity(request)
        if sid is None:
            sid = "guest:" + secrets.token_hex(32)
            request[GUEST] = cipher.encrypt(sid.encode()).decode()
        try:
            remaining = await asyncio.to_thread(store.remaining, keys(request, sid))
        except Exception:
            return error("guest_service_unavailable", 503)
        return json_response({"ok": True, "guest": True, "account": digest(sid)[:24],
            "limit": LIMIT, "remaining": remaining, "models": [FLASH_ID] if flash_enabled() else [],
            "web_search": bool(web_search and web_search.available)})

    async def chat(request):
        if (request.headers.get("Origin") != origin or request.headers.get("X-Velia-Request") != "1"
                or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or request.content_type != "application/json"):
            return error("invalid_origin", 403)
        sid = identity(request)
        if sid is None:
            return error("guest_session_required", 401)
        try:
            data = await request.json()
            if isinstance(data, dict) and data.get("model") != FLASH_ID:
                return error("guest_flash_only", 403)
            request[WEB_CHAT] = True
            payload = validate_payload(prepare_web_payload(request, data,
                search_enabled=bool(web_search and web_search.available)))
            if not flash_enabled():
                return error("flash_unavailable", 503)
            quota_keys = keys(request, sid)
            if await asyncio.to_thread(store.remaining, quota_keys) <= 0:
                return error("guest_limit_reached", 429)
        except web.HTTPRequestEntityTooLarge:
            return error("request_too_large", 413)
        except (ValueError, TypeError, UnicodeDecodeError):
            return error("invalid_messages", 400)
        except Exception:
            return error("guest_service_unavailable", 503)
        failure = handlers["reserve"](sid)
        if failure is not None:
            return failure
        response = None
        request_id = secrets.token_hex(16)
        delivered = False
        reservation = None
        started = time.monotonic()
        def timing(stage):
            # Timings only: no prompts, account identifiers, keys or answers.
            print("VELIA_GUEST_TIMING " + json.dumps({"stage": stage,
                "elapsed_ms": round((time.monotonic() - started) * 1000)}), flush=True)
        async def settle_quota():
            nonlocal reservation
            if reservation is None:
                return
            try:
                await asyncio.shield(reservation)
            except Exception:
                reservation = None
                return
            try:
                await asyncio.to_thread(store.settle, request_id, delivered=delivered)
                reservation = None
            except Exception:
                print("VELIA_GUEST_SETTLEMENT_FAILED", flush=True)
        try:
            async with ClientSession(timeout=ClientTimeout(total=600, sock_read=300)) as client:
                headers = {"Authorization": "Bearer " + os.getenv("VELIA_DESKTOP_FLASH_API_KEY", "")}
                endpoint = flash_endpoint()
                if not free_models.enabled():
                    await check_flash_context(client, endpoint, headers, payload)
                timing("context_checked")
                try:
                    reservation = asyncio.create_task(asyncio.to_thread(store.reserve, quota_keys, request_id=request_id))
                    remaining = await asyncio.shield(reservation)
                except GuestLimitReached:
                    return error("guest_limit_reached", 429)
                except Exception:
                    return error("guest_service_unavailable", 503)
                if free_models.enabled():
                    from velia_quantum_turn import stream_turn
                    from desktop.web_search import SEARCH, source_event
                    config = (free_models.cloud_flash_configuration() if free_models.cloud_text_allowed(payload["messages"]) else None) or free_models.configuration("flash")
                    if config is None:
                        return error("flash_unavailable", 503)
                    response = web.StreamResponse(headers={"Content-Type":"text/event-stream", "Cache-Control":"no-store",
                        "X-Accel-Buffering":"no", "X-Velia-Guest-Remaining":str(remaining)})
                    await response.prepare(request)
                    async for event in stream_turn(client, config, payload["messages"],
                            search=web_search.search if request.get(SEARCH) and web_search and web_search.available else None,
                            max_tokens=payload.get("max_tokens"),guest_flash=True):
                        if "sources" in event:
                            await response.write(source_event(event["sources"]))
                        if "text" in event:
                            wire = {"model":FLASH_ID, "choices":[{"delta":{"content":event["text"]}}]}
                            await response.write(("data: "+json.dumps(wire,ensure_ascii=False)+"\n\n").encode())
                            if not delivered and isinstance(event["text"], str) and event["text"].strip():
                                delivered = True
                                timing("first_text")
                    if not delivered:
                        await settle_quota()
                    await response.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
                    await response.write_eof()
                    return response
                from desktop.web_search import SEARCH, PREPARED_REPLY, SearchUnavailable
                if request.get(SEARCH):
                    if web_search is None:
                        raise SearchUnavailable()
                    payload = await web_search.enrich(request, payload)
                    timing("request_prepared")
                    if request.get(PREPARED_REPLY):
                        response = await prepared_web_response(request, request[PREPARED_REPLY],
                            headers={"X-Velia-Guest-Remaining": str(remaining)})
                        delivered = bool(request[PREPARED_REPLY].strip())
                        return response
                    await check_flash_context(client, endpoint, headers, payload)
                async with client.post(endpoint + "/v1/chat/completions", json=payload, headers=headers, allow_redirects=False) as upstream:
                    if upstream.status != 200 or "text/event-stream" not in upstream.headers.get("Content-Type", ""):
                        return error("model_request_failed", 502)
                    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store",
                        "X-Accel-Buffering": "no", "X-Velia-Guest-Remaining": str(remaining)})
                    await response.prepare(request)
                    timing("model_connected")
                    from desktop.answer_review import REVIEW_CONTEXT, reviewed_web_stream
                    stream = (reviewed_web_stream(request, upstream.content, endpoint, headers)
                        if request.get(REVIEW_CONTEXT) else public_web_stream(request, upstream.content))
                    first_chunk = True
                    async for chunk in stream:
                        if first_chunk:
                            timing("first_event")
                            first_chunk = False
                        if not delivered and (chunk.strip() == b"data: [DONE]" or chunk.startswith(b'data: {"error":')):
                            await settle_quota()
                        await response.write(chunk)
                        if not delivered and guest_text_frame(chunk):
                            delivered = True
                            timing("first_text")
                    if not delivered:
                        await settle_quota()
                    await response.write_eof()
                    timing("complete")
                    return response
        except QuantumError as exc:
            code = free_models.error_code(exc.code, "flash")
            if response is not None and response.prepared:
                if not delivered:
                    await settle_quota()
                await response.write(("data: "+json.dumps({"error":{"message":code}})+"\n\n").encode())
                await response.write_eof()
                return response
            return error(code, exc.status)
        except FlashContextTooLong:
            return error("flash_context_too_long", 400)
        except (ClientError, TimeoutError, OSError, ValueError):
            if response is not None and response.prepared:
                response.force_close()
                return response
            return error("model_connection_failed", 502)
        finally:
            try:
                await settle_quota()
            finally:
                handlers["release"](sid)

    app.router.add_get("/web-api/v1/guest", current)
    app.router.add_post("/web-api/v1/guest/chat/completions", chat)
