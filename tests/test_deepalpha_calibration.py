from copy import deepcopy

import pytest

from desktop.deepalpha_calibration import pilot, venn_abers

NOW = "2026-12-30T12:00:00Z"
CUTOFF = "2026-12-20T12:00:00Z"


def fixture():
    events, rows = [], []
    for i in range(114):
        hold = i >= 72
        freeze = "2026-12-21T12:00:00Z" if hold else "2026-12-14T12:00:00Z"
        resolved = "2026-12-22T12:00:00Z" if hold else "2026-12-16T12:00:00Z"
        cid = f"{i}:yes"
        events.append(dict(event_id=str(i), contract_id=cid, cluster_id=f"g{i}", freeze_at=freeze))
        y = i % 2
        raw = .58 if y else .42
        snapshot = dict(contract_id=cid, observed_at=freeze, recorded_at=freeze, probability=raw)
        rows.append(dict(event_id=str(i), candidate={**snapshot, "latest_input_available_at": freeze},
                         market={**snapshot, "probability": .5},
                         resolution=dict(contract_id=cid, outcome=y, resolved_at=resolved, recorded_at=resolved)))
    return {"cutoff": CUTOFF, "model_version": "fixture",
            "manifest": dict(registered_at="2026-12-12T12:00:00Z", kind="synthetic",
                             max_snapshot_age_seconds=30, events=events)}, rows


def test_chronological_leakage_abstentions_and_strict_metrics():
    plan, rows = fixture()
    plan["manifest"]["events"][0]["cluster_id"] = plan["manifest"]["events"][72]["cluster_id"]
    rows[1]["resolution"]["recorded_at"] = CUTOFF
    rows[2]["candidate"] = None
    rows[-1]["candidate"] = None
    rows[-2]["market"] = None

    def adapter(train, scores):
        assert len(train) == 69 and len(scores) == 41
        return [(0.9 if p > .5 else .1, 0.0, 1.0) for p in scores]

    report = pilot(plan, rows, as_of=NOW, adapter=adapter)
    assert report["status"] == "evaluated" and report["synthetic_not_real_performance"] is True
    assert report["counts"]["train_shared_cluster_excluded"] == 1
    assert report["counts"]["train_unavailable_label"] == 1
    assert report["counts"]["train_candidate_abstained"] == 1
    assert report["matched_raw_vs_calibrated"] == 41
    assert report["raw_on_matched"]["brier"] == .1764
    assert report["calibrated_on_matched"]["brier"] == .01
    assert report["strict_calibrated"]["counts"]["candidate_issued"] == 41
    assert report["strict_calibrated"]["counts"]["jointly_scored"] == 40


def test_small_training_or_missing_labels_never_calls_adapter():
    plan, rows = fixture()
    for row in rows[:72:2]:
        row["resolution"] = None
    result = pilot(plan, rows, as_of=NOW, adapter=lambda *_: pytest.fail("adapter called"))
    assert result["status"] == "insufficient_evidence"


def test_corrupt_cohort_and_bounds_rejected():
    plan, rows = fixture()
    bad = deepcopy(rows)
    bad[0]["candidate"]["latest_input_available_at"] = "2026-12-15T12:00:00Z"
    with pytest.raises(ValueError, match="not available"):
        pilot(plan, bad, as_of=NOW)
    with pytest.raises(ValueError, match="probability or bounds"):
        pilot(plan, rows, as_of=NOW, adapter=lambda _, p: [(0.3, 0.4, 0.9)] * len(p))


def test_optional_real_venn_abers_on_synthetic_data():
    pytest.importorskip("venn_abers")
    plan, rows = fixture()
    result = pilot(plan, rows, as_of=NOW, adapter=venn_abers)
    assert result["status"] == "evaluated"
    assert result["calibrated_on_matched"]["brier"] < result["raw_on_matched"]["brier"]
