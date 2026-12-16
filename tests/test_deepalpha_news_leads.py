import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.deepalpha_news_leads import ENDPOINT, GdeltLeads, discovery_link, news_leads, news_query
from desktop.deepalpha_forecast import PATH, setup_deepalpha
from desktop.web_search import SearchUnavailable
import hashlib

NOW=datetime(2026,12,16,9,tzinfo=timezone.utc)
EXAMPLE=[
    {"url":"https://a.example.org/article","title":"Example about the European Central Bank","seendate":"20261216T050000Z"},
    {"url":"https://b.example.org/wrong","title":"Future headline that must be rejected","seendate":"20261216T100000Z"},
    {"url":"http://127.0.0.1/secrets","title":"Private URL is not linkable","seendate":"20261216T050000Z"},
    {"url":"https://polymarket.com/event/a","title":"Polymarket is not a news lead","seendate":"20261216T050000Z"},
    {"url":"https://z.example.net/story","title":"Undated source is not shown","seendate":""},
]


def test_discovery_only_takes_bounded_public_keywords():
    assert news_query("Will the European Central Bank cut rates today?")=="european central bank cut rates"
    assert not discovery_link("What does my email alice@example.net say?")
    assert not discovery_link("Will an event with my account details happen?")
    assert not discovery_link("Will it happen? Call +90 532 111 2222")
    link=discovery_link("European Central Bank format:json.com sourcecountry:TR")
    assert link.startswith(ENDPOINT+"?")
    query=parse_qs(urlsplit(link).query)
    assert query["format"]==["html"]
    assert ":" not in query["query"][0]


def test_leads_drop_future_private_and_nonoutlets():
    usable=news_leads({"articles":EXAMPLE},set(),NOW)
    assert usable==[{"url":EXAMPLE[0]["url"],"title":EXAMPLE[0]["title"],"seen_date":"2026-12-16"}]
    assert not news_leads({"articles":EXAMPLE},{EXAMPLE[0]["url"]},NOW)


def test_provider_bounded_transport_and_remote_throttle():
    requests=[]
    status=[429,200]
    class Manager:
        def __init__(self,value):self.value=value
        async def __aenter__(self):return self.value
        async def __aexit__(self,*args):return False
    async def chunks(_):
        yield json.dumps({"articles":EXAMPLE}).encode()
    def session_factory(**opt):
        assert opt["timeout"].total==4
        def get(url,*,params,allow_redirects):
            assert not allow_redirects and url==ENDPOINT
            assert params["query"]=="european central bank"
            requests.append(url)
            return Manager(SimpleNamespace(status=status.pop(0),content_type="application/json",
                content=SimpleNamespace(iter_chunked=chunks)))
        return Manager(SimpleNamespace(get=get))
    async def run():
        now=[100]
        source=GdeltLeads(clock=lambda:now[0],session_factory=session_factory)
        assert not await source.discover("European Central Bank",set(),NOW)
        now[0]=140
        assert not await source.discover("European Central Bank",set(),NOW)
        assert len(requests)==1
        now[0]=280
        assert await source.discover("European Central Bank",set(),NOW)
        assert len(requests)==2
    asyncio.run(run())


def test_deepalpha_news_outage_shows_leads_without_model_evidence(monkeypatch):
    monkeypatch.delenv("VELIA_DEEPALPHA_GDELT_LOOKUP",raising=False)
    origin="https://velyoncore.ai"
    account=hashlib.sha256((origin+":1").encode()).hexdigest()[:24]
    class FakeDiscovery:
        async def discover(self, question, rows, now):
            assert question=="European Central Bank"
            return [{"url":"https://a.example.org/article","title":"Headline only","seen_date":"2026-12-16"}]
    async def search(*_args,**_kw):raise SearchUnavailable()
    async def session(_):return SimpleNamespace(user_id=1,access={})
    async def authorize(*_args):return None
    async def generate(*_args,**_kw):raise AssertionError("leads must not go to the model")
    app=web.Application()
    setup_deepalpha(app,session_for=session,same_origin=lambda _:True,
        json_response=lambda value,status:web.json_response(value,status=status),origin=origin,
        web_search=SimpleNamespace(search=search,available=True),
        generate=generate,authorize_model=authorize,news_discovery=FakeDiscovery())
    async def run():
        async with TestClient(TestServer(app)) as client:
            reply=await client.post(PATH,json={"account":account,"language":"en","topic":"European Central Bank","mode":"news"})
            assert reply.status==200
            data=await reply.json()
            assert data["primary_unavailable"] and not data["sources"] and not data["news"]["claims"]
            assert data["news_leads"][0]["title"]=="Headline only"
    asyncio.run(run())
