"""Isolated, chronological offline lab. Qlib optionally scores frozen returns."""
from __future__ import annotations

import hashlib
import json
import math
from importlib.metadata import version

from services.velia_deepalpha_portfolio import (
    CALENDAR_DAYS, _number, simulation, summarize, validate_prices,
)

LOOKBACK = 5
FIRST_SIGNAL = 90
FOLD_DAYS = 30
MIN_LAST_FOLD = 15


def _features(rows):
    return [
        [math.prod(1 + daily[i] for daily in rows[t-LOOKBACK:t]) - 1
         for i in range(len(rows[0]))] if t >= LOOKBACK else None
        for t in range(len(rows))
    ]


def _fit(features, rows, test_start):
    # Row t earns close t -> t+1, but its signal uses the preceding close.
    # Labels ending at the first test signal's close (t=start-1) are excluded.
    x_all, y_all = [], []
    for t in range(LOOKBACK+1, test_start-2):
        x, y = features[t-1], rows[t]
        mean_x, mean_y = math.fsum(x)/len(x), math.fsum(y)/len(y)
        x_all.extend(n - mean_x for n in x)
        y_all.extend(n - mean_y for n in y)
    denominator = math.fsum(x*x for x in x_all)
    return math.fsum(x*y for x, y in zip(x_all, y_all)) / (denominator + 1e-4)


def _top_weights(assets, signals):
    if max(signals) - min(signals) < 1e-12:
        return [1/len(assets)]*len(assets)
    ranked = sorted(range(len(assets)), key=lambda i: (-signals[i], assets[i]))
    top = set(ranked[:2])
    return [.5 if i in top else 0. for i in range(len(assets))]


def _qlib_risk(returns):
    try:
        import pandas as pd
        from qlib.contrib.evaluate import risk_analysis
    except ImportError as exc:
        raise RuntimeError("qlib_requires_offline_dependencies") from exc
    if max(returns) == min(returns):
        # Qlib's information ratio divides by zero on constant-return samples.
        return {"std_daily_log_pct": 0.,
                "max_drawdown_from_first_close_pct": summarize(returns[1:] or returns)["max_drawdown_pct"]
                if len(returns) >= 3 else 0.}
    values = risk_analysis(pd.Series(returns, dtype="float64"), N=CALENDAR_DAYS,
                           freq=None, mode="product")
    result = {"std_daily_log_pct": float(values.loc["std", "risk"])*100,
              "max_drawdown_from_first_close_pct": float(values.loc["max_drawdown", "risk"])*100}
    if not all(math.isfinite(value) for value in result.values()):
        raise ValueError("qlib_nonfinite_results")
    return result


def evaluate_qlib_lab(payload, *, evaluator="reference"):
    """Freeze a toy signed momentum score per fold; compare with two fixed baselines.

    Takes locally supplied prices only. Never calls qlib.init, any data provider,
    a registry, a broker, or a live runner. Candidate score is intentionally
    modest: one fitted coefficient per fold, not Qlib model-training support.
    """
    if not isinstance(payload, dict) or set(payload) - {"assets", "dates", "prices", "fee_bps"}:
        raise ValueError("qlib_invalid_payload")
    if evaluator not in {"reference", "qlib"}:
        raise ValueError("qlib_evaluator_unknown")
    assets, dates, rows = validate_prices(payload)
    fee = _number(payload.get("fee_bps", 10), 0, 200)
    features = _features(rows)
    windows = []
    for start in range(FIRST_SIGNAL, len(rows), FOLD_DAYS):
        end = min(start + FOLD_DAYS, len(rows))
        if end - start < MIN_LAST_FOLD:
            break
        windows.append((start, end))
    candidate, momentum, equal = [], [], []
    fold_info = []
    for start, stop in windows:
        coefficient = _fit(features, rows, start)
        for t in range(start, stop):
            feature = features[t-1]
            candidate.append(_top_weights(assets, [coefficient*r for r in feature]))
            momentum.append(_top_weights(assets, feature))
            equal.append([1/len(assets)]*len(assets))
        fold_info.append({"training_latest_label_utc": dates[start-2],
                          "first_test_signal_utc": dates[start-1],
                          "first_test_entry_utc": dates[start],
                          "first_test_return_utc": dates[start+1],
                          "last_test_return_utc": dates[stop],
                          "holdout_days": stop-start, "score_coefficient": coefficient})
    test_rows = rows[FIRST_SIGNAL:windows[-1][1]]
    streams = {}
    for key, targets in [("candidate", candidate), ("fixed_momentum_baseline", momentum),
                         ("equal_weight_baseline", equal)]:
        returns, turnover = simulation(test_rows, targets, fee)
        streams[key] = {**summarize(returns), "total_one_way_turnover": math.fsum(turnover)}
        if evaluator == "qlib":
            streams[key]["qlib_product"] = _qlib_risk(returns)
        offset = 0
        for fold in fold_info:
            end = offset + fold["holdout_days"]
            fold[key] = summarize(returns[offset:end])
            offset = end
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {"mode": "offline_research_not_a_live_signal", "schema_version": 1,
            "input_sha256": hashlib.sha256(canonical).hexdigest(),
            "evaluator": evaluator,
            "qlib_version": version("pyqlib") if evaluator == "qlib" else None,
            "annualization_days": CALENDAR_DAYS, "fee_bps": fee, "folds": fold_info,
            "omitted_tail_days": len(rows)-windows[-1][1],
            "evaluated_days": len(test_rows), **streams,
            "limitations": ["Same completed UTC-close sample and cost assumptions for all paths.",
                            "One-day outcome test with a fixed embargo; signals take effect at the following UTC close.",
                            "Close-price fills are idealized; no initial entry, final exit, or market-impact fees.",
                            "A strong single historical result is not a rollout condition."] }
