import json
import math

import pytest

from services import velia_deepalpha_stress as stress


def test_regimes_use_first_asset_and_do_not_invent_estimates():
    x = [.005,-.005]*15 + [-.03,-.06]*9
    y = [-v if abs(v)<.01 else v for v in x]
    report = stress.summarize(["BTC","ETH"], [x,y])
    assert report["reference_asset"] == "BTC"
    calm, down = report["regimes"]
    assert (calm["days"], calm["correlation"]) == (30,-1)
    assert (down["days"], down["correlation"]) == (18,1)
    assert report["joint_drop"] == {"threshold_pct":-3,"count":18,"sample_days":48}
    assert report["block_scenario"]["status"] == "short_series"
    empty = stress.summarize(["BTC","ETH"], [[0]*30,[0]*30])
    assert empty["regimes"][0]["correlation"] is None
    assert empty["rolling"]["last"] is None


def test_stress_exact_repeatability_and_tail_monotonicity():
    x = [.01,-.02,-.06,.023,.005]*40
    y = [-.02,.03,-.04,.028,.001]*40
    a = stress.summarize(["BTC","ETH"],[x,y])
    b = stress.summarize(["BTC","ETH"],[x,y])
    assert json.dumps(a,allow_nan=False) == json.dumps(b,allow_nan=False)
    r = a["block_scenario"]
    assert -100 <= r["p10_drawdown_pct"] <= r["median_drawdown_pct"] <= 0
    assert r["horizon_days"] == 30 and r["block_days"] == 7 and r["paths"] == 512


def test_paired_time_blocks_no_wrap_and_loss_handling():
    indices = list(stress.moving_block_indices(180, horizon=30, block=7, draws=32))
    assert all(len(path)==30 and min(path)>=0 and max(path)<180 for path in indices)
    for path in indices:
        for position in range(30):
            if position % 7:
                assert path[position] == path[position-1] + 1
    assert stress.path_drawdown_pct([.1,-.5], [0,1]) == pytest.approx(-50)
    assert stress.path_drawdown_pct([0,-1,math.inf], [0,1,2]) == -100


@pytest.mark.parametrize("series", [[[0,0],[0]], [[0,0],[math.inf,0]], [[0,0],[-1.01,0]]])
def test_invalid_observations_fail_closed(series):
    with pytest.raises(ValueError):
        stress.summarize(["BTC","ETH"], series)


def test_mit_tsbootstrap_reference_when_qualified_packages_installed():
    pytest.importorskip("tsbootstrap")
    from scripts.qualify_deepalpha_stress import run_reference
    assert run_reference()["status"] == "passed"
