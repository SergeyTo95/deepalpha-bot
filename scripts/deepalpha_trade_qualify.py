#!/usr/bin/env python3
"""Offline reference for the Trading Lab SMA20, using bt accounting and ffn metrics."""
import argparse
import csv
import json
import math
import re
import sys
import time
from pathlib import Path

DAY = 86400
SYMBOL = "ASSET"
HEADER = ["time", "open", "high", "low", "close", "volume"]


def load_csv(path, now=None):
    with path.open(encoding="utf-8-sig") as stream:
        data = stream.read(262145)
    if len(data) > 262144:
        raise ValueError("CSV exceeds 256 KiB")
    cells = csv.reader(data.strip().splitlines())
    if next(cells, None) != HEADER:
        raise ValueError("expected time,open,high,low,close,volume")
    now = time.time() if now is None else now
    bars = []
    for line in cells:
        if len(line) != 6 or not re.fullmatch(r"[0-9]{1,10}", line[0]):
            raise ValueError("malformed CSV row")
        ts = int(line[0])
        op, hi, lo, close, vol = map(float, line[1:])
        if (ts % DAY or ts + DAY > now or (bars and ts != bars[-1][0] + DAY)
                or not all(1e-12 <= x <= 1e12 for x in (op, hi, lo, close))
                or not 0 <= vol <= 1e18 or lo > min(op, close) or hi < max(op, close)):
            raise ValueError("daily UTC candles must be consecutive, closed and valid")
        bars.append((ts, op, close))
    if not 120 <= len(bars) <= 720:
        raise ValueError("expected 120–720 closed daily candles")
    return bars


def validate_settings(capital, entry, stop, fee, slip):
    for x, lo, hi in ((capital, 100, 1e9), (entry, 1, 20), (stop, 1, 10), (fee, 0, 200), (slip, 0, 200)):
        if not lo <= x <= hi:
            raise ValueError("settings out of Trading Lab range")


def simulate(bars, start, end, *, capital, entry, stop, fee, slip, mode):
    import bt
    import ffn
    import pandas as pd

    # Encode each bar as two sequential observed prices, not as an intrabar path.
    values = {}
    events = {}
    for i in range(start, end):
        ts, op, close = bars[i]
        for offset, stage, price in ((0, "open", op), (DAY - 1, "close", close)):
            date = pd.Timestamp(ts + offset, unit="s")
            values[date] = price
            events[date] = (i, stage, price)

    class FixedRule(bt.Algo):
        def __init__(self):
            super().__init__()
            self.peak = capital
            self.drawdown = 0.0
            self.halted = False
            self.pending = False
            self.points = {}
            self.trades = 0
            self.fees = 0.0

        def __call__(self, target):
            i, stage, price = events[target.now]
            security = target.children[SYMBOL]
            qty = security.position
            # Observe before an execution at open, and after marking at close.
            equity = target.capital + qty * price * (1 - slip) * (1 - fee)
            self.peak = max(self.peak, equity)
            self.drawdown = max(self.drawdown, (self.peak - equity) / self.peak)
            if mode != "full_hold":
                self.halted |= self.drawdown >= stop
            if stage == "close":
                self.points[pd.Timestamp(bars[i][0], unit="s")] = equity
                last = bars[i - 19:i + 1]
                self.pending = i >= 29 and bars[i][2] > sum(b[2] for b in last) / 20
            else:
                want = not self.halted and (mode != "trend" or self.pending)
                delta = 0.0
                if qty and not want:
                    delta = -qty
                elif not qty and want:
                    budget = target.capital * (1.0 if mode == "full_hold" else entry)
                    delta = budget / ((price * (1 + slip)) * (1 + fee))
                if delta:
                    fill = price * (1 + math.copysign(slip, delta))
                    self.fees += abs(delta) * fill * fee
                    target.transact(delta, child=SYMBOL)
                    self.trades += 1
            return True

    def friction(qty, price):
        # bt books raw open. Convert this to effective fill plus fee as a cash fee.
        slip_price = price * (1 + math.copysign(slip, qty))
        return abs(qty) * (price * slip + slip_price * fee)

    rule = FixedRule()
    ticker = bt.Security(SYMBOL)
    strategy = bt.Strategy(mode, [rule], children=[ticker])
    frame = pd.Series(values, dtype=float).to_frame(SYMBOL)
    test = bt.Backtest(strategy, frame, initial_capital=capital, commissions=friction,
                       integer_positions=False, progress_bar=False)
    bt.run(test)
    # Backtest deep-copies the strategy; state must be read from the executed stack.
    executed = test.strategy.stack.algos[0]
    eq = pd.Series(executed.points, dtype=float)
    origin = eq.index[0] - pd.Timedelta(days=1)
    daily_return = pd.concat([pd.Series({origin: capital}), eq]).pct_change().dropna()
    sharpe = ffn.calc_sharpe(daily_return, rf=0.0, nperiods=365) if daily_return.std() > 0 else None
    return {
        "bars": len(eq), "ending_capital": float(eq.iloc[-1]),
        "return_pct": float((eq.iloc[-1] / capital - 1) * 100),
        "max_open_close_drawdown_pct": float(executed.drawdown * 100),
        "trades": executed.trades, "fees_paid_excludes_slippage": float(executed.fees),
        "risk_stop_triggered": executed.halted,
        "daily_sharpe_365": float(sharpe) if sharpe is not None and math.isfinite(sharpe) else None,
    }


def qualify(bars, *, capital=10000, entry_pct=20, stop_pct=10, fee_bps=10, slip_bps=10):
    validate_settings(capital, entry_pct, stop_pct, fee_bps, slip_bps)
    split = len(bars) * 7 // 10
    params = dict(capital=capital, entry=entry_pct / 100, stop=stop_pct / 100,
                  fee=fee_bps / 10000, slip=slip_bps / 10000)
    return {
        "strategy": "trend: daily close > SMA20, next open",
        "mode": "offline_paper_qualification", "annualization": 365,
        "holdout_start_utc_epoch": bars[split][0],
        "history": simulate(bars, 30, split, mode="trend", **params),
        "holdout": simulate(bars, split, len(bars), mode="trend", **params),
        "lab_benchmark_holdout": simulate(bars, split, len(bars), mode="lab_hold", **params),
        "full_buy_and_hold_holdout": simulate(bars, split, len(bars), mode="full_hold", **params),
        "assumptions": {"entry_pct": entry_pct, "stop_pct": stop_pct, "fee_bps": fee_bps,
                        "slip_bps": slip_bps, "initial_capital": capital},
        "limitations": [
            "All periods start flat and strategy parameters are fixed; first strategy action follows first closed bar.",
            "Drawdown uses open and close only; gaps can exceed the stop. No intrabar fills.",
            "Terminal valuation deducts approximate exit cost, not an invented closing transaction.",
            "Full buy-and-hold commits 100% without a stop, unlike the capped Lab benchmark.",
            "No funding, market impact or taxes; the holdout does not prove future returns.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--capital", type=float, default=10000)
    parser.add_argument("--entry-pct", type=float, default=20)
    parser.add_argument("--stop-pct", type=float, default=10)
    parser.add_argument("--fee-bps", type=float, default=10)
    parser.add_argument("--slip-bps", type=float, default=10)
    args = vars(parser.parse_args())
    try:
        bars = load_csv(args.pop("csv_file"))
        print(json.dumps(qualify(bars, **args), allow_nan=False, indent=2))
    except (ImportError, OSError, ValueError) as exc:
        print(f"qualification unavailable: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
