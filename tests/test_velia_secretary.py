"""Run the secretary through project authentication and isolated provider fixtures."""
import asyncio
import base64
from datetime import datetime, timezone
from email import message_from_bytes
import hashlib
import sqlite3
import time
from types import SimpleNamespace
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.figma_connector import FigmaError
from desktop.mission_routes import setup_mission_routes
from desktop.mission_store import MissionStore
from desktop.secretary_mail import save_draft
from desktop.secretary_routes import Secretary, available_slots, check_reply, connected, project
from desktop.secretary_store import SecretaryStore

ORIGIN = "https://velyoncore.ai"
PROJECT, OTHER = str(uuid4()), str(uuid4())
ACCOUNT = hashlib.sha256((ORIGIN + ":7").encode()).hexdigest()[:24]
FUTURE = "2099-12-01T13:30:00+03:00"


class Mail:
    def __init__(self):
        self.reply = False
        self.writes = []

    async def restore(self, owner):
        pass

    def status(self, owner):
        return {"connected": True}

    def disconnect(self, owner):
        pass

    async def secretary_read(self, owner, action, args):
        if action == "find":
            return {"messages": [{"id": "old", "subject": "Brief", "at": 5000}]}
        if action in {"message", "anchor"}:
            return {"id": args["id"], "subject": "Brief", "thread_id": "thread1", "at": 5000,
                    "mailbox": "fixture@example.com", "text": "Марина пришлёт договор завтра.",
                    "url": "https://mail.google.com/mail/u/0/#all/thread1", "checked_at": int(time.time())}
        if self.reply:
            return [{"id": "reply1", "at": 6000, "labels": ["INBOX"], "from": "client@example.com"}]
        return []

    async def secretary_draft(self, owner, args):
        self.writes.append(args)
        return "draft-fixture"


