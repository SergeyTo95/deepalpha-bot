# VELIA Cinema — director canary

This branch adds the first authenticated Cinema backend, not a released film editor.
It does not start services, allocate GPU resources, enable production flags or
automatically bill users. Existing Studio APIs remain unchanged.

## Integration scope

* Wind Comic (MIT): adapted its four-stage dependency concept to revisioned
  VELIA projects (script, assets, storyboard, final). License preserved in
  WIND_COMIC_LICENSE; the Next.js application itself is not installed.
* PenShot (Apache-2.0, upstream version 0.4.9): actual SDK command in
  scripts/velia_cinema_penshot.py and validated asset_plan/route_plan importer.
  Install in a separate CPU virtual environment, with approved LLM/embedding
  credentials, storage and Redis as required by upstream. Do not add its large
  dependency tree to the main Railway backend. Pin and audit all dependencies
  before deployment. The SDK command is run manually, not from public HTTP.
* Existing VELIA Studio: a user-approved shot can be submitted directly to the
  existing self-hosted video worker via the normal quota/session/reference
  checks. No paid legacy-provider fallback. Idempotency includes revision,
  shot, session and reference. The first-frame reference must be an owned
  asset in the selected video Studio session; import does not fetch remote URLs.
* PostgreSQL stores owner-scoped project, script, storyboard and render links.
  Replacing script/importing plan requires the current revision; older renders
  remain in Studio but no longer belong to the new storyboard.
* Current render profile: 5 seconds per shot, up to 60 shots and 120 planned
  assets. Original PenShot durations remain visible. Negative/audio prompts are
  retained as metadata, not yet independently routed to generation.
* No automated generation of reference assets, final film assembly, sound mix,
  multi-agent automatic workflow, or frontend editor is claimed in this PR.

## Local PenShot adapter

Use an isolated, access-restricted working directory (one project per run).
Install the reviewed PenShot 0.4.9 release and configure the documented
PENSHOT_LLM__DEFAULT__ and PENSHOT_EMBED__DEFAULT__ settings. Then run:

    python scripts/velia_cinema_penshot.py screenplay.txt plan.json

The output can be imported into a Cinema project. No LLM provider credentials
are passed to the Cinema REST API. Never expose PenShot directly to the public.

## Canary API

Set VELIA_CINEMA_ENABLED=true only in a test environment with a valid ADMIN_ID.
Every route requires the existing mobile bearer authentication and matching owner.
Base: /mobile-api/v1/studio/cinema/projects

* GET base: list owner projects
* POST base: {"title":"Film","script":"Screenplay"}
* GET /{project_id}: current plan and linked generation status
* PUT /{project_id}/script: {"revision":1,"script":"New screenplay"}
* POST /{project_id}/penshot: {"revision":1,"result":<SDK result envelope>}
* POST /{project_id}/shots/{shot_id}/render:
  {"revision":2,"session_id":"existing-owned-video-session",
   "reference_asset_id":"owned-reference-if-required"}

Do not enable in production until a real PostgreSQL integration run, quota and
concurrency checks, end-to-end PenShot (including Russian/multilingual quality),
and GPU worker acceptance are complete. Verify code and dependency licenses.
The current owner-only design must be extended with per-user limits and a
durable job orchestrator before a public release.

Upstream:
https://github.com/ChrisChen667788/wind-comic/blob/main/lib/pipeline-stages.ts
https://github.com/neopen/story-shot-agent/blob/main/examples/sdk/01_sync_breakdown.py
https://github.com/neopen/story-shot-agent/blob/main/examples/sdk/08_asset_handoff.py

## Automation extension
The owner-only director endpoint POST /{project_id}/direct requires
VELIA_CINEMA_DIRECTOR_ENABLED=true, revision, confirm=true, idea, style,
language and shots (1..12). Uses the configured VELIA text provider with
the existing provider budget/logging path. One claim per project revision;
failed/uncertain requests are not automatically repeated. To retry, create a
new revision after checking the previous result. It generates a screenplay
and validated storyboard, not a PenShot SDK call. PenShot manual import remains.
No automatic GPU submission. The browser offers a confirmed batch of at most
12 prepared shots using the existing video jobs, and an explicit instrumental
music request using the existing Music Studio.
POST /{project_id}/export requires VELIA_CINEMA_EXPORT_ENABLED=true, installed
FFmpeg/ffprobe, revision and confirm=true, optional owned music_id. It returns
MP4 only if all current clips are completed; 12 clips/120 MiB input/32 MiB
output, 864x480, 24fps, normalized 5s each, original sound plus optional music.
No external URLs. The local assembly helper accepts an optional local WAV
dialogue track, but no TTS pipeline or dialogue upload API is connected.
The result is returned directly, not persisted as a new film artifact.
Owner-only testing, no production flags changed. CPU timeout and resource
acceptance must be measured; full automatic asset generation and TTS remain.

## Cast and dialogue extension
Enable VELIA_CINEMA_CAST_ENABLED only in the private owner canary.
Canonical art generation calls the existing quota-managed image service only
when its actual installed functions target the self-hosted media worker.
No legacy provider fallback. A project revision uses one owned video session;
a generated asset is saved as an owned Studio reference and automatically
reused by shots whose first_frame_asset_id matches it. The server refuses
a conflicting override or different session for a bound first frame.
The claim is one per asset per revision; failed/uncertain jobs require
operator review and a new revision, not silent retries.
Voice assignment is metadata, with browser synthesis restricted to the
existing authorized voice catalog; it does not change live voice policy.
If Velvet is the only available voice, the cast is limited to that voice.
The server accepts bounded, user-provided mono PCM16/16kHz WAV for each
dialogue slot, verifies format and digest, and binds it to the project
revision. It cannot independently attest which voice produced the audio.
Export include_dialogue=true requires all speaking shots to have recordings;
silent slots are padded and dialogue is mixed at the correct five-second
offsets. No automatic lip sync, speaker cloning, identity verification,
multi-character shot compositing, or cross-revision reference reuse.

## Scene-specific references and HD export
With VELIA_CINEMA_SCENE_FRAMES_ENABLED and CAST_ENABLED, the owner can
explicitly generate a separate 864x480 shot frame with 1..3 ready cast
references, via the self-hosted image worker. Its saved reference takes
precedence over the generic cast image. The image quota is reserved and
the result counted in existing generated image storage. No identity
guarantee or automatic retry. Requires target worker reference support.
VELIA_CINEMA_HD_ENABLED enables Lanczos CPU resizing to 1920x1080 (6
clips) or 3840x2160 (3 clips). Not neural super-resolution. Output cap
32 MiB; encoding is bounded and may time out on small CPU instances.
GPU-host MuseTalk evaluation script is in media-worker PR #41.
It is an offline adapter, not an integrated web/API operation. Install
and verify pinned models and dependencies and resolve HDTF licensing
before running. No public feature activation.
