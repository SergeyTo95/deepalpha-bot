# Agentix Vision API qualification

POST /v1/vision/analyze is a separate local image analysis endpoint, not an
image generator or a native multimodal chat endpoint. Both gateway and authority
require VELIA_AGENTIX_VISION_PILOT_ENABLED=true; authority also requires an
explicit project allowlist VELIA_AGENTIX_VISION_PILOT_CLIENT_IDS and an
operator-issued test key with vision:analyze. No public access or live keys.

Input: one inline base64 JPEG, PNG or WebP, max 3 MiB decoded, max 4096 pixels
on either side and 8 million pixels overall. Real format, pixel decode and
single-frame checks; no remote URLs, file paths, SVG or animation. Bounded body
and upload timeout, one in-flight request per process, separate database pilot
lock, five daily jobs per project and 30 globally. Uses existing local CPU
velia_shared_vision.describe or existing local OCR; no cloud vision fallback,
no gallery, no attachment persistence. The local module's own availability
and concurrency checks remain in effect. Image digest, mode and dimensions
are retained as billing metadata; no image bytes or recognized text/description
are written by the new API. Existing infrastructure logging and temporary
worker behavior still require deployment verification.

Modes: visual, detail, ocr. OCR returns recognized text, never claims scene
understanding. No user-directed question, combined OCR/vision or OpenAI
multimodal chat support in this first version.

Pricing: separate fixed positive-price canonical API products
agentix_vision_visual, agentix_vision_detail, agentix_vision_ocr. Existing
operator product configuration is used; no prices or products applied.
Reserve before analysis, charge after success, reserved-only refund on
analysis failure. Duplicate request never reruns analysis. Stale uncharged
jobs are eligible for explicit recovery using
python -m services.agentix_model_recovery --kind vision (dry run by default).
No provider calls, funds, new servers or GPU services initiated.

Eight local tests passed with synthetic images and mocked local vision/OCR
dispatch. Source Git blob 81808e4d48401bc2ca338285dce027cc24dc1a11 and test blob
ad0d5428fdba6e99a27b7498ed6ab5e81039712c match the tested local files.
Actual CPU model/OCR quality, route integration, recovery changes, PostgreSQL
credit settlement, runtime memory/latency impact on chat and deployment
verification remain untested. Production authority remains unchanged.
Studio and image/video/music generation remain excluded.
