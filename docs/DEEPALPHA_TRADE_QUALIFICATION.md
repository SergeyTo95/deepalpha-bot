# Independent Trading Lab qualification

In a separate venv, install `requirements-deepalpha-trade-qa.txt` and run
`python scripts/deepalpha_trade_qualify.py candles.csv`. Input uses the
`time,open,high,low,close,volume` header and consecutive closed daily UTC
bars with Unix seconds. This command neither fetches market data nor places
orders. Do not install it in the web image.

The fixed long-only SMA20 rule observes each close before acting at the next
open. The last 30% is a chronological holdout: no parameter selection, and
cash/positions/stop state reset at the boundary. The report compares the capped
Trading Lab benchmark and an unlevered 100% buy-and-hold alternative. Both
include fees and slippage, but only the capped Lab benchmark has its 10%
(default) stop. Valuation subtracts hypothetical exit costs; there is no
fictitious closing trade. ffn annualizes daily crypto Sharpe with 365 periods
and zero risk-free rate. Gaps and intrabar moves can exceed the stop.

See [bt MIT](https://github.com/pmorissette/bt/blob/v1.2.3/LICENSE) and
[ffn MIT](https://github.com/pmorissette/ffn/blob/v1.3.0/LICENSE). Source data
rights are separate. This is methodology QA, not investment advice.

`python -m pytest -q tests/test_deepalpha_trade_qualify.py` checks CSV validation,
compares the fixed rule and capped benchmark with the actual Node Trading Lab
engine, and tests that future holdout changes cannot alter training results.
