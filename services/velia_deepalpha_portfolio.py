"""Bounded DeepAlpha portfolio scenarios on supplied closed daily spot prices.

No fetching, account access, optimizer, or order execution. Optional numerical
dependencies are imported only for the offline Ledoit–Wolf research mode.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from statistics import stdev

CALENDAR_DAYS = 365
MIN_ASSETS, MAX_ASSETS = 3, 8
MIN_CLOSES, MAX_CLOSES = 121, 731
MIN_TRAIN, MIN_HOLDOUT = 90, 30
_SYMBOL = re.compile(r"[A-Z][A-Z0-9]{0,15}\Z")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("portfolio_numeric_value_out_of_range")
    return float(value)


def validate_prices(payload, *, min_assets=MIN_ASSETS, max_assets=MAX_ASSETS,
                    min_closes=MIN_CLOSES, max_closes=MAX_CLOSES):
    """One close per contiguous UTC day in a single quote currency."""
    if not isinstance(payload, dict):
        raise ValueError("portfolio_invalid_payload")
    assets, dates, prices = (payload.get(k) for k in ("assets", "dates", "prices"))
    if (not isinstance(assets, list) or not min_assets <= len(assets) <= max_assets
            or any(not isinstance(x, str) or not _SYMBOL.fullmatch(x) for x in assets)
            or len(set(assets)) != len(assets)):
        raise ValueError("portfolio_invalid_assets")
    if (not isinstance(dates, list) or not min_closes <= len(dates) <= max_closes
            or not isinstance(prices, list) or len(prices) != len(dates)):
        raise ValueError("portfolio_invalid_history_length")
    cutoff = datetime.now(timezone.utc).date()
    prev = None
    cleaned = []
    for stamp, row in zip(dates, prices):
        if not isinstance(stamp, str) or not _DAY.fullmatch(stamp):
            raise ValueError("portfolio_invalid_date")
        current = date.fromisoformat(stamp)
        if current >= cutoff or (prev is not None and current - prev != timedelta(days=1)):
            raise ValueError("portfolio_history_not_contiguous_closed_utc")
        if not isinstance(row, list) or len(row) != len(assets):
            raise ValueError("portfolio_invalid_price_row")
        cleaned.append([_number(price, 1e-12, 1e12) for price in row])
        prev = current
    returns = [[b / a - 1 for a, b in zip(prev, current)]
               for prev, current in zip(cleaned, cleaned[1:])]
    # An explicit guardrail to reject implausible or ill-scaled snapshots; no clipping,
    # forward-filling, substitution of unlisted quotes, or repair of missing dates.
    if any(not -0.999999 <= r <= 10 for row in returns for r in row):
        raise ValueError("portfolio_extreme_return_check_source")
    return assets, dates, returns


def daily_covariance(rows, shrinkage=.20):
    """Convex shrinkage toward each asset's own variance, using sample covariance."""
    columns = list(zip(*rows))
    means = [math.fsum(col) / len(col) for col in columns]
    cols = [tuple(x - means[i] for x in col) for i, col in enumerate(columns)]
    return [[math.fsum(x * y for x, y in zip(a, b)) / (len(rows) - 1)
             * (1 if i == j else 1 - shrinkage)
             for j, b in enumerate(cols)] for i, a in enumerate(cols)]


def _ledoit_wolf(rows, assets):
    try:
        import pandas as pd
        from pypfopt.risk_models import CovarianceShrinkage
    except ImportError as exc:
        raise RuntimeError("portfolio_ledoit_wolf_requires_offline_dependencies") from exc
    model = CovarianceShrinkage(pd.DataFrame(rows, columns=assets),
                               returns_data=True, frequency=CALENDAR_DAYS)
    cov = model.ledoit_wolf(shrinkage_target="constant_variance").loc[assets, assets]
    result = cov.to_numpy().tolist()
    if any(not math.isfinite(v) for row in result for v in row):
        raise ValueError("portfolio_nonfinite_covariance")
    return result, float(model.delta)


def _dot(a, b):
    return math.fsum(x*y for x, y in zip(a, b))


