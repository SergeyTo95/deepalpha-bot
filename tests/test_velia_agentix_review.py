import asyncio
from copy import deepcopy
from types import SimpleNamespace
from aiohttp import ClientSession,web
from aiohttp.test_utils import TestServer
import pytest
from desktop.agentix_review import ReviewStore,setup_agentix_review
from desktop.agentix_release import ReleaseSigner,ReleaseError
ID="00000000-0000-4000-8000-000000000001"
BASE={"agent_id":"agentix-agent:00000000-0000-4000-8000-000000000000","version":1,"title":"Agent","description":"Description","instruction":"Summarize","source":None,"author":None,"license":None}
def test_signed_queue_isolation(tmp_path):
    s=ReviewStore(sqlite_path=str(tmp_path/"review.db"),session_key="x"*32);s.initialize()
    signer=ReleaseSigner("x"*32);r=signer.issue("a",BASE)
    first=s.submit("a",ID,r,signer)
    assert first==s.submit("a",ID,r,signer) and not first["published"]
    assert first==s.submit("a","00000000-0000-4000-8000-000000000009",r,signer)
    with pytest.raises(ReleaseError):s.decide(ID,first["revision"],"reviewed","a")
    assert s.list("b")==[] and len(s.list())==1
    with pytest.raises(ReleaseError):s.submit("b",ID,r,signer)
    bad=deepcopy(r);bad["payload"]["manifest"]["instruction"]="changed"
    with pytest.raises(ReleaseError):s.submit("a",ID,bad,signer)
    with pytest.raises(ReleaseError):s.remove("b",ID,first["revision"])
    s.decide(ID,first["revision"],"reviewed")
    assert s.list()==[] and s.list("a")[0]["state"]=="reviewed"
    with pytest.raises(ReleaseError):s.decide(ID,first["revision"],"rejected")
    s.remove("a",ID,s.list("a")[0]["revision"]);assert s.list("a")==[]
def test_limit(tmp_path):
    s=ReviewStore(sqlite_path=str(tmp_path/"review.db"),session_key="x"*32);s.initialize()
    signer=ReleaseSigner("x"*32);r=signer.issue("a",BASE)
    for i in range(10):s.submit("a",f"00000000-0000-4000-8000-{i:012x}",signer.issue("a",{**BASE,"version":i+1}),signer)
    with pytest.raises(ReleaseError):s.submit("a","00000000-0000-4000-8000-000000000010",signer.issue("a",{**BASE,"version":11}),signer)
def test_routes_require_moderator_and_confirmation(tmp_path):
    async def run():
        async def session(r):return SimpleNamespace(user_id=r.headers["X-Owner"]) if "X-Owner" in r.headers else None
        app=web.Application();signer=ReleaseSigner("x"*32)
        setup_agentix_review(app,session_for=session,same_origin=lambda r:r.headers.get("X-Origin")=="yes",json_response=lambda d,s=200:web.json_response(d,status=s),store=ReviewStore(sqlite_path=str(tmp_path/"route.db"),session_key="x"*32),signer=signer,reviewers={"moderator"})
        async with TestServer(app) as server,ClientSession() as client:
            async def call(action,data,user="a",origin="yes"):
                return await client.post(server.make_url("/web-api/v1/agentix/review/"+action),json=data,headers={"X-Origin":origin,"X-Owner":user})
            r=signer.issue("a",BASE);data={"id":ID,"receipt":r,"confirmed":True}
            assert (await call("submit",data,origin="no")).status==403
            assert (await call("submit",{**data,"confirmed":False})).status==409
            assert (await call("submit",data)).status==200
            assert (await call("review",{})).status==403
            q=await call("review",{},user="moderator");item=(await q.json())["result"]["items"][0]
            decision={"id":ID,"revision":item["revision"],"state":"reviewed"}
            assert (await call("decide",decision)).status==403
            assert (await call("decide",decision,user="moderator")).status==200
            mine=await call("mine",{});assert (await mine.json())["result"]["items"][0]["published"] is False
    asyncio.run(run())
