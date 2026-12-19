# DeepAlpha: first Polymarket pilot

Scope: internal, read-only forecast validation, not a trading integration.
No accounts, wallets, orders, new services, scraping or public quote feed.

## Data access gate

Polymarket documents the exact outcome identifier in [Market Details](https://docs.polymarket.com/market-data/market-details) and the order-book midpoint in [Prices & Orderbook](https://docs.polymarket.com/concepts/prices-orderbook).
The open endpoint is not a substitute for permission. The [terms](https://polymarket.com/tos) distinguish restricted users, market-data distributors and professional capital-markets customers; restrictions can apply to derived and on-chain data. Confirm the project's exact intended use with the [data licensing contact](https://institutional.polymarket.com/) before collecting it for this product. Ask whether a small internal evaluation may store exact market identifiers, dated quotes and final outcomes, and what terms or fees would apply to a future public feature. Do not infer permissions from a third-party dataset license alone.

## Protocol, once access is cleared

- First smoke cohort: 12 upcoming independent, binary markets, four each from sports, scheduled macro announcements and public events. Register exact YES-side outcome IDs under a common forecast horizon per batch. If a category cannot yield four eligible events, log the gap before collection rather than substituting after outcomes.
- Freeze the snapshot 60 minutes before the predeclared event time. Collect both model outputs and the quote in the preceding 10-minute window. The quote is the midpoint for the registered YES outcome only, with both bid and ask present. Keep raw bid/ask separately, log their spread, and record a null if either side is missing, the book is crossed or its spread exceeds 10 percentage points. Never substitute a last sale, a post-cutoff quote or the NO outcome.
- Both versions use the same frozen evidence pool and known model revisions; the candidate filters that pool and receives no quote. Search only when the operator starts that event analysis, not in the background. Keep event/question rules and final settlement provenance; void or unresolved markets are explicit nulls.
- [FreeTSA](https://www.freetsa.org/freetsa.html) is a no-fee RFC 3161 option for small batches under its stated limits. It permits commercial use of issued timestamps, is best-effort with no SLA, and is not a qualified trust provider. If chosen, pin and independently confirm the official trust certificate. Send only a SHA-256 digest in each request, not forecasts, evidence or account data. Retain both receipts, verify the certificate chain and keep a timing margin. Never proceed without a valid receipt or infer availability from a partial submission.
- Twelve observations test collection and scoring, not model superiority. For release, preregister the larger independent set and compare Brier and coverage against both current DeepAlpha and the market. Do not enable the candidate from the smoke result.

Collection remains disabled until rights are confirmed. No data was downloaded and no external timestamp submitted to prepare this runbook.
