"""Opt-in desktop agent gateway; upstream credentials stay on the server.

Access requires an authenticated account and either an explicit preview entry or
the public-access opt-in. Harness executes tools on the user's computer.
"""
import velia_free_models as free_models
from desktop import model_health, agent_credit_client
import asyncio
import inspect
import json
import os
import time
from collections import deque
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, web
from velia_request_understanding import understanding_messages
import velia_quantum_provider as quantum

MAX_BODY = 1024 * 1024
MODEL_ID = "velia-pro"
FLASH_ID = "velia-flash"
QUANTUM_ID = quantum.MODEL_ID


def public_access_enabled():
    return os.getenv("VELIA_PUBLIC_ACCESS_ENABLED", "").strip().lower() in {"true", "1"}


def account_allowed(user_id):
    value = str(user_id)
    if not value.isascii() or not value.isdigit() or int(value) <= 0:
        return False
    return public_access_enabled() or value in {
        item.strip() for item in os.getenv("VELIA_DESKTOP_PREVIEW_USER_IDS", "").split(",")
    }


def flash_endpoint():
    value = os.getenv("VELIA_DESKTOP_FLASH_BASE_URL", "").strip().rstrip("/")
    parsed = urlsplit(value)
    private = (parsed.hostname or "").endswith(".railway.internal")
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}
            or (parsed.scheme == "http" and not (private or parsed.hostname in {"127.0.0.1", "localhost", "::1"}))):
        return ""
    return value


def flash_enabled():
    if free_models.enabled():
        return free_models.configuration("flash") is not None
    return (os.getenv("VELIA_DESKTOP_FLASH_ENABLED", "").lower() in {"true", "1"}
            and bool(flash_endpoint()) and bool(os.getenv("VELIA_DESKTOP_FLASH_API_KEY", "").strip()))


def flash_messages(messages):
    # Bonsai's pinned template requires one leading system message. Reasoning
    # echoes impair its tool-loop cache; provider reasoning is disabled here.
    instructions, conversation = [], []
    for message in messages:
        if message["role"] in {"system", "developer"}:
            if message.get("content"):
                instructions.append(message["content"])
            continue
        item = {key: value for key, value in message.items()
                if key not in {"reasoning", "reasoning_content", "reasoning_text"}}
        if item.get("tool_calls") is not None:
            if not isinstance(item["tool_calls"], list) or len(item["tool_calls"]) > 32:
                raise ValueError("invalid_tool_calls")
            calls = []
            for call in item["tool_calls"]:
                if (not isinstance(call, dict) or call.get("type") != "function"
                        or not isinstance(call.get("id"), str) or not call["id"]
                        or not isinstance(call.get("function"), dict)
                        or not isinstance(call["function"].get("name"), str)):
                    raise ValueError("invalid_tool_calls")
                function = dict(call["function"])
                arguments = function.get("arguments")
                if arguments is None or arguments == "":
                    arguments = "{}"
                try:
                    parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
                except (ValueError, TypeError):
                    raise ValueError("invalid_tool_arguments") from None
                if not isinstance(parsed, dict):
                    raise ValueError("invalid_tool_arguments")
                function["arguments"] = json.dumps(parsed, ensure_ascii=False)
                calls.append({**call, "function": function})
            item["tool_calls"] = calls
        conversation.append(item)
    return [{"role": "system", "content": "\n\n".join(instructions)}] + conversation


class FlashContextTooLong(Exception):
    pass


class _FlashWorkerStarting(Exception):
    """A transient metadata response while the worker is waking."""


async def _wait_for_flash_worker(client, endpoint, headers, deadline):
    """Wait only for readiness; never retry a model completion."""
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            async with client.get(endpoint + "/health", headers=headers, allow_redirects=False,
                    timeout=ClientTimeout(total=min(5, remaining))) as response:
                if response.status == 200:
                    return
                if response.status not in {502, 503, 504}:
                    raise ValueError("flash_context_validation_failed")
        except (ClientError, TimeoutError, OSError):
            pass
        remaining = deadline - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(min(0.5, remaining))
    raise ValueError("flash_context_validation_failed")


