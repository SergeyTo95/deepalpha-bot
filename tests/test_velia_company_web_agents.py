import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from desktop.company import CompanyStore, setup_company
from desktop.company_web_agents import owner_action, public_message, public_state, origin
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore

OWN="https://velyoncore.ai"
SITE="https://flowers.example"
DRAFT={"name":"Цветы <3","site":SITE,"faq":[{"question":"Сколько стоит доставка?",
        "answer":"Доставка стоит 10."}],"fallback":"Уточните у менеджера."}


@pytest.fixture
def ready(tmp_path):
    state=[1800000000]
    store=CompanyStore(MissionStore(session_key="company-web-agents-tests",
          sqlite_path=tmp_path/"data.sqlite"),OWN,clock=lambda:state[0])
    store.initialize()
    owner,employee,other=[store.account(i) for i in (1,2,3)]
    cid=store.create(owner,"Owner",{"name":"Shop"})["company"]["id"]
    another=store.create(other,"Other",{"name":"Another"})["company"]["id"]
    invite=store.edit(owner,"Owner",cid,"invite.create",{"target":store.invite_code(employee),"role":"member"})["invite"]
    store.accept(employee,"Employee",invite["id"])
    return store,owner,employee,cid,another,state


@pytest.mark.parametrize("bad",["http://example.com","https://example.com/path","https://a.com@b.com",
 "https://a.com:8443","https://example.com; *","https://foo.example\n","https://localhost",
 "https://example.com\\@other.com","https://*.example.com",OWN])
def test_reject_origin(bad):
    with pytest.raises(MissionError): origin(bad,OWN)


def test_owner_draft_key_pause_and_stats(ready):
    s,own,employee,cid,another,clock=ready
    act=lambda action,data={},aid=None: owner_action(s,own,cid,aid,action,data)
    created=act("create",DRAFT); aid=created["id"]
    with pytest.raises(MissionError,match="company_forbidden"): owner_action(s,employee,cid,aid,"list",{})
    assert act("preview",{"message":"Сколько стоит доставка?"},aid)["matched"]
    with pytest.raises(MissionError,match="agent_not_found"): public_state(s,cid,aid)
    with pytest.raises(MissionError,match="agent_confirm"): act("publish",{"rev":1},aid)
    act("publish",{"rev":1,"confirm_public":True},aid)
    with pytest.raises(MissionError,match="agent_stale"): act("pause",{"rev":1},aid)
    key=act("key",{"rev":2},aid)["key"]
    assert key not in str(act("list"))
    with pytest.raises(MissionError): public_message(s,another,aid,1,key,{"message":"Сколько стоит доставка?"})
    assert public_message(s,cid,aid,1,key,{"message":"Сколько стоит доставка?"})=={
        "answer":"Доставка стоит 10.","matched":True,"credits_used":0}
    assert not public_message(s,cid,aid,0,None,{"message":"какая погода"})["matched"]
    changed=act("update",{**DRAFT,"rev":3,"name":"Новый черновик"},aid)
    assert public_state(s,cid,aid)["name"]==DRAFT["name"] and act("list")["agents"][0]["draft_changed"]
    next_key=act("key",{"rev":changed["rev"]},aid)
    with pytest.raises(MissionError,match="agent_key"):
        public_message(s,cid,aid,1,key,{"message":"Сколько стоит доставка?"})
    assert act("list")["agents"][0]["stats"]=={"widget":1,"api":1,"matched":1,"credits":0}
    clock[0]+=31*86400
    assert act("list")["agents"][0]["stats"]=={"widget":0,"api":0,"matched":0,"credits":0}
    act("pause",{"rev":next_key["rev"]},aid)
    with pytest.raises(MissionError,match="agent_not_found"): public_state(s,cid,aid)
    assert not act("list")["agents"][0]["has_key"]
    assert s.view(own,cid)["starter"]["available_credits"] is None


def test_shared_daily_cap_is_atomic(ready,monkeypatch):
    import desktop.company_web_agents as agents
    monkeypatch.setattr(agents,"LIMIT",2)
    s,own,_,cid,_,clock=ready
    aid=owner_action(s,own,cid,None,"create",DRAFT)["id"]
    owner_action(s,own,cid,aid,"publish",{"rev":1,"confirm_public":True})
    def send(_):
        try:return public_message(s,cid,aid,0,None,{"message":"Сколько стоит доставка?"})["matched"]
        except MissionError as e:return e.code
    with ThreadPoolExecutor(max_workers=4) as pool:
        got=list(pool.map(send,range(6)))
    assert got.count(True)==2 and got.count("agent_rate")==4
    clock[0]+=86400
    assert send(0) is True


def test_routes_headers_authority_and_no_cookie(ready):
    async def scenario():
        s,own,_,cid,_,_=ready
        app=web.Application()
        async def session(request):
            return SimpleNamespace(user_id=1,name="Owner") if request.cookies.get("owner")=="1" else None
        setup_company(app,store=s,session_for=session,
                      same_origin=lambda r:r.headers.get("Origin")==OWN,
                      json_response=lambda v,n:web.json_response(v,status=n))
        async with TestClient(TestServer(app)) as client:
            scope="/web-api/v1/company/companies/"+cid+"/site-agents"
            assert (await client.get(scope)).status==401
            h={"Origin":OWN,"Cookie":"owner=1"}
            create=await client.post(scope,headers=h,json={"account":own, **DRAFT})
            assert create.status==200, await create.text()
            aid=(await create.json())["id"]
            public="/embed/v1/company/"+cid+"/"+aid
            assert (await client.get(public)).status==404
            assert (await client.post(scope+"/"+aid+"/publish",headers=h,json={
                "account":own,"rev":1,"confirm_public":True})).status==200
            frame=await client.get(public)
            assert frame.status==200 and frame.headers["Content-Security-Policy"].endswith("frame-ancestors "+SITE)
            assert "Цветы &lt;3" in await frame.text()
            assert "Set-Cookie" not in frame.headers
            assert (await client.post(public+"/message",headers={"Origin":SITE},json={"message":"Доставка"})).status==403
            reply=await client.post(public+"/message",headers={"Origin":OWN,"Sec-Fetch-Site":"same-origin"},json={"message":"Сколько стоит доставка?"})
            assert (await reply.json())["matched"]
            assert (await client.get("/embed/v1/company/widget.js")).status==200
            keys=await client.post(scope+"/"+aid+"/key",headers=h,json={"account":own,"rev":2})
            key=(await keys.json())["key"]
            api="/api/v1/company/"+cid+"/agents/"+aid+"/message"
            assert (await client.post(api,headers=h,json={"message":"Сколько стоит доставка?"})).status==401
            result=await client.post(api,headers={"Authorization":"Bearer "+key},json={"message":"Сколько стоит доставка?"})
            assert (await result.json())["credits_used"]==0
    asyncio.run(scenario())
