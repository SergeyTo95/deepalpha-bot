from datetime import datetime,timezone
from decimal import Decimal
import io,json
from unittest.mock import Mock
import pytest
from desktop.finance import FinanceError
from desktop.finance_terminal import indicators,public_candles

def candles(n=40):
    return [{"time":i*3600,"open":"100","high":"100","low":"100","close":"100","volume":"1"} for i in range(n)]

def test_constant_indicators():
    r=indicators(candles(),60,40*3600)
    assert r["indicators"]["sma20"]=="100"
    assert r["indicators"]["rsi14"]=="50"
    assert r["indicators"]["macd"]=="0"
    assert r["indicators"]["bollinger_lower"]=="100"

def test_gap_resets_history():
    rows=candles();del rows[-3]
    r=indicators(rows,60,40*3600)
    assert r["gap_detected"] and r["contiguous_bars"]==2
    assert r["indicators"]["rsi14"] is None

def test_unclosed_and_invalid_candle_rejected():
    with pytest.raises(FinanceError):indicators(candles(),60,39*3600)
    rows=candles();rows[0]["low"]="101"
    with pytest.raises(FinanceError):indicators(rows,60,40*3600)

def test_provider_drops_last(monkeypatch):
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    monkeypatch.setenv("VELIA_FINANCE_KRAKEN_ENABLED","true")
    opener=Mock()
    doc={"error":[],"result":{"XXBTZUSD":[[i*3600,"100","100","100","100","100","1",1] for i in range(41)],"last":144000}}
    opener.open.return_value=io.BytesIO(json.dumps(doc).encode())
    r=public_candles("BTC/USD",60,opener=opener,now=datetime.fromtimestamp(40*3600,timezone.utc))
    assert r["contiguous_bars"]==40 and r["last_closed_at"]==40*3600
    assert not r["production_qualified"]

def test_disabled_and_unsupported_pair(monkeypatch):
    monkeypatch.delenv("VELIA_FINANCE_KRAKEN_ENABLED",raising=False)
    with pytest.raises(FinanceError):public_candles("BTC/USD",60)
    with pytest.raises(FinanceError):public_candles("https://example.org",60)