def simulation(rows, targets, fee_bps=0):
    """Daily close-to-close constant weights, with optional one-way turnover charge."""
    actual, turnover = [], []
    previous = None
    for target, row in zip(targets, rows, strict=True):
        traded = .5 * math.fsum(abs(x-y) for x, y in zip(previous, target)) if previous else 0.
        gross = _dot(target, row)
        actual.append((1 + gross) * (1 - traded * fee_bps / 10000) - 1)
        turnover.append(traded)
        previous = [w * (1 + r) / (1 + gross) for w, r in zip(target, row)]
    return actual, turnover


def summarize(returns):
    equity = peak = 1.
    drawdown = 0.
    for value in returns:
        equity *= 1 + value
        if not math.isfinite(equity):
            raise ValueError("portfolio_compounded_path_out_of_range")
        peak = max(peak, equity)
        drawdown = min(drawdown, equity / peak - 1)
    return {"return_pct": (equity - 1) * 100, "max_drawdown_pct": drawdown * 100,
            "annualized_volatility_pct": stdev(returns) * math.sqrt(CALENDAR_DAYS) * 100}


def evaluate_portfolio(payload, *, covariance="diagonal_shrinkage"):
    """Compare user weights to equal weights on the same held-out daily window."""
    if not isinstance(payload, dict) or set(payload) - {"assets", "dates", "prices", "weights", "fee_bps"}:
        raise ValueError("portfolio_invalid_payload")
    assets, dates, rows = validate_prices(payload)
    weights = payload.get("weights")
    if not isinstance(weights, list) or len(weights) != len(assets):
        raise ValueError("portfolio_invalid_weights")
    weights = [_number(w, 0, 1) for w in weights]
    total = math.fsum(weights)
    if not math.isclose(total, 1, abs_tol=1e-8, rel_tol=0.0):
        raise ValueError("portfolio_weights_must_sum_to_one")
    weights = [w / total for w in weights]  # only remove float noise, not bad inputs
    fee = _number(payload.get("fee_bps", 0), 0, 200)
    split = min(int(len(rows) * .75), len(rows) - MIN_HOLDOUT)
    if split < MIN_TRAIN:
        raise ValueError("portfolio_insufficient_training")
    train, holdout = rows[:split], rows[split:]

    if covariance == "ledoit_wolf":
        matrix, delta = _ledoit_wolf(train, assets)
    elif covariance == "diagonal_shrinkage":
        delta = .20
        matrix = [[v*CALENDAR_DAYS for v in row] for row in daily_covariance(train, delta)]
    else:
        raise ValueError("portfolio_covariance_unknown")

    covariance_times_weight = [_dot(row, weights) for row in matrix]
    components = [w*v for w, v in zip(weights, covariance_times_weight)]
    variance = math.fsum(components)
    if variance < -1e-12:
        raise ValueError("portfolio_nonpositive_covariance")
    volatility = math.sqrt(max(0., variance))
    attribution = [
        {"asset": asset, "weight": weight,
         "risk_share_pct": contribution / variance * 100 if volatility > 1e-12 else None,
         "contribution_to_volatility_pct_points": contribution / volatility * 100 if volatility > 1e-12 else None}
        for asset, weight, contribution in zip(assets, weights, components)
    ]
    user_returns, user_turnover = simulation(holdout, [weights]*len(holdout), fee)
    equal = [1/len(assets)]*len(assets)
    equal_returns, equal_turnover = simulation(holdout, [equal]*len(holdout), fee)
    return {
        "mode": "historical_scenario_not_forecast", "assets": assets, "weights": weights,
        "training_days": len(train), "holdout_days": len(holdout),
        "training_end": dates[split], "holdout_start": dates[split+1], "holdout_end": dates[-1],
        "covariance": covariance, "shrinkage": delta, "annualization_days": CALENDAR_DAYS,
        "annualized_volatility_pct": volatility * 100, "risk_contributions": attribution,
        "fee_bps": fee,
        "holdout": {**summarize(user_returns), "total_one_way_turnover": math.fsum(user_turnover)},
        "baseline": {**summarize(equal_returns), "total_one_way_turnover": math.fsum(equal_turnover)},
        "baseline_kind": "equal_weight_daily_rebalance",
        "assumptions": ["Common quote currency and consecutive completed UTC daily closes, supplied locally.",
                        "Fixed weights reset at each close; no initial entry or final exit costs.",
                        "Named one-way turnover charge only; no intraday fills, leverage, tax, or recommendation."],
    }
