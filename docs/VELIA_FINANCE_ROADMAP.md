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
