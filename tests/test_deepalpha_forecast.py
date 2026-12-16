import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.deepalpha_forecast import PATH, evidence_rows, request_data, report, setup_deepalpha

ORIGIN="https://velyoncore.ai"
HEADERS={"Origin":ORIGIN}
ACCOUNT=hashlib.sha256((ORIGIN+":42").encode()).hexdigest()[:24]
STAMP=datetime.now(timezone.utc).date().isoformat()
EVIDENCE=[{"title":"Public source A","snippet":"Agency has committed to a schedule.","url":"https://example.com/article","published_at":STAMP},
          {"title":"Public source B","snippet":"A procedural delay remains possible.","url":"https://example.net/article","published_at":STAMP}]
QUESTION="Will the stated event happen?"
RULES="Yes only if the official decision is published."
MODEL={"settlement":{"match":"exact","question_excerpt":QUESTION,"rule_excerpt":RULES},"status":"estimated","yes":62,"range":{"low":58,"high":66},"summary":"Some support","uncertainty":"The decision is pending","arguments":[
    {"side":"yes","text":"First factor","source":1,"relation":"direct","evidence":"Agency has committed to a schedule."},
    {"side":"no","text":"Second factor","source":2,"relation":"direct","evidence":"A procedural delay remains possible."}],"countercheck":{"argument":2,"trigger":"The agency publishes a notice moving the scheduled decision."}}

def evaluated(raw,sources,**options):
    return report(raw,sources,question=QUESTION,rules=RULES,**options)

def payload(**patch):
    today=datetime.now(timezone.utc)
    return {"question":"Will the stated event happen?", "rules":"Yes only if the official decision is published.",
            "url":"https://polymarket.com/event/plain-event/submarket?track=discard", "account":ACCOUNT,
            "quote":57, "deadline":(today+timedelta(days=6)).strftime("%Y-%m-%dT%H:%M"),"language":"en",**patch}

def test_inputs_and_output_validation():
    now=datetime.now(timezone.utc)
    assert request_data(payload(),now)["url"].endswith("/submarket")
    for url in ("http://polymarket.com/event/a","https://polymarket.com.evil.org/event/a",
                "https://polymarket.com@evil.org/event/a","https://polymarket.com/private"):
        with pytest.raises(ValueError):
            request_data(payload(url=url),now)
    refused=evaluated(json.dumps({**MODEL,"arguments":[MODEL["arguments"][0]]}),evidence_rows({"results":EVIDENCE}))
    assert refused["yes"] is None and refused["summary"]==""
    assert evaluated(json.dumps(MODEL),evidence_rows({"results":EVIDENCE}))["yes"]==60

def app_with(rows, calls):
    async def session(request):
        return SimpleNamespace(user_id=42,access="private") if "X-Fixture" in request.headers else None
    async def search(q, *, scope):
        assert scope=="forecast"
        calls.append(q)
        return {"results":rows}
    async def model(name,messages,**options):
        assert name=="velia-flash"
        context=json.loads(messages[1]["content"])
        assert "quote" not in context and "url" not in context
        calls.append(name)
        return json.dumps(MODEL)
    async def permission(*args):
        return None
    app=web.Application()
    setup_deepalpha(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
        json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
        web_search=SimpleNamespace(search=search,available=True),generate=model,authorize_model=permission)
    return app

def test_forecast_route_authorization_limits_and_result():
    asyncio.run(check_forecast_route())

async def check_forecast_route():
    calls=[]
    async with TestClient(TestServer(app_with(EVIDENCE,calls))) as client:
        assert (await client.post(PATH,json=payload(),headers={"X-Fixture":"1"})).status==403
        assert (await client.post(PATH,json=payload(),headers=HEADERS)).status==401
        headers={**HEADERS,"X-Fixture":"1"}
        assert (await client.post(PATH,json=payload(account="wrong"),headers=headers)).status==409
        assert (await client.post(PATH,json=payload(deadline="2000-01-01T12:00"),headers=headers)).status==422
        res=await client.post(PATH,json=payload(),headers=headers)
        assert res.status==200
        body=await res.json()
        assert body["forecast"]["yes"]==60 and body["market_quote"]==57
        assert body["forecast"]["countercheck"]["source"]==2
        assert body["forecast"]["countercheck"]["evidence"]==EVIDENCE[1]["snippet"]
        assert len(body["sources"])==2
        assert body["forecast"]["range"]=={"low":45,"high":75}
        assert body["sources"][0]["date_basis"]=="metadata"
        assert (await client.post(PATH,json=payload(),headers=headers)).status==429
    assert calls==["Will the stated event happen?", "velia-flash"]

def test_one_outlet_no_number_and_no_paid_model_call():
    asyncio.run(check_one_outlet())

async def check_one_outlet():
    calls=[]
    async with TestClient(TestServer(app_with(EVIDENCE[:1],calls))) as client:
        res=await client.post(PATH,json=payload(quote=99),headers={**HEADERS,"X-Fixture":"1"})
        assert res.status==200
        body=await res.json()
        assert body["forecast"]["yes"] is None
        assert body["market_quote"]==99
    assert calls==["Will the stated event happen?"]

