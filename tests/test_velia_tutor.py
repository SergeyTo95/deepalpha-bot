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
            summary = (await call())[1]["courses"][0]
            assert summary["next_title"] == "Наклон" and summary["exercise_pending"] is True
            assert all(key not in summary for key in ("activity", "evidence", "questions", "source"))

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
            summary = (await call())[1]["courses"][0]
            assert summary["next_title"] == "Предел" and summary["exercise_pending"] is False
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


def test_course_checks_transfer_and_verifies_material_quotes(tmp_path):
    from pytest import raises

    from desktop.mission_schema import MissionError

    workspace = MissionStore(sqlite_path=tmp_path/"materials.db", session_key="study"*10)
    store = TutorStore(workspace, ORIGIN, clock=lambda: 1_800_000_000)
    store.initialize()
    id = str(uuid4())
    source = {"kind":"pdf", "name":"Calculus.pdf", "sections":[{"page":7, "text":"A derivative is an instantaneous rate of change."}]}
    data = {"id":id, "goal":"Entender derivadas", "minutes":20, "level":"unknown", "format":"materials",
            "language":"es", "source_language":"en", "source":source}
    course = store.create(11, data)
    assert course["language"] == "es" and course["source_language"] == "en"
    assert course["source"] == {"kind":"pdf","name":"Calculus.pdf","pages":[7]}
    assert store.course(11, id, action="source") == source
    with raises(MissionError, match="tutor_not_found"):
        store.course(12, id, action="source")

    def apply(action, changes):
        nonlocal course
        course = store.course(11, id, action=action, data={"revision":course["revision"], "request_id":str(uuid4()), **changes})

    apply("diagnostic", {"questions":[{"topic":name,"prompt":"¿Qué sabes de "+name+"?"}
                                      for name in ["pendiente","velocidad","derivada"]]})
    apply("plan", {"summary":"Practica la tasa de cambio.", "answers":{str(i):"Paso" for i in range(1,4)},
                   "diagnostic":[{"id":str(i),"observation":"Pendiente de evaluar.","quote":""} for i in range(1,4)],
                   "topics":[{"title":name,"objective":"Resolver un ejercicio."}
                             for name in ["Pendiente","Derivada","Tangente"]]})
    exercise = {"topic_id":"1","kind":"lesson","lesson":"Divide el cambio vertical por el horizontal.",
                "exercise":"Calcula la pendiente de y=3x.","hint":"Compara dos puntos.","criteria":"La pendiente es 3.",
                "references":[{"page":7,"quote":"instantaneous rate of change"}]}
    with raises(MissionError, match="tutor_source_unverified"):
        apply("activity", {**exercise, "references":[{"page":8,"quote":"instantaneous rate of change"}]})
    apply("activity", exercise)
    assert "references" not in course["activity"]
    grade = {"answer":"La pendiente es 3.","quote":"pendiente es 3","result":"correct","feedback":"Es correcto."}
    apply("grade", grade)
    assert course["progress"] == 0 and course["next"]["kind"] == "transfer"
    assert course["stats"]["1"]["due_at"] == 1_800_000_000
    assert course["evidence"][0]["references"] == exercise["references"]
    with raises(MissionError, match="tutor_repeated_exercise"):
        apply("activity", {**exercise,"kind":"transfer","exercise":"Calcula la pendiente de y=3x!"})
    apply("activity", {**exercise,"kind":"transfer","exercise":"Un sensor registra 3 metros adicionales por segundo. ¿Cuál es la tasa?"})
    assert course["activity"]["lesson"] == ""
    apply("grade", {**grade,"answer":"3 metros por segundo","quote":"3 metros por segundo"})
    assert course["progress"] == 1 and course["next"] == {"id":"2","kind":"lesson"}
    assert course["stats"]["1"]["due_at"] == 1_800_000_000 + DAY
