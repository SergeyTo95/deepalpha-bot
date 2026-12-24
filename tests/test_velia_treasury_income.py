from datetime import datetime,timezone,date,timedelta
from decimal import Decimal
import pytest
from services import velia_treasury_income as income

NOW=datetime(2026,12,24,14,0,tzinfo=timezone.utc)

def test_period_and_contribution_not_profit():
    p,start,end=income.period_bounds("7",NOW)
    assert (start,end)==(date(2026,12,18),date(2026,12,25))
    data={"card":[(2,2998,500,0)],"usdt":[(1,Decimal("10.39"))],
          "model":[(3,2,Decimal("0.00123"))],"closed":None,"unmatched":[(1,)]}
    result=income.summarize(p,start,end,data)
    assert result["card_usd"]==Decimal("29.98")
    assert result["nominal_gross_usd"]==Decimal("40.37")
    assert result["known_result_usd"]==Decimal("35.36877")
    assert not result["complete"] and result["reconciled_net_cents"] is None
    assert result["model_priced"]==2 and result["unmatched"]==1
    assert income.summarize(p,start,end,{**data,"usdt":None})["nominal_gross_usd"] is None
    assert income.summarize(p,start,end,{**data,"model":None})["known_result_usd"] is None

def test_manual_verified_totals_replace_not_add_to_automatic_records():
    values=(2000,1000,500,100,200,400,300,100)
    assert income.daily_totals(values)==(3500,1100,2400)
    p,start,end=income.period_bounds("today",NOW)
    data={"card":[(1,2000,100,0)],"usdt":[(1,Decimal("10"))],"closed":[(start,2,*values)]}
    result=income.summarize(p,start,end,data)
    assert result["complete"] and result["reconciled_net_cents"]==2400
    assert result["reconciled_gross_cents"]==3500
    assert not income.summarize("all",None,end,data)["complete"]
    assert not income.summarize("7",start-timedelta(days=6),end,data)["complete"]

@pytest.mark.parametrize("bad",["", "-1","1e2","0.999","NaN","1,5","10000000000",None,1])
def test_reject_invalid_money(bad):
    with pytest.raises(income.IncomeError): income.cents(bad)

def test_exact_cents_and_date_bounds():
    assert income.cents("0.01")==1 and income.cents("12.99")==1299
    assert income.cents("0")==0
    for raw in ("2026-12-25","2026-02-31","2019-10-01","<script>"):
        with pytest.raises(income.IncomeError): income.parse_day(raw,NOW)


def test_financial_panel_shows_known_turnover_not_fake_profit(monkeypatch):
    from services import velia_owner_console as owner
    dates=income.period_bounds("today",NOW)
    data={"card":[(1,1499,100,0)],"usdt":[(1,Decimal("10.39"))],
          "model":[(2,1,Decimal("0.0003234"))],"closed":[],"unmatched":[(1,)]}
    monkeypatch.setattr(income,"report",lambda period:income.summarize(*dates,data))
    page=owner.treasury_income_panel("today",None,None)
    assert "25.38" in page and "10.390000" in page
    assert "Чистый результат" in page and "Нет данных" in page
    assert "не чистая прибыль" in page and "не включены" in page
    assert "<form" not in page
