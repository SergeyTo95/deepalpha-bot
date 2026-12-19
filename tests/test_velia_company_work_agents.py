import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from desktop.company import CompanyStore, setup_company
from desktop.company_work_agents import catalog, begin, finish, run_model
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore

ORIGIN="https://velyoncore.ai"
TODAY="2026-12-19T11:00:00+00:00"
PERSONAL={"name":"Мои задачи","goal":"Собрать работу","scope":"members","skills":["tasks"],"credit_cap":7}


@pytest.fixture
def ws(tmp_path):
    clock=[int(datetime.fromisoformat(TODAY).timestamp())]
    store=CompanyStore(MissionStore(session_key="fixture-work-agents",sqlite_path=tmp_path/"company.sqlite"),ORIGIN,clock=lambda:clock[0])
    store.initialize()
    store.initialize_starter()
    owner,member,viewer,other=[store.account(i) for i in (1,2,3,4)]
    cid=store.create(owner,"Owner",{"name":"Company","timezone":"Europe/Istanbul"})["company"]["id"]
    other_cid=store.create(other,"Other",{"name":"Other company"})["company"]["id"]
    for account,role in [(member,"member"),(viewer,"viewer")]:
        invite=store.edit(owner,"Owner",cid,"invite.create",{"target":store.invite_code(account),"role":role})["invite"]
        store.accept(account,"Test "+role,invite["id"])
    people={m["role"]:m["id"] for m in store.view(owner,cid)["members"]}
    for title,role,due in [("Member work","member","2026-12-19T08:00:00Z"),
                           ("Owner work","owner","2026-12-19T10:00:00Z"),
                           ("Member overdue","member","2026-12-17T08:00:00Z")]:
        store.edit(owner,"Owner",cid,"record.create",{"kind":"task","title":title,"assignee":people[role],"due_at":due})
    return SimpleNamespace(s=store,o=owner,m=member,v=viewer,other=other,cid=cid,other_cid=other_cid,clock=clock,people=people)


def create(x, cfg=PERSONAL, enable=True):
    a=catalog(x.s,x.o,x.cid,None,"create",cfg)
    return catalog(x.s,x.o,x.cid,a["id"],"toggle",{"rev":1,"enabled":True}) if enable else a


def test_private_membership_scope_and_safe_preview(ws):
    x=ws
    a=create(x,enable=False)
    assert catalog(x.s,x.m,x.cid,None,"list",{})["agents"]==[]
    with pytest.raises(MissionError,match="work_agent_not_found"):
        begin(x.s,x.m,x.cid,a["id"],{"rev":1,"horizon":"today"})
    assert begin(x.s,x.o,x.cid,a["id"],{"rev":1,"horizon":"today"})["sections"][0]["count"]==1
    assert catalog(x.s,x.o,x.cid,None,"list",{})["agents"][0]["stats"]["runs"]==0
    a=catalog(x.s,x.o,x.cid,a["id"],"toggle",{"rev":1,"enabled":True})
    response=begin(x.s,x.m,x.cid,a["id"],{"rev":2,"horizon":"today"})
    tasks=response["sections"][0]
    assert [i["title"] for i in tasks["items"]]==["Member work"]
    assert [i["title"] for i in tasks["overdue_items"]]==["Member overdue"]
    assert x.s.view(x.o,x.cid)["starter"]["available_credits"] is None
    for user,cid in ((x.v,x.cid),(x.o,x.other_cid)):
        with pytest.raises(MissionError): begin(x.s,user,cid,a["id"],{"rev":2,"horizon":"today"})
    with pytest.raises(MissionError,match="company_forbidden"):
        catalog(x.s,x.m,x.cid,a["id"],"toggle",{"rev":2,"enabled":False})
    catalog(x.s,x.o,x.cid,a["id"],"update",{**PERSONAL,"rev":2,"name":"Changed"})
    assert catalog(x.s,x.m,x.cid,None,"list",{})["agents"]==[]


