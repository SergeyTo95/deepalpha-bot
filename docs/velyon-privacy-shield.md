# Velyon Privacy Shield — initial backend release

No Privacy Router, new Railway service, model or external privacy vendor.
Enable with `VELIA_PRIVACY_SHIELD_ENABLED=true`.

Pattern-based irreversible credential redaction and request-local identity masking. Exact identity placeholders are restored locally in ordinary selected chat streams. Audit events contain counts and fixed reason codes only. Existing user-scoped access checks and Guardian events remain unchanged. Existing connector Fernet vault supports optional previous keys for controlled rotation; no automatic rotation.

Limitations: pattern matching cannot recognise all secrets, free-form names, medical narratives, addresses or obfuscated data. Pseudonymisation is not anonymisation. This is not end-to-end encryption for inference. Existing chat history, attachment storage, logs/backups, browser OAuth state, separate medical/media/agent integrations and infrastructure encryption require separate inventory and migration. Do not claim full protection or compliance; use synthetic inputs to test.

Legacy VELIA text gateways and CPU Flash are covered. External binary payloads are refused; original VELIA attachments use existing local extraction/OCR instead (no scene interpretation on this path). Search queries with detected identifiers/credentials or privacy placeholders are refused. External Quantum/Kimi endpoints require HTTPS; existing private self-hosted route configuration is preserved.
