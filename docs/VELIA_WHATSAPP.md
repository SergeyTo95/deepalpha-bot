# Velia × WhatsApp

## What runs where

1. **Manual replies (web and installed Android web app):** share selected text or an ordinary unprotected screenshot to Velia (or paste it manually). Choose “Ответ для WhatsApp”, crop the screenshot, remove private details, and confirm review. Velia generates one editable draft using the signed-in Flash chat path. Copy it back or open the OS share sheet, then choose the recipient and send inside WhatsApp yourself. This mode does not read contacts, chat history, or a WhatsApp login, and has no Meta API dependency. A generated draft is saved as a private Velia conversation; it is not a silent Message API send.
2. **Support on a dedicated Business number:** fixed help for sign-in, subscription and errors, with a direct link to first-party human support. This number never calls a language model or impersonates a general assistant. It does not look up accounts, charge or refund a payment, or ask for credentials.
3. **Velia text pilot on a different Business number:** official Cloud API only, default off. This requires explicit confirmation of Meta onboarding for the specific number, permitted markets and individual pilot numbers. It accepts only recent, signed, one-to-one incoming text from the allowlist. Initial notice explains model processing and requires START before answering. STOP disables responses even if the reply budget is exhausted. No access to the user’s private chats, groups, media, tools, connectors, web search, account data or previous turns. Never initiates a conversation.

## Enable on the existing gateway

Prerequisites: existing web gateway and its database, official Meta app and Cloud API credentials and numbers owned by Velia, and a working human support page for the support number. Confirm any Meta plan cost separately. The demo/unit fixtures do not require a real Meta token, recipient, provider or extra service. Keep secrets only in Railway variables; never paste them in chat or commit them.

| Railway setting | Meaning |
| --- | --- |
| `VELIA_WA_APP_SECRET` | App secret used to verify Meta signatures. |
| `VELIA_WA_VERIFY_TOKEN` | Separate random webhook challenge secret. Do not reuse the app or access token. |
| `VELIA_WA_ACCESS_TOKEN` | Official token authorized for only the configured business numbers. |
| `VELIA_WA_GRAPH_VERSION` | Explicit Graph API version supported and verified in the Meta app. |
| `VELIA_WA_SUPPORT_ENABLED=true` | Enables the support branch only with the following verified number and human URL. |
| `VELIA_WA_SUPPORT_WABA_ID`, `VELIA_WA_SUPPORT_PHONE_ID` | Business account and dedicated support phone IDs, not display phone numbers. |
| `VELIA_WA_HUMAN_SUPPORT_URL` | First-party HTTPS page where a person can reach human support. Verify real handling before enabling. |
| `VELIA_WA_AI_WABA_ID`, `VELIA_WA_AI_PHONE_ID` | Official, separate pilot number. Use a different phone ID from support. |
| `VELIA_WA_AI_ONBOARDING_VERIFIED=true` | Leave unset until official access, terms, costs, and pilot scope are checked on that number. |
| `VELIA_WA_AI_MARKETS` | Explicit subset of `EEA,BR,TR`. There is no default enabled market. |
| `VELIA_WA_AI_PILOT_NUMBERS` | Up to 30 informed test numbers in international format, comma separated, in approved markets. No guessing eligibility from IP, locale, or BSUIDs. |
| `VELIA_WA_AI_PRIVACY_URL` | First-party HTTPS privacy notice describing this channel, provider processing, retention, and opt-out. |

Webhook callback: `https://velyoncore.ai/integrations/whatsapp/webhook`. Subscribe only to incoming `messages` for the configured WABAs. When neither channel is enabled the route is absent. Start with official test numbers; verify the signed callback and an inbound-to-outbound response, duplicates, STOP and mismatched number rejection before widening. Automated tests stub recipient delivery and Flash and use a local SQL database, not live Meta or production PostgreSQL.

### Guardrails and pilot limitations

- No templates, proactivity, outbound contact lists, history scraping, QR session automation, account switching tricks, or message retries that could duplicate a response. Webhook replay checks are persisted across processes; in-flight work is deliberately not retained on disk, so a restart during a pilot request can drop that reply. Do not advertise guaranteed delivery.
- One bounded worker on the existing gateway; 80 daily AI admissions (8 per sender) at most and 250 daily support admissions (12 per sender). No new provider, scheduled check, or worker service. Daily limits do not set Meta’s fees. Direct text work uses the existing isolated Flash text completion, not the interactive browser agent.
- Only keyed digests, opt-in state and bounded daily counters are persisted by this integration. The direct channel does not save transcripts or raw numbers in application storage or logs. Meta and the configured model still process message data according to their applicable terms.
- Current generic Meta terms mention the EEA and Brazil. The Turkish competition authority reported on 9 December 2026 that third-party general-purpose assistants regained access for Turkish users as of 15 October under an interim measure. Treat `TR` as a candidate for a verified pilot, not as proof a particular Velia account has access. Recheck terms and access before any activation or expansion.

References: [WhatsApp Business Solution Terms](https://www.whatsapp.com/legal/business-solution-terms/?_fsi=UlJLhmQh), [Business Messaging Policy](https://business.whatsapp.com/policy/), [Meta webhooks and signing](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/), [Turkish competition authority](https://haber.rekabet.gov.tr/haber/whatsappta-yapay-zeka-tercihi-artik-kullanicinin-2).
