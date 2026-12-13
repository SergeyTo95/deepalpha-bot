# VELIA Finance — release sequence
Base: deployed gateway 000bdfd. No automatic deployment. Existing financial
ledger remains authoritative. Finance Center v1 adds calculators, review-only
CSV, reference FX adapter and role instruction catalog. Remaining stages:
1. Test authenticated UI, account-switch cancellation, existing chat, ledger,
   calculators and imports. Validate every formula against independent fixtures.
2. Market data: SEC EDGAR public filings with fair-access User-Agent and bounded
   cache; OpenBB, CCXT read-only connectors after version/license/data rights
   audit. Each observation needs instrument ID, venue, time, source, currency,
   freshness and coverage. No keys for trading or withdrawals.
3. Import: deterministic bank and broker adapters, staged deduplication,
   reconciliation with statements, atomic reviewed edits; OCR with explicit
   preview, no automatic document transfer to a model.
4. Business ledger: double entry, accrual vs cash basis, invoice/receivable and
   liability subledgers, recurring transactions, subscriptions and budgets,
   P&L/balance/cash flow per entity. No jurisdiction-specific tax claims without
   data and official sources. Migration/versioning/rollback before release.
5. Investment transactions and corporate actions, FIFO/lot methods configured
   by jurisdiction, fees/dividends, TWR and money-weighted returns, risk metrics
   with historical data completeness. Evaluate PyPortfolioOpt/QuantStats,
   no optimizer trade authority. Data licenses separate from code licenses.
6. FinRobot and FinGPT: audit pinned versions, dependencies and model licenses;
   use current model authorization, budget, source citations and deterministic
   tools. Independent reviewer role, no invented source facts or execution.
7. Work & Income integration: actual invoice and receipt IDs, no estimated
   earnings credited; reminders via existing Pulse with user authorization.
8. Financial records privacy: owner isolation, encrypted storage, retention and
   export/delete, exact-action approval, no transaction content in Guardian
   logs. Separate scopes for each bank/broker, read-only initially.
9. Bank/broker connections and tax/regulatory review are separate release gates.
No new Railway services, paid API, model weights or credentials in this phase.
No live SEC/CCXT/OpenBB/FinRobot/FinGPT integration claimed.

## Increment 2
Added input-only time-weighted returns with end-period external flows, observed
drawdown, daily sample volatility for consecutive dates, FIFO realized gain
including fees, single-currency double-entry trial balance and receivable/payable
aging. These do not change the accounting ledger. Advanced UI currently uses
editable JSON samples; guided rows and saved inputs remain future work.
SEC submissions reader returns filing metadata and official document links
only; does not extract XBRL numbers. Requires the existing public-data flag
and VELIA_FINANCE_SEC_USER_AGENT with operator contact. See
https://www.sec.gov/search-filings/edgar-application-programming-interfaces
and https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data.
Validate live provider response, fair-access and shared rate limits before
activation. No automatic background market data fetch.

## Increment 3 — provider qualification and native analyst/reviewer missions
- Optional manual CCXT 4.5.97 (MIT) public Kraken spot ticker, five allowed pairs,
  no API keys, no private or trading API, bounded request timeout. OpenBB V5
  openbb-core 2.0.1 + openbb-cboe 2.0.0 (Apache-2.0), provider-scoped historical
  command, 90-day bound. Both return unqualified reports; data rights, freshness,
  corporate action adjustments, currency and live performance must be checked.
  Isolated environment only: no dependencies added to gateway, no live routes.
  `python -m pip install -r requirements-finance-ccxt.txt`
  `python -m scripts.finance_market_qualify ccxt --symbol BTC/USD`
  `python -m pip install -r requirements-finance-openbb.txt`
  `python -m scripts.finance_market_qualify openbb --symbol AAPL --start 2026-11-01 --end 2026-11-30`
  Audit dependency lock, licenses and source redistribution rights before use.
- Finance UI creates a native saved Mission with explicit model selection,
  optional opt-in ledger summary, analyst draft, model-based reviewer draft,
  owner review and export. No automatic run, no web calls or money actions in
  the template. This is an independently implemented FinRobot-style pattern,
  not FinRobot source or an independent audited financial model. Actual model
  calls remain subject to existing quotas and authorization; no new provider.
- Tests for provider adapters use mocked responses; no real network call yet.
  Browser mission plan tests are added; native mission validation and full
  authenticated acceptance remain required before release.
References:
https://docs.openbb.co/odp/python/migration-from-v4
https://docs.openbb.co/odp/python/reference/cboe/equity/historical
https://github.com/ccxt/ccxt/wiki/manual
https://github.com/AI4Finance-Foundation/FinRobot/blob/master/NOTICE

## Increment 4 — safer imports and portfolio concentration
Added exact revision-bound batch append to the existing encrypted ledger.
No implicit account/period creation; unknown account, currency mismatch or
potential duplicate rejects the entire batch. Preview digest binds normalized
rows, revision and operation ID; compare-and-swap protects commit. Existing
observed balances remain unchanged. Confirmation is a UI and API boundary,
not a separate server-issued one-time authorization; authentication and origin
checks still apply. A bank reconciliation is not performed. Identical real
transactions may require individual review through existing chat.
Added concentration (HHI, effective number of positions, top weights) and
simultaneous per-position stress scenario without external dependencies.

