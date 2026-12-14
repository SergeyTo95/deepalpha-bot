# Agentix API Platform — qualification

The existing Developer API/Portal is the sole key store, project owner registry,
usage journal and API credit system. No new financial ledger or provider secrets.

Added opt-in mobile authority adapter and dedicated authenticated gateway portal.
Both require VELIA_AGENTIX_API_PLATFORM_ENABLED=true, default off.
Existing test-key generation (hash at rest) is reused. The adapter permits only
account:read and usage:read for self-service test keys. Rotation and revoke are
restricted to owned test keys with these scopes. Raw credentials appear only in
explicit create/rotate success responses, no-store; no browser persistence.
The UI wipes displayed credentials on close/abort. Do not log response bodies.

The external gateway exposes only GET /api/v1/account, /usage, /capabilities,
using a test bearer key and the canonical authority's authorization, limits and
usage logging. No other paths, live keys or caller-supplied provider endpoints
are relayed. Playground uses these same three routes. Documentation examples
are not promises of active availability before deployment and flag activation.

The existing API credit balance is separate from VELIA chat credits. No automatic
conversion, new tariffs, paid requests, TRON payment activation or developer
payouts are included. Existing analytical endpoints are not expanded by this
adapter. Model calls (Flash, Quantum, PRO, Vision, ASR/TTS, images, agent tools,
search/research), OpenAI-compatible completions, streaming, SDK and billing
must be qualified separately, with server-side entitlement and atomic cost
reservation and settlement; no fake responses or advertised live endpoints.

Two UI tests and four authority tests defined; no execution claimed. Gateway
and authority require integration tests for cross-account access, CSRF,
one-time secret handling, rate limits across replicas and replay-safe mutation
retries before enabling. Current release branch is not deployed to authority.