def test_grounding_duplicate_keys_and_stale_near_term_refuse_forecast():
    now=datetime.now(timezone.utc)
    sources=evidence_rows({"results":[{**x,"published_at":"2004-01-01"} for x in EVIDENCE]},now)
    assert evaluated(json.dumps(MODEL),sources,now=now,deadline=now+timedelta(days=6))["yes"] is None
    assert evaluated(json.dumps(MODEL),sources,now=now,deadline=now+timedelta(days=60))["yes"]==60
    invented={**MODEL,"arguments":[MODEL["arguments"][0],{**MODEL["arguments"][1],"evidence":"Unseen and invented quote"}]}
    assert evaluated(json.dumps(invented),sources)["yes"] is None
    with pytest.raises(ValueError):
        evaluated(json.dumps(MODEL).replace('"yes": 62','"yes": 62, "yes": 99'),sources)
    for state in ("resolved","conflicting_evidence"):
        dismissed=evaluated(json.dumps({**MODEL,"status":state}),sources)
        assert dismissed["yes"] is None and dismissed["status"]==state

def test_evidence_collapses_subdomains_and_identical_reports():
    rows=[EVIDENCE[0],{**EVIDENCE[1],"url":"https://business.example.com/article"},
          {**EVIDENCE[0],"url":"https://syndicated.org/article"},
          {**EVIDENCE[1],"url":"https://independent.net/2020/05/06/feature","published_at":None}]
    sources=evidence_rows({"results":rows})
    assert len(sources)==2
    assert sources[1]["published_at"]=="2020-05-06" and sources[1]["date_basis"]=="url"


def test_news_does_not_turn_single_source_claim_into_a_confirmed_fact():
    from desktop.deepalpha_forecast import news_report
    sources=evidence_rows({"results":EVIDENCE})
    result=news_report(json.dumps({"status":"covered","unknowns":[],
      "claims":[{"kind":"confirmed","text":"The agency published a proposed schedule.","citations":[
        {"source":1,"evidence":EVIDENCE[0]["snippet"]},
        {"source":2,"evidence":"This quote was not found in the source."}]}]}),sources)
    assert result["status"]=="developing"
    assert result["claims"][0]["kind"]=="reported"
    assert result["claims"][0]["sources"]==[1]


def test_news_route_runs_without_market_link_rules_deadline_or_quote():
    asyncio.run(check_news_route())


async def check_news_route():
    calls=[]
    async def session(_):
        return SimpleNamespace(user_id=42,access="private")
    async def search(q,*,scope):
        assert scope=="event_news"
        calls.append(q)
        return {"results":EVIDENCE}
    async def model(name,messages,**options):
        data=json.loads(messages[-1]["content"])
        assert "quote" not in data and "deadline" not in data
        return json.dumps({"status":"covered","unknowns":["Final date."],"claims":[
          {"kind":"confirmed","text":"The agency has issued a short schedule update.","citations":[
            {"source":1,"evidence":EVIDENCE[0]["snippet"]},{"source":2,"evidence":EVIDENCE[1]["snippet"]}]}]})
    async def permission(*args):
        return None
    app=web.Application()
    setup_deepalpha(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
        json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
        web_search=SimpleNamespace(search=search,available=True),generate=model,authorize_model=permission)
    async with TestClient(TestServer(app)) as client:
        res=await client.post(PATH,json={"mode":"news","topic":"An unrelated public event","language":"en","account":ACCOUNT},headers=HEADERS)
        assert res.status==200
        result=await res.json()
        assert result["news"]["status"]=="covered"
        assert result["news"]["claims"][0]["sources"]==[1,2]
        assert "forecast" not in result and "market_quote" not in result
    assert calls==["An unrelated public event"]


def test_wrong_settlement_or_context_only_refuses_number():
    sources=evidence_rows({"results":EVIDENCE})
    for settlement in ({**MODEL["settlement"],"match":"different"},
                       {**MODEL["settlement"],"rule_excerpt":"An unrelated contract settles at noon."}):
        assert evaluated(json.dumps({**MODEL,"settlement":settlement}),sources)["yes"] is None
    assert evaluated(json.dumps({**MODEL,"arguments":[{**arg,"relation":"context"} for arg in MODEL["arguments"]]}),sources)["yes"] is None


def test_known_future_publications_cannot_enter_model_context():
    cutoff=datetime(2026,12,16,10,0,tzinfo=timezone.utc)
    rows=[{**EVIDENCE[0],"published_at":"2026-12-16T12:01:00+02:00"},
          {**EVIDENCE[1],"published_at":"2026-12-16T11:59:00+02:00"},
          {**EVIDENCE[0],"url":"https://other.org/2026/12/17/story","published_at":None}]
    assert [source["url"] for source in evidence_rows({"results":rows},cutoff)]==[EVIDENCE[1]["url"]]

