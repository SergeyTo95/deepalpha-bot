# VELIA Media Lab — closed owner qualification

A fixed, owner-only comparison using the existing Web gateway and DeepInfra credential. **No new service or model call until owner clicks a test.** Ordinary public Studio remains disabled; no customer token deduction. No personal image uploads or custom prompts. No audio generation during this qualification; video is tested without music. Music is a price-only comparison pending a separate decision.

- 3 matching text-to-image prompts per model (product, fictional portrait, Cyrillic typography), 1024×1024; P-Image-2 quality default and Ming 12 steps.
- 3 matching text-to-video prompts per model (nature, product, motion), 5 s 720p; FastWan 24 fps and P-Video 24 fps, no user source, no audio.
- Reference list-cost total: 3 × ($0.008 + $0.01 + $0.0225 + $0.10) = **$0.4215**. Price at provider may vary, check billing. Conservative total reservation $0.93 for all 12, lifetime maximum $2; database atomic reservation, one case once even on failed/ambiguous delivery; no retry or paid fallback. If provider reports cost above reservation, further dispatch disabled. Some responses, including OpenAI Images endpoint, may not report actual cost.
- No standalone GPU, no persistent media files; results may be downloaded in the browser before leaving page. Database records only bounded metadata and pseudonymous owner hash. Owner-only HTML and API, session revalidated, POST exact same-origin, fixed prompts/case IDs, no arbitrary URLs or model identifiers, no redirects, bounded media transfer, no provider bearer to partner downloads. Malformed or undisclosed provider result fails closed. Actual provider compatibility/quality require owner live test.
- Acceptance: correct output format, subject fidelity and geometry, exact Cyrillic label, motion stability and 5s clip, actual latency/cost, review model rights and documented provider data handling (partner models not marked ZDR). No full release just from mocked tests.
- Music budget estimates: DeepInfra ACE-Step 1.5 XL at $0.001/s ($0.03/30s, $0.06/min, $0.18/3min); fal ACE-Step (different version) at $0.0002/s ($0.006/30s, $0.012/min, $0.036/3min); fal MiniMax Music 2.0 $0.03/generation, variable duration. Model and output rights/quality must be evaluated before offering to users; don't promise ownership or lawful reproduction of existing work. No music provider is enabled.

Official model/API refs checked Dec 29:
- https://deepinfra.com/PrunaAI/p-image-2/api
- https://deepinfra.com/inclusionAI/Ming-Image-0.2-Design
- https://deepinfra.com/FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers/api
- https://deepinfra.com/PrunaAI/p-video
- https://deepinfra.com/ACE-Step/acestep-v15-xl-sft
- https://fal.ai/models/fal-ai/ace-step
- https://fal.ai/models/fal-ai/minimax-music/v2

## Follow-up: user-facing design
Owner asked to test the real workflow instead of a dozen fixed cards. The Media Studio now has top tabs for images, video, music, a normal composition form and a private downloadable preview. Image/video custom prompts are length-bounded, models/output sizes are allowlisted. Music is an owner-only original composition pilot using the previously selected ACE-Step 1.5 XL, with structured genre/mood/theme, instrumental or vocals, 30/60 seconds; no external reference audio, artist/track fields or lyric reproduction. Music is charged at the documented rate of $0.03/$0.06, and reserves $0.06/$0.12. Old fixed reservations remain in the same database; new UUID reservations are atomic, (no duplicate send), aggregate lifetime budget unchanged $2. Provider API media parsing and visual flow tested with synthetic fixtures; production model quality and actual output format still must be verified by owner.

### Image-to-video extension (owner only)
- Generated picture → «Оживить картинку» → Video with the actual frame, editable motion description, clear preview and explicit generation click. The owner can also upload PNG/JPEG/WebP (local resize for large phone photos); no public storage or persistent asset.
- DeepInfra's P-Video exposes an `image` first-frame input and the API's transport documentation permits inline binary Data URLs. FastWan's hosted schema is text-only, so choosing a source frame automatically selects P-Video; text-only video still offers both.
- 5 seconds, 720p, 24 fps, source aspect preserved by provider, no audio. Estimate $0.10, existing conservative $0.20 reservation; no reset, no automatic retry. Inline data URL adapter needs first real provider verification.
- Owner authentication and origin checks precede decoding. Input limited to 4 MiB after local preparation; verified raster formats, <=2048 per dimension, one frame, metadata stripped. No arbitrary URLs, no stored image/prompt, and no extra server.

