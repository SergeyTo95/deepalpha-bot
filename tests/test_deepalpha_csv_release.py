import asyncio
import hashlib
from datetime import date, timedelta
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest
from desktop.deepalpha_csv import analyze
from desktop.feature_routes import setup_feature_routes


def data(n=201):
    return {"mode":"pair","same_quote":True,"days":180,"assets":["BTC","ETH"],
            "dates":[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(n)],
            "prices":[[100+i%21+i*.2,50+i%10+i*.15] for i in range(n)]}

def test_pair_stress_from_input_only():
    report = analyze(data())
    assert report["source"] == "user_csv" and report["days"] == 180
    assert report["stress"]["block_scenario"]["status"] == "available"
    assert all(x[0] == 100 and len(x)==181 for x in report["indexed_close"])
    assert len(report["close_times"]) == 181

@pytest.mark.parametrize("change",[{"same_quote":False},{"days":365},
                                  {"prices":[[0,1]]*201},{"wallet":"forbidden"}])
def test_invalid_snapshot(change):
    with pytest.raises(ValueError):
        analyze({**data(),**change})

def test_gateway_is_authenticated_account_bound_and_never_calls_upstream():
    origin = "https://velia.example"
    account=hashlib.sha256((origin+":4").encode()).hexdigest()[:24]
    route = "/web-api/v1/features/deepalpha/csv/analyze"
    async def run():
        async def session(request):
            return SimpleNamespace(user_id=4,access="dummy") if request.headers.get("X-Session") else None
        async def forbidden(*args, **kwargs):
            pytest.fail("CSV analysis must not fetch external data or use billing")
        app=web.Application()
        setup_feature_routes(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==origin,
            upstream=forbidden,json_response=lambda v,s=200:web.json_response(v,status=s),origin=origin)
        async with TestClient(TestServer(app)) as client:
            context={"Origin":origin,"X-Session":"fixture"}
            assert (await client.post(route,json=data(),headers={"Origin":origin})).status==401
            assert (await client.post(route,json=data(),headers={"Origin":"https://foreign.example","X-Session":"fixture"})).status==403
            assert (await client.post(route,json={**data(),"account":"wrong"},headers=context)).status==409
            r=await client.post(route,json={**data(),"account":account},headers=context)
            assert r.status==200 and (await r.json())["analysis"]["days"]==180
            portfolio=data();portfolio.update(mode="portfolio",weights=[.5,.3,.2],assets=["BTC","ETH","SOL"])
            del portfolio["days"]
            for i,row in enumerate(portfolio["prices"]):row.append(25+i%15+i*.2)
            r=await client.post(route,json={**portfolio,"account":account},headers=context)
            assert r.status==200 and len((await r.json())["analysis"]["risk_contributions"])==3
            assert (await client.get("/web-api/v1/features/deepalpha/risk/status",headers=context)).status==404
    asyncio.run(run())
