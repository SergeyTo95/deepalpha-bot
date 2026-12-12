from decimal import Decimal
import io
import pytest
from unittest.mock import Mock
from desktop.finance import FinanceError
from desktop.finance_center import calculate, catalog
from desktop.finance_import import preview_csv
from desktop.finance_market import ecb_rate


def calc(tool, **kw):
    return calculate(tool, kw, "USD")


def test_catalog():
    assert len(catalog()["tools"]) == 10
    assert len(catalog()["roles"]) == 9


def test_business_and_gap():
    r=calc("business", opening="10", revenue="2", expenses="8", growth="0", months="3")
    assert r["first_negative_month"] == 2
    assert Decimal(r["results"]["closing_cash"]) == -8


def test_zero_interest_loan():
    assert Decimal(calc("loan",principal="1200",annual_rate="0",months="12")["results"]["monthly_payment"]) == 100


def test_compound_zero_rate():
    assert Decimal(calc("compound",principal="100",contribution="10",annual_rate="0",months="12")["results"]["ending_value"]) == 220


def test_dcf_terminal_validation():
    with pytest.raises(FinanceError):
        calc("dcf",fcff="100",growth="1",discount="2",terminal_growth="2",years="3",cash="0",debt="0")


def test_saas_zero_churn():
    r=calc("saas",customers="10",arpu="20",margin="80",churn="0",cac="100")
    assert Decimal(r["results"]["mrr"]) == 200
    assert r["results"]["simple_ltv"] is None


def test_break_even_negative_contribution():
    assert calc("break_even",fixed="10",price="1",variable="2")["results"]["break_even_units"] is None


def test_pnl():
    r=calc("pnl",revenue="100",cogs="40",opex="20",da="5",interest="2",tax="6")
    assert Decimal(r["results"]["net_profit"]) == 27


def test_stress_total_loss():
    assert Decimal(calc("stress",value="10",shock="-100")["results"]["scenario_value"]) == 0


def test_import_duplicates_no_commit():
    header="date,kind,amount,currency,account_id,category\n"
    line="2020-01-01,expense,10,USD,a,food\n"
    r=preview_csv(header+line+line)
    assert r["possible_duplicates"] == 1 and r["saved"] is False


def test_import_rejects_unknown_columns():
    with pytest.raises(FinanceError):
        preview_csv("date,amount,secret\n2020-01-01,10,private")


def test_ecb_disabled(monkeypatch):
    monkeypatch.delenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED",raising=False)
    with pytest.raises(FinanceError):
        ecb_rate("USD")


def test_ecb_source_and_date(monkeypatch):
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    opener=Mock()
    opener.open.return_value=io.BytesIO(b"CURRENCY,CURRENCY_DENOM,TIME_PERIOD,OBS_VALUE\nUSD,EUR,2020-01-01,1.1\n")
    r=ecb_rate("USD",opener=opener)
    assert r["rate"]=="1.1" and r["tradable_quote"] is False
    assert opener.open.call_args.args[0].full_url.startswith("https://data-api.ecb.europa.eu/")
