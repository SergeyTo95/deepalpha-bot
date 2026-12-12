import io
import json
from decimal import Decimal
from unittest.mock import Mock
import pytest
from desktop.finance import FinanceError
from desktop.finance_advanced import advanced
from desktop.finance_market import sec_filings

def test_returns_external_flows():
    r=advanced("returns",{"currency":"USD","observations":[{"date":"2020-01-01","value":"100","external_flow":"0"},
        {"date":"2020-01-02","value":"120","external_flow":"10"},{"date":"2020-01-03","value":"108","external_flow":"0"}]})
    assert Decimal(r["twr_percent"]) == -1
    assert Decimal(r["observed_max_drawdown_percent"]) == 10

def test_fifo_fees():
    r=advanced("fifo",{"currency":"USD","instrument":"ABC","trades":[
        {"id":"a","date":"2020-01-01","side":"buy","quantity":"10","price":"10","fee":"2"},
        {"id":"b","date":"2020-01-02","side":"sell","quantity":"5","price":"12","fee":"1"}]})
    assert Decimal(r["realized_gain"]) == 8
    assert Decimal(r["remaining_basis"]) == 51

def test_unbalanced_entry_rejected():
    with pytest.raises(FinanceError):
        advanced("trial_balance",{"currency":"USD","entries":[{"id":"1","date":"2020-01-01","lines":[{"account":"A","debit":"1","credit":"0"},{"account":"B","debit":"0","credit":"2"}]}]})

def test_aging_buckets():
    r=advanced("aging",{"currency":"USD","as_of":"2020-04-01","invoices":[{"id":"1","kind":"receivable","due_date":"2020-03-01","outstanding":"150"}]})
    assert r["receivables"]["31_60"]=="150"

def test_sec_public_filing(monkeypatch):
    monkeypatch.setenv("VELIA_FINANCE_PUBLIC_DATA_ENABLED","true")
    monkeypatch.setenv("VELIA_FINANCE_SEC_USER_AGENT","VELIA admin@example.com")
    opener=Mock()
    opener.open.return_value=io.BytesIO(json.dumps({"cik":"123","name":"Example","filings":{"recent":{"form":["10-K"],"filingDate":["2020-01-01"],"accessionNumber":["0000000123-20-000001"],"primaryDocument":["report.htm"]}}}).encode())
    r=sec_filings("123",opener=opener)
    assert r["filings"][0]["url"]=="https://www.sec.gov/Archives/edgar/data/123/000000012320000001/report.htm"
    assert r["financial_metrics_extracted"] is False

def test_sec_rejects_host_injection():
    with pytest.raises(FinanceError):
        sec_filings("https://example.com")
