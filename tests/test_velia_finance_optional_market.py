from types import SimpleNamespace
from unittest.mock import Mock
from datetime import datetime,timezone
import pytest
from desktop.finance import FinanceError
from desktop.finance_optional_market import crypto_quote,equity_history


def test_public_quote_no_credentials_or_trade_calls():
    ex=Mock()
    ex.fetch_ticker.return_value={"symbol":"BTC/USD","last":"123.45","timestamp":None}
    factory=Mock(return_value=ex)
    report=crypto_quote("BTC/USD",factory=factory)
    assert report["last"]=="123.45" and report["observed_at"] is None
    assert factory.call_args.args[0]["apiKey"]==""
    assert [c[0] for c in ex.mock_calls]==["fetch_ticker"]
    assert not report["production_qualified"]


def test_reject_pair_and_nonfinite():
    with pytest.raises(FinanceError):
        crypto_quote("BTC/USDT")
    ex=Mock()
    ex.fetch_ticker.return_value={"symbol":"BTC/USD","last":float("nan")}
    with pytest.raises(FinanceError):
        crypto_quote("BTC/USD",factory=lambda _:ex)


def test_equity_history_v5_path():
    client=Mock()
    client.cboe.equity.historical.return_value=SimpleNamespace(results=[{"date":"2020-01-02","close":12.5}],warnings=[])
    report=equity_history("ABC","2020-01-01","2020-01-03",client=client)
    assert report["observations"]==[{"date":"2020-01-02","close":"12.5"}]
    assert report["currency"] is None and not report["coverage_verified"]
    client.cboe.equity.historical.assert_called_once_with(symbol="ABC",start_date="2020-01-01",end_date="2020-01-03")


def test_reject_outside_period_and_warnings():
    client=Mock()
    client.cboe.equity.historical.return_value=SimpleNamespace(results=[{"date":"2020-02-01","close":12}],warnings=[])
    with pytest.raises(FinanceError):
        equity_history("ABC","2020-01-01","2020-01-03",client=client)
    client.cboe.equity.historical.return_value=SimpleNamespace(results=[],warnings=["warning"])
    with pytest.raises(FinanceError):
        equity_history("ABC","2020-01-01","2020-01-03",client=client)