def test_project_scope_exact_quote_and_gmail_approval(tmp_path):
    async def scenario():
        mail = Mail()
        workspace = MissionStore(sqlite_path=tmp_path/"missions.sqlite", session_key="test"*12)
        pulse = []

        async def upstream(method, path, token=None, data=None):
            if path == "/mobile-api/v1/projects/" + PROJECT and token == "token-7":
                return 200, {"ok": True, "project": {"passport": {"title": "Студия"}}}
            if path == "/mobile-api/v1/projects/" + OTHER:
                return 200, {"ok": True, "project": {"passport": {"title": "Другая работа"}}}
            if path == "/mobile-api/v1/pulse" and method == "POST":
                pulse.append(data)
                return 201, {"ok": True, "item": {"item_id": data["id"]}}
            return 404, {"ok": False}

        async def auth(request):
            user = int(request.headers.get("Test-User", "7"))
            return SimpleNamespace(user_id=user, id="session", access="token-"+str(user))

        app = web.Application()
        setup_mission_routes(app, store=workspace, tools=object(), google=mail,
                             session_for=auth, same_origin=lambda r: r.headers.get("Origin") == ORIGIN,
                             json_response=lambda v, status=200: web.json_response(v, status=status),
                             upstream=upstream, upstream_stream=None, authorize_model=None, authenticate=None,
                             handlers={}, origin=ORIGIN)
        async with TestClient(TestServer(app)) as client:
            base = "/web-api/v1/missions/secretary/"
            async def call(method, path="", *, payload=None, headers=None, group=PROJECT):
                params = {"headers": {"Origin": ORIGIN, **(headers or {})}}
                if payload is not None:
                    params["json"] = {"account": ACCOUNT, **payload}
                response = await client.request(method, base+group+path, **params)
                return response.status, await response.json()

            code, result = await call("GET")
            assert code == 200 and result["account"] == ACCOUNT and result["profile"]["revision"] == 0
            config = {"sector": "studio", "sources": ["gmail"], "routines": "Релизы", "rules": "Кратко", "revision": 0}
            assert (await call("PATCH", payload=config, headers={"Origin": "https://other.example"}))[0] == 403
            assert (await call("GET", headers={"Test-User": "8"}))[0] == 404
            assert (await call("POST", "/read", payload={"source": "gmail"}))[0] == 409
            assert (await call("PATCH", payload=config))[0] == 200
            assert (await call("PATCH", payload=config))[0] == 409
            assert (await call("GET", group=OTHER, headers={"Test-User": "8"}))[1]["profile"]["rules"] == ""

            email = {"source": "gmail", "email": "client@example.com", "sent": False, "message_id": "old"}
            proof = (await call("POST", "/read", payload=email))[1]["result"]["proof"]
            entry = {"id": str(uuid4()), "kind": "commitment", "title": "Получить договор", "owner": "Марина",
                     "quote": "Марина пришлёт договор", "proof": proof, "due_at": FUTURE}
            assert (await call("POST", "/add", payload={**entry, "quote": "Оплачено"}))[0] == 409
            assert (await call("POST", "/add", payload=entry, group=OTHER))[0] == 409
            code, added = await call("POST", "/add", payload=entry)
            assert code == 201 and added["item"]["receipt"]["quote"] == entry["quote"]
            assert (await call("POST", "/add", payload=entry))[1]["item"]["id"] == entry["id"]
            assert (await call("POST", "/"+entry["id"]+"/remind", payload={"time_zone":"Europe/Istanbul"}))[0] == 200
            assert pulse[0]["resource"]["id"] == "secretary:" + PROJECT + ":" + entry["id"]
            assert "договор" not in pulse[0]["title"] and pulse[0]["schedule"]["time"] == "13:30"

            watch = {"id": str(uuid4()), "kind": "reply", "email":"client@example.com", "message_id": "old",
                     "due_at": datetime.fromtimestamp(time.time()+7200, timezone.utc).isoformat()}
            code, data = await call("POST", "/add", payload=watch)
            assert code == 201 and data["item"]["status"] == "open" and "mailbox" not in data["item"]
            assert (await call("POST", "/add", payload={**watch, "id": str(uuid4())}))[0] == 409
            assert (await call("POST", "/"+watch["id"]+"/gmail-draft", payload={"revision":1, "draft":"Готово?"}))[0] == 400
            assert mail.writes == []
            # Advance only the worker's clock and reload the stored watch like a new process.
            restarted = SecretaryStore(workspace, clock=lambda: time.time()+7300)
            claims = restarted.claim()
            assert len(claims) == 1 and restarted.claim() == []
            service = Secretary(restarted, mail, {}, upstream, ORIGIN)
            await service.reply(*claims[0])
            saved = (await call("GET"))[1]["items"]
            review = next(i for i in saved if i["id"] == watch["id"])
            assert review["status"] == "draft" and review["draft"] and mail.writes == []
            code, result = await call("POST", "/"+watch["id"]+"/gmail-draft",
                                      payload={"revision":review["revision"], "draft":"Здравствуйте! Есть ли новости?"})
            assert code == 200 and result["item"]["draft_state"] == "saved"
            assert len(mail.writes) == 1 and mail.writes[0]["baseline"] == "old"
            assert (await call("POST", "/"+watch["id"]+"/gmail-draft",
                               payload={"revision":review["revision"], "draft":"Повтор"}))[0] == 409
            assert len(mail.writes) == 1

            with sqlite3.connect(workspace.sqlite_path) as db:
                row = db.execute("SELECT encrypted FROM velia_secretary_workspace WHERE owner_hash=?",
                                 (workspace.owner(7),)).fetchone()
            for private in ("Марина","client@example.com","договор"):
                assert private not in row[0]

    asyncio.run(scenario())


def test_background_retry_and_mail_selection(tmp_path):
    original = {"id": "out", "at": 5000, "labels": ["SENT"], "from": "client@example.com"}
    spam = {**original, "id":"spam", "at":5001, "labels":["SPAM"]}
    autoreply = {**spam, "id":"auto", "labels":["INBOX"], "auto_submitted":"auto-replied"}
    reply = {**autoreply,"id":"human","auto_submitted":"no"}
    assert check_reply([original, spam, autoreply], 5000, "client@example.com") is None
    assert check_reply([original, spam, reply], 5000, "client@example.com") == reply

    class Bad(Mail):
        async def secretary_read(self, owner, action, args):
            raise FigmaError("connection_unavailable", 503)

    async def scenario():
        workspace=MissionStore(sqlite_path=tmp_path/"s.sqlite",session_key="test"*12)
        store=SecretaryStore(workspace,clock=lambda:1000)
        store.initialize()
        key=str(uuid4())
        store.change(7,lambda doc: project(doc,PROJECT,create=True)["items"].update({key:{
            "kind":"reply","status":"open","revision":1,"mailbox":"fixture@example.com","baseline":"out",
            "baseline_at":5000,"recipient":"client@example.com","thread_id":"thread1","next_check":1000,"due_at":999,
            "retry":2}}))
        svc=Secretary(store,Bad(),{},None,ORIGIN)
        await svc.reply(*store.claim()[0])
        item=store.change(7,lambda doc:project(doc,PROJECT)["items"][key])
        assert item["status"]=="needs_check" and not item.get("draft")

    asyncio.run(scenario())


