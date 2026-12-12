from datetime import date
from decimal import Decimal
import pytest
from desktop.finance import FinanceError
from desktop.finance_plans import validate_plans,edit_plans,report
from desktop.finance_store import FinanceStore


def record(id,kind,data):
    return {"id":id,"kind":kind,"name":id,"currency":"USD","data":data}


def budget(id="b"):
    return record(id,"budget",{"month":"2020-02","project":"p","category":"food","limit":"100"})


def snapshot():
    return {"period_start":"2020-02-01","period_end":"2020-02-29","source":"test",
            "accounts":[{"id":"a","project":"p","currency":"USD"}],
            "transactions":[{"id":"1","account_id":"a","date":"2020-02-02","kind":"expense","amount":"25","category":"food"},
                            {"id":"2","account_id":"a","date":"2020-02-02","kind":"transfer_out","amount":"20","category":"food"}]}


def test_budget_from_recorded_expense():
    r=report({"records":[budget()]},snapshot(),"2020-02",date(2020,2,29))["budgets"][0]
    assert r["recorded_spend"]=="25" and r["remaining_against_recorded"]=="75" and not r["verified_complete"]


def test_unknown_missing_ledger():
    r=report({"records":[budget()]},None,"2020-02",date(2020,2,29))["budgets"][0]
    assert r["recorded_spend"] is None and r["remaining_against_recorded"] is None


def test_duplicate_envelope_rejected():
    with pytest.raises(FinanceError):
        validate_plans({"records":[budget(),budget("b2")]})


def test_monthly_clamp_and_goal():
    plans={"records":[record("r","recurring",{"amount":"10","start":"2020-01-01","end":None,"day_of_month":31,"direction":"expense"}),
                      record("g","goal",{"target":"100","saved":"20","due":"2020-03-10"})]}
    r=report(plans,None,"2020-02",date(2020,2,29))
    assert r["recurring"][0]["planned_date"]=="2020-02-29"
    assert Decimal(r["goals"][0]["daily_saving_needed"])==8


def test_invoice_open_and_overpayment():
    i=record("i","invoice",{"counterparty":"A","reference":"1","issued":"2020-01-01","due":"2020-01-31","total":"100","paid":"25","direction":"receivable"})
    r=report({"records":[i]},None,"2020-02",date(2020,2,29))
    assert r["invoice_totals"]["USD"]["receivable"]=="75" and r["invoices"][0]["status"]=="overdue"
    i["data"]["paid"]="101"
    with pytest.raises(FinanceError):validate_plans({"records":[i]})


def test_edit_preserves_unrelated():
    current={"records":[budget()]}
    g=record("g","goal",{"target":"100","saved":"20","due":"2020-03-10"})
    updated,change=edit_plans(current,{"action":"upsert","record":g})
    assert len(updated["records"])==2 and len(current["records"])==1 and change["before"] is None
    updated,_=edit_plans(updated,{"action":"delete","id":"g"})
    assert updated==current


def test_storage_isolation_and_revision(tmp_path):
    store=FinanceStore(session_key="x"*64,sqlite_path=str(tmp_path/"finance.sqlite"))
    store.initialize()
    assert store.load_plans(1)["revision"]==""
    saved=store.save_plans(1,{"records":[budget()]},"")
    assert store.load_plans(2)["plans"]=={"records":[]}
    assert store.load(1)["snapshot"] is None
    assert store.load_plans(1)["revision"]==saved["revision"]
    with pytest.raises(FinanceError):store.save_plans(1,{"records":[]},"")
