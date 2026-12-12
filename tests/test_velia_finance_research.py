from decimal import Decimal
from unittest.mock import Mock
import io,json
import pytest
from desktop.finance import FinanceError
from desktop.finance_research import annual_facts,peer_comparison,macro_history,sec_annual

ACC="0000000123-21-000001"
START="2020-01-01"
END="2020-12-31"
ASOF="2021-03-01"


def fact(value,**overrides):
    return {**{"accn":ACC,"form":"10-K","start":START,"end":END,"filed":"2021-02-01","val":value},**overrides}


def doc(rows):
    return {"cik":123,"entityName":"Example","facts":{"us-gaap":{"Revenues":{"units":{"USD":rows}}}}}


def test_exact_annual_accession_period():
    r=annual_facts(doc([fact(100),fact(999,start="2020-10-01"),fact(777,accn="0000000123-22-000001")]),"123",ACC,START,END,ASOF)
    assert r["metrics"]["revenue"]["value"]=="100"
    assert r["metrics"]["net_income"]["value"] is None


def test_conflicting_facts_not_guessed():
    d=doc([fact(100),fact(200)])
    d["facts"]["us-gaap"]["NetIncomeLoss"]={"units":{"USD":[fact(10)]}}
    r=annual_facts(d,"123",ACC,START,END,ASOF)
    assert r["metrics"]["revenue"]["status"]=="conflict"
    assert r["metrics"]["revenue"]["value"] is None


def test_future_filing_excluded():
    with pytest.raises(FinanceError):
        annual_facts(doc([fact(100,filed="2021-04-01")]),"123",ACC,START,END,ASOF)


def test_sec_disabled(monkeypatch):
    monkeypatch.delenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED",raising=False)
    with pytest.raises(FinanceError):
        sec_annual("123",ACC,START,END,ASOF)


def peer(name,**kw):
    return {**{"name":name,"currency":"USD","period_start":START,"period_end":END,"market_date":ASOF,
            "source":"annual report","market_source":"manual close","revenue":"100","net_income":"10",
            "operating_income":"20","equity":"50","market_cap":"200","debt":"30","cash":"10","ebitda":"25"},**kw}


def test_peers_and_negative_profit():
    r=peer_comparison({"companies":[peer("A"),peer("B",net_income="-5")]})
    assert r["companies"][0]["pe"]=="20"
    assert Decimal(r["companies"][0]["ev_ebitda"])==Decimal("8.8")
    assert r["companies"][1]["pe"] is None
    assert not r["verified"]


def test_peer_dates_rejected():
    with pytest.raises(FinanceError):
        peer_comparison({"companies":[peer("A"),peer("B",market_date="2021-03-02")]})


def test_macro_null_and_negative(monkeypatch):
    from desktop.finance import today
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    y=today().year
    rows=[{"countryiso3code":"TUR","indicator":{"id":"NY.GDP.MKTP.KD.ZG"},"date":str(y-1),"value":-1.5},
          {"countryiso3code":"TUR","indicator":{"id":"NY.GDP.MKTP.KD.ZG"},"date":str(y),"value":None}]
    opener=Mock();opener.open.return_value=io.BytesIO(json.dumps([{"pages":1},rows]).encode())
    r=macro_history("TUR","gdp_growth",opener=opener,catalog={"countries":[{"code":"TUR"}]})
    assert r["observations"][-2]["value"]=="-1.5"
    assert r["observations"][-1]["value"] is None
    assert len(r["observations"])==10
    assert "api.worldbank.org" in opener.open.call_args.args[0].full_url


def test_macro_rejects_arbitrary_host():
    with pytest.raises(FinanceError):
        macro_history("https://example.org","gdp_growth")


def test_country_catalog_pagination_and_aggregate_filter(monkeypatch):
    from desktop.finance_research import country_catalog
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    def row(code,name,region="Europe & Central Asia",region_id="ECS"):
        return {"id":code,"name":name,"region":{"id":region_id,"value":region}}
    pages=[
        [{"page":1,"pages":2,"total":3},[row("ISL","Iceland"),row("WLD","World","Aggregates","NA")]],
        [{"page":2,"pages":2,"total":3},[row("GRL","Greenland")]]]
    opener=Mock()
    opener.open.side_effect=[io.BytesIO(json.dumps(x).encode()) for x in pages]
    r=country_catalog(opener=opener)
    assert [c["code"] for c in r["countries"]]==["GRL","ISL"]
    assert r["count"]==2


def test_country_not_in_catalog_rejected(monkeypatch):
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    opener=Mock()
    with pytest.raises(FinanceError):
        macro_history("WLD","gdp_growth",opener=opener,catalog={"countries":[{"code":"ISL"}]})
    opener.open.assert_not_called()
