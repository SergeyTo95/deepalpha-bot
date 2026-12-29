"""Browser session and routing acceptance over HTTP, using fixture credentials."""
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import uuid
from aiohttp import ClientSession, DummyCookieJar, web
from aiohttp.test_utils import TestServer
import pytest
from desktop.gateway import GatewayConfig, create_app
from desktop.web_routes import COOKIE
from desktop.web_search import WebSearch

TOKEN = "va_" + "a" * 48
ROTATED = "va_" + "b" * 48
REFRESH = "vr_" + "r" * 48
CODE = "ABCDEFGH23456789"
ORIGIN = "https://velia.example.com"


def test_gateway_registers_unconfigured_test_webhook_without_browser_session(monkeypatch):
    from desktop.creem_test_webhook import PATH
    async def scenario():
        monkeypatch.delenv('VELIA_CREEM_TEST_WEBHOOK_SECRET', raising=False)
        async with fixture(monkeypatch) as context:
            # Use the same gateway fixture as the browser session acceptance tests.
            server, client, _ = context
            response = await client.post(server.make_url(PATH), json={'id': 'evt_test'})
            assert response.status == 503
            assert (await response.json())['error'] == 'creem_test_not_configured'
    asyncio.run(scenario())


@asynccontextmanager
async def fixture(monkeypatch, **state):
    state.setdefault("user_id", 7)
    state.update(seen=[], payloads=[], refreshes=0, revoked=[], tokens=100, validity=True)
    state.setdefault("credits", 100)
    state.setdefault("conversations", {})
    state["account_calls"] = []
    state["search_queries"] = []
    state["search_payloads"] = []
    state["intent_payloads"] = []
    state["quantum_intent_payloads"] = []
    state["quantum_turn_payloads"] = []
    state["forbidden_model_calls"] = []
    state["review_payloads"] = []
    state["agent_calls"] = []
    state["takeover_calls"] = []
    async def search(request):
        data = await request.json()
        assert data["api_key"] == "fixture-search-key"
        assert request.headers.get("Cookie") is None
        state["search_queries"].append(data["query"])
        state["search_payloads"].append(data)
        return web.json_response(state.get("search_response", {"results": [
            {"title":"Python official", "url":"https://www.python.org/downloads/", "content":"Python test release, official source."},
            {"title":"Docs", "url":"https://docs.python.org/", "content":"Python documentation."}]}),
            status=state.get("search_status", 200))
    async def health(request):
        return web.json_response({"ok": True, "enabled": True})
    async def me(request):
        state["seen"].append({"path": request.path, "cookie": request.headers.get("Cookie")})
        if not state["validity"] or request.headers.get("Authorization") not in {"Bearer " + TOKEN, "Bearer " + ROTATED}:
            return web.json_response({"ok": False}, status=401)
        return web.json_response({"ok": True, "user": {"id": state["user_id"], "language": state.get("language", "")},
            "features": state.get("features", {})})
    async def auth(request):
        data = await request.json()
        state["seen"].append({"path": request.path, "data": data, "cookie": request.headers.get("Cookie")})
        refresh = request.path.endswith("refresh")
        if refresh:
            state["refreshes"] += 1
            await asyncio.sleep(0.01)
        if not refresh and data.get("pairing_code") != CODE:
            return web.json_response({"ok": False}, status=401)
        response = web.json_response({"ok": True, "access_token": ROTATED if refresh else TOKEN,
            "refresh_token": REFRESH, "access_expires_in": 900 if refresh else state.get("expires", 900), "private": "never-return-this"})
        response.set_cookie("authority_cookie", "private")
        return response
    async def logout(request):
        state["revoked"].append(request.headers.get("Authorization"))
        if state.get("logout_unavailable"):
            return web.json_response({"ok": False}, status=503)
        return web.json_response({"ok": True})
    async def economy(request):
        if state.get("economy_unavailable"):
            return web.json_response({"ok": False, "secret": "private"}, status=503)
        return web.json_response({"ok": True, "account": {"credits": state["credits"]}})
    async def conversations(request):
        assert request.headers.get("Authorization") in {"Bearer " + TOKEN, "Bearer " + ROTATED}
        assert request.headers.get("Cookie") is None
        if request.method == "GET":
            return web.json_response({"ok": True, "conversations": [c["conversation"] for c in state["conversations"].values()]})
        data = await request.json()
        value = {"id": str(uuid.uuid4()), "title": data["title"], "user_id": state["user_id"], "updated_at": "2026-10-03T20:00:00"}
        state["conversations"][value["id"]] = {"conversation": value, "messages": []}
        return web.json_response({"ok": True, "conversation": value}, status=201)
    async def stored_messages(request):
        value = state["conversations"].get(request.match_info["conversation_id"])
        if not value:
            return web.json_response({"ok": False, "error": "conversation_not_found"}, status=404)
        return web.json_response({"ok": True, "messages": value["messages"]})
    async def delete(request):
        if state["conversations"].pop(request.match_info["conversation_id"], None) is None:
            return web.json_response({"ok": False, "error": "conversation_not_found"}, status=404)
        return web.json_response({"ok": True, "private": "never"})
    async def stored_send(request):
        data = await request.json()
        state["account_calls"].append(data)
        value = state["conversations"].get(request.match_info["conversation_id"])
        if not value:
            return web.Response(text='data: {"type":"error","error":"conversation_not_found"}\n\n', content_type="text/event-stream")
        from velia_request_understanding import clarification_reply
        answer = {"id": str(uuid.uuid4()), "role": "assistant", "content": clarification_reply(data["content"]) or "Ответ из аккаунта", "status": "completed", "chat_mode": data["chat_mode"], "provider": "private-provider", "usage": {"private": True}}
        value["messages"].extend([{"role": "user", "content": data["content"], "status": "completed"}, answer])
        events = [{"type": "ready"}, {"type": "delta", "text": "Ответ из аккаунта"},
            {"type": "complete", "result": {"ok": True, "assistant_message": answer, "generation": {"private": "never"}}}]
        return web.Response(text="".join("data: " + json.dumps(e) + "\n\n" for e in events), content_type="text/event-stream")
    async def template(request):
        return web.json_response({"prompt": "fixture prompt"})
    async def tokenize(request):
        return web.json_response({"tokens": [1] * state["tokens"]})
    async def model(request):
        data = await request.json()
        is_quantum = data.get("model") == "owned-quantum"
        assert request.headers.get("Authorization") == ("Bearer fixture-quantum-key" if is_quantum else "Bearer fixture-provider-key")
        if state.get("without_flash") and not is_quantum:
            state["forbidden_model_calls"].append(data.get("model"))
            raise web.HTTPInternalServerError()
        if is_quantum and data.get("tools", [{}])[0].get("function", {}).get("name") == "web_search":
            state["quantum_turn_payloads"].append(data)
            if state.get("native_status"):
                return web.json_response({"error": {"code": state.get("native_code", "1302"), "message": "private fixture account"}}, status=state["native_status"])
            if state.get("native_search"):
                args = {"query": "latest stable Python version", "scope": state.get("native_scope", "general")}
                event = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_search", "type": "function",
                    "function": {"name": "web_search", "arguments": json.dumps(args)}}]}, "finish_reason": "tool_calls"}]}
                return web.Response(text="data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n", content_type="text/event-stream")
        if data.get("tools", [{}])[0].get("function", {}).get("name") == "understand_request":
            plans = state["quantum_intent_payloads"] if is_quantum else state["intent_payloads"]
            plans.append(data)
            defaults = state.get("intent", {"action": "search", "quote": "", "query": data["messages"][-1]["content"][:400]})
            sequence = state.get("intent_results")
            args = sequence[min(len(plans) - 1, len(sequence) - 1)] if sequence else defaults
            if state.get("intent_status"):
                return web.json_response({"error": "fixture failure"}, status=state["intent_status"])
            return web.json_response({"choices": [{"message": {"tool_calls": [{"type": "function", "id": "intent-1",
                "function": {"name": "understand_request", "arguments": json.dumps(args, ensure_ascii=False)}}]}, "finish_reason": "tool_calls"}]})
        if data.get("stream") is False:
            state["review_payloads"].append(data)
            if "review_tool_args" in state or "review_tool_args_sequence" in state:
                args_sequence = state.get("review_tool_args_sequence")
                review_args = args_sequence[min(len(state["review_payloads"]) - 1, len(args_sequence) - 1)] if args_sequence else state["review_tool_args"]
                return web.json_response({"choices":[{"message":{"content":"PRIVATE_REVIEW_WRAPPER", "tool_calls":[{"function":{
                    "name":"publish_reviewed_answer", "arguments":json.dumps(review_args, ensure_ascii=False)}}]},
                    "finish_reason":state.get("review_finish", "tool_calls")}]})
            options = state.get("review_contents")
            content = options[min(len(state["review_payloads"]) - 1, len(options) - 1)] if options else state.get("review_content", "Привет, я Велия.")
            return web.json_response({"choices": [{"message": {"content": content},
                "finish_reason": state.get("review_finish", "stop")}], "usage": {"private": True}}, status=state.get("review_status", 200))
        state["payloads"].append(data)
        event = {"model":"private-upstream-model", "system_fingerprint":"private-runtime", "choices":[{
            "delta":{"reasoning_content":"private-thought", "content":state.get("model_content", "Привет, я Велия.")}, "finish_reason": state.get("model_finish", "stop")}]}
        return web.Response(text="data: " + json.dumps(event, ensure_ascii=False) + '\n\ndata: [DONE]\n\n', content_type="text/event-stream")
    async def browser_agent(request):
        assert request.headers.get("Authorization") == "Bearer fixture-browser-agent-secret-0000000000000000"
        assert request.headers.get("Cookie") is None
        data = await request.json()
        state["agent_calls"].append({
            "prompt": data.get("prompt"),
            "user": request.headers.get("X-Velia-User"),
            "session": request.headers.get("X-Velia-Session"),
        })
        if state.get("agent_status"):
            return web.json_response({"ok": False, "error": state.get("agent_error", "browser_agent_unavailable")},
                                     status=state["agent_status"])
        return web.json_response({
            "ok": True,
            "text": state.get("agent_text", "Browser Agent выполнил задачу."),
            "model": "velia-flash",
            "session_id": "session-browser-fixture",
            "tool_count": 2,
            "session_reused": True,
            "user_action_required": state.get("agent_user_action_required"),
        })

    async def browser_takeover_state(request):
        assert request.headers.get("Authorization") == "Bearer fixture-browser-agent-secret-0000000000000000"
        assert request.headers.get("Cookie") is None
        if not state.get("agent_user_action_required"):
            return web.json_response({"ok": False, "error": "browser_takeover_not_required"}, status=409)
        return web.json_response({
            "ok": True,
            "kind": state["agent_user_action_required"],
            "expires_in": 540,
            "image": "a" * 256,
            "viewport": {"width": 800, "height": 600},
            "url": "https://example.com/login",
            "title": "Sign in",
        })

    async def browser_takeover_action(request):
        assert request.headers.get("Authorization") == "Bearer fixture-browser-agent-secret-0000000000000000"
        assert request.headers.get("Cookie") is None
        state["takeover_calls"].append(await request.json())
        if not state.get("agent_user_action_required"):
            return web.json_response({"ok": False, "error": "browser_takeover_not_required"}, status=409)
        return web.json_response({
            "ok": True,
            "kind": state["agent_user_action_required"],
            "expires_in": 539,
            "image": "b" * 256,
            "viewport": {"width": 800, "height": 600},
            "url": "https://example.com/login",
            "title": "Sign in",
        })

    authority = web.Application()
    authority.router.add_get("/mobile-api/v1/health", health)
    authority.router.add_get("/health", health)
    async def owner_console(request):
        state["owner_seen"] = (request.headers.get("Authorization"), request.headers.get("Cookie"))
        return web.Response(text="owner console")
    authority.router.add_route("*", "/admin/owner", owner_console)
    authority.router.add_get("/mobile-api/v1/me", me)
    authority.router.add_get("/mobile-api/v1/economy/me", economy)
    authority.router.add_get("/mobile-api/v1/conversations", conversations)
    authority.router.add_post("/mobile-api/v1/conversations", conversations)
    authority.router.add_get("/mobile-api/v1/conversations/{conversation_id}/messages", stored_messages)
    authority.router.add_delete("/mobile-api/v1/conversations/{conversation_id}", delete)
    authority.router.add_post("/mobile-api/v1/conversations/{conversation_id}/messages/stream", stored_send)
    async def legacy_upload(request):
        state.setdefault("legacy_upload_calls", []).append(request.path)
        return web.json_response({"ok": True, "attachment": {"id": "legacy"}})
    authority.router.add_post("/mobile-api/v1/conversations/{conversation_id}/attachments", legacy_upload)
    authority.router.add_post("/mobile-api/v1/auth/exchange", auth)
    if state.get("signin_authority"):
        authority.router.add_post("/mobile-api/v1/auth/web-signin", state["signin_authority"])
    authority.router.add_post("/mobile-api/v1/auth/refresh", auth)
    authority.router.add_post("/mobile-api/v1/auth/logout", logout)
    authority.router.add_post("/v1/chat/completions", model)
    authority.router.add_post("/apply-template", template)
    authority.router.add_post("/tokenize", tokenize)
    authority.router.add_post("/search", search)
    authority.router.add_post("/v1/run", browser_agent)
    authority.router.add_get("/v1/takeover/state", browser_takeover_state)
    authority.router.add_post("/v1/takeover/action", browser_takeover_action)
    async def background_tasks(request):
        import uuid
        state.setdefault("background_calls",[]).append({"path":request.path,"method":request.method,
            "cookie":request.headers.get("Cookie"),"data":await request.json() if request.method=="POST" else None})
        jobs=state.setdefault("background_jobs",[])
        job_id=request.match_info.get("job_id")
        action=request.match_info.get("action")
        if job_id:
            job=next((j for j in jobs if j["id"]==job_id),None)
            if job is None:return web.json_response({"ok":False,"error":"background_task_not_found"},status=404)
            if action=="cancel":job["status"]="cancelled"
            if action=="revise":job["notes"].append(state["background_calls"][-1]["data"]["note"])
            return web.json_response({"ok":True,"job":job})
        if request.method=="POST":
            data=state["background_calls"][-1]["data"]
            job={"id":str(uuid.uuid4()),"conversation_id":data["conversation_id"],"model":data["model"],"status":"running",
                "revision":1,"created_at":0,"updated_at":0,"title":data["content"],"result":"","error":"", "notes":[],
                "assistant_message_id":str(uuid.uuid4()),"private":"never forward this"}
            jobs.append(job)
            return web.json_response({"ok":True,"job":job},status=202)
        return web.json_response({"ok":True,"jobs":jobs})
    authority.router.add_get("/mobile-api/v1/background-tasks",background_tasks)
    authority.router.add_post("/mobile-api/v1/background-tasks",background_tasks)
    authority.router.add_get("/mobile-api/v1/background-tasks/{job_id}",background_tasks)
    authority.router.add_post("/mobile-api/v1/background-tasks/{job_id}/{action}",background_tasks)
    async with TestServer(authority) as source:
        for key, value in {"VELIA_WEB_ENABLED": "true", "VELIA_WEB_ORIGIN": state.get("web_origin", ORIGIN),
            "VELIA_WEB_SESSION_KEY": base64.urlsafe_b64encode(b"t" * 32).decode(),
            "VELIA_DESKTOP_API_ENABLED": "true", "VELIA_DESKTOP_PREVIEW_USER_IDS": "7",
            "KIMI_API_KEY": "fixture-provider-key", "KIMI_BASE_URL": str(source.make_url("/v1")),
            "VELIA_DESKTOP_FLASH_ENABLED": "true", "VELIA_DESKTOP_FLASH_API_KEY": "fixture-provider-key",
            "VELIA_DESKTOP_FLASH_BASE_URL": str(source.make_url("/")).rstrip("/"),
            "VELIA_BROWSER_AGENT_ENABLED": "true",
            "VELIA_AGENT_CORE_INTERNAL_KEY": "fixture-browser-agent-secret-0000000000000000"}.items():
            monkeypatch.setenv(key, value)
        config = GatewayConfig(
            str(source.make_url("/")).rstrip("/"),
            "https://deepalpha-ai.com",
            agent_origin=str(source.make_url("/")).rstrip("/"),
        )
        if state.get("quantum_api"):
            for key, value in {"VELIA_QUANTUM_ENABLED":"true", "VELIA_QUANTUM_PROVIDER":"self_hosted",
                    "VELIA_QUANTUM_MODEL":"owned-quantum", "VELIA_QUANTUM_BASE_URL":str(source.make_url("/v1")),
                    "VELIA_QUANTUM_API_KEY":"fixture-quantum-key"}.items():
                monkeypatch.setenv(key, value)
        if state.get("without_flash"):
            monkeypatch.setenv("VELIA_DESKTOP_FLASH_ENABLED", "false")
            for key in ("VELIA_DESKTOP_FLASH_API_KEY", "VELIA_DESKTOP_FLASH_BASE_URL"):
                monkeypatch.delenv(key, raising=False)
        search_service = WebSearch(provider="tavily", api_key="fixture-search-key",
            endpoint=str(source.make_url("/search")), store=state["guest_store"]) if state.get("with_search") else None
        async with TestServer(create_app(config, guest_store=state.get("guest_store"),
                web_search=search_service)) as server, ClientSession(cookie_jar=DummyCookieJar()) as client:
            yield server, client, state


