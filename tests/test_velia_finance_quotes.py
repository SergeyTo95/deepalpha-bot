from datetime import datetime,timezone,timedelta
from decimal import Decimal
import io
import json
import pytest
from desktop.finance import FinanceError
from desktop.finance_quotes import QuoteCache,parse_quotes,ASSETS,URL

NOW=datetime(2026,1,1,12,tzinfo=timezone.utc)
def payload(stamp=NOW.isoformat(),price=100):
    return {"status":{"error_code":0},"data":[{"id":1,"symbol":"BTC","quote":{"USD":{"price":price,"last_updated":stamp}}}]}

def test_parses_reference_quote_and_missing():
    r=parse_quotes(payload(),NOW)
    assert r["quotes"][0]["price"]=="100"
    assert r["quotes"][0]["observed_at"]==NOW.isoformat()
    assert len(r["missing"])==len(ASSETS)-1 and not r["saved"] and not r["tradable_quote"]

def test_array_quote_variant():
    doc=payload()
    doc["data"][0]["quote"]=[{"symbol":"USD","price":Decimal("0.123456"),"last_updated":NOW.isoformat()}]
    assert parse_quotes(doc,NOW)["quotes"][0]["price"]=="0.123456"

def test_reject_stale_future_and_invalid():
    for doc in [payload((NOW-timedelta(minutes=11)).isoformat()),payload((NOW+timedelta(minutes=1)).isoformat()),payload(price=-1),payload(price=True),payload(price="100")]:
        with pytest.raises(FinanceError):parse_quotes(doc,NOW)
    doc=payload();doc["data"][0]["symbol"]="ETH"
    with pytest.raises(FinanceError):parse_quotes(doc,NOW)

class Opener:
    def __init__(self):self.calls=0
    def open(self,req,timeout):
        self.calls+=1
        assert req.full_url==URL and timeout==8
        return io.BytesIO(json.dumps(payload()).encode())

def test_gate_cache_and_isolation(monkeypatch):
    monkeypatch.delenv("VELIA_FINANCE_CMC_ENABLED",raising=False)
    monkeypatch.setenv("VELIA_FINANCE_CMC_API_KEY","test-key")
    opener=Opener();clock=[0]
    cache=QuoteCache(opener=opener,monotonic=lambda:clock[0],clock=lambda:NOW)
    with pytest.raises(FinanceError):cache.load()
    assert opener.calls==0
    monkeypatch.setenv("VELIA_FINANCE_CMC_ENABLED","true")
    first=cache.load();first["quotes"][0]["price"]="1"
    assert cache.load()["quotes"][0]["price"]=="100" and opener.calls==1
    clock[0]=301
    assert cache.load()["quotes"][0]["price"]=="100" and opener.calls==2
    monkeypatch.delenv("VELIA_FINANCE_CMC_API_KEY")
    with pytest.raises(FinanceError):cache.load()

def test_failure_cooldown(monkeypatch):
    monkeypatch.setenv("VELIA_FINANCE_CMC_ENABLED","true")
    monkeypatch.setenv("VELIA_FINANCE_CMC_API_KEY","test-key")
    class Broken:
        calls=0
        def open(self,*a,**k):
            self.calls+=1
            raise OSError("secret")
    opener=Broken();clock=[0]
    cache=QuoteCache(opener=opener,monotonic=lambda:clock[0],clock=lambda:NOW)
    with pytest.raises(FinanceError) as err:cache.load()
    assert err.value.code=="finance_market_unavailable"
    with pytest.raises(FinanceError) as err:cache.load()
    assert err.value.code=="finance_market_busy" and opener.calls==1
    clock[0]=61
    with pytest.raises(FinanceError):cache.load()
    assert opener.calls==2
