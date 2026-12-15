"""Bounded, deterministic descriptive analytics for aligned daily spot returns.

Paths are synthetic rearrangements of observations, not forecasts. Sampling
uses the same contiguous time index for both assets, irrespective of regime.
There is deliberately no market fetch, clock, model, or package import here.
"""
import math
import random
import statistics

HORIZON = 30
BLOCK = 7
PATHS = 512
SEED = 60721
MIN_STRESS_DAYS = 180
CORRELATION_WINDOW = 30


def correlation(xs, ys):
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    try:
        value = statistics.correlation(xs, ys)
    except (statistics.StatisticsError, ZeroDivisionError):
        return None
    return round(max(-1.0, min(1.0, value)), 3) if math.isfinite(value) else None


def _regime(pairs, name, minimum, choose):
    rows = [row for row in pairs if choose(row[0])]
    return {
        "id": name,
        "days": len(rows),
        "min_days": minimum,
        "correlation": correlation(*zip(*rows)) if len(rows) >= minimum else None,
    }


def moving_block_indices(length, *, horizon=HORIZON, block=BLOCK, draws=PATHS, seed=SEED):
    """Sample full moving blocks with replacement. No artificial year-end wrap."""
    if not 1 <= block <= min(length, horizon) or not 1 <= horizon <= 60 or not 1 <= draws <= 1024:
        raise ValueError("invalid_stress_configuration")
    rng = random.Random(seed)
    for _ in range(draws):
        for_path = []
        while len(for_path) < horizon:
            start = rng.randrange(length - block + 1)
            for_path.extend(range(start, start + min(block, horizon - len(for_path))))
        yield for_path


def path_drawdown_pct(daily, indices):
    log_equity = peak = worst = 0.0
    for i in indices:
        r = daily[i]
        if r <= -1:
            return -100.0
        log_equity += math.log1p(r)
        peak = max(peak, log_equity)
        worst = min(worst, log_equity - peak)
    return 100 * math.expm1(worst)


def quantile(values, probability):
    ordered = sorted(values)
    at = probability * (len(ordered) - 1)
    lo = int(at)
    return ordered[lo] + (ordered[min(lo + 1, len(ordered) - 1)] - ordered[lo]) * (at - lo)


def summarize(assets, returns, *, simulate=True):
    left, right = returns
    if not 2 <= len(left) == len(right) <= 365:
        raise ValueError("invalid_stress_series")
    pairs = list(zip(left, right))
    if any(not math.isfinite(x) or x < -1 for pair in pairs for x in pair):
        raise ValueError("invalid_stress_return")
    daily = [(a + b) / 2 for a, b in pairs]
    rolling_raw = [
        correlation(left[i-CORRELATION_WINDOW:i], right[i-CORRELATION_WINDOW:i])
        for i in range(CORRELATION_WINDOW, len(pairs) + 1)
    ]
    rolling = [r for r in rolling_raw if r is not None]
    joint = sum(a <= -.03 and b <= -.03 for a, b in pairs)
    result = {
        "version": 1, "days": len(pairs), "reference_asset": assets[0],
        "regimes": [
            _regime(pairs, "calm", 25, lambda a: abs(a) <= .01),
            _regime(pairs, "down", 16, lambda a: a <= -.02),
        ],
        "rolling": {
            "window_days": CORRELATION_WINDOW, "usable_windows": len(rolling),
            "last": rolling_raw[-1] if rolling_raw else None,
            "low": min(rolling) if rolling else None, "high": max(rolling) if rolling else None,
        },
        "joint_drop": {"threshold_pct": -3, "count": joint, "sample_days": len(pairs)},
        "basket": {
            "weights_pct": [50, 50], "historical_worst_day_pct": round(100 * min(daily), 2),
            "historical_max_drawdown_pct": round(path_drawdown_pct(daily, range(len(daily))), 2),
        },
        "block_scenario": {"status": "short_series", "min_days": MIN_STRESS_DAYS},
    }
    if len(daily) < MIN_STRESS_DAYS:
        return result
    if not simulate:
        result["block_scenario"] = {"status": "unverified_input"}
        return result
    values = [path_drawdown_pct(daily, days) for days in moving_block_indices(len(daily))]
    result["block_scenario"] = {
        "status": "available", "method": "moving_block", "paths": PATHS, "seed": SEED,
        "horizon_days": HORIZON, "block_days": BLOCK,
        "p10_drawdown_pct": round(quantile(values, .1), 2),
        "median_drawdown_pct": round(quantile(values, .5), 2),
    }
    return result
