# Agentix Voice API qualification

Two JSON endpoints, POST /v1/voice/transcribe and POST /v1/voice/speech.
Not native OpenAI multipart/binary audio compatibility. Separate default-off
VELIA_AGENTIX_VOICE_PILOT_ENABLED on authority and gateway. Authority allows
only operator-issued test keys with voice:invoke and explicit project IDs
in VELIA_AGENTIX_VOICE_PILOT_CLIENT_IDS. No live or self-service keys.

The existing authority owns billing. It calls a fixed HTTPS internal gateway
route with a separate purpose-specific VELIA_AGENTIX_VOICE_BRIDGE_TOKEN
(at least 32 ASCII characters), which must be securely configured identically
on both services before activation. No token generated, copied or configured
by this change. Gateway validates it with constant-time comparison, requires
the same pilot flag, and only executes the two fixed voice operations.

ASR reuses the existing desktop voice_transcription Groq route and free-account
guard. Audio is sent to that external ASR provider, not processed solely
locally. Commercial rights, retention policy, quota and availability must be
confirmed before activation. Input is mono PCM16 WAV, 8–48 kHz, at most 1 MiB
and 15 seconds, base64 in JSON. Re-encoding removes ancillary WAV metadata.
Optional two-letter language code.

TTS reuses the existing ZONOS3 route and its server-side published Velvet
reference, only when Velvet-only mode is configured. No alternative voices,
user-provided reference, cloning, or provider retry. Input max 240 characters,
optional existing engine language tag; output PCM16 WAV base64, at most 4 MiB
and 40 seconds. Existing engine readiness and reference checks remain.
No new model, GPU, server or external TTS provider added.

Canonical API product codes agentix_voice_asr and agentix_voice_velvet require
explicit approved positive fixed price per bounded request. No product or
price activated. Reserve before execution, charge after validated response,
reserved-only refund on failure, duplicate idempotency key never repeats
generation. Separate DB advisory lock, 5 daily jobs/project, 30 global, one
in-flight operation per process. Existing explicit stale recovery accepts
--kind voice; dry run by default. Billing metadata records digest, duration,
language, character count; no raw audio, prompt, transcript or generated
audio stored by the new API. Existing provider/engine and proxy logging
behavior remains to be verified. A disconnect does not cancel authority
settlement; an unsuccessful delivery after charge is not automatically replayed.

Seven local tests passed on synthetic WAV and text, with exact source blob
f0e97de6b00ad70290888cecd6b329f3bb748b29 and test blob
7daa4f9716672017da044abda7cd944916295708 in both release branches.
Gateway build includes these tests. Real voice generation, ASR, protected
bridge, full HTTP route integration, PostgreSQL settlement, load/latency and
commercial rights remain unverified. Production authority not deployed.
No speech generated, payment enabled, or existing chat voice changed.
