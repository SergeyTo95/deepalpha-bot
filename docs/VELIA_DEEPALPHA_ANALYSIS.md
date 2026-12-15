# DeepAlpha analytical qualification

The web preview has two separate workflows. Neither needs an LLM, GPU, broker,
wallet, or any new service. The change does not set a token price or enable live billing.

## Two-asset market report

Preview a report with 30, 90, 180 or 365 completed UTC returns. The existing
intent ("DeepAlpha сравни BTC и ETH за 365 дней") opens the form only. Basic
metrics remain per asset. The new stress panel shows:

- Conditional correlations. Sort into calm (absolute return of the first
  selected asset no greater than 1%) and falling (reference return at most −2%).
  It needs at least 25 or 16 matching days respectively; flat/undefined data is
  not reported as zero. This is a description of selected days, not a claim of causality.
- Range and latest usable 30-day rolling correlation, and observed days when
  both fell at least 3%. This count is not a future probability.
- Historical drawdown of a hypothetical 50/50 daily-rebalanced basket without
  costs or taxes. With at least 180 observations, generate 512 paired, 30-day
  synthetic paths with contiguous 7-day moving blocks and fixed seed. Both
  assets retain the same indices. Report the median and lower 10th-percentile
  path drawdown, not expected future return. A bootstrap will not reproduce
  every possible future market regime or infrastructure failure.

Primary Binance Spot candles must have consecutive closed UTC timestamps,
finite positive quotes, valid open/high/low/close bounds and finite nonnegative
volume. A daily move above 35% (absolute) or zero volume flags a bar. Only on
flagged data, fetch at most one fixed Bybit Spot request for up to three
contiguous same-symbol USDT days per asset. An exact close mismatch over 1%
means no report and no debit. A missing or incomplete comparison is labelled
as such and suppresses the synthetic stress estimate; zero volume also
suppresses it even when closes match. Never substitute one exchange's series
for the other, convert quotes, use an open candle, or imply the whole history
was cross-checked. The independent public feed can be regionally unavailable.
Check commercial market-data rights separately from the libraries before any public
rollout. Saved earlier reports remain readable with their old schema.

## Portfolio

The **Риск портфеля из CSV** button opens a separate calculation for a
signed-in user. Upload 121–731 contiguous completed daily UTC closes for
three to eight assets in one quote currency, e.g. header
`date,BTC,ETH,SOL`, and choose fixed weights summing to 100% or choose equal
weights by leaving the field blank. The CSV is parsed in the browser. Only the
bounded numerical input reaches the existing VELIA authority, which does not
persist it, bill it or send it to any outside provider. A scoped account check
prevents a stale browser tab from submitting under another signed-in account.
The web evaluator uses diagonal covariance shrinkage and reports each
holding's contribution to annualized volatility. Out-of-sample returns and
drawdowns use existing fixed weights, include explicit turnover cost, and are
compared against equal weights. It does not suggest trades or optimal allocations.

## Independent research tools (not deployed with VELIA)

1. [Pandera MIT](https://github.com/unionai-oss/pandera/blob/main/LICENSE.txt)
   validates a supplied candle fixture and checks schema/continuity. The web
   authority uses strict dependency-free checks.
2. [CCXT MIT](https://github.com/ccxt/ccxt/blob/master/LICENSE.txt) qualifies the
   same secondary contract with an explicit **public spot-only** request,
   under a separate optional dependency pin. No credentials, no accounts or orders.
3. [tsbootstrap MIT](https://github.com/astrogilda/tsbootstrap/blob/main/LICENSE)
   cross-checks the lightweight moving-block implementation on a synthetic fixture.
   Its independently seeded cases need not match sample-for-sample.
4. [bt MIT](https://github.com/pmorissette/bt/blob/v1.2.3/LICENSE) and
   [ffn MIT](https://github.com/pmorissette/ffn/blob/v1.3.0/LICENSE) independently
   qualify the existing Trading Lab on a closed daily CSV. See
   [Trading Lab qualification](DEEPALPHA_TRADE_QUALIFICATION.md).
5. [PyPortfolioOpt MIT](https://github.com/PyPortfolio/PyPortfolioOpt/blob/main/LICENSE)
   offers an offline Ledoit–Wolf covariance comparator.
   [Microsoft Qlib MIT](https://github.com/microsoft/qlib/blob/main/LICENSE) independently
   evaluates frozen results from historical walk-forward folds in research only;
   no Qlib model is trained or advertised in the product. See
   [portfolio/Qlib lab](VELIA_DEEPALPHA_OFFLINE_LAB.md).

In isolated virtual environments, use the corresponding requirements files.
Do not install these optional extras into the web or account images. Recheck
each distribution's dependency notices before vendoring or redistributing.
Example data-tool commands:

```sh
python -m scripts.qualify_deepalpha_candles candles.json DAYS UTC_BOUNDARY_MS
python -m scripts.qualify_deepalpha_stress
python -m scripts.qualify_deepalpha_ccxt BTC --check-public-market
```

Public comparison checks report data availability, not rights to redistribute.
No wallet credentials, customer-account data, or actual trades are needed.
