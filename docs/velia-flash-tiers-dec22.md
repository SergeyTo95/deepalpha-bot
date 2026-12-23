# Flash subscription routing (signed-in web text)

The new routes are disabled until `VELIA_FLASH_TIER_ROUTING_ENABLED=1` in the
account authority, with explicit QA conversation IDs or the public rollout flag. The web gateway identifies ordinary, authenticated,
attachment-free text separately from private/health, voice, guest and tool
routes. The authority derives the active plan from the existing commercial
state and Creem records, never from client-supplied entitlement.

Free: 30 ordinary Flash messages per UTC day, shared across preferred Qwen and
the previous fallback (existing completed/pending Flash messages also count).
Plus/Pro/Max: Luna Standard for ordinary text; no new model-specific allowance.
No subscription, credit, specialist, voice or attachment changes. Existing
technical request lengths, admission and legacy worker guardrails remain.
No paid fallback from Qwen to Luna. A cloud failure before visible text uses
the previous Flash route; after visible text it fails without repeating a call.
The local worker lock is acquired only for the previous worker route.

Configuration on the account authority (no keys in repository or chat):
- `VELIA_FLASH_QWEN_API_KEY` dedicated Alibaba Cloud Model Studio workspace key.
- `VELIA_FLASH_QWEN_WORKSPACE_HOST` actual Frankfurt workspace hostname, as
  documented by Alibaba; no scheme/path. Choose and verify its scope separately.
- `VELIA_FLASH_QWEN_SCOPE` explicitly `global` or `eu`, as configured in Model
  Studio. The endpoint alone does not prove residency or price.
- `VELIA_FLASH_LUNA_API_KEY` dedicated OpenAI project API key.
- Keep `VELIA_FLASH_TIER_PUBLIC_ENABLED` off until both providers have verified
  regional/privacy settings and synthetic QA. For a private test, use the routing
  flag with `VELIA_FLASH_TIER_QA_CHAT_IDS` containing only owned synthetic chat IDs.
  The old pilot flag/chat IDs are not consulted. No additional servers required.

The routing flag does not automatically turn on premium processing or parallel
model calls. The existing output length configuration is preserved; models
receive history as plain text only and do not receive server-added attachment
or web evidence markers. Costs are estimates from returned usage, logged as
numbers only. Missing usage is not evidence of zero cost. A failed provider
request may still incur upstream charges. Provider budget alerts/backstops are
configured separately; no additional per-model message cap is imposed here.

Test with duplicate request IDs, Free #29/#30/#31, expired/active paid
entitlement, and concurrent accounts. Fake provider tests do not prove model
quality, latency, commercial data controls or real usage. Pass synthetic
RU/TR/EN prompts and compare against legacy before enabling real accounts.
