# VELIA Cinema web canary

Separate web branch based on feat/velia-web-signin. Depends on backend PR #727.
Studio adds a lazy-loaded Cinema tab; if backend capability cinema.enabled is
not exactly true, it displays a closed/coming-soon screen and sends no Cinema
project requests. Existing image tab and closed video/music behavior remain.
The gateway allows only named Cinema routes using its existing session and
same-origin mutation checks. All authorization remains at the backend.

Owner can create/open projects, edit and save revisioned scripts, import
PenShot JSON (up to 1 MB), view asset prompts and navigate the five-second
shot timeline. Explicit video-session creation, first-frame upload, per-shot
submission and status refresh/recovery use existing Studio routes. Signed
video URLs are mapped to the same-origin authenticated media relay.
No automatic rendering on mount, automatic paid LLM call, or client-side
credential storage. Asset bindings in the open view are transient; server
generation records preserve submitted references. Reuse existing owned
reference IDs after reload if needed. Timeline shows planned clip order,
not a finished assembled film.

## Acceptance gates

* Deploy backend PR #727 to a private preview with owner-only feature flag.
* Deploy this web branch to a corresponding preview, not production.
* Test signed-out/ordinary user/owner access, cross-account denial, logout,
  revision conflict, upload quota, duplicate requests, pending/recovery,
  playback, responsive widths and light/dark theme.
* Test real PenShot output import and physical GPU clip generation.
* Existing Studio routes and disabled video/music tabs remain unchanged.
* Automatic PenShot invocation, visual asset generation, reordering persisted
  scenes, multitrack editing, sound mixing and final MP4 export are not part
  of this canary. No paid resources were provisioned.

## Automation extension
Director uses the explicitly enabled backend /direct endpoint and returns a
validated screenplay/storyboard. The browser supports 15/30/45/60 seconds.
Batch submits at most 12 eligible planned scenes after confirmation and stops
on error; it does not generate missing reference images.
If Music Studio is enabled, the owner can submit a single instrumental track
for the project revision and chosen music session. Recovery retrieves the
owned media ID; no automatic music submission.
Export uses an explicit POST binary relay, limited to 4 KiB request and
32 MiB MP4 response. The existing same-origin, session and backend owner
checks apply. No generated result is stored by the web client.
Dialogue is still text-only in Cinema. Automatic voice casting, TTS and
lip sync are not connected. No production deployment or feature flags changed.

## Character and voice casting
The cast-enabled owner can generate a single canonical reference or explicitly
submit up to 16 missing references sequentially to the existing self-hosted
image route. References are stored by the backend in the selected video
session; matching shots reuse them automatically. Preview uses a fresh signed
Studio reference URL and same-origin relay. One video session per revision.
Character voice selections use the current authorized catalog only. The
browser obtains a buffered speech artifact, converts to mono 16kHz PCM16,
rejects lines over five seconds, and sends the bounded WAV to the backend.
The final MP4 can explicitly include all completed dialogue tracks.
No changes to live voice settings; if only Velvet is enabled, only Velvet
is offered. No automatic lip sync or guaranteed character identity.
Actual GPU, browser, speech and PostgreSQL acceptance remains pending.
