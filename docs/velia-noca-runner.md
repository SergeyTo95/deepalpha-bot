# VELIA Agent: Railway now, computer runner later

The Railway gateway uses the existing encrypted mission store, fixed tool catalog,
single sequential worker and per-step approval barrier. Logical roles and the
local structural verifier do not launch extra LLMs. The model-step/dispatch
counts are not provider usage or billing totals. History is bounded to 48 state
transitions and stored under the same authenticated account. Old missions have
no reconstructed history. Verification checks structure, file bytes and receipts;
it cannot certify truth or replace user review. No additional service is deployed.

## Future isolated computer runner (not enabled)
NOCA v0.0.2 upstream: https://github.com/NVIDIA/NOCA
NVIDIA requirements: https://docs.nvidia.com/noca/docs/quickstart/requirements

Deploy on a separate supported Docker/OpenShell host with the required
system service and an isolated target desktop per active session, not inside
the Railway gateway. Validate upstream signatures, licenses and model compatibility.
Never reuse a target across tenants without destroying its state.

Proposed integration boundary: the authenticated Railway mission service
remains the authority for account identity, scoped actions, deadlines, cancellation
and spending. The runner receives an opaque run identifier and a single scoped
task with a bounded expiry, reports progress and verified receipts, and cannot
grant itself permissions. Require authenticated encrypted transport, replay
protection, idempotency keys, heartbeat/lease revocation and cancellation that
actually stops target interaction. No Railway credentials or user session tokens
are passed to the desktop. Keep files and screenshots tenant-isolated, minimized
and expiring. Treat websites/documents as untrusted data. Model output cannot
override policies. Require explicit user approval for purchases, sending,
deletion, account changes and disclosure outside the selected scope; no
unrestricted terminal, arbitrary shell execution or automatic payments.

Enable only after real single-tenant and cross-tenant isolation tests, disconnect
and cancellation tests, approval replay tests, cost accounting and explicit
resource budget are verified. Default disabled; no gateway/VM/API provisioning
or new spend has been performed. NVIDIA model and compute costs are separate.
