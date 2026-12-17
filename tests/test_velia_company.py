import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.company import CompanyStore, setup_company
from desktop.mission_store import MissionStore


def test_company_routes_multiple_accounts(tmp_path):
    async def scenario():
        now = datetime(2026, 12, 17, 7, tzinfo=timezone.utc).timestamp()
        store = CompanyStore(MissionStore(session_key="company-test", sqlite_path=tmp_path/"company.db"),
                             "https://velyoncore.ai", clock=lambda:now)
        app = web.Application()
        users = {"o":SimpleNamespace(user_id=1,name="Owner"),"m":SimpleNamespace(user_id=2,name="Worker"),
                 "v":SimpleNamespace(user_id=3,name="Viewer"),"x":SimpleNamespace(user_id=4,name="Outsider"),
                 "a":SimpleNamespace(user_id=5,name="Manager"),"b":SimpleNamespace(user_id=6,name="Worker Two")}
        async def session(request):
            return users.get(request.headers.get("X-Test-User"))
        setup_company(app, store=store, session_for=session,
                      same_origin=lambda req:req.headers.get("Origin") == store.origin,
                      json_response=lambda data,status:web.json_response(data,status=status))
        client = TestClient(TestServer(app))
        await client.start_server()
        async def call(actor, method, path, data=None, expected=200, *, origin=None, hint=None):
            headers = {"Origin":origin or store.origin}
            if actor:
                headers["X-Test-User"] = actor
            payload = None if method=="GET" else {"account":hint or store.account(users[actor].user_id),**(data or {})}
            response = await client.request(method,"/web-api/v1/company"+path,headers=headers,json=payload)
            body = await response.json()
            assert response.status == expected, body
            assert response.headers["Cache-Control"] == "no-store"
            return body
        try:
            await call(None,"GET","/companies",expected=401)
            init = await call("o","POST","/companies",{"name":"Lavanda","timezone":"Europe/Istanbul","template":"carwash"})
            company_id = init["company"]["id"]
            base = f"/companies/{company_id}"
            await call("x","GET",base,expected=404)
            await call("x","GET",base+"/brief",expected=404)
            await call("o","POST",base+"/records",{"kind":"project","title":"Blocked by origin"},expected=403,origin="https://wrong.example")
            await call("o","POST",base+"/records",{"kind":"project","title":"Blocked by account"},expected=403,hint=store.account(2))
            proj = (await call("o","POST",base+"/records",{"kind":"project","title":"Вторая мойка"}))["record"]
            for person,number,role in (("m",2,"member"),("v",3,"viewer"),("a",5,"manager")):
                target = store.invite_code(store.account(number))
                invite = (await call("o","POST",base+"/invites",{"target":target,"role":role}))["invite"]
                join = f"/invites/{invite['id']}/accept"
                assert (await call("x","GET","/companies"))["invites"] == []
                assert (await call(person,"GET","/companies"))["invites"][0]["company_name"] == "Lavanda"
                await call("x","POST",join,expected=404)
                accepted = await call(person,"POST",join)
                assert accepted["company"]["role"] == role
                await call(person,"POST",join,expected=404)
            member = next(m for m in (await call("o","GET",base))["members"] if m["role"]=="member")
            reviewed=(await call("o","POST",base+"/records",{"kind":"task","title":"Проверяемый итог",
                "assignee":member["id"],"review_required":True}))["record"]
            rr=base+"/records/"+reviewed["id"]
            wr=rr+"/work"
            await call("m","POST",base+"/records",{"kind":"task","title":"Лишний флаг","review_required":True},expected=403)
            await call("m","POST",wr,{"change":"finish","revision":1},expected=409)
            await call("a","PATCH",rr,{"revision":1,"status":"done"},expected=409)
            await call("a","POST",wr,{"change":"review_accept","revision":1},expected=409)
            first_result="Смета подготовлена, нужен контроль цифр"
            p1=(await call("m","POST",wr,{"change":"review_send","revision":1,"note":first_result}))["record"]
            assert p1["status"]=="todo" and p1["work_review"]["state"]=="pending"
            assert first_result in str(await call("a","GET",base))
            assert first_result not in str(await call("v","GET",base))
            assert first_result not in str(await call("v","GET",base+"/brief"))
            await call("m","POST",wr,{"change":"review_accept","revision":2},expected=403)
            await call("o","PATCH",rr,{"revision":2,"review_required":False},expected=409)
            await call("a","POST",wr,{"change":"review_return","revision":2,"note":""},expected=400)
            returned=(await call("a","POST",wr,{"change":"review_return","revision":2,"note":"Пересчитай последнюю строку"}))["record"]
            assert returned["work_review"]["state"]=="returned" and returned["status"]=="todo"
            second=(await call("m","POST",wr,{"change":"review_send","revision":3,"note":"Пересчитал итог"}))["record"]
            await call("a","POST",wr,{"change":"review_accept","revision":3},expected=409)
            approval=(await call("a","POST",wr,{"change":"review_accept","revision":second["revision"]}))["record"]
            assert approval["status"]=="done" and approval["work_review"]["state"]=="approved"
            assert approval["completed_at"]=="2026-12-17T07:00:00+00:00"
            opened=(await call("o","PATCH",rr,{"revision":approval["revision"],"status":"todo"}))["record"]
            assert opened["review_required"] and "work_review" not in opened and "completed_at" not in opened
            assert (await call("m","GET",base))["records"][0]["id"] == proj["id"]
            task={"title":"Подготовить комплект","assignee":member["id"],"project_id":proj["id"],"due_at":"2026-12-19T12:00:00+03:00"}
            plan={"plan_id":"e"*32,"tasks":[task,dict(task,title="Проверить комплект")]}
            await call("m","POST",base+"/plans",plan,expected=403)
            await call("v","POST",base+"/plans",plan,expected=403)
            await call("x","POST",base+"/plans",plan,expected=404)
            await call("o","POST",base+"/plans",dict(plan,tasks=[task,dict(task,title="Несуществующий",project_id="e"*32)]),expected=400)
            assert {r["id"] for r in (await call("o","GET",base))["records"]} == {proj["id"],reviewed["id"]}
            await call("o","POST",base+"/plans",dict(plan,tasks=[task,task]),expected=400)
            added=await call("a","POST",base+"/plans",plan)
            assert len(added["task_ids"])==2
            assert (await call("a","POST",base+"/plans",plan))["task_ids"] == added["task_ids"]
            await call("a","POST",base+"/plans",dict(plan,tasks=[task]),expected=409)
            worker=(await call("m","GET",base))
            assert worker["member_id"]==member["id"]
            assert {r["title"] for r in worker["records"] if r["assignee"]==worker["member_id"]}=={"Подготовить комплект","Проверить комплект","Проверяемый итог"}
            work=base+"/records/"+added["task_ids"][0]
            h=work+"/work"
            join=(await call("a","POST",base+"/invites",{"target":store.invite_code(store.account(6)),"role":"member"}))["invite"]
            await call("b","POST","/invites/"+join["id"]+"/accept")
            await call("o","POST",h,{"change":"start","revision":1},expected=403)
            await call("b","POST",h,{"change":"help","revision":1,"note":"Чужое дело"},expected=403)
            await call("x","POST",h,{"change":"help","revision":1,"note":"Чужая компания"},expected=404)
            assert (await call("m","POST",h,{"change":"start","revision":1}))["record"]["status"]=="doing"
            await call("m","POST",h,{"change":"help","revision":1,"note":"Не должно записаться"},expected=409)
            note="Нужен доступ к смете для этой задачи"
            helped=(await call("m","POST",h,{"change":"help","revision":2,"note":note}))["record"]
            assert helped["help"]["note"]==note and helped["status"]=="doing"
            for who in ("m","a","o"):
                assert note in str((await call(who,"GET",base))["records"])
            for who in ("b","v"):
                assert note not in str(await call(who,"GET",base))
                assert note not in str(await call(who,"GET",base+"/brief"))
            patched=(await call("b","PATCH",work,{"revision":3,"title":"Подготовить комплект"}))["record"]
            assert "help" not in patched
            await call("m","POST",h,{"change":"finish","revision":4},expected=409)
            await call("b","POST",h,{"change":"clear","revision":4},expected=403)
            reply="Анна открыла ведомость. Проверь второй лист."
            await call("m","POST",h,{"change":"reply","revision":4,"note":reply},expected=403)
            await call("a","POST",h,{"change":"reply","revision":4,"note":reply,"close":"false"},expected=400)
            sent=(await call("a","POST",h,{"change":"reply","revision":4,"note":reply,"close":False}))["record"]
            assert sent["status"]=="doing" and sent["assignee"]==member["id"] and sent["help"]["note"]==note
            assert sent["work_reply"]["note"]==reply and sent["work_reply"]["by"]=="Manager"
            for who in ("m","a","o"):
                assert reply in str((await call(who,"GET",base))["records"])
            for who in ("b","v"):
                assert reply not in str(await call(who,"GET",base))
                assert reply not in str(await call(who,"GET",base+"/brief"))
            await call("b","POST",h,{"change":"reply","revision":5,"note":reply,"close":True},expected=403)
            await call("o","POST",h,{"change":"reply","revision":4,"note":reply,"close":True},expected=409)
            cleared=(await call("a","POST",h,{"change":"reply","revision":5,"note":reply,"close":True}))["record"]
            assert cleared["status"]=="doing" and "help" not in cleared and cleared["work_reply"]["note"]==reply
            assert cleared["due_at"]==helped["due_at"]
            finished=(await call("m","POST",h,{"change":"finish","revision":6}))["record"]
            assert finished["status"]=="done" and "work_reply" not in finished
            assert finished["completed_at"]=="2026-12-17T07:00:00+00:00"
            assert not any("completed_at" in r for r in (await call("v","GET",base))["records"])
            reopened=(await call("a","PATCH",work,{"revision":7,"status":"todo"}))["record"]
            assert reopened["status"]=="todo" and "completed_at" not in reopened
            completed_again=(await call("a","PATCH",work,{"revision":8,"status":"done"}))["record"]
            assert completed_again["completed_at"]=="2026-12-17T07:00:00+00:00"

            desk=(await call("o","POST",base+"/records",{"kind":"task","title":"Задача со сроком",
                   "assignee":member["id"],"due_at":"2026-12-17T18:00:00+03:00"}))["record"]
            resource=base+"/records/"+desk["id"]
            decision=resource+"/work"
            proposed="2026-12-18T18:00:00+03:00"
            reason="Нужны обновлённые данные"
            await call("m","POST",decision,{"revision":1,"change":"deadline","due_at":"2026-12-16T18:00:00+03:00","note":reason},expected=400)
            set_req=(await call("m","POST",decision,{"revision":1,"change":"deadline","due_at":proposed,"note":reason}))["record"]
            assert set_req["due_at"]==desk["due_at"] and set_req["deadline_request"]["note"]==reason
            await call("b","PATCH",resource,{"revision":2,"due_at":proposed},expected=409)
            await call("m","POST",decision,{"revision":2,"change":"deadline_accept"},expected=403)
            for who in ("b","v"):
                assert reason not in str(await call(who,"GET",base))
            await call("a","POST",decision,{"revision":1,"change":"deadline_accept"},expected=409)
            rejected=(await call("a","POST",decision,{"revision":2,"change":"deadline_decline","note":"Нужен промежуточный результат"}))["record"]
            assert rejected["due_at"]==desk["due_at"] and not rejected["deadline_result"]["accepted"]
            assert "deadline_request" not in rejected
            await call("m","POST",decision,{"revision":3,"change":"deadline","due_at":proposed,"note":reason})
            accepted=(await call("a","POST",decision,{"revision":4,"change":"deadline_accept"}))["record"]
            assert accepted["due_at"]=="2026-12-18T15:00:00+00:00" and accepted["deadline_result"]["accepted"]
            assert accepted["assignee"]==desk["assignee"] and accepted["status"]==desk["status"]
            detail=base+"/records/"+added["task_ids"][1]
            step_path=detail+"/work"
            steps=["Открыть ведомость","Сверить третью строку"]
            await call("o","POST",step_path,{"change":"steps","revision":1,"steps":steps},expected=403)
            await call("m","POST",step_path,{"change":"steps","revision":1,"steps":["Шаг","шаг"]},expected=400)
            await call("m","POST",step_path,{"change":"steps","revision":1,"steps":["Строка\nвторая"]},expected=400)
            saved_steps=(await call("m","POST",step_path,{"change":"steps","revision":1,"steps":steps}))["record"]
            assert [step["text"] for step in saved_steps["work_steps"]]==steps
            assert saved_steps["status"]=="todo"
            assert steps[0] in str(await call("a","GET",base))
            for who in ("b","v"):
                assert steps[0] not in str(await call(who,"GET",base))
                assert steps[0] not in str(await call(who,"GET",base+"/brief"))
            await call("m","POST",step_path,{"change":"steps","revision":2,"steps":["Перезапись"]},expected=409)
            await call("m","POST",step_path,{"change":"step","revision":2,"index":True,"done":True},expected=400)
            await call("m","POST",step_path,{"change":"step","revision":1,"index":0,"done":True},expected=409)
            await call("b","POST",step_path,{"change":"step","revision":2,"index":0,"done":True},expected=403)
            done_steps=(await call("m","POST",step_path,{"change":"step","revision":2,"index":0,"done":True}))["record"]
            assert done_steps["work_steps"][0]["done"] is True and done_steps["status"]=="todo"
            another=next(x["id"] for x in (await call("o","GET",base))["members"] if x["name"]=="Worker Two")
            reassigned=(await call("o","PATCH",detail,{"revision":3,"assignee":another}))["record"]
            assert "work_steps" not in reassigned
            money=base+"/payments/"+added["task_ids"][0]
            await call("o","PATCH",money,{"revision":0,"amount_minor":10000,"currency":"TRY"})
            await call("m","POST",money+"/cost",{"revision":1,"cost_minor":4000},expected=403)
            assert (await call("a","POST",money+"/cost",{"revision":1,"cost_minor":4000}))["payment"]["cost_minor"]==4000
            await call("o","PATCH",money,{"revision":2,"amount_minor":10000,"currency":"USD"},expected=409)
            assert (await call("o","GET",base))["payments"][added["task_ids"][0]]["open_minor"]==10000
            assert "payments" not in (await call("m","GET",base))
            assert "payment.cost" not in {x["action"] for x in (await call("m","GET",base))["audit"]}

            await call("m","POST",base+"/invites",{"target":store.invite_code(store.account(4)),"role":"viewer"},expected=403)
            await call("a","POST",base+"/invites",{"target":store.invite_code(store.account(4)),"role":"manager"},expected=400)
            editorial = base+"/editorial"
            post = {"title":"Новый график","body":"Открываемся раньше по субботам.","kind":"post",
                    "channel":"telegram","day":"2026-12-26","draft_id":"a"*32}
            await call("x","GET",editorial,expected=404)
            await call("v","POST",editorial,post,expected=403)
            await call("m","POST",editorial,dict(post,day="2026-02-30"),expected=400)
            p=(await call("m","POST",editorial,post))["draft"]
            assert (await call("m","POST",editorial,post))["draft"]["id"]==p["id"]
            ep=editorial+"/"+p["id"]
            assert (await call("v","GET",editorial))["drafts"]==[]
            assert len((await call("m","GET",editorial))["drafts"])==1
            assert "drafts" not in (await call("o","GET",base))
            await call("v","PATCH",ep,{"change":"review","revision":1},expected=403)
            await call("a","PATCH",ep,{"change":"approve","revision":1},expected=409)
            assert (await call("m","PATCH",ep,{"change":"review","revision":1}))["draft"]["state"]=="review"
            await call("m","PATCH",ep,{"change":"approve","revision":2},expected=403)
            await call("o","PATCH",ep,{"change":"approve","revision":1},expected=409)
            assert (await call("o","PATCH",ep,{"change":"approve","revision":2}))["draft"]["state"]=="approved"
            assert (await call("v","GET",editorial))["drafts"][0]["body"]==post["body"]
            await call("m","PATCH",ep,{**post,"change":"edit","revision":3,"body":"Несогласованная версия"},expected=409)
            await call("m","PATCH",ep,{"change":"return","revision":3},expected=403)
            assert (await call("a","PATCH",ep,{"change":"return","revision":3}))["draft"]["state"]=="draft"
            assert (await call("v","GET",editorial))["drafts"]==[]
            assert not any(e["action"].startswith("editorial.") for e in (await call("v","GET",base))["audit"])
            await call("v","POST",base+"/records",{"kind":"task","title":"Нельзя"},expected=403)
            existing = {"kind":"booking","title":"Химчистка","assignee":member["id"],
                        "status":"doing","due_at":"2026-12-17T11:00:00+03:00","duration_min":60,"project_id":proj["id"]}
            client_data={"name":"Анна Тестовая","contact":"fixture@example.invalid","note":"Приватная заметка","status":"active"}
            await call("v","POST",base+"/clients",client_data,expected=403)
            crm = (await call("m","POST",base+"/clients",client_data))["client"]
            crm_path = base+"/clients/"+crm["id"]
            await call("m","PATCH",crm_path,{"revision":crm["revision"],"status":"archived"},expected=403)
            foreign=(await call("x","POST","/companies",{"name":"Другой бизнес"}))["company"]
            await call("x","POST","/companies/"+foreign["id"]+"/records",{"kind":"task","title":"Чужой клиент","client_id":crm["id"]},expected=400)
            assert (await call("v","GET",base))["clients"] == [{"id":crm["id"],"name":crm["name"],"kind":"person","status":"active"}]
            assert (await call("m","GET",base))["clients"][0]["contact"] == client_data["contact"]
            existing["client_id"]=crm["id"]
            booked = (await call("m","POST",base+"/records",existing))["record"]
            assert booked["client_id"] == crm["id"]
            assert booked["due_at"] == "2026-12-17T08:00:00+00:00"
            await call("o","POST",base+"/records",dict(existing,due_at="2026-12-17T08:40:00Z"),expected=409)
            preview = await call("m","POST",base+"/booking-preview",
                                 {"due_at":"2026-12-17T08:30:00Z","assignee":member["id"],"duration_min":45})
            assert preview["suggestion"]["due_at"] == "2026-12-17T09:00:00+00:00"
            assert {r["id"] for r in (await call("o","GET",base))["records"]} == {proj["id"],booked["id"],desk["id"],reviewed["id"],*added["task_ids"]}
            await call("v","POST",base+"/booking-preview",{"due_at":"2026-12-17T08:30:00Z"},expected=403)
            sh=base+"/schedules/"+member["id"]
            days={"4":{"start":"12:30","end":"17:00"}}
            await call("m","PATCH",sh,{"days":days,"revision":0},expected=403)
            await call("o","PATCH",sh,{"days":{"4":{"start":"17:00","end":"12:30"}},"revision":0},expected=400)
            shift = (await call("a","PATCH",sh,{"days":days,"revision":0}))["schedule"]
            assert shift=={"revision":1,"days":days}
            await call("o","PATCH",sh,{"days":None,"revision":0},expected=409)
            assert (await call("v","GET",base))["schedules"][member["id"]]==shift
            chosen = (await call("m","POST",base+"/booking-preview",{"due_at":"2026-12-17T08:00:00Z",
                                "assignee":member["id"],"duration_min":45}))
            assert chosen["schedule_mode"]=="working_hours"
            assert chosen["suggestion"]["due_at"]=="2026-12-17T09:30:00+00:00"
            assert (await call("o","POST",base+"/booking-preview",{"due_at":"2026-12-18T08:00:00Z"}))["suggestion"] is None
            owner_id=next(x["id"] for x in (await call("o","GET",base))["members"] if x["role"]=="owner")
            assert (await call("o","POST",base+"/booking-preview",{"due_at":"2026-12-17T08:00:00Z",
                          "assignee":owner_id}))["reason"]=="schedule_missing"
            await call("o","PATCH",sh,{"days":None,"revision":1})
            fallback=await call("m","POST",base+"/booking-preview",{"due_at":"2026-12-17T08:00:00Z",
                          "assignee":member["id"],"booking_id":booked["id"]})
            assert fallback["schedule_mode"]=="bookings_only"
            assert fallback["suggestion"]["due_at"]=="2026-12-17T08:00:00+00:00"
            await call("o","POST",base+"/records",dict(existing,due_at="2026-12-17T09:00:00Z"))
            changed = (await call("o","PATCH",crm_path,{"revision":1,"status":"archived"}))["client"]
            assert changed["status"] == "archived"
            await call("o","PATCH",crm_path,{"revision":1,"name":"Затёрлось"},expected=409)
            await call("o","POST",base+"/records",{"kind":"task","title":"Новая работа","client_id":crm["id"]},expected=400)
            assert (await call("v","GET",base))["records"][-1]["client_id"]==crm["id"]
            await call("o","POST",base+"/records",dict(existing,due_at="2026-12-17T09:00:00"),expected=400)
            update = base+"/records/"+booked["id"]
            await call("m","PATCH",update,{"revision":1,"title":"Химчистка салона"})
            await call("o","PATCH",update,{"revision":1,"status":"done"},expected=409)
            assert "Химчистка салона" in [x["title"] for x in (await call("v","GET",base+"/brief"))["brief"]["today"]]
            await call("o","DELETE",base+"/members/"+member["id"])
            await call("m","GET",base,expected=404)
            await call("m","PATCH",update,{"revision":2,"title":"После отзыва"},expected=404)
            current = await call("o","GET",base)
            assert all(r["assignee"] is None and r["status"]=="todo" for r in current["records"] if r["kind"]=="booking")
            assert current["audit"][0]["action"] == "member.remove"
            assert "Химчистка салона" not in (tmp_path/"company.db").read_bytes().decode("utf-8",errors="ignore")
        finally:
            await client.close()
    asyncio.run(scenario())


