from copy import deepcopy
import pytest

from desktop.deepalpha_eval_strict import evaluate

NOW = "2026-12-20T12:00:00Z"
FREEZE = "2026-12-15T12:00:00Z"


def fixture(n=3, only_one_cluster=False):
    manifest = {"kind": "synthetic", "registered_at": "2026-12-14T12:00:00Z",
                "max_snapshot_age_seconds": 300, "events": []}
    rows = []
    for i in range(n):
        event, contract = str(i), f"contract:{i}:yes"
        manifest["events"].append(dict(event_id=event, contract_id=contract,
            cluster_id="related" if only_one_cluster else f"g{i}", freeze_at=FREEZE))
        snap = dict(contract_id=contract, probability=.5, observed_at=FREEZE, recorded_at=FREEZE)
        rows.append(dict(event_id=event,
            candidate={**snap, "probability": .8 if i%2 else .2, "latest_input_available_at": FREEZE},
            market=snap, resolution=dict(contract_id=contract, outcome=i%2,
                resolved_at="2026-12-16T12:00:00Z", recorded_at="2026-12-16T12:00:01Z")))
    return manifest, rows


def test_strict_metrics_and_resolved_coverage_do_not_reward_abstention_as_a_win():
    manifest, rows = fixture()
    rows[2]["candidate"] = None
    result = evaluate(manifest, rows, as_of=NOW)
    assert result["synthetic_not_real_performance"] is True
    assert result["counts"] == dict(registered=3, not_yet_frozen=0,
        unresolved_as_of=0, resolved_as_of=3, candidate_issued=2, market_issued=3, jointly_scored=2)
    assert result["paired_brier"]["candidate_minus_market"] == -.21
    assert result["market_fallback_brier"]["candidate_minus_market"] == -.14
    assert result["full_resolved_market_coverage"] is True
    assert result["paired_calibration"]["market"][0]["observed_rate"] == .5
    rows[2]["market"] = None
    assert evaluate(manifest, rows, as_of=NOW)["full_resolved_market_coverage"] is False


def test_as_of_uses_recorded_settlement_not_raw_event_outcome_or_future():
    manifest, rows = fixture()
    rows[1]["resolution"]["recorded_at"] = "2026-12-22T12:00:00Z"
    manifest["events"][2]["freeze_at"] = "2026-12-21T12:00:00Z"
    rows[2].update(candidate=None, market=None, resolution=None)
    out = evaluate(manifest, rows, as_of=NOW)
    assert out["counts"]["resolved_as_of"] == 1
    assert out["counts"]["unresolved_as_of"] == 1
    assert out["counts"]["not_yet_frozen"] == 1


@pytest.mark.parametrize("key,field,value", [
    ("market","contract_id","other:yes"),
    ("market","observed_at","2026-12-15T11:47:00Z"),
    ("market","recorded_at","2026-12-15T12:00:01Z"),
    ("candidate","latest_input_available_at","2026-12-15T12:00:01Z"),
    ("candidate","observed_at","2026-12-15 12:00:00Z"),
    ("resolution","resolved_at",FREEZE),
    ("resolution","recorded_at","2026-12-15T11:00:00Z"),
])
def test_wrong_contract_or_timestamp_rejected(key, field, value):
    manifest, rows = fixture()
    rows[0][key][field] = value
    with pytest.raises(ValueError):
        evaluate(manifest, rows, as_of=NOW)


def test_cherry_picking_rejected_and_bootstrap_clustered_and_stable():
    manifest, rows = fixture(32)
    with pytest.raises(ValueError, match="Missing registered"):
        evaluate(manifest, rows[1:], as_of=NOW)
    with pytest.raises(ValueError, match="duplicate event"):
        evaluate(manifest, rows + [rows[0]], as_of=NOW)
    result = evaluate(manifest, rows, as_of=NOW)
    assert result["market_fallback_paired_delta_cluster_ci"] == [-.21, -.21]
    assert evaluate(manifest, list(reversed(rows)), as_of=NOW) == result
    collapsed = deepcopy(manifest)
    for event in collapsed["events"]:
        event["cluster_id"] = "one decision"
    assert evaluate(collapsed, rows, as_of=NOW)["market_fallback_paired_delta_cluster_ci"] is None
