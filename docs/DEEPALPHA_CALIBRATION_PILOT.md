# DeepAlpha offline Venn–Abers pilot

Use an isolated research virtualenv with `requirements-deepalpha-calibration-offline.txt`
([upstream MIT](https://github.com/ip200/venn-abers/blob/main/LICENSE.TXT)).
Preregister a JSON plan whose keys are `manifest` (the existing strict cohort
manifest), `cutoff` (UTC Z timestamp), and `model_version` (immutable candidate
version for **all** records). Preserve its raw SHA-256 before evaluation. The
records use the existing [strict evaluation format](DEEPALPHA_STRICT_EVALUATION.md).
Only supply data you have the rights to evaluate.

    python -m desktop.deepalpha_calibration pilot-plan.json snapshots.jsonl \
      --plan-sha256 PREREGISTERED_DIGEST --as-of 2026-12-30T00:00:00Z

The calibration set contains predictions frozen before the cutoff, with outcome
labels recorded strictly before the cutoff. Any calibration row sharing a
preregistered cluster with a holdout event is excluded; withheld holdout
outcomes cannot train the model. Holdout scoring includes outcomes recorded
by the evaluation timestamp, and keeps original abstentions. No fit below 60
calibration rows, 15 rows per outcome class, two distinct training scores,
30 eligible resolved holdout events, and 20 candidate-scored resolved holdout
events. Raw and calibrated scores are paired against the same outcomes and
reported both with and without market support (via strict evaluation). A
holdout must never be iteratively reused to choose the cutoff, input version
or rules; verify records and version identity independently.

Venn bounds are not confidence intervals or guarantees, especially for
temporally dependent forecasts. Synthetic data verify the workflow only. The
utility has no API, no external fetch, no output history or deployment hook.