def headers(cookie=None, **extra):
    return {"Origin": ORIGIN, "X-Velia-Request": "1", **({"Cookie": COOKIE + "=" + cookie} if cookie else {}), **extra}


async def login(server, client):
    async with client.post(server.make_url("/web-api/v1/auth/exchange"), headers=headers(), json={"pairing_code": CODE}) as response:
        assert response.status == 200
        return response.cookies[COOKIE].value, await response.json(), response.headers["Set-Cookie"]


def test_public_account_can_pair_and_chat_without_preview_entry(monkeypatch):
    async def scenario():
        monkeypatch.setenv('VELIA_PUBLIC_ACCESS_ENABLED', 'true')
        async with fixture(monkeypatch, user_id=123456789) as (server, client, state):
            monkeypatch.setenv('VELIA_DESKTOP_PREVIEW_USER_IDS', '')
            async with client.get(server.make_url('/health')) as response:
                assert response.status == 200
                assert await response.json() == {"ok": True, "service": "velia-desktop-gateway"}
            cookie, profile, _ = await login(server, client)
            async with client.get(server.make_url('/web-api/v1/session'), headers=headers(cookie)) as response:
                assert response.status == 200
            async with client.post(server.make_url('/web-api/v1/chat/completions'),
                    headers=headers(cookie), json={'model':'velia-pro',
                        'messages':[{'role':'user','content':'Hello'}], 'stream':True}) as response:
                assert response.status == 200
                assert 'Привет' in await response.text()
            assert len(state['payloads']) == 1
            state['validity'] = False
            async with client.get(server.make_url('/web-api/v1/session'), headers=headers(cookie)) as response:
                assert response.status == 401
            async with client.post(server.make_url('/web-api/v1/chat/completions'), headers=headers(),
                    json={'model':'velia-pro','messages':[{'role':'user','content':'Hello'}]}) as response:
                assert response.status == 401
            assert len(state['payloads']) == 1
    asyncio.run(scenario())


