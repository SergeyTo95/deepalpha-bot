from datetime import date
import pytest

from desktop.deepalpha_eval import evaluate
from desktop.web_search import forecast_source_date


def event(name, outcome=1, candidate=.8, reference=.5, **extra):
    return {"event_id":name, "forecast_at":"2026-12-05T12:00:00Z",
            "resolved_at":"2026-12-06T12:00:00Z", "outcome":outcome,
            "candidate":candidate, "reference":reference, **extra}


WINDOW = ("2026-12-01T00:00:00Z","2026-12-30T00:00:00Z")


def test_common_support_counts_abstention_without_imputing_probabilities():
    result=evaluate([event("a"),event("b",0,.1),event("c",candidate=None)],*WINDOW)
    assert result["brier"]=={"candidate":.025,"reference":.25,"always_50":.25,"candidate_minus_reference":-.225}
    assert result["brier_delta_95pct_bootstrap"] is None
    assert result["jointly_scored"]==2
    assert result["candidate_issued"]==2 and result["reference_issued"]==3
    assert [x["observed_yes_rate"] for x in result["reliability"]]==[0,1]


def test_excludes_leakage_and_not_yet_resolved_events():
    rows=[event("old",forecast_at="2026-11-15T00:00:00Z"), event("future",resolved_at="2027-01-01T00:00:00Z")]
    assert evaluate(rows,*WINDOW)["holdout_events"]==0
    with pytest.raises(ValueError,match="before resolution"):
        evaluate([event("leak",forecast_at="2026-12-07T00:00:00Z")],*WINDOW)
    with pytest.raises(ValueError,match="Duplicate event"):
        evaluate([event("a"),event("a")],*WINDOW)


def test_bootstrap_deterministic_and_paired():
    r=evaluate([event(str(i)) for i in range(31)],*WINDOW)
    assert r["brier_delta_95pct_bootstrap"]==[-.21,-.21]


def test_source_date_does_not_promote_crawl_or_invalid_dates():
    today=date(2026,12,16)
    assert forecast_source_date({"published_date":"2026-12-09T00:00:00Z"},today=today)=="2026-12-09"
    for row in ({"dateLastCrawled":"2026-12-09"},{"published_date":"2027-03-01"},
                {"published_date":"2026-11-31"},{"date":"3 days ago"}):
        assert forecast_source_date(row,today=today) is None