def test_gmail_provider_receipt_keeps_original_thread():
    calls=[]
    original={"id":"out","threadId":"thread1","internalDate":"5000","labelIds":["SENT"],
              "payload":{"headers":[{"name":"To","value":"client@example.com"},{"name":"Subject","value":"Project"},
                                    {"name":"Message-Id","value":"<original@example.com>"}]}}
    async def api(conn,method,path,**kwargs):
        calls.append((method,path,kwargs))
        if method=="GET":
            return original
        return {"id":"draft","message":{"threadId":"thread1"}}

    bridge=SimpleNamespace(get=lambda owner:{"account":"fixture"},api_request=api)
    result=asyncio.run(save_draft(bridge,("7","browser"),{"thread_id":"thread1","baseline":"out",
                                                        "body":"Уточните статус", "to":"client@example.com"}))
    assert result=="draft" and [method for method,_,_ in calls]==["GET","POST"]
    message=calls[1][2]["data"]["message"]
    assert message["threadId"]=="thread1"
    entity=message_from_bytes(base64.urlsafe_b64decode(message["raw"]))
    assert entity["In-Reply-To"]=="<original@example.com>" and entity["References"]==entity["In-Reply-To"]
    assert entity["To"]=="client@example.com" and entity["Subject"]=="Re: Project"
    assert calls[1][1].endswith("/drafts")


def test_calculated_slots_use_verified_gaps_and_duration():
    start=datetime.fromisoformat("2026-12-12T10:00+00:00")
    end=datetime.fromisoformat("2026-12-12T12:00+00:00")
    busy=[{"start":"2026-12-12T13:30:00+03:00","end":"2026-12-12T14:30:00+03:00"}]
    slots=available_slots(busy,start,end,30)
    assert [s["start"] for s in slots]==["2026-12-12T10:00:00+00:00","2026-12-12T11:30:00+00:00"]


def test_cloud_connector_can_repeat_structured_data_in_content():
    raw = '{"deployments":[{"id":"demo","status":"SUCCESS"}]}'
    async def call(owner, data):
        assert data["connection_id"] == "railway-demo"
        assert data["arguments"] == {"projectId": PROJECT}
        return {"isError": False, "text": raw + "\n" + raw}
    bridge = SimpleNamespace(status=lambda _: {"connection_id":"railway-demo"}, call=call)
    response = asyncio.run(connected(bridge, ("7","web"), "list-deployments", {"projectId": PROJECT}))
    assert response == {"deployments":[{"id":"demo","status":"SUCCESS"}]}


def test_workspace_worker_waits_for_new_checks_while_idle():
    async def scenario():
        class IdleStore:
            count = 0
            def next_due(self):
                self.count += 1
                return None

        store = IdleStore()
        service = Secretary(store, None, {}, None, ORIGIN)
        task = asyncio.create_task(service.worker())
        try:
            for _ in range(20):
                await asyncio.sleep(.005)
                if store.count:
                    break
            prior = store.count
            assert prior == 1
            service.wakeup.set()
            for _ in range(20):
                await asyncio.sleep(.005)
                if store.count > prior:
                    break
            assert store.count == 2
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(scenario())