def test_production_ui_alias_redirects_without_weakening_oauth_origin(monkeypatch):
    async def scenario():
        origin = "https://velyoncore.ai"
        key = "K" * 43
        monkeypatch.setenv("VELIA_WEB_SIGNIN_KEY", key)
        async def authority(request):
            return web.json_response({"ok": True, "email": False, "google": {
                "client_id": "fixture.apps.googleusercontent.com",
                "redirect_uri": origin + "/web-api/v1/auth/google/callback"}})
        async with fixture(monkeypatch, signin_authority=authority, web_origin=origin) as (server, client, _):
            aliases = ("velia.velyoncore.ai", "velia-desktop-gateway-deepalpha-bot-pr-577.up.railway.app")
            for host in aliases:
                async with client.get(server.make_url("/?lang=ru"), headers={"Host": host}, allow_redirects=False) as response:
                    assert response.status == 302
                    assert response.headers["Location"] == origin + "/?lang=ru"
                    assert response.headers["Cache-Control"] == "no-store"
                async with client.post(server.make_url("/web-api/v1/auth/google/start"),
                        headers={"Host": host, "Origin": "https://" + host, "X-Velia-Request": "1"},
                        json={"link": False}, allow_redirects=False) as response:
                    assert response.status == 403
                    assert (await response.json())["error"] == "invalid_origin"
            async with client.get(server.make_url("/"), headers={"Host": "velyoncore.ai"}, allow_redirects=False) as response:
                assert response.status == 200
                html = await response.text()
                assert 'class="pairing-link auth-provider auth-provider-google"' in html
                assert '<span data-ui="google">' in html and '<span data-ui="telegram">' in html
            async with client.post(server.make_url("/web-api/v1/auth/google/start"),
                    headers={"Origin": origin, "X-Velia-Request": "1"}, json={"link": False}) as response:
                assert response.status == 200
                assert (await response.json())["url"].startswith("https://accounts.google.com/")
    asyncio.run(scenario())


