"""Operator-only, read-only qualification adapters. Never imported by gateway routes.

No account credentials, private tools, arbitrary provider names or model calls.
Install optional requirements in a separate trusted CPU environment.
"""
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from desktop.finance import day, fail, today

PAIRS = frozenset({"BTC/USD", "ETH/USD", "SOL/USD", "BTC/EUR", "ETH/EUR"})
MAX_DAYS = 90


def decimal_string(value):
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):
        fail("finance_market_invalid_data")
    try:
        v = Decimal(str(value))
    except InvalidOperation:
        fail("finance_market_invalid_data")
    if not v.is_finite() or not Decimal("1e-36") <= v <= Decimal("1e30"):
        fail("finance_market_invalid_data")
    return format(v, "f")


def crypto_quote(symbol, *, factory=None, now=None):
    if not isinstance(symbol,str) or symbol not in PAIRS:
        fail("finance_market_unsupported_pair")
    if factory is None:
        import ccxt
        factory = ccxt.kraken
    exchange = factory({"enableRateLimit": True, "timeout": 8000,
                        "apiKey": "", "secret": "", "password": ""})
    # This is a manually invoked public endpoint, never a model-selected method.
    data = exchange.fetch_ticker(symbol)
    if not isinstance(data,dict) or data.get("symbol") != symbol:
        fail("finance_market_invalid_data")
    value = decimal_string(data.get("last"))
    current = now or datetime.now(timezone.utc)
    stamp = data.get("timestamp")
    observed = None
    if stamp is not None:
        if type(stamp) is not int or not 0 < stamp <= int(current.timestamp()*1000)+60000:
            fail("finance_market_invalid_timestamp")
        observed = datetime.fromtimestamp(stamp/1000,timezone.utc).isoformat()
    return {"source":"Kraken via CCXT","instrument":symbol,"venue":"kraken",
            "base":symbol.split("/")[0],"quote":symbol.split("/")[1],"last":value,
            "observed_at":observed,"retrieved_at":current.isoformat(),
            "freshness_verified":False,"precision":"provider_parsed",
            "tradable_quote":False,"production_qualified":False}


def equity_history(symbol,start,end,*,client=None):
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z]{1,5}",symbol):
        fail("finance_market_unsupported_symbol")
    first,last = day(start),day(end)
    if first>last or last>today() or last-first>timedelta(days=MAX_DAYS):
        fail("finance_market_invalid_period")
    if client is None:
        from openbb import obb
        client = obb
    result = client.cboe.equity.historical(symbol=symbol,start_date=start,end_date=end)
    if getattr(result,"warnings",None):
        fail("finance_market_provider_warning")
    items = result.results
    if not isinstance(items,list) or not 1<=len(items)<=MAX_DAYS+1:
        fail("finance_market_invalid_data")
    points=[]
    for item in items:
        row = item if isinstance(item,dict) else item.model_dump()
        stamp=row["date"]
        if isinstance(stamp,date) and not isinstance(stamp,datetime):
            stamp=stamp.isoformat()
        when=day(stamp)
        if not first<=when<=last:
            fail("finance_market_invalid_data")
        points.append({"date":stamp,"close":decimal_string(row["close"])})
    points.sort(key=lambda p:p["date"])
    if len({p["date"] for p in points})!=len(points):
        fail("finance_market_invalid_data")
    # Do not invent currency, total-return adjustment, exchange or completeness.
    return {"source":"Cboe via OpenBB V5","symbol":symbol,"observations":points,
            "currency":None,"adjustment_verified":False,"coverage_verified":False,
            "production_qualified":False}
