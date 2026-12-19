import json
from copy import deepcopy

import pytest

from desktop.deepalpha_replay import compare, prepare, validate_answer
from test_deepalpha_eval_strict import FREEZE, NOW, fixture


def packet():
    def source(host, text):
        return dict(url=f"https://{host}/preview", title="Match updates", snippet=text,
                    available_at="2026-12-15T10:00:00Z", captured_at="2026-12-15T11:20:00Z")
    return dict(question="Will North City beat South Rovers?",
        rules="Yes if North City wins in 90 minutes including stoppage time.",
        freeze_at=FREEZE, deadline="2026-12-16T12:00:00Z", language="English",
        required_entities=[["North City", "Север Сити"], ["South Rovers"]],
        sources=[source("first.example.org", "North City striker returned to training ahead of the South Rovers match."),
                 source("second.example.net", "South Rovers confirmed the captain will miss the visit to North City."),
                 source("irrelevant.example.com", "South Rovers have an injury but play East North Citytown next.")])

def test_prepare_uses_archived_relevant_evidence_not_quote_or_url():
    payload = packet()
    payload["sources"] += [
        {**payload["sources"][0], "snippet": "North City and South Rovers trade at 66¢."},
        {**payload["sources"][1], "captured_at": "2026-12-15T12:00:01Z"},
    ]
    messages, evidence = prepare(payload)
    context = json.loads(messages[1]["content"])
    assert len(evidence) == len(context["sources"]) == 2
    assert set(context) == {"question","rules","deadline","language","as_of","sources"}
    assert "first.example.org" not in messages[1]["content"]
    assert "Citytown" not in messages[1]["content"]
    assert "66" not in messages[1]["content"]
    assert not prepare({**payload, "sources":payload["sources"][2:]})


def test_extra_fields_and_price_in_contract_rejected():
    with pytest.raises(ValueError):
        prepare({**packet(), "market": .65})
    with pytest.raises(ValueError):
        prepare({**packet(), "question": "Will North City beat South Rovers at 65％?"})


def test_keeps_exact_settlement_validator():
    payload = packet()
    result = validate_answer(payload, json.dumps({
        "status":"estimated","settlement":{"match":"exact","question_excerpt":"An unrelated market question",
        "rule_excerpt":"also not an exact quote"},"yes":65,"range":{"low":50,"high":80},
        "summary":"Fixture","uncertainty":"Fixture","arguments":[],
    }))
    assert result["status"] != "estimated" and result["yes"] is None


def inputs(n=32):
    manifest, rows = fixture(n)
    for row in rows:
        row["current"] = {**row["candidate"], "probability": .55 if row["resolution"]["outcome"] else .45}
    return manifest, rows


def test_three_way_scores_are_same_cohort_and_deterministic():
    manifest, rows = inputs()
    r = compare(manifest, rows, as_of=NOW)
    assert r["all_three_scored"] == 32
    assert r["paired_brier"] == {"candidate":.04, "current":.2025, "market":.25}
    assert r["paired_delta_ci_candidate_minus_current"] == [-.1625, -.1625]
    assert r["paired_delta_ci_candidate_minus_market"] == [-.21, -.21]
    assert r["release_decision"] == "manual_only"
    assert r == compare(manifest, list(reversed(rows)), as_of=NOW)


def test_no_cherry_picking_when_candidate_abstains_or_market_missing():
    manifest, rows = inputs(3)
    rows[0]["candidate"] = None
    rows[1]["market"] = None
    r = compare(manifest, rows, as_of=NOW)
    assert r["all_three_scored"] == 1
    assert r["market_fallback_scored"] == 2
    assert not r["market_fallback_all_resolved_covered"]
    assert r["market_fallback_brier"]["candidate"] == .145
    with pytest.raises(ValueError):
        compare(manifest, rows[1:], as_of=NOW)


def test_both_forecasters_and_quote_respect_freeze_and_identity():
    manifest, rows = inputs(3)
    for who in ("current", "candidate", "market"):
        copy = deepcopy(rows)
        copy[2][who]["observed_at"] = "2026-12-15T12:00:01Z"
        with pytest.raises(ValueError):
            compare(manifest, copy, as_of=NOW)
        copy = deepcopy(rows)
        copy[2][who]["contract_id"] = "wrong"
        with pytest.raises(ValueError):
            compare(manifest, copy, as_of=NOW)
