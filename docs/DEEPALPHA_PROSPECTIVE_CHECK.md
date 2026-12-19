# Prospectively freeze a DeepAlpha comparison

Offline verification only. No background job, data download, third-party
submission or betting. An externally signed receipt is required for a
non-synthetic pilot; a local filesystem timestamp, commit timestamp supplied
by a client or local test certificate is not an independent witness.

1. Choose a small block of upcoming events with exact YES-side contract IDs,
   genuinely independent clusters and the same planned evidence horizon.
   Choose a fixed cohort and both model revisions before collecting forecasts.
   Build `registration.json` with `cohort` (the strict manifest),
   `models` (`current`, `candidate` exact revision identifiers), and
   `evidence_protocol` (identifier of the frozen collection protocol).
2. Have an independently approved timestamp authority attest the SHA-256
   digest of the registration before collection. Save the DER RFC 3161
   response and its separately obtained trusted certificate bundle.
3. Collect both probabilities without seeing results and log contemporaneous
   quotes from an authorized source; no trading. Use one event row per exact
   contract, with explicit nulls. Use only attributable and lawful sources;
   retain the raw forecast packets and external provenance separately.
   Build `forecasts.json` with `manifest_sha256` (registration file digest),
   the same `models` and `evidence_protocol`, and `rows` with keys
   `event_id,current,candidate,market`. No results are permitted here.
   Seal the batch after recording all included snapshots and well before the
   first registered cutoff, allowing for witness clock precision and delay.
   For staggered cutoffs, register/score separate time blocks prospectively.
4. Later create `outcomes.json` as a complete array of
   `{event_id,resolution}` objects (null when unresolved or void). Verify:

```sh
python -m desktop.deepalpha_freeze \
  --manifest registration.json --manifest-receipt registration.tsr \
  --forecasts forecasts.json --forecast-receipt forecasts.tsr \
  --outcomes outcomes.json --tsa-ca trusted-tsa.pem \
  --as-of 2027-01-15T00:00:00Z
```

OpenSSL verifies the receipts offline against the explicit trust bundle.
The receipts tie file contents to independent clock time, not to data rights,
complete records of all attempted forecasts, factual correctness of evidence
or event outcomes. The checker refuses changed cohorts, model changes after
registration, post-cutoff seals, quotes of the wrong contract, or missing rows.
Treat a small real pilot only as workflow validation and do not ship based on
it; collect enough independent settled events to interpret the intervals.
