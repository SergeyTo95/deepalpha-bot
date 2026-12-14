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

## Metered billing qualification (supersedes fixed-price pilot)

The same canonical product/reservation/job/credit ledger now supports
versioned input and output credit rates per million tokens. The product's
unit_price is the approved minimum; metadata.agentix_metering contains version,
input_per_million and output_per_million. No rates or new products have been
applied. An explicit operator CLI (services.agentix_api_tariff_admin) validates
rates, defaults to dry-run, requires --apply to write and --activate to enable
a product, and audits updates; versions must increase.

The transaction locks the product, saves its tariff snapshot with the request
digest, and reserves the maximum for a conservative 32,768 input-token bound
and requested output cap (at most 1024). No user text is retained in that
record. After a complete response, verified token counts determine actual
credits: max(minimum, ceil((input*input_rate+output*output_rate)/1,000,000)).
Unused credits are released in the same transaction as charge and result
metadata. Missing, inconsistent or out-of-bound usage fails closed. Integer
rounding avoids floating-point currency error. Refund of a charged metered
job can only return net charged credits. Other product pricing paths retain
the existing fixed-price behavior. /v1/models exposes approved rate snapshots.

The operator recovery CLI (services.agentix_model_recovery) defaults to
dry-run and acquires the same global pilot lock. Only queued model jobs with
uncharged reservations older than 30 minutes are candidates; --apply requests
a reserved-only refund through canonical billing. No provider replay, no
automatic scheduled worker. Inactive clients or DB errors remain for operator
review. A charged response lost on disconnect is not automatically refunded.

Eleven tests ran locally and passed: seven standalone metering tests and four
mocked recovery boundary tests; all four source/test blob hashes matched the
branch. Recovery preview does not initiate billing migrations. Integration
with canonical PostgreSQL billing and recovery, authority startup, live
model calls and nine earlier backend tests still require qualification. Direct GitHub clone fails DNS in the
local runner. Real incremental streaming remains off until a tested partial
delivery/cancellation accounting policy exists. Studio, image/video/music
generation are explicitly out of this release scope.

## Incremental SSE qualification

The separate VELIA_AGENTIX_STREAM_PILOT_ENABLED flag is required on both
gateway and authority, in addition to existing model pilot gates. Disabled
by default. The same POST /v1/chat/completions route accepts stream=true and
optional stream_options.include_usage. The authority emits real provider
text as it arrives after the existing maximum credit reservation succeeds.
The gateway uses a fixed upstream route, no buffering of the complete
response, preserves pre-stream HTTP error status and does not fabricate
completion markers.

The bounded bridge isolates delivery from generation and settlement.
A disconnected client does not cancel an admitted generation. A completed,
verified generation is charged for actual usage even if delivery fails;
unused reserved credits are released. On provider failure or unverified
usage the existing reserved-only refund policy applies, including after
partial delivery. This may give partial output without charge; pilot quotas
bound the exposure. No invented partial-usage billing. Final finish reason,
optional usage and [DONE] are emitted only after successful settlement.
No automatic retry or replay of a paid request.

Six local aiohttp/bridge tests passed, including genuinely incremental
delivery before completion, final usage fixture, early HTTP error, partial
failure without DONE, queue overflow and HTTP client disconnect without worker cancellation. The source and test blob hashes
matched GitHub. Additional model request normalization test is defined.
Actual provider streaming, PostgreSQL accounting, real settlement under disconnect and
gateway end-to-end integration remain to be qualified. No model requests,
prices, key issuance or payments were activated by this change. Generation
of images, video and music remains excluded.
