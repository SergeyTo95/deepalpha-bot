import asyncio
from copy import deepcopy
from types import SimpleNamespace
from aiohttp import ClientSession,web
from aiohttp.test_utils import TestServer
import pytest
from desktop.agentix_release import ReleaseSigner,ReleaseError,validate_manifest,setup_agentix_release,ORIGINS,TTL

def manifest(**changes):
    return {"agent_id":"agentix-agent:00000000-0000-4000-8000-000000000000","version":1,
            "title":"Мой агент","description":"Описание","instruction":"Подготовь отчёт",
            "source":None,"author":None,"license":None,**changes}

def test_signature_and_owner_and_expiration():
    s=ReleaseSigner("x"*32);r=s.issue("owner",manifest(),100)
    assert s.verify("owner",r,101)["valid"]
    assert not r["payload"]["publication_approved"] and not r["payload"]["economic_rights"]
    for user,receipt,now,code in [("other",r,101,"agentix_release_owner"),("owner",r,100+TTL,"agentix_release_expired")]:
        with pytest.raises(ReleaseError) as e:s.verify(user,receipt,now)
        assert e.value.code==code
    copy=deepcopy(r);copy["payload"]["manifest"]["instruction"]="changed"
    with pytest.raises(ReleaseError) as e:s.verify("owner",copy,101)
    assert e.value.code=="agentix_release_signature"

def test_bounds_provenance_and_known_secret():
    for patch in [{"instruction":""},{"title":"x"*101},{"version":True},{"source":"https://example.com","author":"a","license":"MIT"},{"instruction":"api_key=abcdefghijklmnopqrst"},{"instruction":"-----BEGIN PRIVATE KEY-----"}]:
        with pytest.raises(ReleaseError):validate_manifest(manifest(**patch))
    source,author=next(iter(ORIGINS.items()))
    assert validate_manifest(manifest(source=source,author=author,license="MIT"))["source"]==source
    with pytest.raises(ReleaseError):validate_manifest({**manifest(),"tools":["shell"]})

def test_route_requires_origin_session_confirmation_and_verifies():
    async def run():
        async def session(request):
            return SimpleNamespace(user_id=request.headers["X-Owner"]) if "X-Owner" in request.headers else None
        app=web.Application()
        setup_agentix_release(app,session_for=session,same_origin=lambda r:r.headers.get("X-Test-Origin")=="yes",
            json_response=lambda d,s=200:web.json_response(d,status=s),secret="x"*32)
        async with TestServer(app) as server,ClientSession() as client:
            url=server.make_url("/web-api/v1/agentix/release/prepare")
            headers={"X-Test-Origin":"yes","X-Owner":"a"}
            assert (await client.post(url,json={"manifest":manifest(),"confirmed":True})).status==403
            assert (await client.post(url,headers={"X-Test-Origin":"yes"},json={"manifest":manifest(),"confirmed":True})).status==401
            assert (await client.post(url,headers=headers,json={"manifest":manifest(),"confirmed":False})).status==400
            r=await client.post(url,headers=headers,json={"manifest":manifest(),"confirmed":True})
            assert r.status==200 and r.headers["Cache-Control"]=="no-store"
            receipt=(await r.json())["receipt"]
            verify=server.make_url("/web-api/v1/agentix/release/verify")
            assert (await client.post(verify,headers=headers,json={"receipt":receipt})).status==200
            assert (await client.post(verify,headers={**headers,"X-Owner":"b"},json={"receipt":receipt})).status==403
    asyncio.run(run())
