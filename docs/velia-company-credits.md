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

