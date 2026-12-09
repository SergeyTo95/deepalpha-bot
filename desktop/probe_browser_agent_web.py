"""Two-turn live acceptance for VELIA Web -> Agent Core -> Flash -> Chromium.

This starts a loopback-only synthetic identity authority and a loopback copy of
the gateway, then sends an authenticated Web Browser Agent request to the real
private Agent Core service. No owner token, pairing code, provider key or
Browser Agent secret is returned to a browser.
"""
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import os
import secrets
import uuid

from aiohttp import ClientConnectionError, ClientError, ClientSession, DummyCookieJar, web
from aiohttp.test_utils import TestServer

from desktop.gateway import GatewayConfig, create_app
from desktop.web_routes import COOKIE

FIXTURE_USER = 99057701
PAIRING = "ABCDEFGH23456789"
ACCESS = "va_" + "a" * 48
REFRESH = "vr_" + "r" * 48
ORIGIN = "https://velia-agent-probe.invalid"
RETRY_DELAYS = (30, 60)
UPSTREAM_ERRORS = {
    "browser_agent_failed", "browser_agent_invalid_response", "browser_agent_timeout",
    "browser_agent_unavailable", "browser_profile_capacity", "browser_storage_capacity",
}


class TransientProbeFailure(RuntimeError):
    pass


async def probe_turns(client, url, headers, prompts, *, wait=asyncio.sleep, cleanup=None):
    """Retry only this fixed read-only acceptance, with a fresh isolated session.

    A transient upstream outage must still produce two verified turns before a
    release can pass. Never apply this retry policy to actual user Agent jobs.
    """
    for attempt in range(len(RETRY_DELAYS) + 1):
        # Mark only synthetic QA sessions; real browser sessions never use cleanup.
        agent_chat_id = "deca5770-" + str(uuid.uuid4())[9:]
        turns = []
        try:
            for index, prompt in enumerate(prompts, start=1):
                async with client.post(url, headers=headers,
                        json={"prompt": prompt, "session_id": agent_chat_id}) as response:
                    if response.status in {502, 503, 504}:
                        try:
                            failure = await response.json()
                        except (ValueError, ClientError):
                            failure = None
                        code = failure.get("error") if isinstance(failure, dict) else None
                        reason = code if isinstance(code, str) and code in UPSTREAM_ERRORS else "upstream_unavailable"
                        raise TransientProbeFailure(f"turn={index} status={response.status} reason={reason}")
                    if response.status == 429:
                        try:
                            failure = await response.json()
                        except (ValueError, ClientError):
                            failure = None
                        if isinstance(failure, dict) and failure.get("error") == "browser_agent_busy":
                            raise TransientProbeFailure(f"turn={index} status=429 reason=browser_agent_busy")
                    if response.status != 200:
                        raise RuntimeError(f"browser_agent_web_turn_{index}_status_{response.status}")
                    body = await response.json()
                    if (body.get("ok") is not True or body.get("model") != "velia-flash"
                            or type(body.get("tool_count")) is not int or body["tool_count"] < 1
                            or not str(body.get("text") or "").strip()
                            or not str(body.get("session_id") or "").strip()):
                        raise RuntimeError(f"browser_agent_web_turn_{index}_result_invalid")
                    turns.append(body)
            return turns
        except (TransientProbeFailure, ClientConnectionError, TimeoutError) as exc:
            detail = str(exc) if isinstance(exc, TransientProbeFailure) else type(exc).__name__
            print(f"VELIA_WEB_BROWSER_AGENT_PROBE_FAILURE attempt={attempt + 1} detail={detail}", flush=True)
            if attempt == len(RETRY_DELAYS):
                raise RuntimeError("browser_agent_web_unavailable_after_3_attempts") from None
        finally:
            if cleanup is not None:
                await cleanup(agent_chat_id)
        if attempt < len(RETRY_DELAYS):
            await wait(RETRY_DELAYS[attempt])


@asynccontextmanager
async def authority():
    async def health(_request):
        return web.json_response({"ok": True, "enabled": True})

    async def exchange(request):
        body = await request.json()
        if body.get("pairing_code") != PAIRING:
            return web.json_response({"ok": False}, status=401)
        return web.json_response({
            "ok": True,
            "access_token": ACCESS,
            "refresh_token": REFRESH,
            "access_expires_in": 900,
        })

    async def me(request):
        if request.headers.get("Authorization") != "Bearer " + ACCESS:
            return web.json_response({"ok": False}, status=401)
        return web.json_response({
            "ok": True,
            "user": {"id": FIXTURE_USER, "first_name": "VELIA Agent probe"},
        })

    async def economy(request):
        if request.headers.get("Authorization") != "Bearer " + ACCESS:
            return web.json_response({"ok": False}, status=401)
        return web.json_response({"ok": True, "account": {"credits": 0}})

    async def logout(_request):
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/mobile-api/v1/health", health)
    app.router.add_post("/mobile-api/v1/auth/exchange", exchange)
    app.router.add_get("/mobile-api/v1/me", me)
    app.router.add_get("/mobile-api/v1/economy/me", economy)
    app.router.add_post("/mobile-api/v1/auth/logout", logout)
    async with TestServer(app) as server:
        yield str(server.make_url("/")).rstrip("/")