def test_deadline_expiring_during_model_refuses_stale_result(monkeypatch):
    from desktop import deepalpha_forecast
    now=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    deadline=now+timedelta(minutes=2)
    pending=iter((now,now,deadline))
    class ControlledClock(datetime):
        @classmethod
        def now(cls,tz):
            return next(pending)
    monkeypatch.setattr(deepalpha_forecast,"datetime",ControlledClock)
    calls=[]
    async def check():
        async with TestClient(TestServer(app_with(EVIDENCE,calls))) as client:
            res=await client.post(PATH,json=payload(deadline=deadline.strftime("%Y-%m-%dT%H:%M")),
                headers={**HEADERS,"X-Fixture":"1"})
            assert res.status==422
            assert (await res.json())["error"]=="deepalpha_deadline"
    asyncio.run(check())
    assert calls==[QUESTION,"velia-flash"]


def test_search_preserves_intraday_cutoff_instead_of_hiding_future_date():
    from desktop.web_search import forecast_source_date
    now=datetime(2026,12,16,11,0,tzinfo=timezone.utc)
    publication=forecast_source_date({"publishedDate":"2026-12-16T14:30:00+03:00"},
        today=now.date(),retain_time=True,exclude_future=False)
    assert publication=="2026-12-16T11:30:00+00:00"
    assert evidence_rows({"results":[{**EVIDENCE[0],"published_at":publication}]},now)==[]


def test_same_source_material_and_exact_contract_skips_second_model_call(monkeypatch):
    from desktop import deepalpha_forecast
    tick=[10]
    monkeypatch.setattr(deepalpha_forecast,"monotonic",lambda:tick[0])
    calls=[]
    async def check():
        async with TestClient(TestServer(app_with(EVIDENCE,calls))) as client:
            headers={**HEADERS,"X-Fixture":"1"}
            initial=await client.post(PATH,json=payload(),headers=headers)
            assert initial.status==200
            record=await initial.json()
            token=record["evidence_token"]
            assert len(token)==64 and len(record["sources"][0]["revision"])==64
            tick[0]+=91
            again=await client.post(PATH,json=payload(previous_evidence=token,quote=67),headers=headers)
            assert again.status==200
            same=await again.json()
            assert same["unchanged"] and "forecast" not in same and same["market_quote"]==67
            assert calls==[QUESTION,"velia-flash",QUESTION]
            tick[0]+=91
            another=await client.post(PATH,json=payload(previous_evidence=token,
                url="https://polymarket.com/event/plain-event/different-market"),headers=headers)
            assert another.status==200
            doc=await another.json()
            assert "unchanged" not in doc and doc["evidence_token"]!=token
            assert calls[-2:]==[QUESTION,"velia-flash"]
    asyncio.run(check())


def test_official_feed_is_explicit_auth_scoped_and_does_not_call_forecast_services(monkeypatch):
    from services import velia_deepalpha_official_feed
    fetched=[]
    def feed(source):
        fetched.append(source)
        return {"source":source,"status":"available","leads":[{"url":"https://www.ecb.europa.eu/press/pr/date/test","title":"Official headline"}]}
    monkeypatch.setattr(velia_deepalpha_official_feed,"official_feed",feed)
    calls=[]
    async def check():
        base="/web-api/v1/deepalpha/official-feed/"
        async with TestClient(TestServer(app_with(EVIDENCE,calls))) as client:
            headers={**HEADERS,"X-Fixture":"1"}
            assert (await client.post(base+"ecb")).status==403
            assert (await client.post(base+"ecb",headers=HEADERS)).status==401
            assert (await client.post(base+"other",headers=headers)).status==404
            assert (await client.get(base+"ecb",headers=headers)).status==405
            assert not fetched
            res=await client.post(base+"ecb",headers=headers)
            assert res.status==200 and (await res.json())["leads"][0]["title"]=="Official headline"
    asyncio.run(check())
    assert fetched==["ecb"] and calls==[]


def test_countercheck_requires_a_grounded_direct_opposing_argument_and_qualitative_trigger():
    sources=evidence_rows({"results":EVIDENCE})
    valid=evaluated(json.dumps(MODEL),sources)["countercheck"]
    assert valid=={"source":2,"text":"Second factor","evidence":EVIDENCE[1]["snippet"],
                   "trigger":MODEL["countercheck"]["trigger"]}
    for patch in (
        {"countercheck":None},
        {"countercheck":{"argument":True,"trigger":valid["trigger"]}},
        {"countercheck":{"argument":1,"trigger":valid["trigger"]}},
        {"countercheck":{"argument":2,"trigger":"The probability drops to 12 percent."}},
        {"countercheck":{"argument":2,"trigger":"The outcome drops to 12% once announced."}},
        {"arguments":[MODEL["arguments"][0],{**MODEL["arguments"][1],"relation":"context"}]},
        {"arguments":[MODEL["arguments"][0],{**MODEL["arguments"][1],"evidence":"This quotation is invented for test."}]},
        {"yes":50,"range":{"low":40,"high":60}},
    ):
        assert "countercheck" not in evaluated(json.dumps({**MODEL,**patch}),sources)
