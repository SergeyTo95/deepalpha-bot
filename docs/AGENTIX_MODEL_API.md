# Agentix model API qualification

The existing VELYON CORE tier configuration, provider transport, privacy
boundary and API client/key registry are reused. No new provider key store,
pricing ledger, server or paid dependency. Model pilot is default off on both
gateway and authority. Operator must explicitly enable
VELIA_AGENTIX_MODEL_PILOT_ENABLED and allow approved numeric API project IDs
in VELIA_AGENTIX_MODEL_PILOT_CLIENT_IDS on authority. Only existing test keys
with operator-granted models:invoke scope are accepted. Ordinary self-service
keys retain account:read and usage:read.

GET /v1/models lists only configured tiers with explicitly enabled positive
price products agentix_flash_text, agentix_quantum_text, agentix_pro_text.
No products or prices have been created/approved. POST /v1/chat/completions
accepts a restricted OpenAI-shaped text request, stream=false only, up to 24
messages and 12,000 UTF-8 input bytes, up to 1024 output tokens. Idempotency-Key
(8–121 ASCII characters) is required. No external tool invocation, vision,
voice, streaming, paid key or arbitrary upstream choice. User system
instructions are treated as untrusted user content. No automatic retries.
Provider token usage is required and validated; do not fabricate usage.

The canonical API credit reservation locks the product and rejects zero price.
The pilot uses a fixed approved per-request price (not per-token pricing);
settles after verified output or refunds after generation failure. Prompt and
answer are not stored in the job ledger, only a request digest and usage/model
metadata. A repeated key returns 409 and never reruns the provider; no cached
answer replay. If the settlement itself is uncertain, no answer is returned
and the job needs reconciliation. The pilot shares existing provider advisory
lock, has one concurrent generation across replicas, and draft limits of ten
reservations per project and 100 globally per database day. Actual provider
cost can exist on a refunded failure. No dollar margin guarantee.

Nine backend regression tests defined, not executed. Before enabling:
complete PostgreSQL and route tests, real usage and provider-commercial-rights
verification, prove quota behavior against canonical chat/worker, implement
stale reservation recovery and verify cancellation/shutdown reconciliation,
approve prices, test controlled project. No automatic funding from chat
balance, no actual calls or charges during this change. Only the gateway
release may be deployed with both model flags absent/false; authority remains
undeployed pending qualification.