def test_combine_dispatch_approvals_and_finance(ws):
    x=ws
    staff=x.people["member"]
    booking=x.s.edit(x.o,"Owner",x.cid,"record.create",{"kind":"booking","title":"Выезд","assignee":staff,"due_at":"2026-12-20T08:00:00Z","duration_min":45})["record"]
    row=x.s.edit(x.o,"Owner",x.cid,"record.create",{"kind":"task","title":"Ждёт проверки","assignee":staff,"review_required":True})["record"]
    x.s.edit(x.m,"Member",x.cid,"work.update",{"revision":row["revision"],"change":"review_send","note":"Done"},row["id"])
    x.s.edit(x.o,"Owner",x.cid,"payment.set",{"revision":0,"amount_minor":2000,"currency":"EUR"},booking["id"])
    with pytest.raises(MissionError,match="work_agent_scope"): create(x,{**PERSONAL,"skills":["payments"]})
    a=create(x,{**PERSONAL,"scope":"managers","skills":["dispatch","approvals","payments"]})
    result=begin(x.s,x.o,x.cid,a["id"],{"rev":a["rev"],"horizon":"tomorrow"})
    dispatch,approval,payment=result["sections"]
    assert dispatch["items"][0]["id"]==booking["id"]
    assert approval["items"][0]["id"]==row["id"]
    assert payment["totals"]["EUR"]["open_minor"]==2000
    with pytest.raises(MissionError,match="work_agent_not_found"):
        begin(x.s,x.m,x.cid,a["id"],{"rev":a["rev"],"horizon":"tomorrow"})


def funded(x):
    x.s.apply_verified_starter_period(x.cid,owner_account=x.o,receipt_ref="fixture_invoice_0001",
       expected_product="company_test_pilot",provider_product="company_test_pilot",paid_minor=1999,currency="USD",
       period_start=x.clock[0],period_end=x.clock[0]+30*86400,allowance=15)


def settings(monkeypatch):
    for k,v in {"URL":"https://supplier.example/v1/chat/completions","KEY":"fixture-only",
                "ID":"fixture","RUN_CREDITS":"3"}.items():
        monkeypatch.setenv("VELIA_COMPANY_AGENT_"+("MODEL_"+k if k!="RUN_CREDITS" else k),v)


def test_model_refunds_validates_quote_and_is_private(ws,monkeypatch):
    x=ws
    a=create(x)
    funded(x)
    settings(monkeypatch)
    base={"rev":a["rev"],"horizon":"today","quote":3}
    def balance(): return x.s.view(x.o,x.cid)["starter"]["available_credits"]
    async def summarize(_,facts):
        assert facts=={"period":"today","sections":[{"skill":"tasks","count":1,"overdue":1,"undated":0}]}
        assert balance()==12
        return "Выберите приоритет."
    async def fail(*args): raise RuntimeError("provider unavailable")
    with pytest.raises(MissionError,match="work_agent_price"):
        asyncio.run(run_model(x.s,x.m,x.cid,a["id"],{**base,"quote":1,"ref":"a"*32},summarize))
    response=asyncio.run(run_model(x.s,x.m,x.cid,a["id"],{**base,"ref":"a"*32},summarize))
    assert response["credits_used"]==3 and balance()==12
    with pytest.raises(MissionError,match="work_agent_duplicate"):
        asyncio.run(run_model(x.s,x.m,x.cid,a["id"],{**base,"ref":"a"*32},summarize))
    with pytest.raises(MissionError,match="work_agent_model_failed"):
        asyncio.run(run_model(x.s,x.m,x.cid,a["id"],{**base,"ref":"b"*32},fail))
    assert balance()==12 and catalog(x.s,x.o,x.cid,None,"list",{})["agents"][0]["stats"]["credits"]==3


def test_atomic_agent_cap_expiry_and_pause(ws):
    x=ws
    a=create(x)
    funded(x)
    def reserve(i):
        return begin(x.s,x.m,x.cid,a["id"],{"rev":a["rev"],"horizon":"today","ref":f"{i:032x}"},4)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(reserve,[1,2]))
    assert sum(r.get("blocked")=="work_agent_cap" for r in results)==1
    assert x.s.view(x.o,x.cid)["starter"]["available_credits"]==11
    x.clock[0]+=91
    assert not reserve(3).get("blocked")
    catalog(x.s,x.o,x.cid,a["id"],"toggle",{"rev":a["rev"],"enabled":False})
    assert not finish(x.s,x.m,x.cid,f"{3:032x}",True)
    assert x.s.view(x.o,x.cid)["starter"]["available_credits"]==15