## Increment 5 — isolated model and quant qualification
PyPortfolioOpt and QuantStats have optional offline adapter and fixed direct
versions; actual package installation/solver execution remain unverified.
Historical holdout with frozen minimum-variance weights and equal-weight
baseline, no price downloads, no brokerage, no portfolio writes. FinGPT
candidate evaluation contract compares sentiment labels to an existing model;
no model weights, inference, training or live connection. See
[FINANCE_MODEL_QUALIFICATION_RU.md](FINANCE_MODEL_QUALIFICATION_RU.md).

## Increment 6 — native planning
Monthly category envelopes (project/currency scoped), goals with manual saved
amount, monthly recurring income/expense schedule, internal invoice and payable/
receivable register. Existing ledger supplies recorded expense totals, not
verified bank balances. Plans use a separate encrypted owner-bound table in the
same database, revision compare-and-swap, reviewed individual edit/delete.
Report is calculated on demand from saved plans and ledger. No scheduled
delivery, auto-posting, bank synchronization, payment, tax invoice generation,
or automatic matching. User manually records invoice settlement. Currency
totals never combined. Full account deletion and export integration for the
new table must be checked before public release.
Actual Budget reference: https://actualbudget.org/docs/api/ (official Node
client @actual-app/api). Envelope concept implemented independently; no
Actual code, server, direct file import or sync installed. Dedicated adapter
requires version-specific test and currency minor-unit validation.

## Increment 7 — Financial Autopilot attention
Read-only attention report computed automatically on opening Finance and manually
refreshed. Fourteen-day deadline horizon includes next-month recurring dates.
Overdue invoices/goals, recorded budget excess and linear projection (at least
7 days and 3 records, recorded coverage only). Unusual expense heuristic uses
8+ prior positive expenses in exact project/currency/category over 60 days,
3x median and 6 MAD threshold. Never labels fraud or verifies settlement.
Pulse handoff opens existing editor with generic title, proposed 09:00 and
one-time or weekly schedule; user reviews and saves. No sensitive financial
amounts/merchant names in notifications. No scheduled report generation or
delivery, no background scanner, no automated money movement. Test full
authenticated interaction and Pulse delivery before release.

Attention baselines are cached per exact group and candidate date to avoid
recomputing median/MAD for every transaction. JSON export is local and
explicit; no external delivery. Same-day reminder leaves time for user input.

## Increment 8 — Financial Research
SEC Company Facts adapter extracts ten standard US GAAP USD concepts, with
exact accession, annual period, as-of filing cutoff and source provenance.
Conflicting or missing figures are not guessed. Only 10-K/10-K/A, 330–400 day
years; no IFRS, quarterly/TTM or automatic restatement selection. SEC response
cap 16 MiB, no redirects, existing opt-in flag and operator contact.
Peer comparison is explicit-input, 2–8 companies, identical fiscal dates and
market observation date, USD only; computes P/E, P/S, P/B, simplified EV/EBITDA
and margins; no recommendation or live market-cap data. World Bank WDI annual
history for 16 allowed countries and four indicators; nulls preserved, no
current rate or economic-calendar claims. Existing authenticated routes and
market semaphore, no new dependencies or services.
Sources: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
and https://datahelpdesk.worldbank.org/knowledgebase/articles/898581.
Live provider validation, shared rate limits/cache, data rights and full
authenticated tests are release gates. Research UI does not automatically feed
results to model or persist reports. Peer form currently uses sample JSON.

## Increment 9 — global macro coverage
Replaces the 16-code allowlist with the paginated official country catalog,
including economies/territories, excluding aggregate groups. Cached in memory
for 24 hours, no disk, bounded pages/response sizes, no arbitrary URL input.
Catalog loaded only on user request; macro query verifies membership and preserves
missing years as null. Ten annual indicators (all in percent or percent of GDP).
Exact count and live provider availability depend on the catalog, not a hardcoded
number. Data may be missing for individual countries. Provider flag still off.
Source: https://datahelpdesk.worldbank.org/knowledgebase/articles/898590-country-api-queries

## Increment 10 — Financial Terminal
Native SVG closed-candle chart and manual indicator engine (SMA20, EMA12/26,
Wilder RSI14, MACD 12/26/9, Bollinger 20/2), resets indicator history on gaps,
does not extrapolate missing bars. Up to 720 validated bars, last 120 rendered.
Kraken public OHLC adapter: five fixed spot pairs, four intervals, drops
uncommitted candle, bounded response, no keys or order methods. Requires both
VELIA_FINANCE_PUBLIC_DATA_ENABLED and VELIA_FINANCE_KRAKEN_ENABLED=true;
remain disabled pending source rights review and live acceptance. Source:
https://support.kraken.com/articles/advanced-api-faq
Watchlist currently in-memory for open section, not persistent or scheduled.
No stock screener, economic calendar, financial news or price-trigger monitoring
yet. Manual candle data stays in authenticated VELIA routes. No new packages.

