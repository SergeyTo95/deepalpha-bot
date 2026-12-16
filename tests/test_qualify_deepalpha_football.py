from dataclasses import replace
from datetime import datetime, timedelta, timezone
from scripts.qualify_deepalpha_football import Match, qualification, timestamp
import pytest

START=datetime(2023,1,1,tzinfo=timezone.utc)
CUT=START+timedelta(days=98)

def fixture():
    return [
        Match("League A", START+timedelta(days=i,hours=12), START+timedelta(days=i,hours=14),
              a,b,hg,ag)
        for i in range(190)
        for a,b,hg,ag in (("A","B",2,0),("C","D",1,1),("E","F",0,1),("G","H",1,1))
    ]

def perfect(train):
    assert all(row.kickoff<CUT and row.known<CUT for row in train)
    return lambda row: {"A":(.88,.06,.06),"C":(.06,.88,.06),"E":(.06,.06,.88),"G":(.06,.88,.06)}[row.home]

def test_synthetic_can_never_qualify_for_publication():
    out=qualification(fixture(),CUT,synthetic=True,build_model=perfect)
    assert out["status"]=="synthetic_smoke_only" and not out["production_allowed"]
    assert out["log_loss_delta_week_block_interval_95"][1]<0

def test_leakage_excluded():
    rows=fixture()
    rows[0]=replace(rows[0],known=CUT)
    out=qualification(rows,CUT,build_model=perfect)
    assert out["excluded_pre_cutoff_results_learned_late"]==1
    assert out["status"]=="passes_holdout_gate_review_required"
    assert not out["production_allowed"]

def test_weak_model_or_missing_sample_not_qualified():
    assert qualification(fixture(),CUT,build_model=lambda _:lambda row:(.90,.05,.05))["status"]=="does_not_beat_baseline"
    assert qualification(fixture()[:100],CUT,build_model=perfect)["status"]=="insufficient_history"

def test_unseen_teams_refuse_instead_of_cherry_picking():
    rows=fixture()
    rows[-1]=replace(rows[-1],away="Promoted")
    out=qualification(rows,CUT,build_model=perfect)
    assert out["status"]=="coverage_partial_baseline_fallback"
    assert out["baseline_fallback_matches"]==1
    assert out["model_covered_matches"]+out["baseline_fallback_matches"]==out["test_matches"]

def test_invalid_model_probabilities_fail_closed():
    with pytest.raises(ValueError,match="invalid 1X2"):
        qualification(fixture(),CUT,build_model=lambda _:lambda row:(.5,.5,.5))

def test_utc_required():
    with pytest.raises(ValueError,match="explicit UTC"):
        timestamp("2026-01-01")
