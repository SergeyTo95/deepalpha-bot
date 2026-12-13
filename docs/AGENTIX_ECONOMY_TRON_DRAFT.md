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

## Validation

Six Python unittest methods passed locally, with 13 adversarial receipt
variants, five invalid invoice variants, 30 allocation combinations and five
invalid split variants. Local source and test Git blob hashes match the files
fetched from GitHub. No CI, Railway build, live RPC or PostgreSQL settlement
test is claimed.

References:
- https://tether.to/en/supported-protocols/
- https://developers.tron.network/docs/confirmation-semantics
- https://developers.tron.network/docs/exchangewallet-integrate-with-the-tron-network