## Increment 11 — Finance UI
Five accessible tabs, first-open lazy section mounting, real per-currency
overview KPI values from ledger analysis, alert counts from attention report,
native CSS responsive cards, collapsible advanced tools and clear empty states.
No new backend route, dependency, polling or background task. Overview makes
one monthly analysis request and one attention request; user can refresh them.
Tab state is in memory for the open section. Existing financial permissions and
confirmations remain. No synthetic balances or cross-currency sums.

## Cross-section usability
Finance assigned to searchable workspace menu. Clearer labels, collapsible project/agent creation and project settings, work settings and search, Agentix architecture, Pulse device settings, and external model settings. Existing actions retained. Shared scoped mobile-friendly CSS; no new requests or services. Studio remains intentionally paused. Full browser acceptance required.

## Trading Lab — browser-first historical simulation
Reference: https://github.com/51bodila/awesome-chatgpt-trading and its code/README.md.
Independent implementation, no upstream code or prompts copied and no dependency
installed. Four simplified single-asset long-only rules: SMA trend, SMA crossover,
time-series momentum, mean reversion. External educational library linked, not
44 executable strategies. Browser-only 120–720 contiguous 24/7 closed OHLCV bars,
manual CSV or explicit transfer of the existing terminal's last 120 bars.
Fixed rules, first 70% context/history (30-bar warmup), last 30% separate flat-start
test, next-open fills, fees/slippage, net liquidation mark, 20% entry allocation
and 10% maximum configurable drawdown trigger (not a guarantee of actual loss).
No parameter search, exchange session calendar, persistent paper account, live
paper feed, order execution, leverage, credentials, alerts or background work.
Paper replay and research draft modes available in code; actual live mode disabled
by absence of any trading endpoint, not merely a UI toggle. Existing two-draft
Missions limit retained: Bull/Bear within one draft and risk reviewer in second,
user review then PDF. Explicit opt-in before sending simulation summary to model.
No independent upstream agents or real-time research feed. Existing provider flags
unchanged. Browser uses floating point, unsuitable for accounting or real orders.
Tests added; deployment and authenticated UX acceptance required.

## Trading Lab increment 2
Eight independent browser rules, now also breakout, Bollinger reversion, simple
rolling RSI (not Wilder RSI), volume-confirmed trend. No external library code.
Persistent owner-encrypted single-asset, single-currency manual paper fund in
existing PostgreSQL, separate from accounting ledger. Maximum 200 immutable
events, server Decimal replay, revision-bound preview and explicit confirmation,
append-only journal, manual price source, 20% marked position cap at purchase,
10% observed drawdown halt on new buys, 0.1% fee and slippage per execution.
Not a loss guarantee; no automatic liquidation, no live prices, brokerage,
keys, orders, shorting or leverage. Export and explicit deletion provided.
Existing full account deletion integration still needs separate audit.
No new server, dependency, polling or background process. New tests in Docker.

## Trading Lab increment 3
Twelve original simplified long-only rules, with EMA, ROC, stochastic and
channel position added. Browser-only comparable runs on identical data and
costs, no automatic selection, CSV export, fixed chronological split.
Multi-asset paper ledger up to ten named assets in one currency, legacy
events without asset field retain original asset identity. Existing encrypted
table and revision protocol reused. 20% per asset and 60% aggregate buy
exposure, same-date marks required for other open positions before purchase.
Asynchronous manual observations can produce stale and mixed-date valuations;
risk halt is based on observed marks, not continuous market prices.
No real brokerage functionality, keys or order endpoints. No upstream
44-strategy parity claim. Future broker adapter requires separate read-only
qualification, secret management and authorization audit before activation.

## Trading Lab increment 4 — market reference prices
Source candidate: CoinMarketCap authenticated Basic plan (current published
commercial terms, one registered product for personal end-users, up to 100k
users); review and accept applicable account terms before enabling.
https://coinmarketcap.com/api/pricing/
https://coinmarketcap.com/legal/pro-api-terms-commercial/
https://coinmarketcap.com/api/documentation/guides/get-latest-crypto-prices
Fixed ID batch for ten USD assets, API key server-only, explicit
VELIA_FINANCE_CMC_ENABLED=true and VELIA_FINANCE_CMC_API_KEY required;
no key created, no paid subscription authorized. Five-minute process-local
temporary cache, one in-flight call, 60s failure cooldown, 8s timeout, no
redirects, bounded body, source timestamps and 10-minute freshness checks.
One successful batch per 5 minutes per process (at most 8928/month in a
31-day month per continuously active process, excluding restarts/failures);
provider credits, actual plan, overage settings and multi-replica usage must
be verified separately. No background requests. User-confirmed identity
mapping for a temporary USD portfolio reference estimate only; no persistence
of provider prices, no automated risk/transaction/AI input. No FX conversion
or fabricated missing prices. Existing Kraken flags unchanged because prior
commercial permission is required. Deployment does not activate any provider.
