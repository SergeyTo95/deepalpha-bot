"""DeepAlpha candle integrity and optional independent Bybit spot checks.

No fallback prices: the quality result qualifies the primary series, never replaces it.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from math import isfinite

DAY_MS = 86_400_000
SECONDARY_URL = "https://api.bybit.com/v5/market/kline"
ASSETS = frozenset({"BTC", "ETH", "SOL", "TON", "BNB", "XRP"})


@dataclass(frozen=True)
class Candle:
    open_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float


def _number(value, minimum, maximum, *, allow_zero=False):
    if not isinstance(value, str) or not value.isascii() or len(value) > 48 or value.strip() != value:
        raise ValueError("invalid_candle_value")
    try:
        exact = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid_candle_value") from exc
    if not exact.is_finite() or not (exact == 0 and allow_zero or minimum <= exact <= maximum):
        raise ValueError("invalid_candle_value")
    return exact


def normalize_binance(raw, days, boundary):
    """Return exactly days + 1 consecutive Binance spot daily candles ending before boundary."""
    if (type(days) is not int or not 1 <= days <= 1000 or type(boundary) is not int
            or boundary <= (days + 1) * DAY_MS or boundary % DAY_MS):
        raise ValueError("invalid_candle_window")
    if not isinstance(raw, list) or len(raw) != days + 1:
        raise ValueError("missing_bars")
    result = []
    for idx, row in enumerate(raw):
        start = boundary - (days + 1 - idx) * DAY_MS
        if (not isinstance(row, list) or len(row) < 7 or type(row[0]) is not int
                or type(row[6]) is not int or row[0] != start or row[6] != start + DAY_MS - 1):
            raise ValueError("misaligned_bars")
        o, h, l, c = (_number(v, Decimal("1e-9"), Decimal("1e12")) for v in row[1:5])
        v = _number(row[5], Decimal("1e-15"), Decimal("1e18"), allow_zero=True)
        if l > min(o, c) or h < max(o, c):
            raise ValueError("invalid_ohlc_bounds")
        result.append(Candle(start, float(o), float(h), float(l), float(c), float(v)))
    return result


def parse_bybit(payload, asset, starts):
    """Validate exact Bybit spot instrument, closed window and unambiguous timestamps."""
    if asset not in ASSETS or not starts or len(starts) > 3:
        raise ValueError("invalid_secondary_scope")
    if not isinstance(payload, dict) or type(payload.get("retCode")) is not int or payload["retCode"] != 0:
        raise ValueError("secondary_unavailable")
    result = payload.get("result")
    if (not isinstance(result, dict) or result.get("symbol") != asset + "USDT"
            or result.get("category") != "spot" or not isinstance(result.get("list"), list)
            or len(result["list"]) > 3):
        raise ValueError("secondary_market_mismatch")
    out = {}
    for row in result["list"]:
        if (not isinstance(row, list) or len(row) < 5 or not isinstance(row[0], str)
                or len(row[0]) > 14 or not row[0].isascii() or not row[0].isdigit()):
            raise ValueError("invalid_secondary_bar")
        start = int(row[0])
        if start in out or start not in starts:
            raise ValueError("secondary_window_mismatch")
        out[start] = float(_number(row[4], Decimal("1e-9"), Decimal("1e12")))
    return out


def bybit_secondary(asset, starts, fetch):
    """Call an injected safe transport once; URLs, symbol, bounds and timeout are server-owned."""
    import json

    if (asset not in ASSETS or not starts or len(starts) > 3 or len(set(starts)) != len(starts)
            or any(type(start) is not int or start <= 0 or start % DAY_MS for start in starts)
            or max(starts) - min(starts) > 2 * DAY_MS):
        raise ValueError("invalid_secondary_scope")
    expected = set(range(min(starts), max(starts) + DAY_MS, DAY_MS))
    payload = json.loads(fetch(SECONDARY_URL, params={
        "category": "spot", "symbol": asset + "USDT", "interval": "D",
        "start": min(expected), "end": max(expected) + DAY_MS - 1,
        "limit": len(expected),
    }, timeout=4))
    return parse_bybit(payload, asset, expected)


def qualify_prices(asset, series, fetch_secondary=None, *, force=False):
    """Flag suspect primary candles and optionally compare a bounded recent cluster.

    Callback receives (asset, tuple of timestamps), returns a timestamp -> close map.
    With no callback no network is used. Raw outliers are retained and explicitly flagged.
    """
    if asset not in ASSETS or not series:
        raise ValueError("invalid_quality_input")
    flags = {}
    prev = None
    for row in series:
        if row.volume == 0:
            flags.setdefault(row.open_ms, []).append("zero_volume")
        if prev is not None and abs(row.close / prev.close - 1) > 0.35:
            flags.setdefault(row.open_ms, []).append("large_daily_move")
        prev = row
    quality = {
        "state": "single_source", "flagged_days": len(flags),
        "flags": sorted({flag for labels in flags.values() for flag in labels}),
        "checked_days": 0, "checked_dates_utc": [], "discrepancies": [],
    }
    if not flags and not force:
        return quality
    quality["state"] = "unverified"
    if fetch_secondary is None:
        return quality
    ref = max(flags) if flags else series[-1].open_ms
    sample = [row for row in series if ref - 2 * DAY_MS <= row.open_ms <= ref]
    try:
        secondary = fetch_secondary(asset, tuple(row.open_ms for row in sample))
    except (OSError, ValueError, TypeError):
        return quality
    if not isinstance(secondary, dict):
        return quality
    checked = set()
    for row in sample:
        close = secondary.get(row.open_ms)
        if type(close) not in (int, float) or not (1e-9 <= close <= 1e12) or not isfinite(close):
            continue
        checked.add(row.open_ms)
        delta = abs(close / row.close - 1)
        if delta > 0.01:
            quality["discrepancies"].append({"open_ms": row.open_ms, "close_diff_pct": round(delta * 100, 3)})
    quality["checked_days"] = len(checked)
    quality["checked_dates_utc"] = [datetime.fromtimestamp(day / 1000, timezone.utc).date().isoformat()
                                    for day in sorted(checked)]
    if quality["discrepancies"]:
        quality["state"] = "disagreement"
    elif len(checked) == len(sample) and set(flags).issubset(checked):
        quality["state"] = "cross_checked"
    elif checked:
        quality["state"] = "partial_check"
    return quality