def test_no_public_routes_and_session_origin(ws):
    x=ws
    async def scenario():
        app=web.Application()
        async def session(request):
            who=request.cookies.get("who")
            return SimpleNamespace(user_id=int(who),name="Test") if who in {"1","2"} else None
        setup_company(app,store=x.s,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
                      json_response=lambda v,n:web.json_response(v,status=n))
        async with TestClient(TestServer(app)) as client:
            base="/web-api/v1/company/companies/"+x.cid+"/work-agents"
            assert (await client.get(base)).status==401
            assert (await client.get("/api/v1/company/"+x.cid+"/work-agents")).status==404
            assert (await client.post(base,headers={"Cookie":"who=1"},json={**PERSONAL,"account":x.o})).status==403
            h={"Cookie":"who=1","Origin":ORIGIN}
            data=await client.post(base,headers=h,json={**PERSONAL,"account":x.o})
            assert data.status==200,await data.text()
            aid=(await data.json())["id"]
            assert (await client.post(base+"/"+aid+"/model",headers=h,json={"account":x.o})).status==409
    asyncio.run(scenario())


def test_dispatch_preview_and_saved_filter_use_same_conflicts(ws):
    from desktop.company_work_agents import dispatch_preview
    x=ws
    # Simulate confirmed overlaps from older/imported schedules. Normal booking
    # confirmation already prevents creating this conflict through the UI.
    staff=x.people["member"]
    ids={}
    for name,when,who in (("First","2026-12-20T08:00:00Z",staff),
                          ("Overlap","2026-12-20T08:20:00Z",staff),
                          ("Clean","2026-12-20T09:05:00Z",staff),
                          ("Different worker","2026-12-20T08:20:00Z",x.people["owner"]),
                          ("Cross day","2026-12-19T20:50:00Z",staff),
                          ("Early","2026-12-19T21:05:00Z",staff)):
        r=x.s.edit(x.o,"Owner",x.cid,"record.create",{"kind":"booking","title":name,
                  "due_at":when,"duration_min":45,"assignee":who,"status":"todo"})["record"]
        ids[name]=r["id"]
    with x.s.transaction(True) as cur:
        d=x.s.read(cur,x.cid,lock=True)
        for rid in ids.values(): d["records"][rid]["status"]="doing"
        x.s.save(cur,d)
    data={"scope":"managers","horizon":"tomorrow","dispatch_mode":"conflicts"}
    with x.s.transaction() as cur:
        original=x.s.read(cur,x.cid)
    view=dispatch_preview(x.s,x.o,x.cid,data)
    sec=view["sections"][0]
    assert view["selected_mode"]=="conflicts"
    assert sec["total"]==5 and sec["conflicts"]==3
    assert {i["title"] for i in sec["conflict_items"]}=={"First","Overlap","Early"}
    with x.s.transaction() as cur:
        assert original==x.s.read(cur,x.cid)
    for user,cid in [(x.m,x.cid),(x.v,x.cid),(x.o,x.other_cid)]:
        with pytest.raises(MissionError): dispatch_preview(x.s,user,cid,data)
    with pytest.raises(MissionError,match="work_agent_dispatch_mode"):
        dispatch_preview(x.s,x.o,x.cid,{**data,"dispatch_mode":"any"})
    team=create(x,{**PERSONAL,**data,"skills":["dispatch"]})
    result=begin(x.s,x.o,x.cid,team["id"],{"rev":team["rev"]})
    assert result["horizon"]=="tomorrow"
    assert result["sections"][0]["items"]==sec["conflict_items"]
    owned=create(x,{**PERSONAL,**data,"scope":"members","skills":["dispatch"]})
    scoped=begin(x.s,x.m,x.cid,owned["id"],{"rev":owned["rev"]})["sections"][0]
    assert scoped["total"]==4 and all(r["id"]!=ids["Different worker"] for r in scoped["items"])


def make_decisions(x):
    from desktop.company import working_bounds,unique_local_instant,utc_time
    from desktop.company_work_agents import decisions
    a=create(x,{**PERSONAL,"skills":["dispatch","tasks","approvals"],"scope":"managers","horizon":"tomorrow"})
    def invoke(action,data=None,who=None,cid=None):
        return decisions(x.s,who or x.o,cid or x.cid,a["id"],action,{"rev":a["rev"],**(data or {})},
                         working_bounds,unique_local_instant,utc_time)
    return invoke


