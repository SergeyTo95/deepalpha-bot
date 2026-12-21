# Luna pilot in VELIA Flash

Off by default. In the authority service, set the dedicated project secret
`VELIA_FLASH_LUNA_API_KEY`, list only owned QA conversation IDs in
`VELIA_FLASH_LUNA_PILOT_CHAT_IDS` (comma-separated), then set
`VELIA_FLASH_LUNA_ENABLED=1`. Never add a real health/Company conversation to the list.
Removing the flag or the allowlist restores the same free path, no deployment required.

Start with synthetic text in private QA chats. Existing signed-in Flash quotas
still apply. A conservative additional ceiling, `VELIA_FLASH_LUNA_DAILY_MAX`
(default 50, max 200), counts all Flash turns for the database day under the
current admission lock; prior free calls reduce the pilot allowance. Each call
has bounded input/output, no web tools, and no automatic paid retry. A transport
failure before visible output tries the existing free chain; a partial answer
does not get mixed with another provider's response. User billing remains Flash.
Public guest chat, photos, attachments, specialist flows outside these QA chats,
and PRO/Quantum are unchanged.

Use an isolated project key and project spending alerts. Test text latency,
first audible phrase, fallback, and Flash user balances before extending the pilot.
Native vision requires a separate authorized integration and privacy review.
