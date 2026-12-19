import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from desktop.deepalpha_forecast import PATH, choice_report, evidence_rows, request_data, setup_deepalpha
from test_deepalpha_forecast import ORIGIN, STAMP, payload

RULES="Only one listed team wins the official tournament final."
CHOICES=["Команда A","Команда B","Команда C","Команда D","Команда E","Другой"]
EVIDENCE=[{"title":"First report", "url":"https://example.com/team-news","published_at":STAMP,
           "snippet":"Команда C reports both starting defenders available for the official final."},
          {"title":"Second report", "url":"https://example.net/final","published_at":STAMP,
           "snippet":"Команда B will be without both starting defenders for the official final."}]
MODEL={"status":"leading","choice":3,"rule_excerpt":RULES,
    "arguments":[{"source":i,"evidence":row["snippet"],"text":f"Reason {i}"} for i,row in enumerate(EVIDENCE,1)],
    "comparison":{"alternative":2,"lead_source":1,"alternative_source":2,
                  "difference":"The leading team has its starters, while its closest rival is missing both."},
    "missing":None,"uncertainty":"The official schedule might change."}

def assess(model=MODEL, evidence=EVIDENCE):
    now=datetime.now(timezone.utc)
    return choice_report(json.dumps(model),evidence_rows({"results":evidence},now),
        {"choices":CHOICES,"rules":RULES},now,now+timedelta(days=5))

def test_the_exact_named_choice_is_selected_not_yes_or_no():
    assert assess()["choice"]=={"id":3,"label":"Команда C"}
    assert assess()["comparison"]["alternative"]=={"id":2,"label":"Команда B"}
    assert assess()["arguments"][1]["evidence"]==EVIDENCE[1]["snippet"]

@pytest.mark.parametrize("change", [
    {"choice":7},{"choice":True},{"status":"too_close"},{"status":"conflicting_evidence"},
    {"rule_excerpt":"Winner twice, no matching rule."},
    {"arguments":[MODEL["arguments"][0]]*2},
    {"arguments":[MODEL["arguments"][0],{**MODEL["arguments"][1],"evidence":"Made-up supporting quote"}]},
])
def test_no_invented_unsupported_or_too_close_choice(change):
    assert assess({**MODEL,**change})["choice"] is None

def test_stale_sources_fail_closed():
    result=assess(evidence=[EVIDENCE[0],{**EVIDENCE[1],"published_at":"2001-01-01"}])
    assert result["choice"] is None and result["missing"]=="current_evidence"

@pytest.mark.parametrize("patch",[{"choices":["A","Ａ"]},{"choices":["Yes","B"]},
    {"choices":["A","B\nC"]},{"choices":["A"]},{"choices":CHOICES,"quote":60},
    {"choices":CHOICES,"previous_evidence":"f"*64}])
def test_invalid_cases_and_binary_values_cannot_leak_into_named_request(patch):
    with pytest.raises(ValueError):
        request_data(payload(**({"quote":None}|patch)),datetime.now(timezone.utc))

def test_named_forecast_reuses_one_search_and_model_call():
    async def check():
        ran=[]
        async def session(req):return SimpleNamespace(user_id=42,access="private")
        async def search(q,*,scope):
            assert scope=="forecast" and q=="Who will win the tournament?"
            ran.append(q)
            return {"results":EVIDENCE}
        async def generate(model,messages,**kw):
            d=json.loads(messages[1]["content"])
            assert "quote" not in d and "url" not in d and len(d["choices"])==6
            ran.append(model)
            return json.dumps(MODEL)
        async def permission(*args):return None
        app=web.Application()
        setup_deepalpha(app,session_for=session,same_origin=lambda r:r.headers.get("Origin")==ORIGIN,
            json_response=lambda value,status:web.json_response(value,status=status),origin=ORIGIN,
            web_search=SimpleNamespace(search=search,available=True),generate=generate,authorize_model=permission)
        data=payload(question="Who will win the tournament?",rules=RULES,choices=CHOICES,quote=None)
        async with TestClient(TestServer(app)) as client:
            res=await client.post(PATH,json=data,headers={"Origin":ORIGIN})
            result=await res.json()
            assert res.status==200 and "forecast" not in result and "market_quote" not in result
            assert result["named_forecast"]["choice"]["label"]=="Команда C"
        assert ran==["Who will win the tournament?","velia-flash"]
    asyncio.run(check())


@pytest.mark.parametrize("change", [
    {"comparison":None},
    {"comparison":{**MODEL["comparison"],"alternative":3}},
    {"comparison":{**MODEL["comparison"],"alternative":7}},
    {"comparison":{**MODEL["comparison"],"alternative":1}},
    {"comparison":{**MODEL["comparison"],"lead_source":2,"alternative_source":1}},
    {"comparison":{**MODEL["comparison"],"lead_source":2}},
    {"comparison":{**MODEL["comparison"],"difference":"It now has a 95% chance of winning."}},
    {"comparison":{**MODEL["comparison"],"difference":"A very high probability of winning."}},
])
def test_a_leader_needs_a_named_direct_sourced_comparison(change):
    assert assess({**MODEL,**change})["choice"] is None


def test_abstention_explains_the_gap_without_releasing_generated_prose():
    result=assess({**MODEL,"status":"too_close","missing":"direct_comparison"})
    assert result=={"status":"too_close","choice":None,"arguments":[],"comparison":None,
                    "missing":"direct_comparison","uncertainty":""}


def test_name_match_does_not_use_prefix_inside_other_teams():
    from desktop.deepalpha_forecast import option_mentioned
    assert option_mentioned("Команда C","Команда C reports two absences.")
    assert not option_mentioned("Команда C","Команда City reports two absences.")
    assert not option_mentioned("C","Completely unrelated")
    assert not option_mentioned("25","There were 25 participants")