def test_confirm_only_and_records_schedule_revalidated(ws):
    x=ws
    staff=x.people["member"]
    x.s.edit(x.o,"Owner",x.cid,"schedule.update",{"revision":0,"days":{"7":{"start":"09:00","end":"18:00"}}},staff)
    rows=[]
    for hour in ("08:00","08:15"):
        rows.append(x.s.edit(x.o,"Owner",x.cid,"record.create",{"kind":"booking","title":"Booking "+hour,
          "assignee":staff,"due_at":"2026-12-20T"+hour+":00Z","duration_min":45})["record"])
    with x.s.transaction(True) as cur:
        doc=x.s.read(cur,x.cid,lock=True)
        for r in rows: doc["records"][r["id"]]["status"]="doing"
        x.s.save(cur,doc)
    call=make_decisions(x)
    assert call("journal")["events"]==[]
    with pytest.raises(MissionError): call("propose",who=x.m)
    with pytest.raises(MissionError): call("journal",cid=x.other_cid)
    packet=call("propose")
    assert packet["counts"]["dispatch"]["proposed"]==2
    e=next(item for item in packet["events"] if item["source"]==rows[0]["id"])
    assert next(r for r in x.s.view(x.o,x.cid)["records"] if r["id"]==e["source"])["due_at"]==e["before"]["due_at"]
    assert call("propose")["added"]==0
    with pytest.raises(MissionError): call("confirm",{"decision_id":e["id"]})
    applied=call("confirm",{"decision_id":e["id"],"confirm":True})
    assert applied["counts"]["dispatch"]["accepted"]==1
    assert next(r for r in x.s.view(x.o,x.cid)["records"] if r["id"]==e["source"])["due_at"]==e["after"]["due_at"]
    with pytest.raises(MissionError,match="work_agent_decision_stale"):
        call("confirm",{"decision_id":e["id"],"confirm":True})
    other=next(p for p in packet["events"] if p["reason"]=="dispatch" and p["id"]!=e["id"])
    with pytest.raises(MissionError,match="work_agent_decision_stale"):
        call("confirm",{"decision_id":other["id"],"confirm":True})


def test_confirm_tasks_or_decline_and_preserve_original(ws):
    x=ws
    staff=x.people["member"]
    blocked=x.s.edit(x.o,"Owner",x.cid,"record.create",{"kind":"task","title":"Need supplies","assignee":staff})["record"]
    x.s.edit(x.m,"Member",x.cid,"work.update",{"revision":blocked["revision"],"change":"help","note":"Supply missing"},blocked["id"])
    call=make_decisions(x)
    packet=call("propose")
    over=next(e for e in packet["events"] if e["reason"]=="overdue")
    e=next(e for e in packet["events"] if e["reason"]=="blocked")
    total=len(x.s.view(x.o,x.cid)["records"])
    assert call("dismiss",{"decision_id":over["id"]})["counts"]["overdue"]["rejected"]==1
    assert len(x.s.view(x.o,x.cid)["records"])==total and call("propose")["added"]==0
    updated=call("confirm",{"decision_id":e["id"],"confirm":True,"title":"Order supplies",
                            "assignee":staff,"due_at":"2026-12-20T08:00:00Z"})
    event=next(z for z in updated["events"] if z["id"]==e["id"])
    rows={r["id"]:r for r in x.s.view(x.o,x.cid)["records"]}
    assert len(rows)==total+1 and rows[blocked["id"]]["help"] and event["status"]=="accepted"
    saved=rows[event["result"]]
    assert saved["title"]=="Order supplies" and saved["assignee"]==staff and saved["due_at"].startswith("2026-12-20")
    assert saved["assignment_notice"] and call("propose")["added"]==0


def workshop_apply_data(d):
    return {"confirm":True,"request_id":"a"*32,"project":d["project"],"agents":d["agents"],"tasks":d["tasks"],"sop_steps":d["sop_steps"]}


def workshop_call(x, action, data, *, account=None, cid=None):
    from desktop.company import MAX_RECORDS, utc_time
    from desktop.company_work_agents import workshop
    return workshop(x.s,account or x.o,cid or x.cid,"workshop-"+action,data,utc_time,MAX_RECORDS)