async def check_flash_context(client, endpoint, headers, payload):
    readiness_deadline = time.monotonic() + 75
    template = {"messages": payload["messages"], "chat_template_kwargs": {"enable_thinking": False},
                "add_generation_prompt": True}
    if payload.get("tools"):
        template["tools"] = payload["tools"]
    if "tool_choice" in payload:
        template["tool_choice"] = payload["tool_choice"]
    async def send_metadata(path, data):
        async with client.post(endpoint + path, json=data, headers=headers, allow_redirects=False) as response:
            if response.status in {502, 503, 504}:
                raise _FlashWorkerStarting()
            if response.status != 200:
                raise ValueError("flash_context_validation_failed")
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 4 * 1024 * 1024:
                    raise ValueError("flash_context_validation_failed")
            return json.loads(body)

    async def post(path, data):
        try:
            return await send_metadata(path, data)
        except (_FlashWorkerStarting, ClientError, TimeoutError, OSError):
            await _wait_for_flash_worker(client, endpoint, headers, readiness_deadline)
            try:
                return await send_metadata(path, data)
            except _FlashWorkerStarting:
                raise ValueError("flash_context_validation_failed") from None

    rendered = await post("/apply-template", template)
    if not isinstance(rendered, dict) or not isinstance(rendered.get("prompt"), str):
        raise ValueError("flash_context_validation_failed")
    result = await post("/tokenize", {"content": rendered["prompt"], "add_special": True})
    if not isinstance(result, dict) or not isinstance(result.get("tokens"), list):
        raise ValueError("flash_context_validation_failed")
    try:
        context = min(8192, max(2048, int(os.getenv("VELIA_DESKTOP_FLASH_CONTEXT_TOKENS", "8192"))))
    except ValueError:
        context = 8192
    if len(result["tokens"]) + payload["max_tokens"] + 64 > context:
        raise FlashContextTooLong()


class AuthenticationUnavailable(Exception):
    """The identity authority could not verify a device session."""


def validate_payload(data):
    if not isinstance(data, dict) or data.get("model") not in {MODEL_ID, FLASH_ID, QUANTUM_ID}:
        raise ValueError("unsupported_model")
    messages = data.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 256:
        raise ValueError("invalid_messages")
    if any(not isinstance(m, dict) or m.get("role") not in
           {"system", "developer", "user", "assistant", "tool"} for m in messages):
        raise ValueError("invalid_messages")
    # Text-only preview. Reject images instead of silently charging for vision.
    normalized_messages = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            if any(not isinstance(part, dict) or part.get("type") != "text"
                   or not isinstance(part.get("text"), str) for part in content):
                raise ValueError("text_only_preview")
            content = "\n".join(part["text"] for part in content)
        elif content is not None and not isinstance(content, str):
            raise ValueError("text_only_preview")
        normalized_messages.append({**message, "content": content})
    tools = data.get("tools", [])
    if not isinstance(tools, list) or len(tools) > 128:
        raise ValueError("invalid_tools")
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or not isinstance(tool.get("function"), dict)
                or not isinstance(tool["function"].get("name"), str)):
            raise ValueError("invalid_tools")
    output_limit = 8192 if data["model"] == QUANTUM_ID or free_models.enabled() and data["model"] == MODEL_ID else 4096
    # Keep the historical short default for direct Flash clients, while the
    # trusted web gateway may explicitly ask for a longer text completion.
    default_limit = 512 if data["model"] == FLASH_ID else output_limit
    limit = data.get("max_completion_tokens", data.get("max_tokens", default_limit))
    if type(limit) is not int or not 1 <= limit <= output_limit:
        raise ValueError("invalid_output_limit")
    if type(data.get("stream", False)) is not bool:
        raise ValueError("invalid_stream")
    if free_models.enabled():
        config = free_models.configuration(data["model"].removeprefix("velia-"))
        if config is None:
            raise quantum.QuantumError("quantum_unavailable", 503)
        return quantum.payload(config, understanding_messages(normalized_messages), stream=data.get("stream", False),
            max_tokens=limit, tools=tools or None, tool_choice=data.get("tool_choice"))
    is_flash = data["model"] == FLASH_ID
    result = {"model": os.getenv("VELIA_DESKTOP_PRO_MODEL", "kimi-k3") if not is_flash else FLASH_ID,
              "messages": understanding_messages(normalized_messages), "max_completion_tokens": limit,
              "stream": data.get("stream", False)}
    if is_flash:
        result["messages"] = flash_messages(result["messages"])
        result["max_tokens"] = min(result.pop("max_completion_tokens"), 512 if tools else 1536)
        # Keep the qualified tool profile. Use a steadier plain-text profile:
        # repeated user terms must not be discouraged into malformed words.
        result.update(temperature=0.7 if tools else 0.3, top_p=0.8, top_k=20, min_p=0.05 if tools else 0.0,
                      chat_template_kwargs={"enable_thinking": False}, reasoning_effort="none",
                      reasoning_format="deepseek", thinking_budget_tokens=0, parallel_tool_calls=False)
        if not tools:
            result["presence_penalty"] = 0.0
    elif data["model"] == QUANTUM_ID:
        config = quantum.configuration()
        if config is None:
            raise quantum.QuantumError("quantum_unavailable", 503)
        result = quantum.payload(config, result["messages"], stream=result["stream"], max_tokens=limit)
    elif result["model"].lower().startswith("kimi-k3"):
        effort = os.getenv("VELIA_DESKTOP_REASONING_EFFORT", "low")
        result["reasoning_effort"] = effort if effort in {"low", "medium", "high"} else "low"
    if tools:
        result["tools"] = tools
    if "tool_choice" in data:
        choice = data["tool_choice"]
        if choice not in ("auto", "none", "required"):
            raise ValueError("invalid_tool_choice")
        result["tool_choice"] = choice
    return result


