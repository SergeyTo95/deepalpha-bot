# DeepAlpha forecasting quality

## GitHub assessment

- [ForecastBench](https://github.com/forecastingresearch/forecastbench) (code: [MIT](https://github.com/forecastingresearch/forecastbench/blob/main/LICENSE)): best fit for **evaluation**. Copy the idea of scoring forecasts frozen before an outcome against the same resolved questions as a reference, not the entire platform. Our offline utility implements standard Brier scoring and coarse reliability bins independently; it isn't the benchmark's difficulty-adjusted leaderboard. Do not import or redistribute benchmark data without separately reviewing its terms.
- [Metaculus forecasting-tools](https://github.com/Metaculus/forecasting-tools) (code: [MIT](https://github.com/Metaculus/forecasting-tools/blob/main/LICENSE)): useful forecast-research workflow: define the exact outcome first, find relevant analogies/base rates where available, and examine what would change the estimate. Adapt selectively in the current Flash call; don't pull in bot submission, paid provider defaults, or an extra agent stack.
- Keep uPlot/portfolio analytics separate. Price time-series and popularity are not evidence that an event will resolve one way. Polymarket quotes, when included by the user, are a reference, not an independent model input.

## Offline check

`python -m desktop.deepalpha_eval resolved.jsonl --cutoff 2026-12-01T00:00:00Z` scores the held-out part. Each line keys: `event_id`, `forecast_at`, `resolved_at`, `outcome` (0 or 1), `candidate` and `reference` (0–1, or null for abstention). Use exactly one snapshot per event; candidate and reference must use the same cutoff and exact contract. For release comparison, use the previous DeepAlpha as reference, with a separate always-50% baseline. Record both abstentions; a version can't claim superiority by refusing harder questions.

The evaluator compares both versions only on jointly scored questions; coverage for each is shown on the full held-out set. Calibration is binned and descriptive, with sample counts. Synthetic test rows demonstrate logic, not real performance. Keep inference and evidence frozen at prediction time, avoid related submarkets across splits, predefine eligible questions, and get enough resolved events per topic/horizon before claiming calibration. No production monitoring, training, paid API, or storage runs from this utility.

## General event and news analysis

The normal entry point is now news analysis. It works with an event or topic instead of a market URL, settlement rule, quote, or deadline; the Polymarket forecast is a separate mode. The same search and Flash budgets guard both modes, with no extra infrastructure. Confirmed claims must be tied to two de-duplicated, cited snippets; single-source assertions are attributed, and unsupported citations remove the claim. This is an analysis of the available reports, not independent fact verification.

[RapidFuzz](https://github.com/rapidfuzz/RapidFuzz/blob/main/LICENSE) is a good MIT option for duplicate stories at higher volume. With at most six sources, the release uses pre-normalized token overlap and exact de-duplication in the standard library instead. [Newspaper4k](https://github.com/AndyTheFactory/newspaper4k) has MIT code for article extraction, but is not included: fetching and republishing articles would add load and requires a separate source-rights and security review. This release uses only snippets returned by the configured search provider.