def test_web_signin_google_and_email_use_existing_session_and_link_only_in_account(monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    from desktop.signin_routes import CALLBACK, EMAIL_COOKIE, GOOGLE_COOKIE

    async def scenario():
        key = "K" * 43
        calls = []
        monkeypatch.setenv("VELIA_WEB_SIGNIN_KEY", key)

        async def authority(request):
            assert request.headers["Authorization"] == "Bearer " + key
            assert "Cookie" not in request.headers
            data = await request.json()
            calls.append(data)
            if data["action"] == "options":
                return web.json_response({"ok": True, "email": True, "google": {
                    "client_id": "fixture.apps.googleusercontent.com", "redirect_uri": ORIGIN + CALLBACK}})
            if data["action"] == "email_start":
                return web.json_response({"ok": True, "challenge": "C" * 43})
            if "link_token" in data:
                assert data["link_token"] == TOKEN
                return web.json_response({"ok": True, "linked": True})
            return web.json_response({"ok": True, "access_token": TOKEN, "refresh_token": REFRESH,
                                      "access_expires_in": 900})

        async with fixture(monkeypatch, signin_authority=authority) as (server, client, _):
            def url(suffix):
                return server.make_url("/web-api/v1/auth/" + suffix)

            response = await client.get(url("methods"))
            assert await response.json() == {"ok": True, "email": True, "google": True}
            response = await client.post(url("google/start"), json={"link": False})
            assert response.status == 403
            response = await client.post(url("google/start"), headers=headers(), json={"link": False})
            data = await response.json()
            state = parse_qs(urlsplit(data["url"]).query)
            assert state["code_challenge_method"] == ["S256"]
            assert "code_verifier" not in state
            flow = response.cookies[GOOGLE_COOKIE]
            assert flow["httponly"] and flow["secure"] and flow["samesite"] == "Lax"
            request_headers = {"Cookie": f"{GOOGLE_COOKIE}={flow.value}"}
            response = await client.get(url("google/callback"), headers=request_headers,
                params={"state": "B" * 43, "code": "test"}, allow_redirects=False)
            assert response.headers["Location"] == "/?signin=signin_google_failed"
            assert not any(entry["action"] == "google_verify" for entry in calls)
            response = await client.get(url("google/callback"), headers=request_headers,
                params={"state": state["state"][0], "code": "test"}, allow_redirects=False)
            assert response.headers["Location"] == "/?signin=signed_in"
            cookie = response.cookies[COOKIE].value
            assert TOKEN not in cookie
            assert calls[-1]["action"] == "google_verify"

            response = await client.post(url("email/start"), headers=headers(cookie),
                json={"email": "sample@example.com", "link": True})
            assert await response.json() == {"ok": True}
            email_flow = response.cookies[EMAIL_COOKIE].value
            request_headers = headers(Cookie=f"{COOKIE}={cookie}; {EMAIL_COOKIE}={email_flow}")
            response = await client.post(url("email/verify"), headers=request_headers, json={"code":"12345678"})
            assert await response.json() == {"ok": True, "linked": True}
            assert COOKIE not in response.cookies
            assert calls[-1]["challenge"] == "C" * 43
            assert calls[-1]["link_token"] == TOKEN
            assert response.cookies[EMAIL_COOKIE]["max-age"] == "0"

    asyncio.run(scenario())


def test_voice_channel_module_and_media_policy_support_the_browser_flow(monkeypatch):
    async def scenario():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.get(server.make_url('/web/voice-channel.mjs')) as response:
                assert response.status == 200
                assert 'createSpeechChannel' in await response.text()
                policy = response.headers['Content-Security-Policy']
                assert "media-src 'self' blob: data:" in policy
                assert 'wss://' in policy and "connect-src 'self'" in policy
    asyncio.run(scenario())


def test_background_browser_bridge_is_private_owner_scoped_and_at_most_once(monkeypatch):
    async def scenario():
        key='background-bridge-fixture-key-'+'a'*32
        monkeypatch.setenv('VELIA_BACKGROUND_AGENT_KEY',key)
        async with fixture(monkeypatch,features={'chat_free_api_tiers':True,'chat_background_tasks':True,
                'chat_background_agent':True,'chat_quantum':True}) as (server,client,state):
            cookie,profile,_=await login(server,client)
            assert profile['background_agent'] is True
            data={'job_id':str(uuid.uuid4()),'conversation_id':str(uuid.uuid4()),'user_id':7,'prompt':'Прочти открытую страницу'}
            endpoint=server.make_url('/internal/background-agent/run')
            async with client.post(endpoint,headers=headers(cookie),json=data) as response:assert response.status==401
            async with client.post(endpoint,headers={'Authorization':'Bearer '+key},json={**data,'provider':'forged'}) as response:assert response.status==400
            async with client.post(endpoint,headers={'Authorization':'Bearer '+key},json=data) as response:
                assert response.status==200 and (await response.json())['tool_count']==2
            async with client.post(endpoint,headers={'Authorization':'Bearer '+key},json=data) as response:assert response.status==409
            assert len(state['agent_calls'])==1
            assert state['agent_calls'][0]['user']=='7' and state['agent_calls'][0]['session']==data['conversation_id']
            assert state['agent_calls'][0]['prompt'].endswith('ORIGINAL_TASK:\n'+data['prompt'])
            assert 'observable completion criteria' in state['agent_calls'][0]['prompt']
            assert 'grants no new permissions' in state['agent_calls'][0]['prompt']
            async with client.post(endpoint,headers={'Authorization':'Bearer '+key},json={**data,'job_id':str(uuid.uuid4()),'prompt':'\n'*8500+'task'}) as response:
                assert response.status==400
            assert len(state['agent_calls'])==1
            body={'model':'velia-pro','content':'Read the page','idempotency_key':'agent-owner-task','agent':True}
            cid=str(uuid.uuid4())
            async with client.post(server.make_url('/web-api/v1/conversations/'+cid+'/tasks'),headers=headers(cookie),json=body) as response:assert response.status==202
            assert state['background_calls'][-1]['data']['agent'] is True
            state['credits']=0
            async with client.post(server.make_url('/web-api/v1/conversations/'+cid+'/tasks'),headers=headers(cookie),json=body) as response:assert response.status==402
            state['features']['chat_background_agent']=False
            async with client.post(server.make_url('/web-api/v1/conversations/'+cid+'/tasks'),headers=headers(cookie),json={**body,'model':'velia-quantum'}) as response:assert response.status==503
    asyncio.run(scenario())


def test_quantum_account_routing_history_and_capability_revocation(monkeypatch):
    async def run():
        async with fixture(monkeypatch, credits=0, features={"chat_quantum": True,
                "chat_quantum_source": "GLM-5.3 через Experiential"}) as (server, client, state):
            cookie, profile, _ = await login(server, client)
            assert "velia-quantum" in profile["models"] and "velia-pro" not in profile["models"]
            assert "quantum_source" not in profile
            assert "GLM" not in json.dumps(profile) and "Experiential" not in json.dumps(profile)
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                refreshed = await response.json()
                assert response.status == 200 and "quantum_source" not in refreshed
                assert "GLM" not in json.dumps(refreshed) and "Experiential" not in json.dumps(refreshed)
            async with client.post(server.make_url("/web-api/v1/conversations"), headers=headers(cookie),
                    json={"title": "Quantum test"}) as response:
                cid = (await response.json())["conversation"]["id"]
            endpoint = server.make_url("/web-api/v1/conversations/" + cid + "/messages/stream")
            data = {"content": "Составь план", "model": "velia-quantum", "idempotency_key": "quantum-test-1"}
            async with client.post(endpoint, headers=headers(cookie), json=data) as response:
                text = await response.text()
                assert response.status == 200 and "velia-quantum" in text and "[DONE]" in text
                assert "private-provider" not in text
            assert state["account_calls"][-1]["chat_mode"] == "quantum"
            async with client.get(server.make_url("/web-api/v1/conversations/" + cid + "/messages"),
                    headers=headers(cookie)) as response:
                saved = (await response.json())["messages"]
                assert saved[-1]["chat_mode"] == "quantum"
            state["features"]["chat_quantum"] = False
            async with client.post(endpoint, headers=headers(cookie), json={**data, "idempotency_key": "quantum-test-2"}) as response:
                assert response.status == 503
                assert (await response.json())["error"] == "quantum_unavailable"
            assert len(state["account_calls"]) == 1
    asyncio.run(run())


def test_opaque_secure_cookie_and_no_authority_secrets(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, result, wire = await login(server, client)
            assert all(value not in json.dumps(result) + wire for value in (TOKEN, REFRESH, "never-return-this", "authority_cookie"))
            assert all(flag in wire for flag in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/"))
            assert set(result) == {"ok", "account", "name", "models", "credits", "pro_locked_reason", "web_search", "browser_agent", "history_cache_key", "selected_model_inputs", "language", "site_locale"}
            assert result["site_locale"] == "en"
            assert result["browser_agent"] is True
            assert result["models"] == ["velia-pro", "velia-flash"]
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 200
            assert all(item.get("cookie") is None for item in state["seen"])
    asyncio.run(run())


@pytest.mark.parametrize("model", ["velia-pro", "velia-flash"])
def test_browser_chat_streams_each_mode_with_server_persona(monkeypatch, model):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie), json={
                "model": model, "stream": True, "messages": [{"role": "user", "content": "Привет"}]}) as response:
                assert response.status == 200
                text = await response.text()
                assert "Привет" in text and model in text
                assert "private-" not in text
            payload = state["payloads"][0]
            assert payload["messages"][0]["role"] == "system"
            assert "женском роде" in payload["messages"][0]["content"]
            assert payload["model"] == ("velia-flash" if model.endswith("flash") else "kimi-k3")
            assert payload.get("max_tokens", payload.get("max_completion_tokens")) == (1024 if model.endswith("flash") else 4096)
            assert "tools" not in payload
    asyncio.run(run())


def test_agentix_business_brief_budget_is_larger_but_voice_unchanged(monkeypatch):
    from desktop.web_routes import WEB_CHAT, prepare_web_payload
    monkeypatch.delenv("VELIA_FREE_API_TIERS_ENABLED", raising=False)
    prompt = ("VELIA / AGENTIX BUSINESS BUILDER — запрос на проект\n"
              "Создай цветочный интернет-магазин с ИИ для заказов.")
    for voice, expected in ((False, 1536), (True, 128)):
        request = {WEB_CHAT: True}
        result = prepare_web_payload(request, {
            "model": "velia-flash", "stream": True,
            "messages": [{"role": "user", "content": prompt}],
            "voice_turn": voice,
        }, search_enabled=False)
        assert result["max_tokens"] == expected
        assert "voice_turn" not in result


def test_browser_agent_is_account_only_flash_and_keeps_internal_secret_server_side(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, profile, _ = await login(server, client)
            assert profile["browser_agent"] is True
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser"),
                    headers=headers(cookie),
                    json={"prompt": "Открой example.com и скажи заголовок.",
                          "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 200
                result = await response.json()
                assert result == {
                    "ok": True,
                    "text": "Browser Agent выполнил задачу.",
                    "model": "velia-flash",
                    "session_id": "session-browser-fixture",
                    "tool_count": 2,
                    "session_reused": True,
                    "user_action_required": None,
                }
                wire = json.dumps(result, ensure_ascii=False)
                assert "fixture-browser-agent-secret" not in wire
            assert len(state["agent_calls"]) == 1
            task = state["agent_calls"][0]
            assert task['user'] == '7'
            assert task['session'] == '11111111-1111-4111-8111-111111111111'
            assert task['prompt'].endswith('ORIGINAL_TASK:\nОткрой example.com и скажи заголовок.')
            assert 'observable completion criteria' in task['prompt']
            assert 'login/OTP/manual handoff rules' in task['prompt']
            assert state["payloads"] == []

            async with client.post(
                    server.make_url("/web-api/v1/agent/browser"),
                    headers=headers(),
                    json={"prompt": "test", "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 401
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser"),
                    headers=headers(cookie, Origin="https://evil.example"),
                    json={"prompt": "test", "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 403
            assert len(state["agent_calls"]) == 1
    asyncio.run(run())


def test_browser_agent_forwards_structured_user_action_required(monkeypatch):
    async def run():
        async with fixture(
                monkeypatch,
                agent_text="Нужен код подтверждения. Введи его на открытой странице.",
                agent_user_action_required="otp") as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser"),
                    headers=headers(cookie),
                    json={"prompt": "Войди в аккаунт",
                          "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 200
                result = await response.json()
                assert result["user_action_required"] == "otp"
                assert "код подтверждения" in result["text"]
                assert result["session_reused"] is True
    asyncio.run(run())


def test_browser_takeover_requires_handoff(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser/takeover"),
                    headers=headers(cookie),
                    json={"session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 409
                assert (await response.json())["error"] == "browser_takeover_not_required"
    asyncio.run(run())


def test_browser_takeover_state_and_controls_are_account_scoped(monkeypatch):
    async def run():
        async with fixture(monkeypatch, agent_user_action_required="otp") as (server, client, state):
            cookie, _, _ = await login(server, client)
            session_id = "11111111-1111-4111-8111-111111111111"
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser/takeover"),
                    headers=headers(cookie), json={"session_id": session_id}) as response:
                assert response.status == 200
                result = await response.json()
                assert result["kind"] == "otp"
                assert result["viewport"] == {"width": 800, "height": 600}
                assert result["url"] == "https://example.com/login"
                assert "fixture-browser-agent-secret" not in json.dumps(result)
            actions = [
                {"action": "click", "x": 320.5, "y": 210},
                {"action": "text", "text": "654321"},
                {"action": "key", "key": "Enter"},
                {"action": "scroll", "delta_y": 450},
            ]
            for action in actions:
                async with client.post(
                        server.make_url("/web-api/v1/agent/browser/takeover/action"),
                        headers=headers(cookie),
                        json={"session_id": session_id, **action}) as response:
                    assert response.status == 200
                    assert (await response.json())["kind"] == "otp"
            assert state["takeover_calls"] == actions
    asyncio.run(run())


def test_browser_agent_failures_are_sanitized(monkeypatch):
    async def run():
        async with fixture(monkeypatch, agent_status=503) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(
                    server.make_url("/web-api/v1/agent/browser"),
                    headers=headers(cookie),
                    json={"prompt": "Открой сайт", "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 503
                body = await response.text()
                assert "browser_agent_unavailable" in body
                assert "fixture-browser-agent-secret" not in body
    asyncio.run(run())


@pytest.mark.parametrize("extra", [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"X-Velia-Request": ""}, {"Sec-Fetch-Site": "cross-site"}])
def test_cross_site_login_rejected_before_authority(monkeypatch, extra):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.post(server.make_url("/web-api/v1/auth/exchange"), headers=headers(**extra), json={"pairing_code": CODE}) as response:
                assert response.status == 403
            assert state["seen"] == []
    asyncio.run(run())


def test_logout_revokes_cookie_and_upstream_device(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/auth/logout"), headers=headers(cookie), json={}) as response:
                assert response.status == 200
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 401
            assert state["revoked"] == ["Bearer " + TOKEN]
    asyncio.run(run())


def test_logout_waits_for_authority_and_can_be_retried(monkeypatch):
    async def run():
        async with fixture(monkeypatch, logout_unavailable=True) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/auth/logout"), headers=headers(cookie), json={}) as response:
                assert response.status == 503
                assert "Set-Cookie" not in response.headers
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 401
            state["logout_unavailable"] = False
            async with client.post(server.make_url("/web-api/v1/auth/logout"), headers=headers(cookie), json={}) as response:
                assert response.status == 200
                assert response.cookies[COOKIE]["max-age"] == "0"
            assert state["revoked"] == ["Bearer " + TOKEN] * 2
    asyncio.run(run())


def test_active_cookie_is_only_sent_again_when_credentials_change(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, _):
            cookie, _, _ = await login(server, client)
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 200
                assert "Set-Cookie" not in response.headers
    asyncio.run(run())


def test_pairing_budget_is_scoped_to_the_canonical_network(monkeypatch):
    from types import SimpleNamespace
    from multidict import CIMultiDict
    from desktop.auth_admission import AuthAdmission

    monkeypatch.setenv("VELIA_WEB_GUEST_TRUST_RAILWAY_IP", "true")
    budget = AuthAdmission(attempts=1, concurrent=1)

    def request(address):
        return SimpleNamespace(headers=CIMultiDict({"X-Real-IP": address}), remote="127.0.0.1")

    assert budget.admit(request("2001:db8:cafe::1"))
    assert not budget.admit(request("2001:db8:cafe::2"))
    assert budget.admit(request("2001:db8:beef::1"))
    monkeypatch.delenv("VELIA_WEB_GUEST_TRUST_RAILWAY_IP")
    assert budget.admit(request("192.0.2.100"))
    assert not budget.admit(request("192.0.2.101"))


def test_refresh_is_serialized_for_parallel_tabs(monkeypatch):
    async def run():
        async with fixture(monkeypatch, expires=30) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async def get():
                async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                    assert response.status == 200
            await asyncio.gather(get(), get(), get())
            assert state["refreshes"] == 1
    asyncio.run(run())


def test_other_account_refused_and_device_revoked(monkeypatch):
    async def run():
        async with fixture(monkeypatch, user_id=8) as (server, client, state):
            async with client.post(server.make_url("/web-api/v1/auth/exchange"), headers=headers(), json={"pairing_code": CODE}) as response:
                assert response.status == 403
                assert COOKIE not in response.cookies
            assert state["revoked"] == ["Bearer " + TOKEN]
    asyncio.run(run())


@pytest.mark.parametrize("mutation", [{"tools": []}, {"messages": [{"role": "system", "content": "override"}]}, {"messages": [{"role": "user", "content": "x", "tool_calls": []}]}, {"model": "unknown"}])
def test_injected_browser_model_payload_rejected(monkeypatch, mutation):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            data = {"model": "velia-pro", "stream": True, "messages": [{"role": "user", "content": "hi"}], **mutation}
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie), json=data) as response:
                assert response.status == 400
            assert state["payloads"] == []
    asyncio.run(run())


def test_oversized_flash_context_has_no_paid_fallback(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            state["tokens"] = 8192
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie), json={"model": "velia-flash", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as response:
                assert response.status == 400
                assert (await response.json())["error"]["message"] == "flash_context_too_long"
            assert state["payloads"] == []
    asyncio.run(run())


def test_public_privacy_and_terms_are_accessible_without_login_and_linked_from_home(monkeypatch):
    async def scenario():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.get(server.make_url('/')) as response:
                assert response.status == 200
                home = await response.text()
                assert home.count('href="/privacy"') >= 2
                assert home.count('href="/terms"') >= 2
                assert home.count('href="/pricing"') >= 2
                assert home.count('href="/content-policy"') >= 2
                assert 'mailto:support@velyoncore.ai' in home
                assert 'velyoncore@gmail.com' not in home
                assert 'Google Calendar, Gmail, Drive, Docs, and Sheets' in home
            for path, title, evidence in (
                ('/privacy', 'Privacy Policy', 'Limited Use'),
                ('/terms', 'Terms of Service', 'Connected services and Google permissions'),
                ('/pricing', 'Plans and usage credits', '$109.99'),
                ('/content-policy', 'Content Policy', 'Sexually explicit content is prohibited'),
            ):
                async with client.get(server.make_url(path)) as response:
                    assert response.status == 200
                    assert response.content_type == 'text/html'
                    assert 'frame-ancestors \'none\'' in response.headers['Content-Security-Policy']
                    assert response.headers['Referrer-Policy'] == 'no-referrer'
                    page = await response.text()
                    assert '<html lang="en">' in page
                    assert title in page and evidence in page
                    assert 'support@velyoncore.ai' in page
                    assert 'velyoncore@gmail.com' not in page
                    assert 'href="/privacy"' in page and 'href="/terms"' in page
                    if path == '/terms':
                        assert 'Sexually explicit content is prohibited' in page
                        assert 'href="/content-policy"' in page
                        assert 'href="/pricing"' in page
                        assert 'href="/web/document-recognition-license.txt"' in page
                        assert 'paragraph 5 and Attachment A' in page
                    if path == '/pricing':
                        assert 'Sign in and open Balance and usage' in page
                        assert 'Plus — $14.99/month' in page and 'Pro — $29.99/month' in page and 'Max — $59.99/month' in page
                        assert 'Баланс и использование' in page
                        assert '<script' not in page
            async with client.get(server.make_url('/web/document-recognition-license.txt')) as response:
                assert response.status == 200
                assert response.content_type == 'text/plain'
                license_text = await response.text()
                assert 'https://huggingface.co/llamaindex/OCRia-nano-1' in license_text
                assert 'OCRia-nano-1 MODEL LICENSE' in license_text
                assert 'USE RESTRICTIONS' in license_text
            async with client.get(server.make_url('/web/legal.css')) as response:
                assert response.status == 200
                assert response.content_type == 'text/css'
            async with client.get(server.make_url('/web/secrets.env')) as response:
                assert response.status == 404
            assert state['payloads'] == []
    asyncio.run(scenario())


def test_purchase_return_is_public_and_ignores_forged_checkout_claims(monkeypatch):
    async def scenario():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.get(server.make_url('/thanks')) as response:
                assert response.status == 200
                assert response.content_type == 'text/html'
                assert response.headers['Cache-Control'] == 'no-store'
                assert response.headers['Referrer-Policy'] == 'no-referrer'
                assert response.headers['X-Robots-Tag'] == 'noindex, nofollow'
                assert "frame-ancestors 'none'" in response.headers['Content-Security-Policy']
                original = await response.text()
                assert '<html lang="en">' in original
                assert 'Thank you for' in original and 'Return to VELIA' in original
                assert 'href="/"' in original and 'mailto:support@velyoncore.ai' in original
                assert '<script' not in original and '<form' not in original
            for path in ('/thanks?status=paid&amount=0&plan=max&credits=999999&signature=forged',
                         '/thanks?checkout_id=%3Cscript%3Ealert(1)%3C%2Fscript%3E',
                         '/web/thanks.html?status=completed'):
                async with client.get(server.make_url(path)) as response:
                    assert response.status == 200 and await response.text() == original
                    assert response.headers['Cache-Control'] == 'no-store'
            assert (await client.post(server.make_url('/thanks'), json={'status': 'paid'})).status == 405
            assert (await client.get(server.make_url('/web/thanks.css'))).status == 200
            assert state['tokens'] == 100 and state['credits'] == 100
            assert state['account_calls'] == [] and state['payloads'] == [] and state['seen'] == []
    asyncio.run(scenario())


def test_public_credit_prices_match_the_existing_account_catalog():
    import ast
    from html.parser import HTMLParser
    from pathlib import Path

    class Prices(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.row, self.capture = [], [], False
        def handle_starttag(self, tag, attrs):
            if tag == 'tr':
                self.row = []
            if tag in {'td', 'th'}:
                self.capture = True
        def handle_endtag(self, tag):
            if tag in {'td', 'th'}:
                self.capture = False
            if tag == 'tr' and self.row:
                self.rows.append(self.row)
        def handle_data(self, data):
            if self.capture:
                self.row.append(data)

    root = Path(__file__).resolve().parents[1]
    source = ast.parse((root / 'services/velia_mobile_commercial_service.py').read_text())
    catalog = next(ast.literal_eval(item.value) for item in source.body
                   if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name) and item.target.id == 'TOPUPS')
    parser = Prices()
    parser.feed((root / 'desktop/web/pricing.html').read_text())
    assert parser.rows[1:] == [[f"{item['credits']:,} credits", f"${item['store_price_usd']:.2f}"] for item in catalog]


def test_unauthenticated_browser_cannot_use_models_or_read_assets(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(), json={}) as response:
                assert response.status == 401
            for path in ("/", "/web/app.mjs", "/web/research-visuals.mjs", "/web/token-purchase.mjs", "/web/subscription-plans.mjs", "/web/sandbox-billing.mjs", "/web/balance-overview.mjs", "/web/work.mjs", "/web/income-planner.mjs", "/web/voice.mjs", "/web/speech-audio.mjs", "/web/style.css", "/web/syntax.mjs", "/web/syntax-vendor.mjs"):
                async with client.get(server.make_url(path)) as response:
                    assert response.status == 200
                    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
            for path in ("/web/web_routes.py", "/web/app.mjs.map", "/web/leaflet.js.map",
                         "/web/tests/core.test.mjs"):
                async with client.get(server.make_url(path)) as response:
                    assert response.status == 404
            assert state["payloads"] == []
    asyncio.run(run())


def test_tinyasr_asset_pilot_is_owner_only_and_worker_scoped(monkeypatch, tmp_path):
    from desktop import web_routes
    for name in ("index.html", "style.css", "tinyasr-worker.mjs"):
        (tmp_path/name).write_bytes((web_routes.STATIC/name).read_bytes())
    asset = "tinyasr-ded454fb-en-ru-uk.tzf.bin"
    (tmp_path/asset).write_bytes(b"fixture model")
    monkeypatch.setattr(web_routes, "STATIC", tmp_path)
    async def run():
        async with fixture(monkeypatch, features={"owner_console": False}) as (server, client, state):
            url = server.make_url("/web/"+asset)
            async with client.get(url) as r:
                assert r.status == 404
            cookie, _, _ = await login(server, client)
            async with client.get(url, headers=headers(cookie)) as r:
                assert r.status == 404
            state["features"]["owner_console"] = True
            async with client.get(url, headers=headers(cookie)) as r:
                assert r.status == 200 and await r.read() == b"fixture model"
                assert r.headers["Content-Type"] == "application/octet-stream"
                assert r.headers["Cache-Control"] == "private, max-age=31536000, immutable"
            async with client.get(server.make_url("/web/tinyasr-worker.mjs")) as r:
                assert r.status == 200
                assert "'wasm-unsafe-eval'" in r.headers["Content-Security-Policy"]
                assert "connect-src 'self'" in r.headers["Content-Security-Policy"]
            async with client.get(server.make_url("/")) as r:
                assert "'wasm-unsafe-eval'" not in r.headers["Content-Security-Policy"]
            assert not state["payloads"]
    asyncio.run(run())


def test_rotated_encrypted_cookie_survives_a_gateway_restart(monkeypatch):
    async def run():
        async with fixture(monkeypatch, expires=30) as (server, client, state):
            cookie, result, _ = await login(server, client)
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 200
                rotated_cookie = response.cookies[COOKIE].value
                assert rotated_cookie != cookie and TOKEN not in rotated_cookie
            import os
            from cryptography.fernet import Fernet
            clear = json.loads(Fernet(os.environ["VELIA_WEB_SESSION_KEY"]).decrypt(rotated_cookie.encode()))
            assert clear["access"] == ROTATED
            config = GatewayConfig(os.environ["KIMI_BASE_URL"].removesuffix("/v1"), "https://deepalpha-ai.com")
            async with TestServer(create_app(config)) as restarted:
                async with client.get(restarted.make_url("/web-api/v1/session"), headers=headers(rotated_cookie)) as response:
                    assert response.status == 200
                    assert (await response.json())["account"] == result["account"]
            assert state["refreshes"] == 1
    asyncio.run(run())


def test_tampered_cookie_does_not_reach_the_authority(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            before = len(state["seen"])
            bad = cookie[:30] + ("A" if cookie[30] != "A" else "B") + cookie[31:]
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(bad)) as response:
                assert response.status == 401
            assert len(state["seen"]) == before
    asyncio.run(run())


@pytest.mark.parametrize("credits,unavailable,status", [(0, False, 402), (-3, False, 402), (0, True, 503)])
def test_pro_balance_gate_cannot_be_bypassed_by_browser_or_desktop(monkeypatch, credits, unavailable, status):
    async def run():
        async with fixture(monkeypatch, credits=credits, economy_unavailable=unavailable) as (server, client, state):
            cookie, profile, _ = await login(server, client)
            assert profile["models"] == ["velia-flash"]
            assert profile["pro_locked_reason"]
            for path, extra, body in [
                ("/web-api/v1/chat/completions", headers(cookie), {"model": "velia-pro", "stream": True, "messages": [{"role": "user", "content": "hi"}]}),
                ("/desktop-api/v1/chat/completions", {"Authorization": "Bearer " + TOKEN}, {"model": "velia-pro", "stream": True, "messages": [{"role": "user", "content": "hi"}]}),
                ("/web-api/v1/conversations/" + str(uuid.uuid4()) + "/messages/stream", headers(cookie), {"model": "velia-pro", "content": "hi", "idempotency_key": str(uuid.uuid4())}),
            ]:
                async with client.post(server.make_url(path), headers=extra, json=body) as response:
                    assert response.status == status
                    wire = await response.text()
                    assert "private" not in wire
            assert state["payloads"] == [] and state["account_calls"] == []
    asyncio.run(run())


def test_flash_remains_available_without_tokens_and_balance_refreshes(monkeypatch):
    async def run():
        async with fixture(monkeypatch, credits=0) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie), json={
                    "model": "velia-flash", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as response:
                assert response.status == 200
            state["credits"] = 2
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert (await response.json())["models"] == ["velia-pro", "velia-flash"]
            state["credits"] = 0
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie), json={
                    "model": "velia-pro", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as response:
                assert response.status == 402
            assert len(state["payloads"]) == 1 and state["payloads"][0]["model"] == "velia-flash"
    asyncio.run(run())


def test_old_account_history_new_messages_and_deletion_use_the_same_store(monkeypatch):
    async def run():
        old = str(uuid.uuid4())
        conversations = {old: {"conversation": {"id": old, "title": "Старый диалог", "user_id": 7}, "messages": [
            {"id": "old-user", "role": "user", "content": "Моя старая идея", "status": "completed"},
            {"id": "old-assistant", "role": "assistant", "content": "Помню идею", "status": "completed", "usage": {"provider": "secret"}},
        ]}}
        async with fixture(monkeypatch, credits=0, conversations=conversations) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.get(server.make_url("/web-api/v1/conversations"), headers=headers(cookie)) as response:
                result = await response.json()
                assert result["conversations"][0]["id"] == old and "user_id" not in await response.text()
            async with client.get(server.make_url("/web-api/v1/conversations/" + old + "/messages"), headers=headers(cookie)) as response:
                result = await response.json()
                assert [m["content"] for m in result["messages"]] == ["Моя старая идея", "Помню идею"]
                assert "usage" not in await response.text()
            async with client.post(server.make_url("/web-api/v1/conversations/" + old + "/messages/stream"), headers=headers(cookie), json={
                    "model": "velia-flash", "content": "Продолжи мою идею", "idempotency_key": str(uuid.uuid4())}) as response:
                assert response.status == 200
                wire = await response.text()
                assert "Ответ из аккаунта" in wire and "[DONE]" in wire and "private" not in wire
            assert state["account_calls"][0]["chat_mode"] == "flash" and len(conversations[old]["messages"]) == 4
            async with client.post(server.make_url("/web-api/v1/conversations"), headers=headers(cookie), json={"title": "Новый диалог"}) as response:
                assert response.status == 201
                new = (await response.json())["conversation"]["id"]
            assert new in state["conversations"]
            async with client.post(server.make_url("/web-api/v1/conversations/" + old + "/delete"), headers=headers(cookie), json={}) as response:
                assert response.status == 200
            assert old not in state["conversations"]
    asyncio.run(run())


@pytest.mark.parametrize("path,body", [("conversations", {"title": "hi"}),
    ("conversations/11111111-1111-1111-1111-111111111111/delete", {}),
    ("conversations/11111111-1111-1111-1111-111111111111/messages/stream", {"model": "velia-flash", "content": "hi", "idempotency_key": "request-test"})])
def test_account_mutations_require_same_origin_and_a_signed_in_user(monkeypatch, path, body):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            for incoming, status in [(headers(), 401), (headers(cookie, Origin="https://evil.example"), 403)]:
                async with client.post(server.make_url("/web-api/v1/" + path), headers=incoming, json=body) as response:
                    assert response.status == status
            assert state["account_calls"] == [] and state["conversations"] == {}
    asyncio.run(run())


def test_account_history_rejects_other_accounts_and_path_injection(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            for path in [str(uuid.uuid4()), "not-a-uuid", "..%2Fauth%2Flogout"]:
                async with client.get(server.make_url("/web-api/v1/conversations/" + path + "/messages"), headers=headers(cookie)) as response:
                    assert response.status == 404
            async with client.get(server.make_url("/web-api/v1/conversations"), headers=headers()) as response:
                assert response.status == 401
    asyncio.run(run())


@pytest.mark.parametrize("code,expected", [
    ("browser_storage_capacity", "browser_storage_capacity"),
    ("browser_profile_capacity", "browser_profile_capacity"),
    ("private-server-path-and-secret", "browser_agent_unavailable"),
])
def test_browser_capacity_errors_are_allowlisted(monkeypatch, code, expected):
    async def run():
        async with fixture(monkeypatch, agent_status=503, agent_error=code) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/agent/browser"), headers=headers(cookie),
                    json={"prompt": "Открой сайт", "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 503
                assert (await response.json())["error"] == expected
    asyncio.run(run())


def test_browser_agent_reports_executor_crash_without_mislabeling_availability(monkeypatch):
    async def run():
        async with fixture(monkeypatch, agent_status=502, agent_error="browser_agent_failed") as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/agent/browser"), headers=headers(cookie),
                    json={"prompt": "Найди цену роз на сайте", "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 502
                assert (await response.json())["error"] == "browser_agent_failed"
            assert len(state["agent_calls"]) == 1
    asyncio.run(run())


def test_agentix_business_project_cannot_launch_browser_agent(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            async with client.post(server.make_url("/web-api/v1/agent/browser"), headers=headers(cookie),
                    json={"prompt": "VELIA / AGENTIX BUSINESS BUILDER — запрос на проект\nХочу цветочный магазин",
                          "session_id": "11111111-1111-4111-8111-111111111111"}) as response:
                assert response.status == 409
                assert (await response.json())["error"] == "agentix_project_requires_chat"
            assert state["agent_calls"] == []
    asyncio.run(run())


def test_voice_account_turn_keeps_fast_reply_and_selected_search_policy(monkeypatch, tmp_path, caplog):
    from desktop.guest_store import GuestStore
    caplog.set_level("INFO", logger="desktop.account_routes")
    async def run():
        old = str(uuid.uuid4())
        conversations = {old: {"conversation": {"id": old, "title": "Голос", "user_id": 7}, "messages": []}}
        async with fixture(monkeypatch, conversations=conversations, with_search=True,
                intent={"action":"direct","quote":"","query":""},
                guest_store=GuestStore(sqlite_path=tmp_path/"voice.db")) as (server, client, state):
            cookie, _, _ = await login(server, client)
            data={"model":"velia-flash","content":"Велия привет","idempotency_key":str(uuid.uuid4()),"voice_turn":True}
            async with client.post(server.make_url("/web-api/v1/conversations/"+old+"/messages/stream"),headers=headers(cookie),json=data) as response:
                assert response.status == 200
                assert "Ответ из аккаунта" in await response.text()
            assert state["search_queries"] == []
            assert state["agent_calls"] == []
            assert state["account_calls"][0]["voice_turn"] is True
            assert len(conversations[old]["messages"]) == 2
            data["voice_turn"]="true"
            async with client.post(server.make_url("/web-api/v1/conversations/"+old+"/messages/stream"),headers=headers(cookie),json=data) as response:
                assert response.status == 400
            data.pop("voice_turn")
            data["idempotency_key"]=str(uuid.uuid4())
            async with client.post(server.make_url("/web-api/v1/conversations/"+old+"/messages/stream"),headers=headers(cookie),json=data) as response:
                assert response.status == 200
                await response.read()
    asyncio.run(run())
    import re
    observed=[r.getMessage() for r in caplog.records if r.getMessage().startswith("VELIA_FLASH_VOICE_AUTHORITY ")]
    assert len(observed)==1
    assert re.fullmatch(
        r"VELIA_FLASH_VOICE_AUTHORITY connection=(?:new|reused) pool_wait_ms=-?\d+ connect_ms=-?\d+ "
        r"headers_ms=\d+ headers_to_text_ms=\d+ first_text_ms=\d+ text_kind=delta outcome=complete",
        observed[0])


def test_voice_direct_turn_is_bounded_and_never_calls_browser_or_search(monkeypatch):
    class Store:
        def initialize_search(self): pass
    async def run():
        async with fixture(monkeypatch,with_search=True,guest_store=Store()) as (server,client,state):
            cookie, _, _ = await login(server,client)
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie),json={
                    "model":"velia-flash","stream":True,"voice_turn":True,"messages":[{"role":"user","content":"Привет"}]}) as response:
                assert response.status==200
                assert "Привет" in await response.text()
            assert state["search_queries"] == [] and state["agent_calls"] == []
            assert state["payloads"][0]["max_tokens"] == 128
            assert state["payloads"][0]["reasoning_effort"] == "none"
    asyncio.run(run())


def test_local_history_key_requires_auth_and_is_account_scoped(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers()) as response:
                assert response.status == 401
                assert "history_cache_key" not in await response.text()
            cookie, first, _ = await login(server, client)
            assert len(first["history_cache_key"]) == 64
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.headers["Cache-Control"] == "no-store"
                assert (await response.json())["history_cache_key"] == first["history_cache_key"]
            state["user_id"] = 8
            monkeypatch.setenv("VELIA_DESKTOP_PREVIEW_USER_IDS", "7,8")
            _, second, _ = await login(server, client)
            assert second["account"] != first["account"]
            assert second["history_cache_key"] != first["history_cache_key"]
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert response.status == 401
                assert "history_cache_key" not in await response.text()
    asyncio.run(run())


@pytest.mark.parametrize("language", ["ru", "tr-TR", "ja-JP", "ar-EG", "zh-Hant-TW"])
def test_account_language_reaches_profile_and_model_without_changing_user_text(monkeypatch, language):
    async def run():
        async with fixture(monkeypatch, language=language) as (server, client, state):
            cookie, profile, _ = await login(server, client)
            assert profile["language"] == language
            original = "Please answer this one in English: explain the test."
            async with client.post(server.make_url("/web-api/v1/chat/completions"), headers=headers(cookie),
                    json={"model":"velia-pro", "stream":True, "messages":[{"role":"user","content":original}]}) as response:
                assert response.status == 200
                await response.read()
            sent = state["payloads"][0]["messages"]
            assert sent[-1] == {"role":"user","content":original}
            assert "account locale " + language + " may be used as a fallback" in sent[0]["content"]
            assert "language of the latest genuine user request" in sent[0]["content"]
            assert "explicit request for a particular answer or translation language" in sent[0]["content"]
            state["language"] = "de-DE"
            async with client.get(server.make_url("/web-api/v1/session"), headers=headers(cookie)) as response:
                assert (await response.json())["language"] == "de-DE"
    asyncio.run(run())


def test_web_push_assets_have_root_scope_and_installable_manifest(monkeypatch):
    async def scenario():
        async with fixture(monkeypatch) as (server,client,state):
            worker=await client.get(server.make_url('/velia-sw.js'))
            assert worker.status==200 and worker.headers['Service-Worker-Allowed']=='/'
            assert 'javascript' in worker.headers['Content-Type']
            assert worker.headers['Cache-Control']=='no-cache'
            assert "addEventListener('push'" in await worker.text()
            manifest=await client.get(server.make_url('/manifest.webmanifest'))
            assert manifest.status==200 and manifest.headers['Content-Type'].startswith('application/manifest+json')
            data=await manifest.json();assert data['scope']=='/' and data['display']=='standalone'
            for icon in data['icons']:
                response=await client.get(server.make_url(icon['src']));assert response.status==200 and response.headers['Content-Type']=='image/png'
            assert (await client.get(server.make_url('/web/web-push.mjs'))).status==200
            assert (await client.get(server.make_url('/web/private-key.pem'))).status==404
    asyncio.run(scenario())


def test_notification_session_exposes_only_an_authenticated_account_fingerprint(monkeypatch):
    async def scenario():
        async with fixture(monkeypatch) as (server,client,state):
            url=server.make_url('/web-api/v1/notification-session')
            assert (await client.get(url)).status==401
            cookie,profile,_=await login(server,client)
            response=await client.get(url,headers=headers(cookie))
            assert response.status==200 and response.headers['Cache-Control']=='no-store'
            assert await response.json()=={'ok':True,'account':profile['account']}
            state['validity']=False
            assert (await client.get(url,headers=headers(cookie))).status==401
    asyncio.run(scenario())


def test_browser_shell_carries_a_public_client_version_without_model_calls(monkeypatch):
    import re
    async def scenario():
        async with fixture(monkeypatch) as (server,client,state):
            response=await client.get(server.make_url('/'))
            assert response.status==200 and response.headers['Cache-Control']=='no-store'
            html=await response.text();version=re.search(r'data-client-version="([a-f0-9]{64})"',html).group(1)
            assert '/web/app.mjs?v='+version+'"' in html
            assert '/web/style.css?v='+version+'"' in html
            response=await client.get(server.make_url('/web-api/v1/client-version'))
            assert response.status==200 and response.headers['Cache-Control']=='no-store'
            assert await response.json()=={'ok':True,'version':version}
            assert (await client.get(server.make_url('/web/client-updates.mjs'))).status==200
            pet=await client.get(server.make_url('/web/velia-pet.mjs'))
            assert pet.status==200 and 'javascript' in pet.headers['Content-Type']
            assert state['payloads']==[]
    asyncio.run(scenario())


def test_browser_agent_polling_is_owned_and_deduplicated(monkeypatch):
    async def run():
        async with fixture(monkeypatch) as (server, client, state):
            cookie, _, _ = await login(server, client)
            url = server.make_url("/web-api/v1/agent/browser")
            job = {"session_id": "11111111-1111-4111-8111-111111111111",
                   "job_id": "22222222-2222-4222-8222-222222222222"}
            async with client.post(url, headers=headers(cookie), json=job) as response:
                assert response.status == 404
            async with client.post(url, headers=headers(cookie),
                                   json={**job, "prompt": "Open example.com"}) as response:
                assert response.status == 202
                assert (await response.json())["pending"] is True
            for _ in range(100):
                async with client.post(url, headers=headers(cookie), json=job) as response:
                    status, result = response.status, await response.json()
                if status != 202:
                    break
                await asyncio.sleep(0.02)
            assert status == 200 and result["ok"] is True
            async with client.post(url, headers=headers(cookie),
                                   json={**job, "prompt": "Open example.com"}) as response:
                assert response.status == 200
            async with client.post(url, headers=headers(), json=job) as response:
                assert response.status == 401
            assert len(state["agent_calls"]) == 1
    asyncio.run(run())


def test_web_interface_locale_persists_without_overwriting_other_account(tmp_path):
    from desktop.mission_store import MissionStore
    from desktop.web_locale import WebLocaleStore, request_locale
    from types import SimpleNamespace
    db = MissionStore(session_key="locale-unit-test", sqlite_path=tmp_path / "locale.sqlite")
    db.initialize()
    store = WebLocaleStore(db)
    request = SimpleNamespace(cookies={}, headers={"Accept-Language":"de-DE;q=0.3,fr-CA;q=0.9"})
    assert request_locale(request) == "fr"
    assert store.read_or_seed(1, request_locale(request)) == "fr"
    assert store.read_or_seed(1, "tr") == "fr"
    assert store.save(1, "uk") == "uk"
    assert WebLocaleStore(db).read_or_seed(1, "de") == "uk"
    assert store.read_or_seed(2, "ja") == "ja"
    assert db.transaction(1)["missions"] == []
    request.cookies["velia_site_language"] = "pt"
    assert request_locale(request) == "pt"


def test_flash_tariff_gate_only_on_ordinary_account_turn(monkeypatch):
    async def run():
        cid=str(uuid.uuid4())
        conversations={cid:{"conversation":{"id":cid,"title":"Chat","user_id":7},"messages":[]}}
        async with fixture(monkeypatch,conversations=conversations) as (server,client,state):
            cookie,_,_=await login(server,client)
            endpoint=server.make_url("/web-api/v1/conversations/"+cid+"/messages/stream")
            for extra,ordinary in [({},True),({"voice_turn":True},False),
                                  ({"medical_no_search":True},False),({"medical_consult":True},False)]:
                async with client.post(endpoint,headers=headers(cookie),json={
                    "model":"velia-flash","content":"Hello","idempotency_key":str(uuid.uuid4()),**extra}) as response:
                    assert response.status==200
                    assert "[DONE]" in await response.text()
                assert state["account_calls"][-1].get("ordinary_text",False) is ordinary
            async with client.post(endpoint,headers=headers(cookie),json={
                "model":"velia-flash","content":"Hello","idempotency_key":str(uuid.uuid4()),"ordinary_text":True}) as response:
                assert response.status==400
    asyncio.run(run())


def test_flash_tier_excludes_attachments_and_nonflash():
    from desktop.account_routes import ordinary_flash_text
    assert not ordinary_flash_text({"model":"velia-flash"},["file"])
    assert not ordinary_flash_text({"model":"velia-pro"},[])

def test_owner_console_uses_authoritative_identity_and_rejects_cross_site_post(monkeypatch):
    async def scenario():
        monkeypatch.setenv("VELIA_PUBLIC_ACCESS_ENABLED","true")
        async with fixture(monkeypatch,features={"owner_console":False}) as (server,client,state):
            cookie,profile,_=await login(server,client)
            assert "owner_console" not in profile
            async with client.get(server.make_url("/admin/owner"),headers=headers(cookie,Authorization="Bearer forged")) as r:
                assert r.status==404
            assert "owner_seen" not in state
            async with client.get(server.make_url("/admin/owner/treasury-company"),headers=headers(cookie)) as r:
                assert r.status==404
            state["features"]["owner_console"]=True
            async with client.get(server.make_url("/web-api/v1/session"),headers=headers(cookie)) as r:
                assert (await r.json())["owner_console"] is True
            async with client.get(server.make_url("/admin/owner"),headers=headers(cookie,Authorization="Bearer forged")) as r:
                assert r.status==200 and await r.text()=="owner console"
            assert state["owner_seen"]==("Bearer "+TOKEN,None)
            async with client.get(server.make_url("/admin/owner/treasury-company"),headers=headers(cookie)) as r:
                assert r.status==200 and "Отдельный источник" in await r.text()
                assert r.headers["Cache-Control"]=="private, no-store"
            async with client.post(server.make_url("/admin/owner"),headers=headers(cookie,Origin="https://attacker.example"),data={"x":"1"}) as r:
                assert r.status==403
            state["features"]["owner_console"]=False
            async with client.get(server.make_url("/admin/owner"),headers=headers(cookie)) as r:
                assert r.status==404
    asyncio.run(scenario())


def test_plan_access_profile_cannot_be_elevated_from_browser_and_owner_is_exempt(monkeypatch):
    async def scenario():
        rights={"enforced":True,"authoritative":True,"plan_code":"free","owner":False,
                "actions":{"premium_models":False,"scheduled_tasks":False}}
        async with fixture(monkeypatch,features={"owner_console":False,"chat_quantum":True,
                                                "chat_free_api_tiers":True,"plan_access":rights}) as (server,client,state):
            cookie,profile,_=await login(server,client)
            assert profile["plan_access"]["plan_code"]=="free"
            assert "velia-pro" not in profile["models"] and "velia-quantum" not in profile["models"]
            assert profile["pro_locked_reason"]=="plan_upgrade_required"
            # The API identity, not a browser header, changes permissions.
            async with client.get(server.make_url("/web-api/v1/session"),headers=headers(cookie,**{"X-Plan":"max"})) as r:
                out=await r.json();assert "velia-pro" not in out["models"]
            state["features"]["owner_console"]=True
            state["features"]["plan_access"]={**rights,"owner":True,"actions":{"premium_models":True,"scheduled_tasks":True}}
            async with client.get(server.make_url("/web-api/v1/session"),headers=headers(cookie)) as r:
                out=await r.json();assert out["owner_console"] and out["plan_access"]["actions"]["premium_models"]
                assert "velia-pro" in out["models"]
    asyncio.run(scenario())
