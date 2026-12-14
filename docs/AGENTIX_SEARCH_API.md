# Agentix Search API qualification

POST /v1/search accepts {"query":"...","limit":3}. Query max 400 characters
and 50 words, limit 1–3, JSON body max 4096 bytes. Returns result titles,
links, snippets and UTC retrieval timestamp, explicitly marked untrusted,
not a generated answer or full-page crawl. Existing WebSearch.search is reused
on the existing gateway, with exactly one search call, no additional provider
configuration, model generation, scraping or arbitrary URL fetching. Existing
provider can return fewer results or fail when no usable result exists.
Returned links are syntax-filtered and deduplicated, not independently verified
for factual accuracy or DNS safety; the API never visits them.

Both services require VELIA_AGENTIX_SEARCH_PILOT_ENABLED=true (default off).
Authority requires operator-issued test key with search:query scope and
explicit VELIA_AGENTIX_SEARCH_PILOT_CLIENT_IDS allowlist. A separate
VELIA_AGENTIX_SEARCH_BRIDGE_TOKEN (at least 32 ASCII characters) is needed on
both services; no secret was configured. Authority calls only the fixed HTTPS
gateway bridge, no redirects. The authority invokes existing protect_search
privacy guard before reserving or transmitting; its protection is conditional
on existing privacy configuration and does not guarantee removal of all
personal data. Search queries are transmitted to the configured external
search provider. Do not submit confidential data. Provider terms and rights to
commercial redistribution of snippets must be verified.

Canonical product agentix_search_web must have explicitly approved positive
fixed price. No price/product applied. One reservation before search, charge
on validated result, reserved-only refund on error; duplicate attempts never
repeat provider call. Separate database lock, 10 jobs/project/day, 100
globally/day, one admitted request per process. Recovery supports --kind search
and is dry-run by default. New API persists only keyed query digest, limit,
result count, retrieval time and ordinary billing metadata, not full query or
snippets. Existing proxy/provider log retention needs verification.

Six local contract tests passed, source blob
df46b8c7c3d70cfc48a2f1380f659c2b385c1bd9 and test blob
546cf552d308b41f8dc01f18c7943e2bc6c75e36 verified in both branches.
Mandatory gateway build includes these tests. Real provider calls, bridge
auth, route integration, PostgreSQL settlement, privacy configuration and
performance under shared chat load remain unverified. Production authority
unchanged, no live API keys, fees or search requests activated. No new servers.
Studio and media generation remain disabled and outside scope.
