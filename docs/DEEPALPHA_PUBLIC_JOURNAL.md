# DeepAlpha first-party public journal

The static manifest `desktop/web/deepalpha-journal.json` starts **empty**.
It contains only deliberately authored and reviewed public VELIA forecasts.
It does not record private chats, users' questions, prompts, account IDs,
wallets, trades, third-party feeds or automatically generated model output.
Never copy user content into a receipt. An editor must inspect each payload;
the tool validates schema, not human consent or origin.

For a forecast, the reviewed local JSON payload has keys `kind: "forecast"`,
`id` (short lower-case identifier), `created_at` (whole-second UTC with Z),
`question`, `criteria` (exact Yes/No settlement conditions),
`resolve_not_before` and `probability_bps` (integer 0–10000, e.g. 6250 = 62.50%).
A separate resolution receipt has `kind: "settlement"`, matching `id`,
`created_at`, `outcome` (`yes`, `no` or `void`) and reviewed public `reason`.
Settlement is allowed once and not before the declared bound. The first
forecast and settlement must represent actual editorial work, not examples.

    python -m desktop.deepalpha_journal append desktop/web/deepalpha-journal.json \
      reviewed-payload.json next-journal.json --confirm-first-party-public
    python -m desktop.deepalpha_journal verify next-journal.json \
      --trusted-checkpoint PRIOR_ENTRY_COUNT PRIOR_HEAD_SHA256

The append command creates a **new** local file exclusively. Before release,
verify the new file against the independently retained prior head/sequence and
review that the diff only appends the expected payload. Then publish the new
manifest with the ordinary site release. Append serially; if two editors work
in parallel, rebuild one append on the newest verified head. Publishing and
checkpoint storage are separate editorial operations, not automated by this CLI.

Each receipt hashes `VELIA/DEEPALPHA/PUBLIC-JOURNAL/1` plus a NUL byte and
canonical JSON of `sequence`, `previous_sha256`, and `payload`. Canonical JSON
uses Python JSON with ASCII escapes, sorted keys, compact separators and no
NaN; genesis is 64 zeroes. A digest checks byte-equivalent content and order.
**A matching chain alone does not prove authorship, external publication time,
truth, or that the publisher did not rewrite the complete chain.** Retain
prior checkpoints independently (e.g. a separately timestamped public record)
if you need to detect replacement or truncation. A checkpoint proves consistency
with that known prefix; it does not establish the time of later entries.

Tests use isolated synthetic fixtures only. The public manifest never includes them.
