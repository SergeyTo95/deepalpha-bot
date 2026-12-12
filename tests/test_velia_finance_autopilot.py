from datetime import date
from decimal import Decimal
from desktop.finance_autopilot import build_attention


def item(key,kind,data):
    return {"id":key,"kind":kind,"name":key,"currency":"USD","data":data}


def ledger():
    return {"period_start":"2020-01-01","period_end":"2020-03-25","source":"test",
            "accounts":[{"id":"a","project":"p","currency":"USD"}],
            "transactions":[{"id":str(i),"account_id":"a","date":f"2020-02-{i+1:02d}",
                             "kind":"expense","amount":"10","category":"food"} for i in range(8)]+
                           [{"id":"large","account_id":"a","date":"2020-03-25","kind":"expense","amount":"100","category":"food"}]}


def test_due_across_month_and_no_unverified_overdue_recurring():
    plans={"records":[item("r","recurring",{"amount":"10","start":"2020-01-01","end":None,"day_of_month":1,"direction":"expense"})]}
    r=build_attention(plans,None,date(2020,3,25))
    assert len(r["alerts"])==1 and r["alerts"][0]["due"]=="2020-04-01"
    assert r["alerts"][0]["paid_verified"] is False


def test_unusual_expense_with_baseline():
    r=build_attention({"records":[]},ledger(),date(2020,3,25))
    assert r["unusual_expense_count"]==1
    assert r["unusual_expenses"][0]["historical_median"]=="10"
    assert r["unusual_expenses"][0]["status"]=="review_only"


def test_insufficient_history_not_classified():
    s=ledger();s["transactions"]=s["transactions"][-2:]
    assert build_attention({"records":[]},s,date(2020,3,25))["unusual_expense_count"]==0


def test_budget_and_no_projection_for_sparse_records():
    p={"records":[item("b","budget",{"month":"2020-03","project":"p","category":"food","limit":"50"})]}
    r=build_attention(p,ledger(),date(2020,3,25))
    assert r["alerts"][0]["code"]=="budget_exceeded"
    assert r["budget_forecasts"][0]["projected_month_end"] is None


def test_no_data_not_claimed_verified():
    r=build_attention({"records":[]},None,date(2020,3,25))
    assert r["ledger_available"] is False and r["automated_delivery"] is False


def test_settled_invoice_not_alerted():
    p={"records":[item("i","invoice",{"counterparty":"A","reference":"1","issued":"2020-01-01","due":"2020-02-01","total":"100","paid":"100","direction":"payable"})]}
    assert build_attention(p,None,date(2020,3,25))["alert_count"]==0


def test_projection_with_three_expenses_and_covered_dates():
    s=ledger()
    s["transactions"] += [
        {"id":"m1","account_id":"a","date":"2020-03-02","kind":"expense","amount":"20","category":"food"},
        {"id":"m2","account_id":"a","date":"2020-03-10","kind":"expense","amount":"20","category":"food"}]
    p={"records":[item("b","budget",{"month":"2020-03","project":"p","category":"food","limit":"160"})]}
    r=build_attention(p,s,date(2020,3,25))
    assert r["alerts"][0]["code"]=="budget_projected_excess"
    assert Decimal(r["budget_forecasts"][0]["projected_month_end"])==Decimal("173.6")


def test_currency_and_category_isolation():
    s=ledger()
    for t in s["transactions"][:-1]:
        t["category"]="other"
    assert build_attention({"records":[]},s,date(2020,3,25))["unusual_expense_count"]==0
