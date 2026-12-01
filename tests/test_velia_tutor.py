"""Course access, resumable stages, scored attempts and scheduled review."""
import asyncio
import hashlib
from types import SimpleNamespace
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.mission_store import MissionStore
from desktop.tutor import DAY, TutorStore, setup_tutor

ORIGIN = "https://velyoncore.ai"
BASE = "/web-api/v1/tutor/courses"


def test_tutor_saves_progress_with_account_and_revision_checks(tmp_path):
    async def scenario():
        now = [1_800_000_000]
        workspace = MissionStore(sqlite_path=tmp_path/"courses.db", session_key="study"*10)
        store = TutorStore(workspace, ORIGIN, clock=lambda: now[0])
        app = web.Application()

        async def user(request):
            value = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(value)) if value else None

        setup_tutor(app, store=store, session_for=user, same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
                    json_response=lambda data,status=200:web.json_response(data,status=status))
        async with TestClient(TestServer(app)) as client:
            async def call(path="", data=None, owner=11, origin=ORIGIN):
                account = hashlib.sha256((ORIGIN+":"+str(owner)).encode()).hexdigest()[:24]
                kwargs = {"headers":{"Origin":origin, **({"Test-User":str(owner)} if owner else {})}}
                if data is not None:
                    kwargs["json"] = {"account":account, **data}
                r = await client.request("GET" if data is None else "POST", BASE+path, **kwargs)
                return r.status, await r.json()

            id = str(uuid4())
            create = {"goal":"Понять производные","level":"beginner","minutes":20,"id":id}
            assert (await call("", create, origin="https://other.example"))[0] == 403
            assert (await call(owner=None))[0] == 401
            code, data = await call("", create)
            assert code == 201 and data["course"]["stage"] == "setup"
            assert (await call("", create))[1]["course"]["id"] == id
            assert (await call("/"+id, owner=12))[0] == 404
            assert (await call(owner=12))[1]["courses"] == []
            assert (await call("/"+id+"/hint", {"revision":1,"request_id":str(uuid4())}))[0] == 409

            state = data["course"]
            async def apply(action, data=None, status=200):
                nonlocal state
                value, got = await call("/"+id+"/"+action, {"revision":state["revision"],"request_id":str(uuid4()),**(data or {})})
                assert value == status, got
                if status == 200:
                    state = got["course"]
                return got

            diagnostic = {"questions":[{"topic":topic,"prompt":prompt} for topic,prompt in (
                ("График","Что показывает наклон?"),("Разность","Чему равно 5−2?"),("Скорость","Опиши мгновенную скорость."))]}
            await apply("diagnostic", diagnostic)
            assert len((await call("/"+id))[1]["course"]["questions"]) == 3
            plan = {"summary":"Начни с наклона прямой.", "answers":{"1":"Пока не знаю.","2":"Получается 3.","3":"Мгновенная скорость"},
                    "diagnostic":[{"id":"1","observation":"Нужно разобрать наклон.","quote":""},
                                  {"id":"2","observation":"Вычитание верно.","quote":"Получается 3"},
                                  {"id":"3","observation":"Смысл нужно уточнить.","quote":""}],
                    "topics":[{"title":title,"objective":"Разобрать один пример."} for title in ("Наклон","Предел","Производная")]}
            await apply("plan", {**plan, "diagnostic":[plan["diagnostic"][0],
                {**plan["diagnostic"][1], "quote":"Вымышленная цитата"},plan["diagnostic"][2]]}, status=400)
            await apply("plan", plan)
            assert state["next"] == {"id":"1","kind":"lesson"}
            lesson = {"topic_id":"1","kind":"lesson","lesson":"Наклон — отношение приращений.",
                      "exercise":"Найди наклон от (0,0) до (1,2).","hint":"Сначала найди разности координат.","criteria":"Наклон равен 2."}
            await apply("activity", {**lesson, "topic_id":"2"}, status=409)
            await apply("activity", lesson)
            assert "hint" not in state["activity"]
            await apply("hint")
            assert state["activity"]["hint_used"] and state["activity"]["hint"] == lesson["hint"]
            grade = {"answer":"Наклон равен 2.", "result":"correct","quote":"Наклон равен 2","feedback":"Правильное отношение."}
            await apply("grade", {**grade,"quote":""}, status=400)
            await apply("grade", grade)
            assert state["progress"] == 0 and state["next"] == {"id":"1","kind":"practice"}
            assert state["evidence"][0]["hint_used"]

            await apply("activity", {**lesson,"kind":"practice","exercise":"Найди наклон от (2,4) до (3,6)."})
            request = {"revision":state["revision"],"request_id":str(uuid4()), **grade}
            status, response = await call("/"+id+"/grade", request)
            assert status == 200
            state = response["course"]
            assert (await call("/"+id+"/grade",request))[1]["course"]["revision"] == state["revision"]
            assert len(state["evidence"]) == 2 and state["progress"] == 1
            assert state["next"] == {"id":"2","kind":"lesson"}
            assert state["stats"]["1"]["due_at"] == now[0] + DAY

            now[0] += DAY + 1
            state = (await call("/"+id))[1]["course"]
            assert state["next"] == {"id":"1","kind":"review"}
            await apply("activity", {**lesson,"kind":"review"})
            assert state["activity"]["lesson"] == ""
            await apply("grade", grade)
            assert state["stats"]["1"]["due_at"] == now[0] + 3*DAY
            assert state["next"] == {"id":"2","kind":"lesson"}
            assert TutorStore(workspace, ORIGIN, clock=lambda: now[0]).course(11,id)["progress"] == 1
            await apply("remove")
            assert (await call("/"+id))[0] == 404

    asyncio.run(scenario())


def test_pulse_resolves_tutor_reminder_without_exposing_course_data():
    from desktop.feature_routes import pulse_mission_resource
    id = str(uuid4())
    entry = {"resource":{"kind":"chat","id":"tutor:"+id}}
    pulse_mission_resource(entry)
    assert entry == {"resource":{"kind":"tutor","id":id}}
