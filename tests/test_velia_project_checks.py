"""Exercise the handoff through the real gateway routes with a simulated Google authority."""
import asyncio
from base64 import b64encode
import hashlib
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.fernet import Fernet
from PIL import Image

from desktop.feature_routes import setup_feature_routes
from desktop.mission_store import MissionStore
from desktop.project_checks import COOKIE, ProjectChecks, setup_project_checks
from desktop.signin_routes import CALLBACK, GOOGLE_COOKIE, setup_signin_routes

ORIGIN = "https://velyoncore.ai"
PROJECT = "6bf8e3e1-2c84-4daf-940a-b1d68e23bab2"
PREFIX = "/web-api/v1/projects/" + PROJECT + "/checks"
ACCOUNT = hashlib.sha256((ORIGIN + ":7").encode()).hexdigest()[:24]
HEADERS = {"Origin": ORIGIN}


def test_checks_through_oauth_gateway_and_pulse(tmp_path, monkeypatch):
    monkeypatch.setenv("VELIA_WEB_SIGNIN_KEY", "s"*43)

    async def scenario():
        app = web.Application()
        store = ProjectChecks(MissionStore(sqlite_path=tmp_path/"checks.db", session_key="t"*48), ORIGIN)
        flow_cipher = Fernet(Fernet.generate_key())
        devices = {}
        codes = []
        pulse_reads = []

        async def session(request):
            if request.headers.get("Test-Owner") == "7":
                return SimpleNamespace(user_id=7, access="owner", device="owner-browser")
            if request.headers.get("Test-Owner") == "8":
                return SimpleNamespace(user_id=8, access="other", device="other-browser")
            return devices.get(request.cookies.get("test-session"))

        async def upstream(method, path, *, token=None, data=None):
            if path.endswith("/auth/web-signin"):
                if data["action"] == "options":
                    return 200, {"ok":True, "google":{"client_id":"example-google", "redirect_uri":ORIGIN+CALLBACK}}
                codes.append(data["code"])
                return 200, {"ok":True}
            if path == "/mobile-api/v1/projects/" + PROJECT:
                return (200, {"ok":True}) if token == "owner" else (404, {"ok":False})
            if path == "/mobile-api/v1/pulse":
                return 200, {"ok":True, "items":[], "notifications":[]}
            if "/pulse/notifications/" in path:
                pulse_reads.append((token,path))
            return 404, {"ok":False}

        async def complete(request, data, device, response):
            devices[device] = SimpleNamespace(user_id=23,access="tester",device=device)
            response.set_cookie("test-session", device)
            return response

        def json_response(data, status=200):
            return web.json_response(data, status=status)

        def same_origin(request):
            return request.headers.get("Origin") == ORIGIN

        setup_project_checks(app, store=store, session_for=session, same_origin=same_origin,
                             upstream=upstream, json_response=json_response)
        setup_signin_routes(app, origin=ORIGIN, cipher=flow_cipher, same_origin=same_origin, session_for=session,
                            upstream=upstream, json_response=json_response, complete_signin=complete, project_checks=store)
        setup_feature_routes(app, origin=ORIGIN, session_for=session, same_origin=same_origin, upstream=upstream,
                             json_response=json_response, project_checks=store)

        async with TestClient(TestServer(app)) as client:
            async def create(request_id):
                r = await client.post(PREFIX, headers={**HEADERS,"Test-Owner":"7"},
                                      json={"account":ACCOUNT,"instructions":"С телефона","request_id":request_id})
                assert r.status == 200
                check = (await r.json())["check"]
                return check, urlsplit(check["url"]).fragment

            async def state(token, cookies=None):
                return await client.post("/web-api/v1/check/open", headers=HEADERS,json={"token":token},cookies=cookies)

            async def start(token, cookies):
                r = await client.post("/web-api/v1/auth/google/start", headers=HEADERS,
                                      json={"check":token,"link":False},cookies=cookies)
                assert r.status == 200
                return (parse_qs(urlsplit((await r.json())["url"]).query)["state"][0],
                        {**cookies,GOOGLE_COOKIE:r.cookies[GOOGLE_COOKIE].value})

            async def send(token, cookies, outcome, **more):
                return await client.post("/web-api/v1/check/report", headers=HEADERS, cookies=cookies,
                                         json={"token":token,"outcome":outcome,**more})

            rid = str(uuid4())
            check, token = await create(rid)
            assert (await create(rid))[0]["id"] == check["id"]
            r = await client.get(PREFIX,headers={"Test-Owner":"8"})
            assert r.status == 404
            r = await state(token)
            assert r.status == 200 and (await r.json())["check"]["instructions"] == "С телефона"
            assert r.cookies[COOKIE]["secure"] and r.cookies[COOKIE]["httponly"]
            actor = {COOKIE:r.cookies[COOKIE].value}
            denied = await send(token,actor,"passed")
            assert denied.status == 409
            state_value, flow = await start(token, actor)
            stolen = await state(token,cookies={COOKIE:"m"*43})
            assert stolen.status == 409
            forged = await client.get(CALLBACK,params={"state":"x"*43,"code":"fake"},cookies=flow,allow_redirects=False)
            assert "signin_google_failed" in forged.headers["Location"] and codes == []
            r = await client.get(CALLBACK,params={"state":state_value,"code":"fixture"},cookies=flow,allow_redirects=False)
            assert r.headers["Location"] == "/check" and codes == ["fixture"]
            session_cookie = r.cookies["test-session"].value
            latest = {**actor,"test-session":session_cookie}
            r = await state(token,cookies=latest)
            assert (await r.json())["check"]["session_verified"] is True
            r = await send(token,latest,"passed")
            assert r.status == 200 and (await r.json())["check"]["status"] == "passed"
            r = await send(token,latest,"issue",note="late retry")
            assert r.status == 200 and (await r.json())["check"]["status"] == "passed"
            r = await client.get(CALLBACK,params={"state":state_value,"code":"fixture-replay"},cookies=flow,allow_redirects=False)
            assert r.status == 303 and codes == ["fixture"]
            devices.clear()
            second, token2 = await create(str(uuid4()))
            r = await state(token2,cookies={COOKIE:"m"*43})
            assert r.status == 200
            state_value, flow = await start(token2,{COOKIE:"m"*43})
            r = await client.get(CALLBACK,params={"state":state_value,"error":"access_denied"},cookies=flow,allow_redirects=False)
            assert r.headers["Location"] == "/check"
            denied = await send(token2,{COOKIE:"m"*43},"passed")
            assert (await denied.json())["error"] == "check_signin_unverified"
            pic = BytesIO()
            Image.new("RGB",(20,20),color="blue").save(pic,"PNG")
            r = await send(token2,{COOKIE:"m"*43},"issue",note="Остановился на выборе аккаунта",
                           screenshot=b64encode(pic.getvalue()).decode())
            assert (await r.json())["check"]["status"] == "issue"
            r = await client.get(PREFIX,headers={"Test-Owner":"7"})
            reports = {c["id"]:c["report"] for c in (await r.json())["checks"]}
            assert reports[check["id"]]["session_verified"] is True
            assert reports[second["id"]]["stage"] == "cancelled" and reports[second["id"]]["screenshot"] is True
            r = await client.get(PREFIX+"/"+second["id"]+"/screenshot",headers={"Test-Owner":"7"})
            assert r.content_type == "image/jpeg" and (await r.read()).startswith(b"\xff\xd8")
            r = await client.get(PREFIX+"/"+second["id"]+"/screenshot",headers={"Test-Owner":"8"})
            assert r.status == 404
            r = await client.get("/web-api/v1/features/pulse",headers={"Test-Owner":"7"})
            notifications = (await r.json())["notifications"]
            assert len(notifications) == 2 and all(n["status"] == "unread" for n in notifications)
            problem = next(n for n in notifications if n["check_issue"])
            r = await client.post("/web-api/v1/features/pulse/notifications/"+problem["id"]+"/read",
                                  headers={**HEADERS,"Test-Owner":"7"},json={"account":ACCOUNT})
            assert r.status == 200 and next(n for n in store.pulse(7) if n["id"] == problem["id"])["status"] == "read"
            assert not pulse_reads
            pending, token3 = await create(str(uuid4()))
            r = await client.post(PREFIX+"/"+pending["id"]+"/revoke", headers={**HEADERS,"Test-Owner":"7"},
                                  json={"account":ACCOUNT})
            assert r.status == 200 and (await state(token3)).status == 404

    asyncio.run(scenario())
