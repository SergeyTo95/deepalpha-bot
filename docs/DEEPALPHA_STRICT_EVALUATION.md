# Strict offline DeepAlpha evaluation

Use only synthetic fixtures or historical records for which you have evaluation rights.
This tool does not fetch, redistribute, train on, or publish market history.

Before the eligible forecasts are made, commit the raw manifest SHA-256 in an
independently timestamped record. The manifest needs a `registered_at` UTC instant,
`kind` (`synthetic` or `authorized_history`), `max_snapshot_age_seconds`, and
`events` (each with `event_id`, exact Yes-side `contract_id`, `cluster_id`,
and `freeze_at`). Predeclare all eligible questions and horizons; do not
choose them once outcomes are available. Related contracts share a cluster ID.

Exactly one JSONL row per registered ID: `event_id`, `candidate`, `market`,
and `resolution`. Use null for absent snapshots or unresolved results.
Candidate and market carry exact `contract_id`, `probability`, `observed_at`,
`recorded_at`; candidate additionally carries `latest_input_available_at`.
Resolution carries `contract_id`, `outcome` (integer 0 or 1), `resolved_at` and
`recorded_at`. Supply independently recorded availability times, not crawl
or article dates. All timestamps are RFC3339 UTC with Z.

    python -m desktop.deepalpha_eval_strict manifest.json snapshots.jsonl \
      --manifest-sha256 PRE_REGISTERED_HASH --as-of 2026-12-30T00:00:00Z

The paired Brier scores and calibration bins restrict both estimates to the
same resolved observations. The market-assisted policy uses the market on
candidate abstentions and reports its full denominator; absent market quotes
make full coverage unproven. Cluster bootstrap intervals are descriptive and
omitted below 30 clusters. The command enforces file contract, cutoff and cohort
integrity but cannot prove the supplied timestamps or rights. Synthetic results
are workflow verification only, never a historical accuracy claim. A release
claim needs lawfully obtained, independently frozen historical snapshots,
predeclared eligibility, broad coverage, and enough unrelated resolved events.
