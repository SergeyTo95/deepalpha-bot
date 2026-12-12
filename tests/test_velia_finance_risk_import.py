from decimal import Decimal
import pytest
from desktop.finance import FinanceError
from desktop.finance_risk import concentration
from desktop.finance_import import prepare_import

REV="a"*32
OP="import-operation-001"
CSV="date,kind,amount,currency,account_id,category\n2020-01-02,expense,10,USD,a,food\n"


def snapshot():
    return {"period_start":"2020-01-01","period_end":"2020-01-31","source":"test",
            "accounts":[{"id":"a","project":"P","currency":"USD","balance":"100",
                         "restricted":"0","due":"0","liquid":True,"as_of":"2020-01-31"}],
            "transactions":[]}


def test_concentration():
    r=concentration({"currency":"USD","positions":[{"id":"a","value":"60","shock_percent":"-20"},
                                                     {"id":"b","value":"40","shock_percent":"-10"}]})
    assert Decimal(r["hhi"])==Decimal(".52")
    assert Decimal(r["scenario_value"])==84
    assert Decimal(r["top_one_percent"])==60


def test_atomic_prepare_and_stable_digest():
    s=snapshot()
    updated,p=prepare_import(s,CSV,REV,OP)
    assert len(updated["transactions"])==1 and s["transactions"]==[]
    assert updated["accounts"][0]["balance"]=="100"
    assert p["saved"] is False
    assert prepare_import(s,CSV,REV,OP)[1]["preview_hash"]==p["preview_hash"]
    assert prepare_import(s,CSV.replace(",10,",",11,"),REV,OP)[1]["preview_hash"]!=p["preview_hash"]


def test_duplicates_and_wrong_currency_rejected():
    updated,_=prepare_import(snapshot(),CSV,REV,OP)
    for s,source in [(updated,CSV),(snapshot(),CSV.replace("USD","EUR")),
                     (snapshot(),CSV+CSV.splitlines()[1]+"\n")]:
        with pytest.raises(FinanceError):
            prepare_import(s,source,REV,OP)


def test_date_outside_coverage():
    with pytest.raises(FinanceError):
        prepare_import(snapshot(),CSV.replace("2020-01-02","2020-02-02"),REV,OP)
