import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.deepalpha_forecast import PATH, request_data, report, setup_deepalpha

ORIGIN="https://velyoncore.ai"
HEADERS={"Origin":ORIGIN}
ACCOUNT=hashlib.sha256((ORIGIN+":42").encode()).hexdigest()[:24]
EVIDENCE=[{"title":"Public source A","snippet":"Evidence for","url":"https://example.com/article"},
          {"title":"Public source B","snippet":"Evidence against","url":"https://example.net/article"}]
MODEL={"yes":62,"summary":"Some support","uncertainty":"The decision is pending","arguments":[
    {"side":"yes","text":"First factor","source":1},{"side":"no","text":"Second factor","source":2}]}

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
    refused=report(json.dumps({**MODEL,"arguments":[MODEL["arguments"][0]]}),EVIDENCE)
    assert refused["yes"] is None and refused["summary"]==""
    assert report(json.dumps(MODEL),EVIDENCE)["yes"]==62

def app_with(rows, calls):
    async def session(request):
        return SimpleNamespace(user_id=42,access="private") if "X-Fixture" in request.headers else None
    async def search(q):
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
        assert body["forecast"]["yes"]==62 and body["market_quote"]==57
        assert len(body["sources"])==2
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
