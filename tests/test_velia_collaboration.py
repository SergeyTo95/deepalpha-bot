"""Check sharing and project links at the authenticated gateway boundary."""
import asyncio
from hashlib import sha256
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.collaboration import Collaboration, setup_collaboration
from desktop.mission_store import MissionStore

ORIGIN = "https://velyoncore.ai"
PROJECT, CHAT = str(uuid4()), str(uuid4())
BASE = "/web-api/v1/collaboration/"
LINKS = "projects/" + PROJECT + "/chats"


def fingerprint(user):
    return sha256((ORIGIN + ":" + str(user)).encode()).hexdigest()[:24]


def test_project_links_and_single_account_membership(tmp_path):
    async def scenario():
        workspace = MissionStore(sqlite_path=tmp_path/"collab.sqlite", session_key="c"*48)
        at = 1700000000
        store = Collaboration(workspace, ORIGIN, clock=lambda:at)
        app = web.Application()

        async def session(request):
            user = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(user), access=user, name="Participant "+user) if user else None

        async def upstream(method, path, *, token):
            assert method == "GET"
            if path == "/mobile-api/v1/projects/"+PROJECT and token == "7":
                return 200, {"ok":True,"project":{"passport":{"title":"VELIA","goal":"Проверка входа"}}}
            if path == "/mobile-api/v1/conversations/"+CHAT+"/messages?limit=200" and token == "7":
                return 200, {"ok":True,"messages":[{"role":"user","content":"Подготовить релиз","attachments":[{"id":"private"}]},
                    {"role":"assistant","content":"План релиза","status":"completed"},{"role":"system","content":"private system"},
                    {"role":"assistant","content":"not done","status":"pending"}]}
            return 404, {"ok":False}

        setup_collaboration(app, store=store, session_for=session, same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
                            upstream=upstream, json_response=lambda data,status=200:web.json_response(data,status=status))
        async with TestClient(TestServer(app)) as client:
            async def call(user, path, data=None, origin=ORIGIN):
                r = await client.request("GET" if data is None else "POST", BASE+path,
                                         headers={"Origin":origin,**({"Test-User":str(user)} if user else {})},
                                         json={**data,"account":data.get("account",fingerprint(user))} if data is not None else None)
                return r.status, await r.json()

            data = {"chat":CHAT,"title":"Релиз","remote":True}
            assert (await call(7, LINKS, data, "https://evil.example"))[0] == 403
            assert (await call(8, LINKS, data))[0] == 404
            assert (await call(7, LINKS, data))[0] == 200
            assert (await call(7, LINKS, data))[0] == 200
            assert len((await call(7, LINKS))[1]["links"]) == 1
            room_data = {"kind":"project","source":PROJECT}
            assert (await call(8,"rooms",room_data))[0] == 404
            room_id = (await call(7,"rooms",room_data))[1]["id"]
            room = "rooms/"+room_id
            assert (await call(7,"rooms",room_data))[1]["id"] == room_id
            assert (await call(7,room+"/publish",{"chat":CHAT}))[0] == 200
            invite = (await call(7,room+"/invite",{}))[1]["room"]["invite"]
            token = urlsplit(invite["url"]).fragment.split("=")[1]
            assert (await call(None,"join",{"token":token}))[0] == 401
            preview = (await call(8,"join",{"token":token,"preview":True}))[1]["room"]
            assert preview["title"] == "VELIA" and "discussion" not in preview and "source" not in preview
            assert (await call(8,room))[0] == 404
            joined = (await call(8,"join",{"token":token}))[1]["room"]
            assert joined["owner"] is False and "source" not in joined and "people" not in joined
            assert joined["chats"][0]["history"] == [
                {"role":"user","content":"Подготовить релиз"},{"role":"assistant","content":"План релиза"}]
            assert (await call(8,"join",{"token":token}))[0] == 200  # retry after a dropped response
            assert (await call(9,"join",{"token":token}))[0] == 404
            assert (await call(8,room+"/invite",{}))[0] == 404
            assert (await call(8,room+"/publish",{"chat":CHAT}))[0] == 404
            assert (await call(8,"rooms"))[1]["rooms"][0]["id"] == room_id
            request_id = str(uuid4())
            message = {"text":"Проверка готова","request_id":request_id}
            assert (await call(8,room+"/say",{**message,"account":fingerprint(7)}))[0] == 403
            assert (await call(8,room+"/say",message))[0] == 200
            assert (await call(8,room+"/say",message))[0] == 200
            assert (await call(8,room+"/say",{**message,"text":"Другой текст"}))[0] == 409
            snapshot = (await call(7,room))[1]["room"]
            assert len(snapshot["discussion"]) == 1 and snapshot["discussion"][0]["name"] == "Participant 8"
            assert (await call(7,room+"?revision="+snapshot["revision"]))[1]["room"]["unchanged"]
            assert (await call(7,room+"/remove",{"member":snapshot["people"][0]["id"]}))[0] == 200
            assert (await call(8,room))[0] == 404
            assert (await call(8,"join",{"token":token}))[0] == 404
            assert (await call(8,"rooms"))[1]["rooms"] == []

            standalone = {"kind":"chat","source":CHAT,"title":"Релиз","remote":True,"history":[]}
            assert (await call(8,"rooms",standalone))[0] == 404
            shared_chat = (await call(7,"rooms",standalone))[1]["id"]
            assert (await call(7,"rooms/"+shared_chat))[1]["room"]["history"][0]["content"] == "Подготовить релиз"
            assert (await call(7,LINKS,{"chat":CHAT,"remove":True}))[0] == 200
            assert (await call(7,LINKS))[1]["links"] == []

    asyncio.run(scenario())