def test_expiry_and_atomic_conflicts(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    now = [10000]
    s = CompanyStore(MissionStore(session_key="companies",sqlite_path=tmp_path/"race.db"),
                     "https://velyoncore.ai",clock=lambda:now[0])
    s.initialize()
    o, m = s.account(1),s.account(2)
    cid = s.create(o,"O",{"name":"Test"})["company"]["id"]
    invite = s.edit(o,"O",cid,"invite.create",{"target":s.invite_code(m),"role":"member"})["invite"]
    now[0] = invite["expires"]
    assert not s.list(m)["invites"]
    from desktop.mission_schema import MissionError
    try:
        s.accept(m,"M",invite["id"])
    except MissionError as e:
        assert e.code == "company_invite_invalid"
    else:
        raise AssertionError("expired invitation accepted")
    rec = s.edit(o,"O",cid,"record.create",{"kind":"task","title":"Test"})["record"]
    def patch(title):
        try:
            s.edit(o,"O",cid,"record.update",{"title":title,"revision":1},rec["id"])
        except MissionError as e:
            return e.code
        return "ok"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(patch,["One","Two"])) == ["company_conflict","ok"]


def test_working_hours_handle_dst_safely():
    from datetime import date
    from zoneinfo import ZoneInfo
    from desktop.company import unique_local_instant, working_bounds
    zone = ZoneInfo("America/New_York")
    assert unique_local_instant(datetime(2026, 3, 8, 2, 15), zone) is None
    assert unique_local_instant(datetime(2026, 11, 1, 1, 15), zone) is None
    bounds = working_bounds({"days":{"7":{"start":"01:00","end":"05:00"}}}, date(2026,3,8), zone)
    assert bounds[0].isoformat()=="2026-03-08T06:00:00+00:00"
    assert bounds[1].isoformat()=="2026-03-08T09:00:00+00:00"
    assert working_bounds({"days":{"7":{"start":"01:00","end":"05:00"}}}, date(2026,11,1), zone) is None


