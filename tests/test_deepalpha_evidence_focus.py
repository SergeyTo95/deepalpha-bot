import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop.deepalpha_evidence_focus import evidence_focus, focused_query
from desktop.deepalpha_forecast import PATH, evidence_rows, setup_deepalpha, snapshot_revisions
from test_deepalpha_forecast import ORIGIN, HEADERS, payload
from test_deepalpha_named_outcomes import MODEL, CHOICES, RULES


@pytest.mark.parametrize("question,expected",[
    ("Снизит ли ФРС ставку на заседании 2027-01-21?", "fed"),
    ("ECB interest rate decision in January", "ecb"),
    ("Арсенал против Ливерпуля 2027-01-03: кто победит?", "soccer"),
    ("Кто победит на выборах президента?", "election"),
    ("What did the Fed say about football?", None),
    ("Will the ECB and Fed cut rates on the same day? European Central Bank interest rate", None),
    ("Will the stated event happen?", None),
])
def test_focused_query_keeps_the_original_question(question,expected):
    chosen=evidence_focus(question)
    assert (chosen.key if chosen else None)==expected
    assert focused_query(question,chosen).startswith(question)
    if chosen is None:
        assert focused_query(question,chosen)==question


def test_provider_limits_do_not_drop_any_question_terms():
    q="ECB interest rate " + "keepme "*50
    assert focused_query(q,evidence_focus(q))==q


def test_prioritizes_recent_issuer_before_reprint_but_not_spoofed_stale_or_future():
    now=datetime(2026,12,19,20,tzinfo=timezone.utc)
    q="FOMC interest rate decision in January"
    rows=[
        {"title":"Copy of the FOMC notice","url":"https://agency.example/post","snippet":
         "The FOMC confirmed that the next schedule will be published after the policy meeting this week.","published_at":"2026-12-19"},
        {"title":"FOMC schedule","url":"https://www.federalreserve.gov/calendar","snippet":
         "The FOMC confirmed that the next schedule will be published after the policy meeting this week.","published_at":"2026-12-19"},
        {"title":"New prediction about FOMC", "url":"https://federalreserve.gov.evil.test/calendar",
         "snippet":"Analysts mention a cut in another year with no dates.","published_at":"2026-12-19"},
        {"title":"Official inflation historical", "url":"https://www.bls.gov/archive",
         "snippet":"An older inflation release published many years ago.","published_at":"2018-01-01"},
        {"title":"Future announcement","url":"https://www.bea.gov/future",
         "snippet":"A future inflation release that should be excluded.","published_at":"2026-12-19T21:00:00Z"},
    ]
    observed=evidence_rows({"results":rows},now,focus=evidence_focus(q))
    assert [r["url"] for r in observed]==[rows[i]["url"] for i in (1,2,3)]
    assert [r["official_source"] for r in observed]==[True,False,False]
    prepared=dict(question=q,rules="The contract rules",url="",deadline="2027-01-21T20:00")
    assert snapshot_revisions(prepared,observed,evidence_focus(q))[0]!=snapshot_revisions(prepared,observed)[0]


def test_named_route_uses_one_search_only_and_keeps_rules_choices_quote_out_of_query():
    async def check():
        calls=[]
        q="Arsenal vs Liverpool in the Premier League"
        fixture = [
            {"title":"Team news: availability", "url":"https://premierleague.com/current",
             "published_at":datetime.now(timezone.utc).date().isoformat(),
             "snippet":"Команда C reports both starting defenders available for the official final."},
            {"title":"Two absences","url":"https://example.com/match",
             "published_at":datetime.now(timezone.utc).date().isoformat(),
             "snippet":"Команда B will be without both starting defenders for the official final."},
        ]
        async def session(req):return SimpleNamespace(user_id=42,access="private")
        async def search(query,*,scope):
            assert scope=="forecast" and query.startswith(q) and "starting lineups" in query
            assert RULES not in query and "Команда" not in query and "polymarket" not in query
            calls.append("search")
            return {"results":fixture}
        async def generate(model,messages,**kw):
            calls.append(model)
            data=json.loads(messages[1]["content"])
            assert "regulation time" in data["evidence_focus"]
            assert data["sources"][0]["official_source"] is True
            assert "quote" not in data and "url" not in data
            return json.dumps(MODEL)
        async def permission(*args):return None
        app=web.Application()
        setup_deepalpha(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
            json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
            web_search=SimpleNamespace(search=search,available=True),generate=generate,authorize_model=permission)
        async with TestClient(TestServer(app)) as client:
            res=await client.post(PATH,json=payload(question=q,rules=RULES,choices=CHOICES,quote=None),headers=HEADERS)
            body=await res.json()
            assert res.status==200 and body["sources"][0]["official_source"] is True
            assert body["named_forecast"]["comparison"]["alternative"]["label"]=="Команда B"
            assert calls==["search","velia-flash"]
    asyncio.run(check())
