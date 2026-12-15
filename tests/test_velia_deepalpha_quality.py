import json
import pytest
from services.velia_deepalpha_quality import (
    DAY_MS, SECONDARY_URL, bybit_secondary, normalize_binance, qualify_prices,
)

BOUNDARY = 19999 * DAY_MS

def rows():
    return [[t, "100", "120", "90", "110", "5", t + DAY_MS - 1] for t in
            range(BOUNDARY - 3*DAY_MS, BOUNDARY, DAY_MS)]

@pytest.mark.parametrize("idx,value", [(2,"99"),(3,"111"),(4,"NaN"),(4,"0"),(5,"-1"),(5,"Infinity"),(6,BOUNDARY)])
def test_reject_invalid_bar(idx, value):
    raw=rows()
    raw[1][idx]=value
    with pytest.raises(ValueError):
        normalize_binance(raw,2,BOUNDARY)

def test_duplicate():
    raw=rows()
    raw[-1]=raw[0]
    with pytest.raises(ValueError, match="misaligned_bars"):
        normalize_binance(raw,2,BOUNDARY)

def test_secondary_bounded_and_on_demand():
    series=normalize_binance(rows(),2,BOUNDARY)
    def fetch(url, *, params, timeout):
        assert url==SECONDARY_URL and timeout==4 and params["limit"]==3
        assert params["symbol"]=="BTCUSDT" and params["category"]=="spot"
        assert params["end"]==BOUNDARY-1
        return json.dumps({"retCode":0,"result":{"symbol":"BTCUSDT","category":"spot",
            "list":[[str(x.open_ms),"100","120","90","110"] for x in reversed(series)]}})
    checks=[]
    def secondary(asset, starts):
        checks.append(starts)
        return bybit_secondary(asset,starts,fetch)
    assert qualify_prices("BTC",series,secondary)["state"]=="single_source"
    assert not checks
    assert qualify_prices("BTC",series,secondary,force=True)["state"]=="cross_checked"
    assert len(checks)==1

def test_bybit_wrong_or_missing_market_not_accepted():
    series=normalize_binance(rows(),2,BOUNDARY)
    def wrong_market(*a, **kw):
        return json.dumps({"retCode":0,"result":{"symbol":"BTCUSD","category":"spot","list":[]}})
    def secondary(asset,starts):
        return bybit_secondary(asset,starts,wrong_market)
    assert qualify_prices("BTC",series,secondary,force=True)["state"]=="unverified"

def test_flag_comparison_is_not_fallback():
    raw=rows()
    raw[-1][5]="0"
    series=normalize_binance(raw,2,BOUNDARY)
    quality=qualify_prices("BTC",series,lambda asset,starts:{starts[-1]:99.0})
    assert quality["state"]=="disagreement"
    assert quality["discrepancies"][0]["close_diff_pct"]==10.0
    assert series[-1].close==110.0


def test_ccxt_adapter_calls_only_public_and_checks_exact_spot_market():
    from scripts.qualify_deepalpha_ccxt import fetch_asset
    from services.velia_deepalpha_quality import DAY_MS
    days = (20_001*DAY_MS,20_002*DAY_MS)
    class Stub:
        apiKey=secret=''
        def public_get_v5_market_kline(self, params):
            assert params['category']=='spot' and params['symbol']=='BTCUSDT'
            assert params['start']==days[0] and params['end']==days[-1]+DAY_MS-1
            return {'retCode':0,'result':{'category':'spot','symbol':'BTCUSDT','list':[
                [str(day),'12','13','11','12.50','100','1000'] for day in days
            ]}}
    assert fetch_asset(Stub(),'BTC',days)=={day:12.5 for day in days}
