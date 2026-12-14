# Agentix Economy + TRON USDT — inactive draft

This branch is based on the accessible Agentix architecture preview, not on the
unverified December marketplace/moderation head. It is not deployed or wired to
HTTP, balance, Creem, or agent execution. Do not merge into production as-is.

## Product flow

- Keep existing Creem/card purchases unchanged. Add optional USDT (TRC-20)
  checkout for VELIA credit packs; subscription renewal is a separate decision.
- Quote price, credit quantity and expiry server-side using the existing
  approved pricing catalog. No discount, exchange rate or platform fee is
  assumed by this implementation.
- Assign a unique, never-reused address per invoice from a controlled address
  pool; keep signing keys outside the application. Confirm network, exact
  amount, expiry and address on the checkout screen; show QR and TXID status.
- Server queries a configured trusted TRON mainnet solidity RPC. The official
  USDT contract is TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t. Never trust client
  receipts, screenshots, token names, or unconfirmed events.
- Persist invoice, verification outcome and credit ledger in the existing
  PostgreSQL transaction. Unique (network, txid, log_index), unique invoice
  settlement, unique never-reused recipient, authenticated account binding,
  row locks, idempotency and reconciliation are mandatory. A valid result from
  economy_draft.py is not itself a settlement or replay guard.
- Wrong amounts, expired invoices, unsupported assets, suspicious receipts and
  unmatched deposits go to manual reconciliation; no automatic refund.
- For paid marketplace agents, reserve credits before execution, settle actual
  approved usage once, release unused reservation, and record the platform and
  developer allocation atomically. Provider inference costs and fees must be
  covered by approved pricing; developer reward is a ledger accrual, not a
  transfer or withdrawal. Refund and payout policies remain unapproved.

## Gates

Integrate against the actual latest marketplace branch and actual billing
schema, test authorization and concurrent replay on PostgreSQL, validate
server-fetched receipts with a controlled live/mainnet test or approved
testnet fixture, add monitoring and admin reconciliation, confirm applicable
payment/custody/compliance obligations, and only then consider enabling checkout.
No wallet or RPC credential is committed. No new server or dependency required
for these pure draft primitives.

## Stage 2 implementation

- agentix/tron_topup.py: explicit schema initialization, operator-controlled
  never-reused address pool, immutable server pack quotes, per-account attempt
  deduplication, account-bound status, fixed read-only TronGrid mainnet RPC,
  row locking and unique settlement event, atomic update of users.token_balance.
- agentix/tron_topup_routes.py: opt-in aiohttp routes under
  /mobile-api/v1/economy/tron/{catalog|checkout|status|confirm}, using the
  account authority's authentication contract. No route is wired into startup.
- The existing branch db/database.py uses INTEGER token_balance, so the store
  guards its upper bound. Creem remains untouched. The existing token_packages
  catalog on this branch prices in TON, not USD; no USDT conversion or price
  is inferred from it. Operator must approve a separate USDT pack catalog.
- Checkout is invoice-based; stage 3 adds confirmed-history discovery and an
  optional manual TXID fallback. Stage 4 adds an opt-in persistent reconciliation loop; production
  lifecycle registration remains pending.
- Before activation, add distributed account/IP rate limits, address allocation
  quotas and reconciliation for expired or unmatched payments. The address
  pool requires operator-controlled custody, key isolation and inventory.
  Never use generated test addresses for real funds.
- Apply migrations only in a test environment first. Verify PostgreSQL
  concurrency, balance accounting across other existing spend paths, route
  authorization, frontend, live RPC and compliance. Do not activate yet.

## Stage 3 — Crypto Checkout

- The isolated draft now mounts a checkout panel in desktop/web/features.mjs
  (the older Balance branch). The panel remains hidden unless a real server
  catalog succeeds. The relay explicitly allows six TRON endpoints only.
  Reapply the mount to the latest Creem Balance branch after locating its
  actual deployed head; never overwrite newer features.mjs wholesale.
- The address-only QR is generated locally as PNG using pinned free
  qrcode==8.2; no remote QR service. Amounts use six atomic decimals and
  travel as decimal strings. Copy the address; enter the amount separately.
- Authenticated history returns at most 50 invoices from the current account.
  Reopening an invoice resumes foreground discovery; the panel polls every
  15 seconds while current and pending, stopping after five errors or expiry.
  Manual TXID confirmation remains available, including for a previously
  submitted in-window transfer on an expired invoice.
- TronGrid history uses only_confirmed, only_to, contract_address and the
  invoice time range; at most three pages of 50 records. History is never
  evidence for settlement: the original solidified receipt verifier and
  atomic balance ledger are reused. Ambiguous matches or exhausted pagination
  require manual review. The index may lag. Stage 4 supplies an optional in-process worker, not installed in production;
  global wallet reconciliation remains pending.
- Draft policy: at most 3 concurrently active unpaid invoices and 10 newly
  created invoices per rolling day per account, checked under user row lock.
  These defaults are provisional; global rate limiting and wallet pool
  abuse protections remain mandatory.
- Account authority route startup, real credentials, real address pool,
  approved prices, PostgreSQL test, browser integration test, actual live
  settlement and an end-to-end deployment remain pending. No funds accepted.

## Stage 4 — Crypto Treasury and marketplace ledger

- agentix/tron_treasury.py implements persistent reconciliation state,
  per-invoice leased claims, stale-lease recovery, bounded batches and
  retry backoff. It reuses the same verified settlement path as checkout.
  Pending invoices are checked independently of browser sessions after the
  lifecycle is explicitly attached. The draft scans within the original
  payment window, continuing checks for up to 24 hours after invoice expiry.
  Ambiguity and failed verification enter a review queue; unpaid invoices
  also enter review after the grace period. Late and wrong-amount deposits
  require separate operator investigation; they are not automatically
  attributed or refunded. A periodic whole-wallet reconciliation is pending.
