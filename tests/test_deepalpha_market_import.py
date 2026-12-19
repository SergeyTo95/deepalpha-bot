import asyncio
from datetime import datetime, timezone
from hashlib import sha256
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop import deepalpha_market_import as imp
from desktop.deepalpha_indexed_links import canonical_polymarket_link

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
END = "2027-01-01T02:00:00Z"
EVENT = "https://polymarket.com/event/match"
LINK = canonical_polymarket_link(EVENT)
GROUP = "0x" + "a"*64
RULE = "This market resolves YES if this named team wins subject to the event rules."


def entry(i, **changes):
    return {
        "id": str(i), "slug": f"team-{i}", "question": f"Will Team {i} win this match?",
        "description": RULE, "outcomes": '["Yes","No"]', "groupItemTitle": f"Team {i}",
        "negRisk": True, "negRiskMarketID": GROUP,
        "active": True, "closed": False, "endDate": END, **changes,
    }


def event(*rows, **changes):
    return {"id": "100", "slug": "match", "title": "Who will win this match?",
            "active": True, "closed": False, "negRisk": True, "negRiskAugmented": False,
            "negRiskMarketID": GROUP, "markets": list(rows), **changes}


def test_named_six_keep_all_rules_and_no_prices():
    payload = event(*(entry(i, description=RULE + f" Exact condition {i}.", outcomePrices='["0.99","0.01"]') for i in range(1,7)))
    rows = imp.source_records(LINK, payload)
    notes = imp.clarification_map(rows, [{"marketId":1,"id":55,"content":"Regulation time only.","state":"success"}])
    group = imp.exclusive_group(LINK, payload, rows, notes, NOW)
    assert group["choices"] == [f"Team {i}" for i in range(1,7)]
    assert group["deadline"] == "2027-01-01T02:00Z"
    assert all(row["description"] in group["rules"] for row in rows)
    assert "Regulation time only." in group["rules"]
    assert "0.99" not in str(group)
    assert group["url"] == EVENT


@pytest.mark.parametrize("changes", [
    {"negRiskAugmented": True},
    {"negRiskAugmented": None},
    {"negRisk": False},
    {"moduleType": "directional"},
    {"negRiskMarketID": ""},
])
def test_ambiguous_event_never_grouped(changes):
    payload = event(entry(1), entry(2), **changes)
    assert imp.exclusive_group(LINK,payload,payload["markets"],{"1":[],"2":[]},NOW) is None


@pytest.mark.parametrize("changes", [
    {"groupItemTitle":"Ｔｅａｍ １"}, {"groupItemTitle":"Placeholder 2"}, {"groupItemTitle":"Yes"},
    {"negRiskMarketID":"0x"+"b"*64}, {"closed":True}, {"umaResolutionStatus":"proposed"},
    {"endDate":"2027-01-01"}, {"outcomes":'["Over","Under"]'},
])
def test_cannot_drop_or_group_uncertain_children(changes):
    payload = event(entry(1), entry(2, **changes))
    assert imp.exclusive_group(LINK,payload,payload["markets"],{"1":[],"2":[]},NOW) is None


def test_exact_match_never_falls_back_to_nearby_slug():
    chosen = canonical_polymarket_link(EVENT+"?marketSlug=team-2")
    rows = imp.source_records(chosen,event(entry(1),entry(2)))
    assert [x["id"] for x in rows] == ["2"]
    for payload in (event(entry(1)),event(entry(2),slug="wrong"), event(entry(2),entry(2))):
        with pytest.raises(imp.ImportUnavailable):
            imp.source_records(chosen,payload)


def test_single_named_and_undated_rules_are_not_invented():
    market = imp.candidate(LINK, entry(1,outcomes=["Arsenal","Liverpool","Draw"],endDate="2027-01-01"),
                           {"1":[]}, NOW)
    assert market["choices"] == ["Arsenal","Liverpool","Draw"]
    assert market["deadline"] is None
    assert imp.candidate(LINK, entry(1,description=""),{"1":[]},NOW) is None


def test_truncation_or_unmatched_clarifications_are_not_confirmed():
    with pytest.raises(imp.ImportUnavailable):
        imp.clarification_map([entry(1)], [{"marketId":2,"id":42,"content":"Other rules.","state":"success"}])
    assert imp.candidate(LINK,entry(1),{"1":["a"*1580]},NOW) is None


def test_mixed_event_requests_only_gamma_rules_even_when_just_one_supported(monkeypatch):
    calls = []
    async def gamma(_session,path,*,params=None):
        calls.append((path,params))
        if path == "/events/slug/match":
            return event(entry(1), entry(2,description=""), negRisk=False)
        assert path == "/market-clarifications"
        return []
    monkeypatch.setattr(imp,"gamma_json",gamma)
    rows, pick = asyncio.run(imp.import_market(LINK))
    assert pick and len(rows) == 1 and rows[0]["url"] == EVENT+"/team-1"
    assert calls == [("/events/slug/match",None),
                     ("/market-clarifications",[("market_id","1"),("market_id","2"),("limit","100")])]