def test_pulse_has_one_owned_result_and_persists_reads(tmp_path):
    from desktop.feature_routes import setup_feature_routes
    from desktop.secretary_routes import Secretary
    from desktop.secretary_store import update_reply_event

    async def scenario():
        legacy_id, deadline_id, early_id = (str(uuid4()) for _ in range(3))
        mailbox = Mail()
        now = int(time.time())
        workspace = MissionStore(sqlite_path=tmp_path/"pulse.sqlite", session_key="test"*12)
        store = SecretaryStore(workspace, clock=lambda: now)
        store.initialize()

        def seed(doc):
            value = project(doc, PROJECT, create=True)
            value["title"] = "Студия"
            for key, due in [(deadline_id, now-5), (early_id, now+600)]:
                value["items"][key] = {
                    "id": key, "kind": "reply", "status": "open", "revision": 1, "title": "Договор",
                    "created_at": now-100, "due_at": due, "next_check": now, "pulse_enabled": True,
                    "subject": "Договор", "recipient": "client@example.com", "mailbox": "fixture@example.com",
                    "thread_id": "thread1", "baseline": "old", "baseline_at": 5000,
                }
            value["items"][early_id]["pulse_id"] = legacy_id
        store.change(7, seed)
        service = Secretary(store, mailbox, {}, None, ORIGIN)
        await service.reply(*store.claim()[0])
        early_claim = store.claim()[0]
        mailbox.reply = True
        await service.reply(*early_claim)
        snapshot = store.pulse_snapshot(7)
        assert len(snapshot["attention"]) == 1
        assert snapshot["attention"][0]["project_title"] == "Студия"
        draft = next(n for n in snapshot["notifications"] if n["secretary_status"] == "draft")
        reply = next(n for n in snapshot["notifications"] if n["secretary_status"] == "replied")
        assert draft["status"] == "unread" and reply["status"] == "read"
        assert len(mailbox.writes) == 0

        old_resource = {"kind": "chat", "id": "secretary:" + PROJECT + ":" + early_id}
        cancellations = []
        async def upstream(method, path, token, data):
            if method == "GET":
                old = ({"item_id": legacy_id, "revision": 1, "state": "active", "due_at": now+600, "resource": old_resource}
                       if token == "owner7" else None)
                return 200, {"ok": True, "items": [old] if old else [],
                             "notifications": [{"id": "legacy", "item_id": old["item_id"], "status": "unread"}] if old else []}
            if path == "/mobile-api/v1/pulse/" + legacy_id:
                assert token == "owner7" and data["revision"] == 1 and data["action"] == "cancel"
                cancellations.append(path)
                return 200, {"ok": True}
            return 404, {"ok": False}

        async def auth(request):
            user = int(request.headers.get("Test-User", "7"))
            return SimpleNamespace(user_id=user, access="owner"+str(user))

        app = web.Application()
        setup_feature_routes(app, session_for=auth, same_origin=lambda r:r.headers.get("Origin") == ORIGIN,
                             upstream=upstream, json_response=lambda value,status=200:web.json_response(value,status=status),
                             origin=ORIGIN, secretary_store=store)
        async with TestClient(TestServer(app)) as client:
            base = "/web-api/v1/features/pulse"
            headers = {"Origin": ORIGIN}
            r = await client.get(base)
            inbox = await r.json()
            assert inbox["items"] == [] and len(inbox["notifications"]) == 2 and len(cancellations) == 1
            assert "legacy" not in [notice["id"] for notice in inbox["notifications"]]
            assert inbox["secretary_links"]["legacy"] == {"kind":"secretary", "id":PROJECT+":"+early_id}
            other = hashlib.sha256((ORIGIN + ":8").encode()).hexdigest()[:24]
            route = base + "/notifications/" + draft["id"] + "/read"
            r = await client.post(route, json={"account": ACCOUNT}, headers={**headers, "Test-User": "8"})
            assert r.status == 403
            r = await client.post(route, json={"account": other}, headers={**headers, "Test-User": "8"})
            assert r.status == 404
            r = await client.post(route, json={"account": ACCOUNT}, headers=headers)
            assert r.status == 200 and (await r.json())["account"] == ACCOUNT
            second = SecretaryStore(workspace).pulse_snapshot(7)
            assert {n["status"] for n in second["notifications"]} == {"read"}
            assert len(second["attention"]) == 1  # Reading does not resolve a decision.
            r = await client.get(base, headers={"Test-User": "8"})
            assert (await r.json())["notifications"] == []

        def new_decision(doc):
            item = project(doc, PROJECT)["items"][deadline_id]
            item.update(status="needs_check", revision=item["revision"]+1)
            update_reply_event(item, "draft", now+5)
        store.change(7, new_decision)
        new = next(n for n in store.pulse_snapshot(7)["notifications"] if n["secretary_status"] == "needs_check")
        assert new["id"] != draft["id"] and new["status"] == "unread"
        assert not store.read_pulse_notice(7, draft["id"])

    asyncio.run(scenario())
