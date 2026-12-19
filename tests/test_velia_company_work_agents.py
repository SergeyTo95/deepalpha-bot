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