def setup_velia_desktop_routes(app, authenticate, *, prepare_payload=None, filter_stream=None, authorize_model=None, enrich_payload=None, quantum_browser=None, quantum_search=None):
    """Mount a disabled-by-default, bounded preview using mobile access tokens."""
    calls = {}
    active = set()
    flash_waiters = deque()

    def error(code, status):
        return web.json_response({"error": {"message": code, "type": "velia_desktop_error"}},
                                 status=status, headers={"Cache-Control": "no-store"})

    def reserve(user_id, *, background=False):
        user_id = str(user_id)
        active_key = ('background:' if background else '') + user_id
        queue = calls.setdefault(user_id, deque())
        now = time.monotonic()
        while queue and queue[0] < now - 3600:
            queue.popleft()
        if active_key in active or len(active) >= 2 or background and any(k.startswith('background:') for k in active):
            return error("preview_capacity_exceeded", 429)
        if len(queue) >= 30:
            return error("preview_hourly_request_limit", 429)
        active.add(active_key)
        queue.append(now)
        return None

    async def model_permission(request, model):
        if authorize_model is None:
            return None
        token = request.headers.get("Authorization", "")[7:]
        try:
            failure = await authorize_model(token, model)
            return error(*failure) if failure else None
        except AuthenticationUnavailable:
            return error("token_balance_unavailable", 503)

    async def authorize(request):
        if os.getenv("VELIA_DESKTOP_API_ENABLED", "").lower() not in {"true", "1"}:
            return None, error("desktop_api_disabled", 503)
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.lower().startswith("bearer ") else ""
        try:
            if not token:
                identity = None
            elif inspect.iscoroutinefunction(authenticate):
                identity = await authenticate(token)
            else:
                identity = await asyncio.to_thread(authenticate, token)
        except AuthenticationUnavailable:
            return None, error("authentication_unavailable", 503)
        if not identity:
            return None, error("unauthorized", 401)
        user_id = str(identity["user_id"])
        if not account_allowed(user_id):
            return None, error("preview_access_required", 403)
        return user_id, None

    async def models(request):
        _, failure = await authorize(request)
        if failure is not None:
            return failure
        catalog = [] if await model_permission(request, MODEL_ID) is not None else [
            {"id": MODEL_ID, "object": "model", "owned_by": "velia"}
        ]
        if flash_enabled():
            catalog.append({"id": FLASH_ID, "object": "model", "owned_by": "velia"})
        if quantum.available() and await model_permission(request, QUANTUM_ID) is None:
            catalog.append({"id": QUANTUM_ID, "object": "model", "owned_by": "velia"})
        return web.json_response({"object": "list", "data": catalog}, headers={"Cache-Control": "no-store"})

    async def complete(request):
        user_id, failure = await authorize(request)
        if failure is not None:
            return failure
        if user_id in active:
            return error("request_already_running", 429)
        queue = calls.setdefault(user_id, deque())
        now = time.monotonic()
        while queue and queue[0] < now - 3600:
            queue.popleft()
        if len(queue) >= 30:
            return error("preview_hourly_request_limit", 429)
        body = bytearray()
        async for chunk in request.content.iter_chunked(65536):
            body.extend(chunk)
            if len(body) > MAX_BODY:
                return error("request_too_large", 413)
        try:
            data = json.loads(body)
            if prepare_payload is not None:
                data = prepare_payload(request, data)
            if isinstance(data, dict) and data.get("model") == FLASH_ID and not flash_enabled():
                return error("flash_unavailable", 503)
            payload = validate_payload(data)
        except quantum.QuantumError as exc:
            code = free_models.error_code(exc.code, data["model"].removeprefix("velia-")) if free_models.enabled() and isinstance(data, dict) else exc.code
            return error(code, exc.status)
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            return error(str(exc) if str(exc) in {"unsupported_model", "invalid_messages", "text_only_preview",
                         "invalid_tools", "invalid_output_limit", "invalid_stream", "invalid_tool_choice",
                         "invalid_tool_calls", "invalid_tool_arguments"}
                         else "invalid_json", 400)
        is_flash = data["model"] == FLASH_ID
        from desktop.web_routes import WEB_VOICE, WEB_CHAT, WEB_AGENT_PAID
        quantum_config = (free_models.configuration(data["model"].removeprefix("velia-"), voice=bool(request.get(WEB_VOICE))) if free_models.enabled()
            else quantum.configuration() if data["model"] == QUANTUM_ID else None)
        if is_flash and free_models.enabled() and request.get(WEB_CHAT) and not request.get(WEB_VOICE):
            # Only the validated, authenticated Agent endpoint can select Luna.
            agent = request.path == "/web-api/v1/missions/plan"
            if (agent or request.path == "/web-api/v1/chat/completions") and quantum_browser and quantum_browser(request) and free_models.cloud_text_allowed(payload["messages"]):
                cloud = free_models.cloud_flash_configuration(
                    agent=agent, paid=agent and request.get(WEB_AGENT_PAID, False))
                if cloud:
                    quantum_config = cloud
                    payload=quantum.payload(cloud,payload["messages"],stream=payload["stream"],max_tokens=payload.get("max_tokens"),
                        tools=payload.get("tools"),tool_choice=payload.get("tool_choice"))
                    # Preserve the public output limit for the validated Turn builder.
                    if "max_completion_tokens" in payload:
                        payload["max_tokens"]=payload["max_completion_tokens"]
        if data["model"] == QUANTUM_ID and quantum_config is None:
            return error("quantum_unavailable", 503)
        failure = await model_permission(request, data["model"])
        if failure is not None:
            return failure
        key = quantum_config.api_key if quantum_config else os.getenv("VELIA_DESKTOP_FLASH_API_KEY" if is_flash else "KIMI_API_KEY", "").strip()
        if not key:
            return error(data["model"].removeprefix("velia-") + "_unavailable", 503)
        # A bounded FIFO for free web Flash, without increasing concurrency
        # or spending quotas. Other preview routes retain immediate admission.
        if is_flash and free_models.enabled() and request.get(WEB_CHAT) and not request.get(WEB_VOICE) and (len(active) >= 2 or flash_waiters):
            if user_id in active or user_id in flash_waiters or len(flash_waiters) >= 8:
                return error("preview_capacity_exceeded", 429)
            flash_waiters.append(user_id)
            deadline = time.monotonic() + 8
            try:
                while flash_waiters[0] != user_id or len(active) >= 2:
                    if time.monotonic() >= deadline or user_id in active:
                        return error("preview_capacity_exceeded", 429)
                    await asyncio.sleep(.2)
            finally:
                flash_waiters.remove(user_id)
        # Body reading yields: repeat admission immediately before reserving.
        if user_id in active or len(active) >= 2 or len(queue) >= 30:
            return error("preview_capacity_exceeded", 429)
        # The desktop route has its own bounded preview budget (30 calls/hour,
        # 4096 output tokens/call). It must gain commercial accounting before GA.
        failure = reserve(user_id)
        if failure is not None:
            return failure
        response = None
        agent_admission=None; agent_success=False
        start_model = time.monotonic()
        def health(status, code=""):
            model_health.observe(data["model"], status=status,
                elapsed_ms=(time.monotonic() - start_model) * 1000, code=code)
        try:
            timeout = ClientTimeout(total=360, sock_read=300) if is_flash or quantum_config else ClientTimeout(total=180, sock_read=90)
            async with ClientSession(timeout=timeout, cookie_jar=DummyCookieJar(), trust_env=False) as client:
                endpoint = flash_endpoint() if is_flash else os.getenv("KIMI_BASE_URL", "https://api.moonshot.ai/v1").rstrip("/")
                if quantum_config:
                    endpoint = quantum_config.base_url
                headers = {"Authorization": "Bearer " + key}
                if enrich_payload is not None:
                    payload = await enrich_payload(request, payload)
                    if isinstance(payload, web.StreamResponse):
                        return payload
                if is_flash and not free_models.enabled():
                    await check_flash_context(client, endpoint, headers, payload)
                if quantum_config and quantum_browser and quantum_browser(request):
                    from velia_quantum_turn import stream_turn
                    from desktop.web_search import SEARCH, source_event
                    response = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                        "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
                    from desktop import agent_credit_client as agent_billing
                    if (agent_billing.enabled() and request.path=="/web-api/v1/missions/plan"
                            and quantum_config.provider in free_models.CLOUD_FLASH_PROVIDERS):
                        from desktop.web_routes import WEB_SESSION
                        session=request.get(WEB_SESSION)
                        if not session:return error("credit_meter_unavailable",503)
                        agent_admission=agent_billing.Admission(int(session.user_id),"gateway")
                    await response.prepare(request)
                    async for event in stream_turn(client, quantum_config, payload["messages"],
                            search=quantum_search if request.get(SEARCH) else None, max_tokens=payload.get("max_tokens"),
                            voice_turn=bool(request.get(WEB_VOICE)),
                            **({"credit_admission":agent_admission} if agent_admission is not None else {}),
                            google_plan=bool(is_flash and request.get(WEB_CHAT)
                                and request.path == "/web-api/v1/connections/google/plan")):
                        if "sources" in event:
                            await response.write(source_event(event["sources"]))
                        if "text" in event:
                            wire = {"model": data["model"], "choices": [{"delta": {"content": event["text"]}}]}
                            await response.write(("data: " + json.dumps(wire, ensure_ascii=False) + "\n\n").encode())
                    agent_success=True
                    if agent_admission:await agent_admission.finish(True)
                    await response.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
                    await response.write_eof()
                    health(200)
                    return response
                if quantum_config:
                    await quantum.verify_zero_spend_async(client, quantum_config)
                async with client.post(endpoint + ("/v1/chat/completions" if is_flash and not free_models.enabled() else "/chat/completions"), json=payload,
                                       headers=headers,
                                       allow_redirects=False) as upstream:
                    if upstream.status != 200:
                        if quantum_config:
                            code, reason = await quantum.read_provider_error(upstream)
                            failure = quantum.response_error(upstream.status, provider_code=code, quota_reason=reason)
                            health(failure.status, failure.code)
                            return error(failure.code, failure.status)
                        code = "flash_provider_error" if is_flash else "pro_provider_error"
                        health(502, code)
                        return error(code, 502)
                    if payload["stream"]:
                        if "text/event-stream" not in upstream.headers.get("Content-Type", ""):
                            code = "flash_invalid_response" if is_flash else "pro_invalid_response"
                            health(502, code)
                            return error(code, 502)
                        response = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                            "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
                        await response.prepare(request)
                        content = quantum.PublicContent(upstream.content) if quantum_config else upstream.content
                        stream = filter_stream(request, content) if filter_stream else content.iter_chunked(65536)
                        async for chunk in stream:
                            await response.write(chunk)
                        await response.write_eof()
                        health(200)
                        return response
                    result = await quantum.read_result(upstream.content) if quantum_config else await upstream.json()
                    if not isinstance(result, dict) or not isinstance(result.get("choices"), list):
                        code = "flash_invalid_response" if is_flash else "pro_invalid_response"
                        health(502, code)
                        return error(code, 502)
                    result["model"] = data["model"]
                    health(200)
                    return web.json_response(result, headers={"Cache-Control": "no-store"})
        except agent_credit_client.MeterError as exc:
            if response is not None and response.prepared:
                await response.write(("data: "+json.dumps({"error":{"message":exc.code}})+"\n\n").encode())
                await response.write_eof()
                return response
            return error(exc.code,exc.status)
        except FlashContextTooLong:
            return error("flash_context_too_long", 400)
        except quantum.QuantumError as exc:
            code = free_models.error_code(exc.code, data["model"].removeprefix("velia-")) if free_models.enabled() else exc.code
            health(exc.status, code)
            if response is not None and response.prepared:
                await response.write(("data: " + json.dumps({"error": {"message": code}}) + "\n\n").encode())
                await response.write_eof()
                return response
            return error(code, exc.status)
        except (TimeoutError, OSError, ClientError, ValueError):
            code = "flash_provider_error" if is_flash else "pro_provider_error"
            health(503, code)
            if response is not None and response.prepared:
                response.force_close()
                return response
            return error(code, 502)
        finally:
            if agent_admission:await agent_admission.finish(agent_success)
            active.discard(user_id)

    app.router.add_get("/desktop-api/v1/models", models)
    app.router.add_post("/desktop-api/v1/chat/completions", complete)
    return {"models": models, "complete": complete, "reserve": reserve,
            "release": lambda user_id: active.discard(str(user_id)),
            "reserve_background": lambda user_id: reserve(user_id, background=True),
            "release_background": lambda user_id: active.discard("background:"+str(user_id))}