def test_manual_payments_are_admin_only_and_keep_currencies_separate(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import pytest
    from desktop.mission_schema import MissionError
    s=CompanyStore(MissionStore(session_key="payments",sqlite_path=tmp_path/"payments.db"),"https://velyoncore.ai")
    s.initialize()
    owner, manager, member, viewer, outsider=[s.account(i) for i in range(5)]
    cid=s.create(owner,"Owner",{"name":"Manual"})["company"]["id"]
    for person,role in [(manager,"manager"),(member,"member"),(viewer,"viewer")]:
        invite=s.edit(owner,"Owner",cid,"invite.create",{"target":s.invite_code(person),"role":role})["invite"]
        s.accept(person,role,invite["id"])
    def rec(title):
        return s.edit(member,"Member",cid,"record.create",{"kind":"booking","title":title})["record"]["id"]
    row=rec("First")
    eur=rec("Second")
    def payment(account,kind,path,data):
        return s.edit(account,"Staff",cid,"payment."+kind,data,path)["payment"]
    with pytest.raises(MissionError,match="company_forbidden"):
        payment(member,"set",row,{"revision":0,"currency":"TRY","amount_minor":10000})
    with pytest.raises(MissionError,match="company_not_found"):
        payment(outsider,"set",row,{"revision":0,"currency":"TRY","amount_minor":10000})
    with pytest.raises(MissionError,match="company_payment_amount"):
        payment(owner,"set",row,{"revision":0,"currency":"TRY","amount_minor":True})
    payment(owner,"set",row,{"revision":0,"currency":"TRY","amount_minor":10000})
    payment(manager,"set",eur,{"revision":0,"currency":"EUR","amount_minor":1701})
    def receive(_):
        try:
            result=payment(manager,"receipt",row,{"revision":1,"amount_minor":3307})
        except MissionError as e:
            return e.code
        return result["events"][0]["id"]
    with ThreadPoolExecutor(2) as pool:
        first,second=pool.map(receive,[0,1])
    assert "company_conflict" in (first,second)
    receipt=first if second=="company_conflict" else second
    with pytest.raises(MissionError,match="company_payment_exceeds_open"):
        payment(manager,"receipt",row,{"revision":2,"amount_minor":6700})
    with pytest.raises(MissionError,match="company_payment_currency_locked"):
        payment(manager,"set",row,{"revision":2,"currency":"EUR","amount_minor":11000})
    with pytest.raises(MissionError,match="company_payment_below_received"):
        payment(manager,"set",row,{"revision":2,"currency":"TRY","amount_minor":3300})
    totals=s.view(manager,cid)["payment_totals"]
    assert totals=={"TRY":{"expected_minor":10000,"received_minor":3307,"open_minor":6693},
                    "EUR":{"expected_minor":1701,"received_minor":0,"open_minor":1701}}
    reversed_payment=payment(owner,"reverse",row,{"revision":2,"movement_id":receipt})
    assert reversed_payment["received_minor"]==0
    assert [e["kind"] for e in reversed_payment["events"]]==["receipt","reversal"]
    with pytest.raises(MissionError,match="company_payment_already_reversed"):
        payment(owner,"reverse",row,{"revision":3,"movement_id":receipt})
    for audience in (viewer,member):
        restricted=s.view(audience,cid)
        assert "payments" not in restricted and "payment_totals" not in restricted
        assert all(not e["action"].startswith("payment.") for e in restricted["audit"])
        assert all("amount_minor" not in r for r in restricted["records"])

def test_company_legacy_completion_not_backfilled(tmp_path):
    store=CompanyStore(MissionStore(session_key="legacy-completion",sqlite_path=tmp_path/"legacy.db"),
                       "https://velyoncore.ai",clock=lambda:0)
    row={"id":"c"*32,"kind":"task","title":"Old","status":"done","revision":1,"assignee":None}
    doc={"records":{row["id"]:row},"members":{}}
    changed=store.record(doc,{"revision":1,"title":"Renamed old task"},row["id"])
    assert "completed_at" not in changed
