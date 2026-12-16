# DeepAlpha offline football pilot

The pinned production-independent candidate is Dixon–Coles.

Only historical team outcomes, no odds, bets, trading, scraping, or automatic
market data. The production app neither imports nor launches this qualification
command. [penaltyblog v1.13.2 MIT licence](https://github.com/martineastwood/penaltyblog/blob/v1.13.2/LICENCE)
covers the code, not match data. The optional dependency pin is not a
transitive reproducible lock; review and lock all packages before reuse.

Use a separate Python environment. Provide your own licensed single-league
CSV export with columns:
`league,kickoff_at,result_known_at,home,away,home_goals_90,away_goals_90`.
Scores mean 90 minutes plus stoppage time, no extra time or penalties.
Exclude abandoned/awarded games, postponed unplayed fixtures and neutral-site
matches. Use stable IDs and UTC timestamps with seconds and trailing Z.
`result_known_at` is when the data was available, not an assumed kickoff
offset. The CLI provenance label declares your supplied source; the script
cannot verify rights or prove that records are real.

```bash
python -m pip install -r requirements-deepalpha-football.txt
python -m scripts.qualify_deepalpha_football local-results.csv \
  --source 'Club licensed results export v1' --confirm-data-rights \
  --cutoff 2025-08-01T00:00:00Z
```

Fix the chronological cutoff before comparing models. Matches before the
cutoff train the model and league-frequency baseline **only if** the result
was already known. All later matches form a frozen holdout. The gate requires
300+ training matches, 200+ holdout matches, 12+ distinct test weeks, and
previously observed teams. The candidate must improve multiclass Brier and log
loss and have a below-zero upper bound for paired log-loss difference from
resampling calendar-week blocks. This interval is descriptive and cannot
establish results across other leagues or seasons. A fixture with a previously unseen team gets the frozen league baseline in
the model column, counts towards the full holdout, is tracked separately as
fallback coverage, and prevents automatic qualification. Passing
the holdout gate is not production approval; independently review the dataset,
configuration, and at least one additional fixed real-season evaluation.

Use `--synthetic` for a plumbing smoke test. Even a large synthetic metric
improvement never qualifies for public use. The pilot does not claim improved
real-match results until independently tested on actual licensed seasons.

## Fixed-season diagnostic (not qualified)

- Data: [openfootball/football.json](https://github.com/openfootball/football.json/tree/254520874b77d916d77ce64888e7889963b4efc6), which declares its data public domain. Source files: `2023-24/en.1.json` and `2024-25/en.1.json` at that exact revision.
- Historical evaluation used match-date buckets encoded as UTC midnight **only as day labels**, disregarding upstream clock times without a verified zone. Availability was conservatively modelled as the next seventh day, not represented as a measured result-publication time. This assumption does not affect the split: the entire 2023–24 season predates the frozen 2024-08-01 cutoff by over two months.
- The parser's source values were `date`, `team1`, `team2`, and `score.ft` (mapped to stable team names by the source). There are 380 training matches and 380 holdout matches across 36 weekly buckets.
- Model covered 272 holdout fixtures; 108 used the same empirical baseline for both methods because Ipswich, Leicester or Southampton did not appear in training. No match was omitted.
- Full holdout log loss: 1.065023 (model + fallback) vs 1.083155 (baseline). Multiclass Brier: 0.645047 vs 0.657070. Paired weekly bootstrap 95% log-loss difference interval: [-0.044585, +0.010654]. It crosses zero; **not qualified**.
- Machine verification used the exact optional 1.13.2 wheel, importing only the Dixon–Coles model module in an isolated smoke environment with the numerical stack already installed. The ordinary full wheel-only dependency install was blocked by upstream `socks` availability in that environment. No deployments or production dependencies changed.