@pytest.mark.parametrize("enabled", [True,False])
def test_api_rejects_bad_origin_account_url_and_abuse(enabled):
    async def go():
        origin = "https://velyoncore.ai"
        account = sha256((origin+":42").encode()).hexdigest()[:24]
        received = []
        async def importer(link):
            received.append(link)
            return [{"question":"Known market"}], False
        async def session_for(request):
            return SimpleNamespace(user_id=42) if request.headers.get("X-Login") else None
        app = web.Application()
        imp.setup_market_import(app, session_for=session_for,
            same_origin=lambda req:req.headers.get("Origin")==origin,
            json_response=lambda obj,status:web.json_response(obj,status=status),
            origin=origin,importer=importer,enabled=enabled)
        headers = {"Origin":origin,"X-Login":"yes"}
        async with TestClient(TestServer(app)) as client:
            body = {"url":EVENT,"account":account}
            assert (await client.post(imp.PATH,json=body)).status == 403
            assert (await client.post(imp.PATH,json=body,headers={"Origin":origin})).status == 401
            if not enabled:
                assert (await client.post(imp.PATH,json=body,headers=headers)).status == 503
                assert not received
                return
            assert (await client.post(imp.PATH,json={**body,"account":"other"},headers=headers)).status == 409
            assert (await client.post(imp.PATH,json={**body,"url":"https://bad.example/event/match"},headers=headers)).status == 422
            assert (await client.post(imp.PATH,data=b"x"*2049,headers=headers)).status == 413
            result = await client.post(imp.PATH,json={**body,"url":EVENT+"?tracking=private"},headers=headers)
            assert result.status == 200 and not (await result.json())["selection_required"]
            assert len(received)==1 and received[0]["url"]==EVENT
            assert (await client.post(imp.PATH,json=body,headers=headers)).status == 429
    asyncio.run(go())


def test_augmented_event_can_select_a_specific_contract_without_trimming_the_group():
    rows = [entry(i, active=i<62, manualActivation=i>=62) for i in range(1,129)]
    payload = event(*rows, negRiskAugmented=True)
    assert len(imp.source_records(LINK, payload)) == 128
    assert imp.exclusive_group(LINK,payload,rows,{},NOW) is None
    chosen = canonical_polymarket_link(EVENT+"/team-41")
    assert imp.source_records(chosen, payload)[0]["id"] == "41"


def test_closed_pilot_allows_only_configured_tester(monkeypatch):
    monkeypatch.setenv("VELIA_POLYMARKET_LINK_IMPORT","pilot")
    monkeypatch.setenv("VELIA_POLYMARKET_LINK_IMPORT_TESTER_IDS"," 42, junk, 0")
    async def go():
        origin="https://velyoncore.ai"
        calls=[]
        async def session_for(req):
            return SimpleNamespace(user_id=int(req.headers["X-QA-User"]))
        async def importer(link):
            calls.append(link["event_slug"])
            return [{"question":"Known market"}], False
        app=web.Application()
        imp.setup_market_import(app,session_for=session_for,same_origin=lambda req:req.headers.get("Origin")==origin,
            json_response=lambda obj,status:web.json_response(obj,status=status),
            origin=origin,importer=importer)
        async with TestClient(TestServer(app)) as client:
            async def test_user(user):
                return await client.post(imp.PATH,json={"url":EVENT,"account":sha256((origin+f":{user}").encode()).hexdigest()[:24]},
                    headers={"Origin":origin,"X-QA-User":str(user)})
            assert (await test_user(77)).status==503
            assert not calls
            assert (await test_user(42)).status==200
            assert calls==["match"]
    asyncio.run(go())


def test_pilot_profile_code_is_verified_against_authenticated_owner(monkeypatch):
    origin="https://velyoncore.ai"
    def code(uid):
        return sha256((origin+f":{uid}").encode()).hexdigest()[:24]
    monkeypatch.setenv("VELIA_POLYMARKET_LINK_IMPORT","pilot")
    monkeypatch.delenv("VELIA_POLYMARKET_LINK_IMPORT_TESTER_IDS",raising=False)
    monkeypatch.setenv("VELIA_POLYMARKET_LINK_IMPORT_TESTER_ACCOUNTS",f" bad, {code(42).upper()}")
    async def go():
        calls=[]
        async def session_for(req):
            return SimpleNamespace(user_id=int(req.headers["X-QA-User"])) if "X-QA-User" in req.headers else None
        async def importer(link):
            calls.append(link["event_slug"])
            return [{"question":"Known market"}], False
        app=web.Application()
        imp.setup_market_import(app,session_for=session_for,same_origin=lambda req:req.headers.get("Origin")==origin,
            json_response=lambda obj,status:web.json_response(obj,status=status),
            origin=origin,importer=importer)
        async with TestClient(TestServer(app)) as client:
            async def test_user(user,account):
                headers={"Origin":origin}
                if user is not None:
                    headers["X-QA-User"]=str(user)
                return await client.post(imp.PATH,json={"url":EVENT,"account":account},headers=headers)
            assert (await test_user(None,code(42))).status==401
            assert (await test_user(77,code(42))).status==503
            assert (await test_user(42,code(77))).status==409
            assert not calls
            assert (await test_user(42,code(42))).status==200
            assert calls==["match"]
    asyncio.run(go())
