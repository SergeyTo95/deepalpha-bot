"""Release-mode DeepAlpha: analyze supplied candles only; no providers or billing."""
from datetime import datetime, timezone
import statistics
from services.velia_deepalpha_portfolio import evaluate_portfolio, validate_prices
from services.velia_deepalpha_stress import summarize, correlation


def analyze(payload):
    if not isinstance(payload, dict) or payload.get("same_quote") is not True:
        raise ValueError("deepalpha_csv_currency_required")
    mode = payload.get("mode")
    common = {"mode", "assets", "dates", "prices", "same_quote"}
    if mode == "portfolio" and set(payload) <= common | {"weights", "fee_bps"}:
        return evaluate_portfolio({k: v for k, v in payload.items() if k not in {"mode", "same_quote"}})
    if mode != "pair" or set(payload) - (common | {"days"}):
        raise ValueError("deepalpha_csv_invalid_mode")
    assets, dates, _ = validate_prices(payload, min_assets=2,max_assets=2,min_closes=31,max_closes=731)
    days = payload.get("days", len(dates) - 1)
    if type(days) is not int or not 30 <= days <= 365 or days + 1 > len(dates):
        raise ValueError("deepalpha_csv_insufficient_period")
    dates = dates[-days-1:]
    rows = payload["prices"][-days-1:]
    series = list(zip(*rows, strict=True))
    returns, metrics = [], []
    for asset, prices in zip(assets, series, strict=True):
        daily = [b/a-1 for a,b in zip(prices, prices[1:])]
        peak, loss = prices[0], 0.
        for price in prices:
            peak, loss = max(peak, price), min(loss, price/max(peak,price)-1)
        returns.append(daily)
        metrics.append({"asset":asset, "return_pct":round((prices[-1]/prices[0]-1)*100,2),
                        "max_drawdown_pct":round(loss*100,2),
                        "daily_volatility_pct":round(statistics.stdev(daily)*100,2),
                        "worst_day_pct":round(min(daily)*100,2)})
    return {"version":2,"assets":assets,"days":days,"metrics":metrics,
            "as_of":dates[-1]+"T23:59:59+00:00","source":"user_csv",
            "indexed_close":[[round(100*p/row[0],7) for p in row] for row in series],
            "close_times":[int(datetime.fromisoformat(d+"T23:59:59+00:00").astimezone(timezone.utc).timestamp()) for d in dates],
            "correlation":correlation(*returns), "stress":summarize(assets,returns)}
