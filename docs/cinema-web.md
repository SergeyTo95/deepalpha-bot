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
