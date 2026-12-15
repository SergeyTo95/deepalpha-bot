import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from services import velia_deepalpha_risk as risk

DAY = risk.DAY_MS
BOUNDARY = 20500 * DAY


def candles(days, boundary, step=1):
    start = boundary - (days + 1) * DAY
    return [[t, str(100 + idx * step), str(100 + idx * step), str(100 + idx * step),
             str(100 + idx * step), "1000", t + DAY - 1]
            for idx, t in enumerate(range(start, boundary, DAY))]


def test_metrics_and_bars(monkeypatch):
    def fetch(url, *, params, timeout):
        assert url == risk.MARKET and timeout == 7
        assert params["interval"] == "1d" and params["endTime"] == BOUNDARY - 1
        return json.dumps(candles(30, BOUNDARY, 1 if params["symbol"] == "BTCUSDT" else -1))
    monkeypatch.setattr(risk, "_fetch", fetch)
    monkeypatch.setattr(risk.time, "time_ns", lambda: BOUNDARY * 1_000_000)
    report = risk.compute(("BTC", "ETH"), 30)
    assert report["close_times"][-1] == BOUNDARY // 1000
    assert report["metrics"][0]["return_pct"] == 30
    assert report["metrics"][1]["max_drawdown_pct"] == -30
    assert report["correlation"] > .95  # Returns shift with both series' changing bases.
    assert [series[0] for series in report["indexed_close"]] == [100, 100]
    assert risk.stats([100, 120, 90, 98])[1]["max_drawdown_pct"] == -25
    assert report["sources"][1]["url"].startswith(risk.MARKET)


@pytest.mark.parametrize("mutator", [
    lambda rows: rows.pop(), lambda rows: rows.reverse(),
    lambda rows: rows[1].__setitem__(4, "NaN"),
    lambda rows: rows[-1].__setitem__(6, BOUNDARY),
    lambda rows: rows[1].__setitem__(4, True),
])
def test_reject_invalid_bars(mutator):
    rows = candles(30, BOUNDARY)
    mutator(rows)
    with pytest.raises(ValueError):
        risk.closed_prices(rows, 30, BOUNDARY)


@pytest.mark.parametrize("data", [
    {"days": True}, {"assets": ["BTC", "BTC"]}, {"assets": [["BTC"],"ETH"]},
    {"assets": ["BTC", "https://example.com"]}, {"accept_tokens": True}, {"price":0},
])
def test_reject_tampering(data):
    with pytest.raises(risk.Error):
        risk.validate({"assets": ["BTC","ETH"], "days": 30, "accept_tokens": 3, **data})


