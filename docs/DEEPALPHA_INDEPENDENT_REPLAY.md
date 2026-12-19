# DeepAlpha independent forecast replay

An offline experiment, not a production path or a source of wagering advice.
No hosted Raven, external downloads, jobs, automatic orders, or keys.
[Predict Raven](https://github.com/Alchemist-X/predict-raven) informed testing
without revealing market odds; [Polymoney](https://github.com/natekali/polymoney)
informed ranking for event relevance. No upstream code, model, or feeds were
copied. The existing forecast already omits the supplied market quote from
its direct prompt; the experiment also excludes market fields and recognizable
odds-bearing snippets from the candidate context and compares both versions
on the same cases. This heuristic may miss implicit odds or overfilter relevant
percentages. Review frozen inputs. It is not an assurance of market blindness.

## Build an offline candidate

`desktop.deepalpha_replay.prepare(packet)` takes exact question and rules,
UTC `freeze_at` and `deadline`, language, and `required_entities` (one list of
curated aliases per required entity). Supply at most 24 already retrieved
source records: `url,title,snippet,available_at,captured_at`. A qualifying
source needs a whole-phrase match for every required entity (aliases may span
languages); the candidate still must verify that the source refers to exactly
the right event and rule, not just the same people or teams. The function
returns model messages and source rows or abstains. It never fetches pages or
calls a model. The experiment reuses the existing exact-excerpt, settlement
and syndication safeguards. `validate_answer(packet, answer)` uses the same
production validator for the candidate. Send only the prepared messages to the
approved model when collecting experimental results; keep the quote and
outcome in a separate offline scoring file.

## Compare

Use the preregistered manifest format in
[Strict offline evaluation](DEEPALPHA_STRICT_EVALUATION.md). For every
registered exact YES-side contract, supply one JSONL row
`event_id,current,candidate,market,resolution`. Both model snapshots use the
same schema as the strict tool's `candidate`; missing values are null. Capture
both models and the quote at the same declared horizon and fix the allowed
age before collection. Use the same model version and saved evidence pool;
the candidate applies its own relevance filter. Evaluate the entire
predeclared cohort, including abstentions and missing quotes.

```sh
python -m desktop.deepalpha_replay manifest.json snapshots.jsonl \
  --manifest-sha256 PRE_REGISTERED_HASH --as-of 2026-12-30T00:00:00Z
```

Report paired Brier (lower is better), coverage and calibration for the same
three-way cohort, paired clustered intervals against both the old system
and market, and a separate market-fallback score to reveal selective abstention.
Use only archived data with permission and independently recorded timestamps.
An LLM can know an old outcome from training, even if the supplied snippets are
clean; use historical reconstruction for diagnosis, then freeze genuine
forward forecasts before settlement to establish skill. Don't ship on a
synthetic win or on a historical comparison with hindsight risk. The current
football pilot stays separate and unqualified; no new sport prior is enabled.
