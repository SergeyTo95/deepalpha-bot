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
- Checkout is invoice-based; confirmation requires a TXID submitted by the
  user. Automatic deposit discovery and reconciliation are not implemented.
- Before activation, add distributed account/IP rate limits, address allocation
  quotas and reconciliation for expired or unmatched payments. The address
  pool requires operator-controlled custody, key isolation and inventory.
  Never use generated test addresses for real funds.
- Apply migrations only in a test environment first. Verify PostgreSQL
  concurrency, balance accounting across other existing spend paths, route
  authorization, frontend, live RPC and compliance. Do not activate yet.

## Validation status

Test files contain six original verification/allocation methods and ten new
top-up methods, including 16 concurrent duplicate confirmation attempts,
cross-account denial, event replay across invoices and rollback on update
failure. These are test definitions, not verified execution results. This
session could not fetch GitHub source into the local runner (DNS unavailable).
No CI, Railway, live RPC or PostgreSQL result is claimed.

References:
- https://tether.to/en/supported-protocols/
- https://developers.tron.network/docs/confirmation-semantics
- https://developers.tron.network/reference/gettransactioninfobyid-1
