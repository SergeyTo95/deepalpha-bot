# VELIA Company credit authority (not wired)

`desktop/company_credits.py` contains dormant Company-store primitives. It does not authorize or
route a checkout, touch personal `users.token_balance`, show a deposit address, or provide an API.
Do not expose `grant_verified_tron` / `charge` directly from a browser.

Existing personal checkout intentionally creates `velia_payment_intents` for numeric users;
`services/payments/live_runtime.py` credits their personal token balance. Company memberships live
under separate gateway account identities in `desktop/company.py`. Do not add a user-supplied company
field to the personal checkout or rely on a JSON flag to switch its settlement target.

Before public launch:
1. Add an owner/manager-only server-authorized company intent with immutable bound company ID,
   product/credit count, canonical USDT TRC-20 contract, recipient, expiry and transfer matching rules.
   Reject non-TRON and subscription/card products. Use a separately approved receiving and
   operational reconciliation strategy before showing a deposit address. Never reuse a personal
   intent as a Company intent.
2. Route a unique finalized TRON event on the existing watcher to one authority destination
   (personal OR Company), never both. Use replay-safe outbox/inbox or shared transaction, with explicit
   late/ambiguous-transfer handling; do not mark fulfilled until that authority reports a durable grant.
3. Wire charges only inside existing authenticated Company operations whose measured credit cost
   has been agreed. Tie the meter reference to a stable operation ID and reconcile job failures.
   Insufficient Company credits must never use personal credits.
4. Integration-test two distinct companies, personal versus Company, replay, chain/contract,
   membership removal, job failure, concurrent exhaustion, and recovery before enabling.

Existing personal TRON config names (values not inspected): `VELIA_PAYMENT_WORKER_ENABLED`,
`VELIA_USDT_CHECKOUT_ENABLED`, `VELIA_PAYMENT_TRON_ENABLED`,
`VELIA_PAYMENT_TRON_DEPOSIT_ADDRESS`, `TRON_RPC_URL`, `TRON_RPC_API_KEY`,
`TRON_USDT_CONTRACT`. A configured personal receiver is not evidence of an approved Company receiver.

## Dedicated receiver pilot (offline fixtures only)

`desktop/company_tron.py` adds an internal owner/manager quote and a finalized observer
handler. New env name only: `VELIA_COMPANY_TRON_DEPOSIT_ADDRESS`. Missing/malformed or
equal-to-personal address is rejected. Its optional adapter factory reuses the existing
`TronUSDTAdapter` with a distinct address; it does not start a worker or submit transactions.
Pass an owner-approved credit-only catalog (no subscriptions/cards). A paid event is
accepted only for the immutable quote's receiver, asset, exact amount, pre-expiry chain
timestamp, and finalized trusted lane. Credit and fulfillment writes are atomic in the
Company database. Permanent fingerprints bound ambiguity but impose finite capacity per
receiver/base amount; a sold-out prefix fails closed and needs operational planning.

Current TRON adapter derives `transfer_index` from a hash of transaction/from/to/value,
not authoritative log position; identical events can be merged. Before live, verify
stable event identities, confirmed result and pagination/late reconciliation against the
actual provider, and add a durable cross-process bridge from the existing payment observer
to the Company authority. None of these fixtures launch the worker or contact the chain.

The offline pilot now refuses discovery-level observations altogether. Its pure
`desktop/company_tron_receipt.py` parser should be fed only authoritative
[Solidity-node transaction receipts](https://developers.tron.network/reference/gettransactioninfobyid-1)
from the configured provider, matched to the originally requested hash. It
requires successful execution, canonical USDT emitting contract, exact Transfer
signature/recipient/data, and uses the real position in the receipt's full log
array. The pending-window scanner and bridge are deliberately not connected.


## Disabled app and worker integration

Company owners/managers can use a manual TXID checkout in an enabled test harness.
Create quotes only after confirming a dedicated, owner-approved receiving address and a
supported recovery process. Reopen recent quotes after reload. The verified transfer must match
one event in the requested repository invoice. Settlement and credit grant are atomic. A
confirmed on-chain timestamp before invoice expiry is valid even if investigated later.

The existing payment worker offers authenticated internal Solidity-receipt checks, not a new
scanner or transaction signer. The existing personal poll/checkout paths remain untouched.
Set up the private worker origin `VELIA_COMPANY_TRON_WORKER_ORIGIN` and shared server-only
`VELIA_COMPANY_TRON_BRIDGE_TOKEN`, and verify `VELIA_COMPANY_TRON_DEPOSIT_ADDRESS` is distinct from
`VELIA_PAYMENT_TRON_DEPOSIT_ADDRESS`. The separate `VELIA_COMPANY_TRON_ENABLED` flag defaults off.
No configured values or addresses are included in this branch. Readiness checks both services'
receiver agreement, not live deposit or fund recovery.

Do not publish this as available: application wiring passes the default false `meter_ready`
callback. Company AI actions still call the existing individual `/web-api/v1/missions/plan`.
Implement approved company-only usage metering and a manual exception process before wiring
that readiness callback. Keep confirmation and support available for outstanding invoices when
a future operator pauses quote creation. The fixture verifies lease-free manual checks only,
not production RPC, private network ingress, operational reconciliation or real wallet funds.

This branch's receipt worker only accepts the official mainnet HTTPS RPC root `https://api.trongrid.io` (port 443). A different configured provider fails closed pending review.
