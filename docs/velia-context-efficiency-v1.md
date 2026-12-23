# VELIA Context Efficiency v1

VELIA Context Efficiency is a native Python adaptation of efficiency patterns from
[NVlabs/SoL-Pi](https://github.com/NVlabs/SoL-Pi) (MIT). VELIA does not install Pi or
vendor SoL-Pi; it applies compatible ideas at VELIA's own prompt/tool boundaries.

## v1 scope

The first rollout is deliberately lossless/exact-only:

- Research evidence removes empty metadata, canonicalizes whitespace, deduplicates
  repeated author names, and replaces only byte-identical normalized excerpts with
  an `excerpt_same_as` reference to the first supplied source.
- Agent planner tool catalogs remove only empty fields and redundant whitespace.
- Coding planning evidence replaces only exact repeated blocks. Exact source used for
  patch generation is not compacted, so exact-replacement semantics stay unchanged.
- An ObservationPack-compatible placeholder helper exists for later tool/log rollout,
  but v1 does not replace a live observation unless the caller can guarantee exact
  recall of the archived source.

No extra model call is introduced by v1. No provider, safety, approval, merge,
deployment, repository-write, or Research Center policy is relaxed.

## Rollout

`VELIA_CONTEXT_EFFICIENCY_ENABLED=false` by default. Set it to `true` after
acceptance. `VELIA_CONTEXT_EFFICIENCY_USER_IDS` can optionally restrict the rollout
to a comma-separated user allowlist.

Every active compaction emits `VELIA_CONTEXT_EFFICIENCY` telemetry with character
counts, estimated tokens removed, and reduction ratio. Token estimates use the same
simple four-characters-per-token accounting as SoL-Pi and are telemetry only; actual
provider usage remains authoritative.

## Deferred stages

Evidence-Preserving Reducer for CI/research logs, exact observation archival/recall,
and semantic Online Context Compact remain separate gated stages. They must preserve
source evidence and pass quality/cost acceptance before production enablement.

## CodeGraph pilot and exact source-window deduplication (23 Dec 2026)

Google's MIT SpannerCG derives from the MIT CodeGraph project
(https://github.com/colbymchenry/codegraph). Spanner's commercial database is
not needed for the local tool. Pinned CodeGraph 1.6.7 was tested locally with
telemetry disabled: 1,033 indexed files, 22,111 nodes, 67,289 edges, ~17 seconds
indexing on the test machine, ~81 MB index. The installed package occupied
~303 MB. These are local measurements, not Railway resource estimates.

The local developer helper `scripts/velia_codegraph_context.py` uses the
installed CodeGraph CLI only on an explicit invocation, with an exact clean
Git checkout and a locally-built index. It treats graph output as untrusted
line-range hints, re-reads regular files from the specified commit, excludes
sensitive paths, applies existing source redaction and bounds output. It
does not install anything or call a model. Example (local machine, explicit
setup, not a production credential environment):

```
DO_NOT_TRACK=1 CODEGRAPH_TELEMETRY=0 codegraph init --local-only -y .
python scripts/velia_codegraph_context.py --repo . --commit "$(git rev-parse HEAD)" "compact_history"
```

A probe of the context engine returned 7 symbols in 4 related files, 5 code
blocks and 6 relationships; the helper produced 6,806 characters of verified
source. The full related files were 84,128 bytes, a deliberately broad
comparison, not actual provider-token or answer-quality savings.

The existing IT read-only and coding-planning path can merge overlapping
already-selected source windows only if their blob SHA and every shared
numbered line match. The merge occurs after source selection and budget
enforcement. No unique selected line is removed, no new file is exposed,
and citation ranges are updated to the equivalent contiguous union.
Conflicts, unknown SHAs, malformed line ranges and different blobs remain
separate. Only size telemetry is recorded, never source data.

Do not install CodeGraph in the production authority container or index every
customer repository automatically. The full multi-tenant graph service still
requires per-account isolation, exact SHA validation, bounded index CPU/disk,
permission revocation and a quality/cost pilot; reuse the existing read-only
context-provider contract rather than introducing a second new server.

For the rest of VELIA, the existing Flash history compaction, shared research
evidence packing, planner catalog compaction and provider cache accounting are
the appropriate optimization boundaries. Measure provider-reported input and
cached tokens; compare equal tasks and source coverage before global rollout.
Do not compress last user instructions, safety constraints, medical evidence,
exact code edit context or private account/tool results using a lossy summary.
The V1 feature flag is not changed by this pilot.
