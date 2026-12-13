from datetime import date
from decimal import Decimal
import pytest
from desktop.finance import FinanceError
from desktop.finance_paper import edit_paper,replay
from desktop.finance_store import FinanceStore

def create():
    return edit_paper(None,{"action":"create","fund":{"asset":"BTC","currency":"USD","initial":"10000","start":"2020-01-01"}})[0]

def e(i,kind,price,qty=None,when="2020-01-02"):
    row={"id":f"00000000-0000-4000-8000-{i:012d}","kind":kind,"price":price,"date":when,"source":"test"}
    if qty is not None:row["quantity"]=qty
    return {"action":"append","event":row}

def test_buy_mark_sell():
    f,r=edit_paper(create(),e(1,"buy","100","10"))
    assert r["virtual"] and r["quantity"]=="10"
    assert Decimal(r["cash"])==Decimal("8997.999")
    f,r=edit_paper(f,e(2,"mark","120"))
    assert Decimal(r["equity"])>10000
    f,r=edit_paper(f,e(3,"sell","120","10"))
    assert r["quantity"]=="0" and r["cash"]==r["equity"]
    assert len(r["journal"])==3

def test_exposure_and_short_blocked():
    with pytest.raises(FinanceError):edit_paper(create(),e(1,"buy","100","21"))
    with pytest.raises(FinanceError):edit_paper(create(),e(1,"sell","100","1"))

def test_stop_blocks_entries_but_allows_sell():
    f,r=edit_paper(create(),e(1,"buy","100","19"))
    f,r=edit_paper(f,e(2,"mark","20"))
    assert r["halted"] and Decimal(r["drawdown_percent"])>10
    with pytest.raises(FinanceError):edit_paper(f,e(3,"buy","20","1"))
    f,r=edit_paper(f,e(3,"sell","20","19"))
    assert r["halted"] and r["quantity"]=="0"

def test_duplicate_and_backdated_rejected():
    f,_=edit_paper(create(),e(1,"mark","100"))
    with pytest.raises(FinanceError):edit_paper(f,e(1,"mark","101"))
    with pytest.raises(FinanceError):edit_paper(f,e(2,"mark","101",when="2020-01-01"))

def test_storage_owner_revision_delete(tmp_path):
    s=FinanceStore(session_key="x"*64,sqlite_path=str(tmp_path/"paper.sqlite"))
    s.initialize()
    result=s.save_paper(1,create(),"")
    assert s.load_paper(2)["fund"] is None
    assert s.load_paper(1)["report"]["equity"]=="10000"
    assert s.load(1)["snapshot"] is None
    with pytest.raises(FinanceError):s.save_paper(1,create(),"")
    s.delete_paper(1,result["revision"])
    assert s.load_paper(1)["fund"] is None
