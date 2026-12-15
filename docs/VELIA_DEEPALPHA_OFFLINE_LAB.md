# DeepAlpha portfolio risk and offline research lab

Neither lab fetches exchanges, opens a wallet, places an order, touches balances,
or shares customer data with another party. They need local, consecutive daily
UTC closes (3–8 distinct uppercase tickers, 121–731 dates, same quote currency).
Missing days, duplicate timestamps, invalid numbers, and extreme jumps are
rejected rather than filled or clipped. Price provenance and market-data rights
remain the operator's responsibility.

## Portfolio risk attribution

Local JSON format:
- `assets` contains the ordered ticker symbols.
- `dates` contains ascending `YYYY-MM-DD` dates **before** today's date in UTC.
- `prices` contains one row of closing prices per date, in asset order.
- `weights` is an array of long-only weights that sum to 1 (e.g. `[0.5,0.3,0.2]`).
- Optional `fee_bps` is a combined one-way implementation-cost assumption (0–200).

```sh
python -m scripts.deepalpha_offline_lab portfolio ./closed-spot.json
# Only in a separately audited research environment:
python -m pip install -r requirements-deepalpha-portfolio-offline.txt
python -m scripts.deepalpha_offline_lab portfolio ./closed-spot.json --covariance ledoit_wolf
```

The dependency-free path shrinks off-diagonal sample covariances by a fixed
20%; that is **not** estimated Ledoit–Wolf shrinkage. The optional
[PyPortfolioOpt back end](https://github.com/PyPortfolio/PyPortfolioOpt/blob/v1.5.6/LICENSE)
uses Ledoit–Wolf shrinkage to constant variance, with a 365-day crypto calendar.
Covariance estimates use only the first chronological segment (at least 90 daily
returns). Shares attribute variance via `w_i * (Σw)_i / (w'Σw)`; a negative share
means offsetting covariance, not a negative amount invested. When total risk is
effectively zero, shares are omitted as undefined. We compare the user's fixed
daily target weights to equal-weight rebalancing on the same last segment (at
least 30 days) using identical cost assumptions. No weight recommendations.
The first entry and final exit are not priced; execution at the supplied close is
an idealized scenario, not a fill estimate.

## Qlib research harness

Use the same JSON without the `weights` key. Dependencies are **optional and
separate from the gateway**; review and lock transitive dependencies before use.

```sh
python -m scripts.deepalpha_offline_lab qlib ./research-candles.json
# Only in the offline research environment:
python -m pip install -r requirements-deepalpha-qlib-offline.txt
python -m scripts.deepalpha_offline_lab qlib ./research-candles.json --evaluator qlib
```

The first 90 days precede the first walk-forward window. Each chronological
window freezes a deterministic one-coefficient momentum experiment trained
only on pre-window data; even labels ending on the first evaluation close
are excluded. Features use nothing after the signal close, and the signal takes
effect at the following close. Two baselines use
the same prices and turnover cost: fixed lagged momentum and daily equal
weight. A 15-day minimum for the final window avoids tiny tail windows;
differences across regimes still require multiple independent samples.
The report includes the input hash, settings, cutoffs, fold outcomes and
aggregate metrics. Neither mode is a production model or trading signal.

The optional [Qlib MIT back end](https://github.com/microsoft/qlib/blob/v0.9.7/LICENSE)
runs its native [product-mode risk evaluator](https://github.com/microsoft/qlib/blob/v0.9.7/qlib/contrib/evaluate.py)
at explicit frequency 365 against those frozen return paths. Qlib's log-return
standard deviation and drawdown starting from its first evaluated close are
labelled separately from the reference metrics. It does not call Qlib's global
initialization, data provider, registry or model training. No customer data,
online model, scheduled task, new production service, or user-facing pricing.