- agentix/tron_treasury_lifecycle.py supplies an optional aiohttp cleanup
  context in the existing account authority. No new process/service is
  created. It is not registered in startup; no background work is running.
- Address import accepts public addresses only, validates Base58Check,
  never recycles assigned addresses, and records an operator audit event.
  Operator identity and ownership verification are external trust gates.
  Treasury overview and review queue are internal functions, not exposed
  administrative endpoints or a finished dashboard. Totals describe recorded
  settlements, not actual wallet holdings.
- agentix/marketplace_ledger.py implements atomic credit reservation and
  actual-use settlement against the existing users.token_balance. A fee
  rate is captured at reservation, unused credits return on settlement, and
  platform/developer allocations are immutable ledger entries. Duplicate
  run IDs are checked and a repeated settlement cannot charge twice.
  The developer summary is gross internal accrual, not a withdrawable
  balance. The marketplace's trusted execution lifecycle, stale-reservation
  recovery, cost pricing, moderation, chargeback and payout policies remain
  rollout gates. No commission rate is enabled in production.
- Default choices: 15-second lifecycle interval, up to five claims per
  tick, 120-second lease, 30-second active retry and 5-minute post-expiry
  retry, temporary error backoff up to 15 minutes. These are tunable draft
  defaults, not a throughput or finality guarantee.
- All services remain disabled by default. Do not run migrations against
  production before testing PostgreSQL, existing balance spend paths, and
  account-authority startup/authorization. No keys, money transfers,
  sweeps, withdrawals, new server or paid dependency introduced.

## Stage 5 — Agentix Developer Center

- DeveloperCenter provides account-scoped agent statistics, gross token
  accrual, earnings history, price proposals with revision checks, and
  operator-only review methods. Agent ownership must be registered by the
  trusted marketplace catalogue/moderation adapter, which is not wired.
  Reviewed prices are NOT effective execution prices.
- Ratings are limited to the actual paying account and one per settled,
  paid run. Public marketplace display, review abuse controls and a
  post-run rating UI are not integrated.
- The payout-intent flag is separately disabled by default. A request
  captures a requested quantity of internal credits and a Base58Check
  TRON destination, bounded by recorded gross accrual; at most one open
  request per developer. Idempotent retries and owner-only cancellation
  of pending requests are supported. Operator review is NOT payment
  authorization. Reviewed intents remain open pending future resolution
  policy. The official USDT contract cannot be a destination.
- No redeemable balance, conversion rate, payout reservation, fiat/USDT
  liability, transaction signing, money transfer or withdrawal is created.
  Before any payout feature is enabled, establish actual eligible funded
  revenue vs promotional tokens, compute costs, reversals, fraud controls,
  tax/compliance obligations, verified destination ownership, approval
  policy and an independent financial settlement ledger.
- The user-facing aiohttp route adapter exposes seven explicit paths, no
  operator endpoints. The existing web relay allowlist and Agentix page
  in this isolated older branch mount the dashboard for authenticated
  users only, hidden unless the server returns a successful dashboard.
  Account authority startup, admin UI and current marketplace branch
  integration remain pending. Operator queue and audit are backend-only.
- No new service or dependency added at this stage.

## Stage 6 — Financial Control

- FinancialControl records immutable, uniquely referenced run cost and funding
  attestations. It separates paid, bonus and unknown consumed credits and
  prevents reporting cash revenue or developer cash allocation for unknown
  funding. A missing or incomplete attestation suppresses contribution
  estimates rather than inventing a zero cost or zero margin.
- Report aggregates actual recorded TRON deposits, issued credits, gross
  developer token accrual, recorded USD cost and attested USD revenue and
  developer allocation, globally and for up to 100 agents. The contribution
  estimate subtracts developer allocation and recorded cost from revenue
  only with complete evidence; it is not net income or audited accounts.
  USDT atomic units and USD micros remain separate. Open reservations and
  reserve observations are reported; reserve observations older than one
  hour are flagged. No live wallet balance or payout coverage is inferred.
- Existing global balance still lacks a reconciled issuance/debit lineage.
  The module does not enforce paid vs bonus consumption or generate proof of
  funding; trusted evidence adapters and a migration covering every spend
  path (including Creem and promotions) must precede real activation.
  Only finalized attestations should be recorded; correction/reversal
  procedures and financial source authentication still need implementation.
  Developer cash allocations are informational, not payable liabilities.
- The explicit internal read-only report adapter requires a trusted async
  operator authorizer, is not in the public relay, and is disabled by default.
  No production startup hook or admin UI is installed. Rate limits,
  consistent reporting snapshots under concurrent writes, operator auth
  integration, live custody reconciliation, and real payout policy remain
  pending. No funds accepted or moved.

## Validation status

The previous 37 tests are defined but their execution is not verified.
Ten new finance tests were run locally against a synthetic SQLite store
(seven) and aiohttp test server with fixture authorization (three).
Final run: 10/10 passed, including cost conflict, funding classification,
bonus-only loss, stale reserve observations, missing evidence, read-only
authorization and disabled behavior. The four source/test Git blob hashes
match the tested local files. Direct git ls-remote still failed DNS resolution;
no full repo checkout, PostgreSQL, real operator auth, live RPC, CI or
Railway deployment is claimed. No new servers or dependencies were added.

References:
- https://tether.to/en/supported-protocols/
- https://developers.tron.network/docs/confirmation-semantics
- https://developers.tron.network/reference/get-trc20-transaction-info-by-account-address