async def release_probe_session(client, agent_origin, secret, session_id):
    headers = {"Authorization": "Bearer " + secret, "X-Velia-User": str(FIXTURE_USER),
               "X-Velia-Session": session_id}
    for attempt in range(3):
        try:
            async with client.post(agent_origin.rstrip("/") + "/v1/probe/release",
                                   headers=headers, allow_redirects=False) as response:
                if response.status == 200:
                    result = await response.json()
                    if result.get("released") is True:
                        print("VELIA_WEB_BROWSER_AGENT_PROBE_RELEASED", flush=True)
                        return
                elif response.status not in {409, 502, 503, 504}:
                    break
        except (ClientError, TimeoutError):
            pass
        if attempt < 2:
            await asyncio.sleep(2)
    raise RuntimeError("browser_agent_probe_release_failed")


async def run():
    agent_origin = str(os.getenv("VELIA_AGENT_CORE_BROWSER_ORIGIN", "") or "").strip()
    secret = str(os.getenv("VELIA_AGENT_CORE_INTERNAL_KEY", "") or "").strip()
    if not agent_origin or not secret:
        raise RuntimeError("browser_agent_configuration_missing")

    async with ClientSession() as health_client:
        async with health_client.get(
            agent_origin.rstrip("/") + "/health",
            allow_redirects=False,
        ) as response:
            health = await response.json()
            if response.status != 200 or health.get("durable_storage") is not True:
                raise RuntimeError("browser_agent_storage_not_durable")
            if health.get("release_probe_cleanup") is not True:
                raise RuntimeError("browser_agent_probe_cleanup_not_deployed")
            storage = health.get("storage")
            low_space = storage.get("low_space") if isinstance(storage, dict) else None
            count = health.get("active_sessions")
            print("VELIA_WEB_BROWSER_AGENT_PROBE_HEALTH " + json.dumps({
                "active_sessions": count if type(count) is int else None,
                "low_space": low_space if type(low_space) is bool else None,
            }), flush=True)

    previous = {
        key: os.environ.get(key)
        for key in (
            "VELIA_WEB_ENABLED",
            "VELIA_WEB_ORIGIN",
            "VELIA_WEB_SESSION_KEY",
            "VELIA_DESKTOP_API_ENABLED",
            "VELIA_DESKTOP_PREVIEW_USER_IDS",
            "VELIA_BROWSER_AGENT_ENABLED",
        )
    }
    os.environ.update({
        "VELIA_WEB_ENABLED": "true",
        "VELIA_WEB_ORIGIN": ORIGIN,
        "VELIA_WEB_SESSION_KEY": base64.urlsafe_b64encode(b"w" * 32).decode(),
        "VELIA_DESKTOP_API_ENABLED": "true",
        "VELIA_DESKTOP_PREVIEW_USER_IDS": str(FIXTURE_USER),
        "VELIA_BROWSER_AGENT_ENABLED": "true",
    })

    try:
        async with authority() as auth_origin:
            config = GatewayConfig(
                auth_origin=auth_origin,
                browser_origin=ORIGIN,
                admin_origin=auth_origin,
                agent_origin=agent_origin,
            )
            async with TestServer(create_app(config, web_origin=ORIGIN)) as gateway:
                async with ClientSession(cookie_jar=DummyCookieJar()) as client:
                    headers = {"Origin": ORIGIN, "X-Velia-Request": "1"}
                    async with client.post(
                        gateway.make_url("/web-api/v1/auth/exchange"),
                        headers=headers,
                        json={"pairing_code": PAIRING},
                    ) as response:
                        login = await response.json()
                        if response.status != 200 or login.get("browser_agent") is not True:
                            raise RuntimeError("browser_agent_web_login_failed")
                        cookie = response.cookies[COOKIE].value

                    headers["Cookie"] = COOKIE + "=" + cookie
                    prompts = [
                        (
                            "Открой https://example.com. Прочитай заголовок страницы и первый абзац. "
                            "Ответь одной короткой фразой по-русски. Не отвечай по памяти: обязательно "
                            "используй браузерный инструмент."
                        ),
                        (
                            "Продолжи в уже открытом браузере. Никуда больше не переходи и не открывай "
                            "новый сайт. Через браузерный инструмент проверь текущую вкладку и назови "
                            "точный URL и заголовок страницы одной короткой фразой."
                        ),
                    ]
                    async def cleanup(session_id):
                        await release_probe_session(client, agent_origin, secret, session_id)
                    turns = await probe_turns(client,
                        gateway.make_url("/web-api/v1/agent/browser"), headers, prompts, cleanup=cleanup)

                    if turns[0]["session_id"] != turns[1]["session_id"]:
                        raise RuntimeError("browser_agent_web_session_not_resumed")
                    if turns[1].get("session_reused") is not True:
                        raise RuntimeError("browser_agent_web_server_session_not_reused")
                    second_text = str(turns[1]["text"]).lower()
                    if "example.com" not in second_text:
                        raise RuntimeError("browser_agent_web_page_not_preserved")

                    receipt = {
                        "ok": True,
                        "model": "velia-flash",
                        "authenticated_web_route": True,
                        "private_agent_route": True,
                        "browser_tool_used_each_turn": True,
                        "persistent_agent_session": True,
                        "server_session_reused": True,
                        "durable_storage": True,
                        "current_page_preserved": True,
                        "turns": 2,
                        "tool_count": sum(int(turn["tool_count"]) for turn in turns),
                        "answer_chars": sum(len(str(turn["text"])) for turn in turns),
                        "paid_fallback": False,
                    }
                    print(
                        "VELIA_WEB_BROWSER_AGENT_ACCEPTED "
                        + json.dumps(receipt, sort_keys=True),
                        flush=True,
                    )
                    return receipt
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == "__main__":
    print(
        "VELIA_WEB_BROWSER_AGENT_E2E "
        + json.dumps(asyncio.run(run()), sort_keys=True),
        flush=True,
    )
