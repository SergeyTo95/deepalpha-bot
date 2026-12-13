"""Fixed, read-only reference market prices. No user data sent upstream.
Requires explicit operator approval of the commercial data license and a key.
Cache is process-local, temporary, and never persisted in a portfolio.
"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json
import os
import threading
import time
from urllib.request import Request, build_opener
from desktop.finance import FinanceError, fail, number
from desktop.finance_market import NoRedirect

ASSETS={1:("BTC","Bitcoin"),1027:("ETH","Ethereum"),5426:("SOL","Solana"),
        1839:("BNB","BNB"),52:("XRP","XRP"),2010:("ADA","Cardano"),
        74:("DOGE","Dogecoin"),5805:("AVAX","Avalanche"),1975:("LINK","Chainlink"),
        6636:("DOT","Polkadot")}
URL="https://pro-api.coinmarketcap.com/v3/cryptocurrency/quotes/latest?id="+",".join(map(str,ASSETS))+"&convert=USD"
TTL=300
COOLDOWN=60
MAX_AGE=timedelta(minutes=10)
LIMIT=256*1024
def configured():
    return (os.getenv("VELIA_FINANCE_CMC_ENABLED","false").lower()=="true"
            and bool(os.getenv("VELIA_FINANCE_CMC_API_KEY","").strip()))

def parse_quotes(doc, now):
    if not isinstance(doc,dict) or not isinstance(doc.get("status"),dict) or doc["status"].get("error_code")!=0:
        fail("finance_market_invalid_data")
    rows=doc.get("data")
    if not isinstance(rows,list) or not 1<=len(rows)<=len(ASSETS):
        fail("finance_market_invalid_data")
    seen=set(); quotes=[]
    for row in rows:
        if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"] not in ASSETS or row["id"] in seen:
            fail("finance_market_invalid_data")
        ident=row["id"];seen.add(ident)
        symbol,name=ASSETS[ident]
        if row.get("symbol")!=symbol:fail("finance_market_invalid_data")
        raw=row.get("quote")
        # API reference variants use either a currency map or an array with symbol.
        if isinstance(raw,dict):
            q=raw.get("USD")
        elif isinstance(raw,list):
            usd=[x for x in raw if isinstance(x,dict) and x.get("symbol")=="USD"]
            q=usd[0] if len(usd)==1 else None
        else:q=None
        if not isinstance(q,dict):fail("finance_market_invalid_data")
        price=q.get("price")
        if isinstance(price,bool) or not isinstance(price,(int,Decimal)):
            fail("finance_market_invalid_data")
        price=Decimal(price)
        if not price.is_finite() or not Decimal("1e-12")<=price<=Decimal("1e12"):
            fail("finance_market_invalid_data")
        try:
            stamp=q["last_updated"]
            if not isinstance(stamp,str) or len(stamp)>40:raise ValueError()
            observed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
            if observed.tzinfo is None:raise ValueError()
            observed=observed.astimezone(timezone.utc)
        except (KeyError,TypeError,ValueError,OverflowError):
            fail("finance_market_invalid_data")
        if observed>now+timedelta(seconds=5):fail("finance_market_invalid_data")
        # Partial availability is explicit; stale assets never get a current price.
        if now-observed>MAX_AGE:continue
        quotes.append({"id":ident,"asset":symbol,"name":name,"price":number(price),
                       "observed_at":observed.isoformat(),"currency":"USD"})
    if not quotes:fail("finance_market_stale")
    return {"quotes":quotes,"missing":[symbol for ident,(symbol,_) in ASSETS.items() if ident not in {q["id"] for q in quotes}],
            "source":"CoinMarketCap","source_url":"https://coinmarketcap.com/",
            "retrieved_at":now.isoformat(),"tradable_quote":False,"saved":False,
            "cache_seconds":TTL,"valuation_only":True}

class QuoteCache:
    def __init__(self,*,opener=None,monotonic=time.monotonic,clock=None):
        self.opener=opener
        self.monotonic=monotonic
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.lock=threading.Lock()
        self.cached=None
        self.expires=0
        self.retry_at=0

    def load(self):
        if not configured():raise FinanceError("finance_quotes_not_configured",503)
        if not self.lock.acquire(blocking=False):raise FinanceError("finance_market_busy",429)
        try:
            current=self.monotonic()
            if self.cached is not None and current<self.expires:
                result=deepcopy(self.cached)
                now=self.clock()
                result["quotes"]=[q for q in result["quotes"] if now-datetime.fromisoformat(q["observed_at"])<=MAX_AGE]
                present={q["id"] for q in result["quotes"]}
                result["missing"]=[symbol for ident,(symbol,_) in ASSETS.items() if ident not in present]
                if result["quotes"]:return result
                raise FinanceError("finance_market_stale",503)
            if current<self.retry_at:raise FinanceError("finance_market_busy",429)
            # Fixed batch, at most one upstream request each five minutes after success;
            # failed requests back off without unbounded queues.
            self.retry_at=current+COOLDOWN
            self.cached=None
            key=os.environ["VELIA_FINANCE_CMC_API_KEY"].strip()
            req=Request(URL,headers={"Accept":"application/json","X-CMC_PRO_API_KEY":key,"User-Agent":"VELIA-Finance/1.0"})
            try:
                with (self.opener or build_opener(NoRedirect())).open(req,timeout=8) as response:
                    body=response.read(LIMIT+1)
                if len(body)>LIMIT:fail("finance_market_response_limit")
                result=parse_quotes(json.loads(body,parse_float=Decimal),self.clock())
            except FinanceError:raise
            except Exception:
                # Never expose request, key, upstream body or exception text.
                raise FinanceError("finance_market_unavailable",503) from None
            self.cached=deepcopy(result)
            self.expires=self.monotonic()+TTL
            return result
        finally:self.lock.release()
