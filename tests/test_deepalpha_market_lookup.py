import asyncio
import hashlib
from datetime import datetime,timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer

from desktop.deepalpha_market_lookup import MARKET_LOOKUP_PATH,public_keywords,setup_market_lookup
from desktop.web_search import WebSearch

ORIGIN="https://velyoncore.ai"
HEADERS={"Origin":ORIGIN,"X-Fixture":"yes"}
ACCOUNT=hashlib.sha256((ORIGIN+":42").encode()).hexdigest()[:24]
NOW=datetime(2026,12,16,22,30,tzinfo=timezone.utc)
URL="https://polymarket.com/event/arsenal-liverpool-2026-12-17/regulation"


def test_relative_date_uses_user_zone_and_rejects_private_text():
    assert public_keywords("сегодня Арсенал против Ливерпуля","Europe/Istanbul",now=NOW)==("Арсенал против Ливерпуля","2026-12-17")
    assert public_keywords("today Arsenal Liverpool","UTC",now=NOW)==("Arsenal Liverpool","2026-12-16")
    for value in ("сегодня завтра Евро финал", "Call me +90 530 000 4444",
                  "alex@example.org чемпионат", "Реал https://foo.bar /"):
        with pytest.raises(ValueError):
            public_keywords(value,"UTC",now=NOW)


def test_lookup_scopes_one_link_search_and_never_runs_forecast():
    calls=[]
    async def session(req):
        return SimpleNamespace(user_id=42) if req.headers.get("X-Fixture")=="yes" else None
    async def search(q,*,scope):
        calls.append((q,scope))
        return {"results":[{"url":URL,"title":"not returned","snippet":"private never returned"}]}
    app=web.Application()
    setup_market_lookup(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
        json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
        web_search=SimpleNamespace(available=True,search=search))
    base={"query":"Arsenal Liverpool 2026-12-17","timezone":"Europe/Istanbul","account":ACCOUNT}
    async def run():
        async with TestClient(TestServer(app)) as client:
            assert (await client.post(MARKET_LOOKUP_PATH,json=base)).status==403
            assert (await client.post(MARKET_LOOKUP_PATH,json=base,headers={"Origin":ORIGIN})).status==401
            assert (await client.post(MARKET_LOOKUP_PATH,json={**base,"account":"not mine"},headers=HEADERS)).status==409
            assert not calls
            res=await client.post(MARKET_LOOKUP_PATH,json=base,headers=HEADERS)
            assert res.status==200
            data=await res.json()
            assert not data["verified"] and data["candidates"][0]["url"]==URL
            assert "snippet" not in data["candidates"][0] and "probability" not in data
            assert (await client.post(MARKET_LOOKUP_PATH,json=base,headers=HEADERS)).status==429
    asyncio.run(run())
    assert calls==[("Arsenal Liverpool 2026-12-17","market_discovery")]


def test_tavily_market_scope_uses_domain_and_keeps_only_links(monkeypatch):
    monkeypatch.setenv("VELIA_WEB_SESSION_KEY","fixture-secret")
    calls=[]
    async def provider(request):
        calls.append(await request.json())
        return web.json_response({"results":[{"url":URL},{"url":URL,"title":"same"},
            {"url":"https://other.example.org/markets","snippet":"never"}]})
    async def run():
        app=web.Application()
        app.router.add_post("/search",provider)
        async with TestServer(app) as upstream:
            search=WebSearch(provider="tavily",api_key="fixture",endpoint=str(upstream.make_url("/search")))
            x=await search.search("Arsenal Liverpool",scope="market_discovery")
            assert x["results"]==[{"url":URL}]
    asyncio.run(run())
    assert calls[0]["include_domains"]==["polymarket.com"]
    assert calls[0]["include_raw_content"] is False and calls[0]["include_answer"] is False