### Optional scene sound (owner only)
- The video checkbox is off by default; opt-in selects P-Video and sends its documented `save_audio: true`. The prompt requests only natural, non-musical scene effects (no songs, speech or user audio reference). Preview plays with sound unmuted only for the sound-enabled result, with no autoplay.
- The five-second 720p estimate/reservation is unchanged on the published provider tariff; real sound output, quality and billed price still need owner verification. No second inference, no retries or new service. Native SFX quality may vary.

## Dec 30: video options
P-Video supports 5/10 seconds, 720p/1080p, and 24/48 fps; FastWan remains 5 s, 720p, 24 fps (text only). Changing any extended setting, enabling scene sounds or attaching a starting frame selects P-Video. Same existing DeepInfra endpoint and native non-musical sound. Published non-draft 720p/1080p rates are $0.02/$0.04 per second; actual billing may differ. Server returns the explicit option/estimate/reserve catalog to the owner interface; validation precedes reservation, and the reserve is twice the published estimate. Existing $2 lifetime cap is untouched. Larger results remain bounded (48 MiB only for extended P-Video, original 24 MiB otherwise). No paid requests from tests; verify real extended output and actual billing in owner pilot.

### Dec 30: owner-approved budget adjustment

Lifetime reservation limit raised from $2 to $5 by owner approval. Existing reservations, including failures and timeouts, remain counted; overspend freeze, owner-only access, and per-request prices/reserves are unchanged. No new inference is triggered by this change.

### Dec 30: source preparation and diagnostic errors

One owner request returned provider HTTP 400, though a previous $0.40 render succeeded. The precise original rejection body was unavailable; source size/format is a hypothesis, not a confirmed cause. Conservatively target <=1 MiB of prepared source pixels before base64; keep small PNGs lossless, otherwise use high-quality JPEG, preserving dimensions when practical, with bounded proportional downscaling only if needed. The chosen output duration, resolution, FPS, price, reserve and previous reservations remain unchanged. For provider rejection, classify a bounded response into fixed, user-readable categories when possible; log only status, stage, model and numeric/allowlisted settings, never request/response content, credentials, URLs, or prompt. No automatic retry, no new paid requests.

### Dec 30: owner's unlimited lifetime budget

The owner requested removal of the aggregate lifetime reservation ceiling in Media Studio. The authenticated owner-only route now returns `limit: null`; the UI keeps generation enabled when the prior $5 total is reached. All past and future reservations and reported costs remain recorded. The provider continues charging its normal prices. No public access, concurrent generation, automatic retry, model or parameter changes; unexpected provider charges above the per-request reserve still trigger the independent safety stop. The legacy capped storage mode remains available.

### Dec 30: optional Flash prompt assistant
Image and video creators may enter a rough idea (up to 1,800 characters) and explicitly request a suggested generator prompt (up to 800 characters). The current model, video duration, resolution, frame rate, reference-presence flag and scene-audio choice inform the suggestion, without uploading any reference pixels to Flash. The original remains untouched until Apply; dismiss or undo are available. Music ideas map only to the existing original-composition genre/mood/theme allowlist, preserving duration and instrumental choice. The helper uses the configured ordinary DeepInfra Flash text route, a single non-streaming request with a 600-output-token limit, no tools, no fallback, no automatic media generation. Owner session, origin, text privacy check and per-request $0.002 reserve apply; reported actual price is recorded separately from usage-derived estimates (not actual invoices). No new service, public rollout or paid regression calls.

### Dec 30: music description field
An always-visible optional music prompt beside existing quick presets accepts up to 1,800 characters in Russian or English. It compiles recognized general genres, instruments, moods, vocal character, arrangement and dynamics to original-composition descriptors; raw user text, artist/title/lyric references and melodies are never forwarded to the music provider. Explicit copying requests and descriptions with no recognized traits are rejected before reservation. Duration, instrumental flag, tariff and provider remain unchanged; no model call for description compilation. The optional Flash helper remains separate and shows an honest disabled state when unavailable.

### Dec 30: vocal language and arrangement controls
The owner pilot now explicitly selects English (default) or another supported vocal language and a Western/automatic arrangement. DeepInfra's published ACE-Step XL schema (https://deepinfra.com/ACE-Step/acestep-v15-xl-sft) defines `language_code` for auto-written lyrics; send it for vocals only, leave `lyrics` empty for original auto-written lyrics. Western adds a generic contemporary production direction and raises documented `guidance_scale` from 7 to 10 for closer prompt adherence; the effect is a preference, not a guaranteed style or language in rendered audio. Negative prompt is not sent because the provider documents that it is ignored with auto-lyrics. No reference audio, song reproduction, added model call, or price/duration change; quality must be assessed by the owner on a new render.
