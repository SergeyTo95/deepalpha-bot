"""DeepAlpha risk reports: closed UTC bars, no trading or model dependency."""
import json
import math
import os
import statistics
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlencode

from services import velia_project_service as projects
from services.velia_deepalpha_research import _fetch

ASSETS = ("BTC", "ETH", "SOL", "TON", "BNB", "XRP")
WINDOWS = (30, 90)
DAY_MS = 86_400_000
MARKET = "https://api.binance.com/api/v3/klines"
CAPACITY = threading.BoundedSemaphore(3)
READY = False
Error = projects.ProjectError


def price():
    raw = os.getenv("VELIA_DEEPALPHA_RISK_PRICE_TOKENS", "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 5 and int(raw) > 0 else None


def ensure_tables():
    global READY
    with projects.transaction() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS velia_deepalpha_risk_runs (
            user_id BIGINT NOT NULL, request_key TEXT NOT NULL, digest TEXT NOT NULL,
            id UUID NOT NULL UNIQUE, started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            state TEXT NOT NULL CHECK(state IN ('running','ready','failed')),
            price INT NOT NULL CHECK(price > 0), report TEXT,
            PRIMARY KEY(user_id, request_key),
            CHECK((state='ready') = (report IS NOT NULL))
        )""")
        cur.execute("""CREATE INDEX IF NOT EXISTS idx_velia_deepalpha_risk_history
            ON velia_deepalpha_risk_runs(user_id, started_at DESC)""")
    READY = True


def validate(data):
    if not isinstance(data, dict) or set(data) != {"assets", "days", "accept_tokens"}:
        raise Error("deepalpha_invalid_inputs")
    assets, days, cost = data["assets"], data["days"], data["accept_tokens"]
    if (not isinstance(assets, list) or len(assets) != 2
            or any(type(a) is not str or a not in ASSETS for a in assets) or assets[0] == assets[1]
            or type(days) is not int or days not in WINDOWS or type(cost) is not int or not 0 < cost < 10000):
        raise Error("deepalpha_invalid_inputs")
    return tuple(assets), days, cost


def _params(asset, days, boundary):
    return dict(symbol=asset + "USDT", interval="1d", limit=days + 1,
                startTime=boundary - (days + 1) * DAY_MS, endTime=boundary - 1)


def closed_prices(raw, days, boundary):
    if not isinstance(raw, list) or len(raw) != days + 1:
        raise ValueError("missing_bars")
    points = []
    for idx, row in enumerate(raw):
        start = boundary - (days + 1 - idx) * DAY_MS
        if (not isinstance(row, list) or len(row) < 7 or type(row[0]) is not int
                or type(row[6]) is not int or row[0] != start or row[6] != start + DAY_MS - 1
                or not isinstance(row[4], str)):
            raise ValueError("misaligned_bars")
        close = float(row[4])
        if not math.isfinite(close) or not 1e-9 <= close <= 1e12:
            raise ValueError("invalid_price")
        points.append(close)
    return points


def stats(prices):
    daily = [b / a - 1 for a, b in zip(prices, prices[1:])]
    peak = prices[0]
    drawdown = 0.0
    for p in prices:
        peak = max(peak, p)
        drawdown = min(drawdown, p / peak - 1)
    return daily, dict(return_pct=round((prices[-1] / prices[0] - 1) * 100, 2),
                       max_drawdown_pct=round(drawdown * 100, 2),
                       daily_volatility_pct=round(statistics.stdev(daily) * 100, 2),
                       worst_day_pct=round(min(daily) * 100, 2), last_close=prices[-1])


def compute(assets, days):
    boundary = time.time_ns() // (DAY_MS * 1_000_000) * DAY_MS
    series, returns, metrics, sources = [], [], [], []
    for asset in assets:
        params = _params(asset, days, boundary)
        prices = closed_prices(json.loads(_fetch(MARKET, params=params, timeout=7)), days, boundary)
        daily, metrics_row = stats(prices)
        returns.append(daily)
        metrics.append(dict(asset=asset, **metrics_row))
        series.append([round(100 * p / prices[0], 7) for p in prices])
        sources.append(dict(asset=asset, url=MARKET + "?" + urlencode(params)))
    try:
        correlation = round(statistics.correlation(*returns), 3)
    except statistics.StatisticsError:
        correlation = None  # Undefined for a constant return series.
    return dict(version=1, assets=list(assets), days=days, metrics=metrics,
                correlation=correlation, indexed_close=series,
                close_times=[(boundary - (days - idx) * DAY_MS) // 1000
                             for idx in range(days + 1)],
                as_of=datetime.fromtimestamp(boundary / 1000, timezone.utc).isoformat(),
                sources=sources)


def _balance(cur, uid):
    cur.execute("SELECT token_balance FROM users WHERE user_id=%s", (uid,))
    row = cur.fetchone()
    return int(row["token_balance"] or 0) if row else 0


def _payload(row):
    return {"id": str(row["id"]), "tokens_charged": row["price"], "report": json.loads(row["report"])}


def status(uid):
    amount = price()
    with projects.transaction() as cur:
        return {"price_tokens": amount, "balance_tokens": _balance(cur, uid),
                "assets": list(ASSETS), "days": list(WINDOWS)}


def history(uid):
    with projects.transaction() as cur:
        cur.execute("""SELECT id, price, report FROM velia_deepalpha_risk_runs
            WHERE user_id=%s AND state='ready' ORDER BY started_at DESC, id LIMIT 12""", (uid,))
        return [_payload(row) for row in cur.fetchall()]


def _begin(uid, key, digest, accepted):
    with projects.transaction(uid) as cur:
        cur.execute("""SELECT *, started_at > NOW() - INTERVAL '90 seconds' AS fresh
            FROM velia_deepalpha_risk_runs WHERE user_id=%s AND request_key=%s""", (uid, key))
        row = cur.fetchone()
        if row and row["digest"] != digest:
            raise Error("idempotency_conflict", 409)
        if row and row["state"] == "ready":
            return None, _payload(row)
        if row and row["state"] == "running" and row["fresh"]:
            raise Error("deepalpha_in_progress", 409)
        if row and row["state"] == "failed":
            raise Error("deepalpha_report_not_completed", 422)
        if price() != accepted:
            raise Error("deepalpha_price_changed", 409)
        cur.execute("""UPDATE velia_deepalpha_risk_runs SET state='failed'
            WHERE user_id=%s AND state='running' AND started_at <= NOW() - INTERVAL '90 seconds'""", (uid,))
        if row:
            # An old worker cannot charge after this transition.
            return None, None
        cur.execute("""SELECT COUNT(*) AS total,
            COUNT(*) FILTER (WHERE started_at > NOW() - INTERVAL '1 day') AS daily,
            COUNT(*) FILTER (WHERE state='running') AS busy
            FROM velia_deepalpha_risk_runs WHERE user_id=%s""", (uid,))
        quota = cur.fetchone()
        if quota["busy"]:
            raise Error("deepalpha_in_progress", 409)
        if quota["daily"] >= 12 or quota["total"] >= 1000:
            raise Error("deepalpha_report_limit", 429)
        if _balance(cur, uid) < accepted:
            raise Error("deepalpha_insufficient_tokens", 402)
        run = str(uuid.uuid4())
        cur.execute("""INSERT INTO velia_deepalpha_risk_runs
          (user_id, request_key, digest, id, state, price)
          VALUES (%s,%s,%s,%s,'running',%s)""", (uid, key, digest, run, accepted))
        return run, None


def _finish(uid, run, report, accepted):
    with projects.transaction(uid) as cur:
        cur.execute("""SELECT state, started_at > NOW() - INTERVAL '90 seconds' AS fresh
            FROM velia_deepalpha_risk_runs WHERE user_id=%s AND id=%s FOR UPDATE""", (uid, run))
        row = cur.fetchone()
        if not row or row["state"] != "running":
            return None, "deepalpha_report_not_completed"
        error = None
        if not row["fresh"] or report is None:
            error = "deepalpha_market_unavailable"
        else:
            cur.execute("""UPDATE users SET token_balance=token_balance-%s
                WHERE user_id=%s AND token_balance >= %s RETURNING token_balance""", (accepted, uid, accepted))
            if cur.fetchone() is None:
                error = "deepalpha_insufficient_tokens"
        if error:
            cur.execute("UPDATE velia_deepalpha_risk_runs SET state='failed' WHERE user_id=%s AND id=%s", (uid, run))
            return None, error
        # Debit and durable, replayable receipt are committed in the same transaction.
        cur.execute("""UPDATE velia_deepalpha_risk_runs SET state='ready', report=%s
            WHERE user_id=%s AND id=%s RETURNING id,price,report""",
                    (json.dumps(report, allow_nan=False), uid, run))
        return _payload(cur.fetchone()), None


def create(uid, key, data):
    assets, days, accepted = validate(data)
    key = projects.request_key(key)
    if not CAPACITY.acquire(blocking=False):
        raise Error("deepalpha_busy", 429)
    try:
        run, previous = _begin(uid, key, projects._hash([assets, days, accepted]), accepted)
        if previous is not None:
            return previous
        if run is None:
            raise Error("deepalpha_report_not_completed", 422)
        try:
            report = compute(assets, days)
        except Exception as exc:
            import requests
            if not isinstance(exc, (requests.RequestException, ValueError, TypeError, OverflowError)):
                _finish(uid, run, None, accepted)
                raise
            report = None
        receipt, error = _finish(uid, run, report, accepted)
        if error:
            raise Error(error, 402 if error == "deepalpha_insufficient_tokens" else 422)
        return receipt
    finally:
        CAPACITY.release()
