from copy import deepcopy
from datetime import date, timedelta
import json
import math
import subprocess
import sys

import pytest

from services.velia_deepalpha_portfolio import (
    daily_covariance, evaluate_portfolio, simulation,
)
from services.velia_deepalpha_qlib_lab import evaluate_qlib_lab


def fixture(count=181):
    first = date(2024, 1, 1)
    rows = [[100., 50., 25.]]
    for t in range(1, count):
        change = [.017*math.sin(.23*t), .009*math.cos(.17*t), -.015*math.sin(.19*t)]
        rows.append([p*(1+r) for p, r in zip(rows[-1], change)])
    return {"assets": ["BTC", "ETH", "SOL"],
            "dates": [(first + timedelta(days=t)).isoformat() for t in range(count)], "prices": rows}


def test_attribution_adds_up_and_holdout_is_temporal():
    value = {**fixture(), "weights":[.6,.3,.1], "fee_bps": 20}
    before = evaluate_portfolio(value)
    modified = deepcopy(value)
    cutoff_index = value["dates"].index(before["training_end"])
    for i in range(cutoff_index + 1, len(value["prices"])):
        modified["prices"][i][0] *= 1.02**(i-cutoff_index)
    after = evaluate_portfolio(modified)
    assert before["annualization_days"] == 365
    assert before["training_end"] < before["holdout_start"]
    assert sum(c["risk_share_pct"] for c in before["risk_contributions"]) == pytest.approx(100)
    assert sum(c["contribution_to_volatility_pct_points"]
               for c in before["risk_contributions"]) == pytest.approx(before["annualized_volatility_pct"])
    assert before["risk_contributions"] == after["risk_contributions"]
    assert before["holdout"]["return_pct"] != after["holdout"]["return_pct"]
    assert before["baseline_kind"] == "equal_weight_daily_rebalance"


def test_equal_weight_result_matches_baseline_and_flat_risk_is_unknown():
    value = fixture(121)
    value["prices"] = [[5., 10., 20.]] * 121
    report = evaluate_portfolio({**value, "weights":[1/3]*3})
    assert report["training_days"] == 90 and report["holdout_days"] == 30
    assert report["annualized_volatility_pct"] == 0
    assert report["holdout"] == report["baseline"]
    assert all(row["risk_share_pct"] is None for row in report["risk_contributions"])


@pytest.mark.parametrize("change", [
    lambda p: p["assets"].__setitem__(1, "BTC"),
    lambda p: p["assets"].__setitem__(1, "btc"),
    lambda p: p["dates"].__setitem__(1, p["dates"][0]),
    lambda p: p["dates"].__setitem__(-1, "2099-01-01"),
    lambda p: p["prices"][1].__setitem__(1, float("nan")),
    lambda p: p["prices"][1].__setitem__(1, True),
    lambda p: p["prices"][1].__setitem__(1, 0),
    lambda p: p["prices"][1].__setitem__(1, 1e12),
    lambda p: p["weights"].__setitem__(0, -0.1),
    lambda p: p["weights"].__setitem__(0, 0.5),
    lambda p: p.__setitem__("source_url","https://invalid.example")
])
def test_asset_day_price_and_weight_validation(change):
    value = {**fixture(), "weights":[.6,.3,.1]}
    change(value)
    with pytest.raises(ValueError):
        evaluate_portfolio(value)


def test_covariance_shrinkage_leaves_variances_and_reduces_covariance():
    rows = [[1., 1., 2.], [2., 2., 4.], [3., 3., 6.]]
    raw = daily_covariance(rows, 0)
    clean = daily_covariance(rows, .2)
    assert clean[0][0] == raw[0][0]
    assert clean[0][1] == raw[0][1] * .8
    assert clean[0][2] == clean[2][0]


def test_cost_only_on_turnover_and_marks_before_rebalance():
    gross, _ = simulation([[.1, .0, .0], [.0,.1,.0]], [[.5,.5,0.]]*2)
    net, turnover = simulation([[.1, .0, .0], [.0,.1,.0]], [[.5,.5,0.]]*2, 100)
    assert turnover[0] == 0 and turnover[1] > 0
    assert net[0] == gross[0] and net[1] < gross[1]


def test_qlib_lab_provenance_folds_reproducibility_and_no_future_look():
    payload = fixture(204)
    report = evaluate_qlib_lab(payload)
    assert report == evaluate_qlib_lab(payload)
    assert report["evaluated_days"] == 113 and report["omitted_tail_days"] == 0
    assert report["qlib_version"] is None
    for fold in report["folds"]:
        assert fold["training_latest_label_utc"] < fold["first_test_signal_utc"]
        assert fold["first_test_signal_utc"] < fold["first_test_entry_utc"] < fold["first_test_return_utc"]
    modified = deepcopy(payload)
    for t in range(121, len(payload["dates"])):
        modified["prices"][t][1] *= 1.01**(t - 120)
    reevaluated = evaluate_qlib_lab(modified)
    assert report["input_sha256"] != reevaluated["input_sha256"]
    assert report["folds"][0] == reevaluated["folds"][0]
    assert report["folds"][1]["score_coefficient"] == reevaluated["folds"][1]["score_coefficient"]
    assert report["candidate"]["return_pct"] != reevaluated["candidate"]["return_pct"]


def test_command_line_reads_local_fixture_and_rejects_bad_data(tmp_path):
    p = tmp_path/"inputs.json"
    p.write_text(json.dumps({**fixture(121), "weights":[.6,.3,.1]}))
    command = [sys.executable, "-m", "scripts.deepalpha_offline_lab", "portfolio", str(p)]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    assert json.loads(result.stdout)["holdout_days"] == 30
    p.write_text("{}")
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 2 and not result.stdout


def test_real_pypfopt_optional():
    pytest.importorskip("pypfopt")
    value = {**fixture(), "weights":[.6,.3,.1]}
    report = evaluate_portfolio(value, covariance="ledoit_wolf")
    assert 0 <= report["shrinkage"] <= 1
    assert report["annualized_volatility_pct"] > 0
    assert sum(row["risk_share_pct"] for row in report["risk_contributions"]) == pytest.approx(100)


def test_real_qlib_optional_and_same_frozen_results():
    pytest.importorskip("qlib")
    value = fixture()
    ref = evaluate_qlib_lab(value)
    report = evaluate_qlib_lab(value, evaluator="qlib")
    assert report["qlib_version"]
    assert all(key in report for key in ("candidate", "fixed_momentum_baseline", "equal_weight_baseline"))
    assert report["candidate"]["return_pct"] == ref["candidate"]["return_pct"]
    assert math.isfinite(report["candidate"]["qlib_product"]["std_daily_log_pct"])
