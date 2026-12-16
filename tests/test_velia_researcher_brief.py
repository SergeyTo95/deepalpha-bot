import asyncio
import hashlib
import json
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.deepalpha_forecast import setup_deepalpha
from desktop.researcher_brief import PATH, parse_brief, prepare
from desktop.web_search import SearchUnavailable

ORIGIN="https://velyoncore.ai"
HEADERS={"Origin":ORIGIN,"X-Fixture":"1"}
ACCOUNT=hashlib.sha256((ORIGIN+":42").encode()).hexdigest()[:24]
TOPIC="What is the difference between a library and a framework?"
A="A library supplies functions that an application can call."
B="An application may call library code for a particular task."
ROWS=[
 {"id":1,"title":"Reference A","url":"https://example.com/library","excerpt":A},
 {"id":2,"title":"Reference B","url":"https://example.org/library","excerpt":B},
]
def payload(**changes):
    return {"topic":TOPIC,"language":"en","account":ACCOUNT,"public_query":True,**changes}


def test_public_topic_gate_holds_private_query_before_search():
    assert prepare(payload())["question"]==TOPIC
    for data in (payload(public_query=False),payload(topic="Find me at secret@example.org"),
                 payload(topic="Перечитай мои письма и нашу переписку"),payload(topic="найди пароль 123456789 для входа"),
                 payload(topic="Read https://example.com/private"),payload(topic="word "*80),payload(attachment="x")):
        with pytest.raises(ValueError):
            prepare(data)


def claim(kind,refs):
    return {"kind":kind,"text":"An application can call a library for specific needs.",
            "citations":[{"source":sid,"evidence":q} for sid,q in refs]}


def test_sources_must_match_actual_excerpts_and_conflicts_are_not_faked():
    raw={"claims":[claim("supported",[(1,A),(2,B)]),claim("disputed",[(1,A),(9,B)])],
         "questions":["Does the framework decide when code runs?", "Unverified assertion"]}
    result=parse_brief(json.dumps(raw),ROWS)
    assert result["claims"]==[raw["claims"][0]]
    assert result["questions"]==["Does the framework decide when code runs?"]
    raw["claims"]=[claim("supported",[(1,A),(2,"Made up unsupported passage")])]
    assert parse_brief(json.dumps(raw),ROWS)["claims"][0]["kind"]=="reported"
    raw["claims"]=[claim("reported",[(2,A)])]
    assert parse_brief(json.dumps(raw),ROWS)=={"claims":[],"questions":[]}
    with pytest.raises(ValueError):
        parse_brief('{"claims":[],"claims":[],"questions":[]}',ROWS)


def fixture(results,calls):
    async def session(request):
        return SimpleNamespace(user_id=42,access="token") if request.headers.get("X-Fixture") else None
    async def search(query,*,scope):
        calls.append(("search",query,scope))
        if results is None:raise SearchUnavailable()
        return {"results":[{"title":r["title"],"url":r["url"],"snippet":r["excerpt"]} for r in results]}
    async def model(name,messages,max_tokens):
        context=json.loads(messages[-1]["content"])
        assert set(context)=={"as_of","question","language","sources"}
        assert ACCOUNT not in messages[-1]["content"]
        calls.append(("model",name,max_tokens))
        return json.dumps({"claims":[claim("supported",[(1,A),(2,B)])],"questions":[]})
    async def authorize(*args):
        return None
    async def no_gdelt(*args):
        raise AssertionError("Researcher must not call secondary search")
    app=web.Application()
    setup_deepalpha(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
        json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
        web_search=SimpleNamespace(search=search,available=True),generate=model,authorize_model=authorize,
        news_discovery=SimpleNamespace(discover=no_gdelt))
    return app


def test_research_route_uses_one_search_and_one_model_at_most():
    async def run():
        for sources,expected,ncalls in [(ROWS,200,2),([],200,1),(None,503,1)]:
            calls=[]
            async with TestClient(TestServer(fixture(sources,calls))) as client:
                assert (await client.post(PATH,json=payload(),headers={"X-Fixture":"1"})).status==403
                assert (await client.post(PATH,json=payload(),headers={"Origin":ORIGIN})).status==401
                assert (await client.post(PATH,json=payload(account="wrong"),headers=HEADERS)).status==409
                assert (await client.post(PATH,json=payload(topic="Open my email inbox"),headers=HEADERS)).status==422
                assert calls==[]
                response=await client.post(PATH,json=payload(),headers=HEADERS)
                assert response.status==expected
                body=await response.json()
                assert calls[0]==("search",TOPIC,"public_research") and len(calls)==ncalls
                if sources:
                    assert body["research"]["claims"][0]["kind"]=="supported"
                    assert body["research"]["claims"][0]["citations"][1]["evidence"]==B
                    assert calls[1]==("model","velia-flash",1200)
                    assert (await client.post(PATH,json=payload(),headers=HEADERS)).status==429
                elif sources==[]:assert body["research"]=={"claims":[],"questions":[]}
                else:assert body["error"]=="researcher_search_unavailable"
    asyncio.run(run())