def test_workshop_editable_preview_atomic_apply_replay_and_growth(ws):
    x=ws
    with x.s.transaction(True) as cur:
        doc=x.s.read(cur,x.cid,lock=True)
        doc["template"]="cleaning"
        x.s.save(cur,doc)
    before=x.s.view(x.o,x.cid)
    d=workshop_call(x,"preview",{"goal":"Два сотрудника, теряются заявки","customer":"Управляющие",
                                 "evidence":"Отзывы двух клиентов","process":"1. Принять заявку\n2. Подтвердить время\n3. Проверить результат"})["draft"]
    assert d["focus"]=="dispatch" and d["agents"]==["coordinator","dispatch","growth"]
    assert d["sop_steps"]==["Принять заявку","Подтвердить время","Проверить результат"]
    assert "не проверены" in d["tasks"][2]["detail"]
    assert x.s.view(x.o,x.cid)==before
    assert catalog(x.s,x.o,x.cid,None,"list",{})["agents"]==[]
    data=workshop_apply_data(d)
    data["tasks"][-1]["assignee"]=x.people["member"]
    data["tasks"][0]["title"]="Следить за заявками"
    with pytest.raises(MissionError,match="workshop_confirmation"):
        workshop_call(x,"apply",{**data,"confirm":False})
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(workshop_call,x,"apply",data) for _ in range(2)]
        result=futures[0].result()
        assert futures[1].result()==result
    with pytest.raises(MissionError,match="company_conflict"):
        workshop_call(x,"apply",{**data,"project":"Другое название"})
    with pytest.raises(MissionError,match="workshop_duplicate"):
        workshop_call(x,"apply",{**data,"request_id":"b"*32})
    records={r["id"]:r for r in x.s.view(x.m,x.cid)["records"]}
    assert len(records)==len(before["records"])+7
    assert records[result["task_ids"][0]]["title"]=="Следить за заявками"
    assert records[result["task_ids"][-1]]["work_steps"][1]=={"text":"Подтвердить время","done":False}
    x.s.edit(x.m,"Member",x.cid,"work.update",{"revision":1,"change":"step","index":0,"done":True},result["task_ids"][-1])
    steps=x.s.view(x.o,x.cid)["records"]
    assert next(r for r in steps if r["id"]==result["task_ids"][-1])["work_steps"][0]["done"]
    changed=x.s.edit(x.o,"Owner",x.cid,"record.update",{"revision":2,"assignee":x.people["owner"]},result["task_ids"][-1])["record"]
    assert changed["work_steps"][0]=={"text":"Принять заявку","done":False}
    agents=catalog(x.s,x.o,x.cid,None,"list",{})["agents"]
    assert len(agents)==3 and not any(a["enabled"] or a["credit_cap"] for a in agents)
    assert catalog(x.s,x.m,x.cid,None,"list",{})["agents"]==[]
    growth=next(a for a in agents if a["skills"]==["growth"])
    assert begin(x.s,x.o,x.cid,growth["id"],{"rev":1})["sections"][0]["count"]==3
    x.s.edit(x.o,"Owner",x.cid,"record.update",{"revision":1,"status":"done"},result["task_ids"][2])
    numbers=begin(x.s,x.o,x.cid,growth["id"],{"rev":1})["sections"][0]
    assert numbers["completed"]==1 and numbers["count"]==2
    assert x.s.view(x.o,x.cid)["starter"]==before["starter"]


def test_workshop_permissions_validation_and_safe_template_coverage(ws):
    from desktop.company import TEMPLATES
    from desktop.company_work_agents import WORKSHOP_FLOWS
    x=ws
    assert set(WORKSHOP_FLOWS)==TEMPLATES
    payload={"goal":"Наладить работу","focus":"operations"}
    for account,cid in ((x.m,x.cid),(x.v,x.cid),(x.other,x.cid),(x.o,x.other_cid)):
        with pytest.raises(MissionError):
            workshop_call(x,"preview",payload,account=account,cid=cid)
        with pytest.raises(MissionError):
            workshop_call(x,"apply",{},account=account,cid=cid)
    before=x.s.view(x.o,x.cid)
    d=workshop_call(x,"preview",{**payload,"process":"\n".join(f"Шаг {i}" for i in range(8))})["draft"]
    assert d["sop_overflow"] is True and len(d["sop_steps"])==6
    data=workshop_apply_data(d)
    data["tasks"][0]["assignee"]=x.people["viewer"]
    with pytest.raises(MissionError,match="company_assignee_invalid"):
        workshop_call(x,"apply",data)
    with pytest.raises(MissionError,match="workshop_invalid"):
        workshop_call(x,"apply",{**data,"agents":["shell"]})
    assert x.s.view(x.o,x.cid)==before
    assert catalog(x.s,x.o,x.cid,None,"list",{})["agents"]==[]