@pytest.fixture
def db(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL not configured")
    import psycopg2
    schema = "da_risk_" + uuid4().hex
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("CREATE SCHEMA " + schema)
    def connect():
        return psycopg2.connect(dsn, options=f"-c search_path={schema}")
    monkeypatch.setattr(risk.projects, "get_connection", connect)
    monkeypatch.setenv("VELIA_DEEPALPHA_RISK_PRICE_TOKENS", "3")
    with risk.projects.transaction() as cur:
        cur.execute("CREATE TABLE users (user_id BIGINT PRIMARY KEY, token_balance BIGINT)")
        cur.execute("INSERT INTO users VALUES (1,9),(2,2),(3,9)")
    risk.ensure_tables()
    try:
        yield
    finally:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA " + schema + " CASCADE")
        conn.close()


INPUT = {"assets":["BTC","ETH"], "days":30,"accept_tokens":3}


def err(fn, status):
    with pytest.raises(risk.Error) as e:
        fn()
    assert e.value.status == status
    return e.value.code


def test_balance_and_replay(db, monkeypatch):
    calls = []
    monkeypatch.setattr(risk, "compute", lambda *a: calls.append(a) or {"report":"done"})
    assert err(lambda: risk.create(2, "risk-key-1", INPUT), 402) == "deepalpha_insufficient_tokens"
    assert err(lambda: risk.create(1, "risk-key-1", {**INPUT, "accept_tokens":1}), 409) == "deepalpha_price_changed"
    receipt = risk.create(1, "risk-key-1", INPUT)
    monkeypatch.setenv("VELIA_DEEPALPHA_RISK_PRICE_TOKENS", "5")
    assert risk.create(1, "risk-key-1", INPUT) == receipt
    assert len(calls) == 1 and receipt["tokens_charged"] == 3
    assert risk.status(1)["balance_tokens"] == 6
    assert risk.history(1) == [receipt] and risk.history(2) == []
    assert err(lambda: risk.create(1, "risk-key-1", {**INPUT,"days":90}), 409) == "idempotency_conflict"


def test_concurrent_and_no_charge_on_missing_data(db, monkeypatch):
    entered, release = Event(), Event()
    def compute(*args):
        entered.set()
        assert release.wait(5)
        raise ValueError("missing_bars")
    monkeypatch.setattr(risk,"compute",compute)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(err, lambda: risk.create(1,"same-key-1",INPUT), 422)
        assert entered.wait(5)
        try:
            assert err(lambda: risk.create(1,"same-key-1",INPUT),409) == "deepalpha_in_progress"
            assert err(lambda: risk.create(1,"other-key-2",INPUT),409) == "deepalpha_in_progress"
        finally:
            release.set()
        assert future.result() == "deepalpha_market_unavailable"
    assert risk.status(1)["balance_tokens"] == 9 and risk.history(1) == []
    assert err(lambda: risk.create(1,"same-key-1",INPUT),422) == "deepalpha_report_not_completed"


def test_no_second_charge_when_another_product_spends_balance(db, monkeypatch):
    def compute(*a):
        with risk.projects.transaction() as cur:
            cur.execute("UPDATE users SET token_balance=2 WHERE user_id=1")
        return {"report": "would succeed"}
    monkeypatch.setattr(risk,"compute",compute)
    err(lambda: risk.create(1,"risk-key-2",INPUT),402)
    assert risk.status(1)["balance_tokens"] == 2 and risk.history(1) == []


def test_receipt_write_failure_rolls_back_debit(db, monkeypatch):
    with risk.projects.transaction() as cur:
        cur.execute("""ALTER TABLE velia_deepalpha_risk_runs ADD CHECK (report IS NULL)""")
    monkeypatch.setattr(risk,"compute",lambda *a: {"report": "would succeed"})
    import psycopg2
    with pytest.raises(psycopg2.errors.CheckViolation):
        risk.create(1,"risk-key-3",INPUT)
    assert risk.status(1)["balance_tokens"] == 9 and risk.history(1) == []


def test_http_gateway_to_authority(db, monkeypatch):
    import asyncio
    import hashlib
    from types import SimpleNamespace
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from desktop.feature_routes import setup_feature_routes
    from services import velia_project_runtime
    import velia_project_routes as routes

    monkeypatch.setattr(velia_project_runtime, "install", lambda chat: None)
    monkeypatch.setattr(routes, "_mobile_api_available", lambda: True)
    monkeypatch.setattr(routes, "_require_mobile_auth", lambda r: {"user_id":1} if r.headers.get("Authorization") == "Bearer example" else None)
    monkeypatch.setattr(risk, "compute", lambda *a: {"report": "valid"})
    async def run():
        auth_app = web.Application()
        routes.setup_velia_project_routes(auth_app)
        async with TestClient(TestServer(auth_app)) as auth:
            async def session(req):
                return SimpleNamespace(user_id=1, access="example") if req.headers.get("X-Session") == "fixture" else None
            async def upstream(method, path, *, token, data, idempotency_key=None):
                headers = {"Authorization": "Bearer " + token}
                if idempotency_key:
                    headers["Idempotency-Key"] = idempotency_key
                res = await auth.request(method, path, headers=headers, json=data)
                return res.status, await res.json()
            origin = "https://velia.example"
            account = hashlib.sha256((origin + ":1").encode()).hexdigest()[:24]
            app = web.Application()
            setup_feature_routes(app, session_for=session, same_origin=lambda r:r.headers.get("Origin")==origin,
                upstream=upstream, json_response=lambda data,status=200:web.json_response(data,status=status),origin=origin)
            async with TestClient(TestServer(app)) as client:
                path = "/web-api/v1/features/deepalpha/risk/reports"
                body = {**INPUT,"account":account}
                headers = {"Origin":origin,"X-Session":"fixture","Idempotency-Key":"web-test-run"}
                assert (await client.get(path)).status == 401
                assert (await client.post(path,json=body,headers={**headers,"Origin":"https://other.example"})).status == 403
                assert (await client.post(path,json={**body,"account":"wrong"},headers=headers)).status == 409
                first = await client.post(path,json=body,headers=headers)
                assert first.status == 200
                saved = (await first.json())["receipt"]
                less = await client.get("/web-api/v1/features/deepalpha/risk/status",headers=headers)
                assert (await less.json())["balance_tokens"] == 6
                replay = await client.post(path,json=body,headers=headers)
                assert (await replay.json())["receipt"] == saved
                history = await client.get(path,headers=headers)
                assert (await history.json())["reports"] == [saved]
                assert (await client.post(path+"/some-other-endpoint",json=body,headers=headers)).status == 404
    asyncio.run(run())


def test_disagreeing_second_source_refuses_report_without_debit(db, monkeypatch):
    calls = []
    def fetch(url, *, params, timeout):
        calls.append(url)
        if url == risk.MARKET:
            rows = candles(30, BOUNDARY)
            rows[-1][1:5] = ["220"]*4
            return json.dumps(rows)
        assert params["category"] == "spot" and params["symbol"] == "BTCUSDT"
        return json.dumps({"retCode":0,"result":{"category":"spot","symbol":"BTCUSDT","list":[
            [str(BOUNDARY - risk.DAY_MS),"124","131","122","129","1","129"]]}})
    monkeypatch.setattr(risk, "_fetch", fetch)
    monkeypatch.setattr(risk.time, "time_ns", lambda: BOUNDARY * 1_000_000)
    assert err(lambda: risk.create(1, "disagreement-key1", INPUT),422) == "deepalpha_market_disagreement"
    assert calls == [risk.MARKET,risk.data_quality.SECONDARY_URL]
    assert risk.status(1)["balance_tokens"] == 9 and risk.history(1) == []


def test_portfolio_route_returns_analysis_without_debit(db, monkeypatch):
    import asyncio
    from datetime import date, timedelta
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    import velia_project_routes as routes
    from services import velia_project_runtime
    monkeypatch.setattr(velia_project_runtime, "install", lambda chat: None)
    monkeypatch.setattr(routes, "_mobile_api_available", lambda:True)
    monkeypatch.setattr(routes, "_require_mobile_auth", lambda r: {"user_id":1} if r.headers.get("Authorization") else None)
    data = {"assets":["BTC","ETH","SOL"],"same_quote":True,"weights":[.5,.3,.2],"fee_bps":10,
            "dates":[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(151)],
            "prices":[[100+i*.2+(i%3), 60+i*.1+(i%7)*.2,20+i*.03+(i%4)*.1] for i in range(151)]}
    async def test():
        app=web.Application()
        routes.setup_velia_project_routes(app)
        async with TestClient(TestServer(app)) as client:
            route="/mobile-api/v1/deepalpha/portfolio/evaluate"
            headers={"Authorization":"fixture"}
            assert (await client.post(route,json=data)).status==401
            assert (await client.post(route,json={**data,"same_quote":False},headers=headers)).status==400
            assert (await client.post(route,json={**data,"weights":[.2,.3,.2]},headers=headers)).status==422
            r=await client.post(route,json=data,headers=headers)
            assert r.status==200
            payload=(await r.json())["analysis"]
            assert [x["asset"] for x in payload["risk_contributions"]]==data["assets"]
            assert payload["holdout_days"]>=30
            assert risk.status(1)["balance_tokens"]==9 and risk.history(1)==[]
    asyncio.run(test())
