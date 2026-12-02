# Local end-of-turn preview

Disabled by default. In a test environment only, set VELIA_WEB_TURN_PREVIEW_ENABLED=true and VELIA_WEB_TURN_PREVIEW_USER_ID to a single owner account ID. In Voice settings enable "Проверка пауз (тест)" and open the test recording. Record and send as usual. The regular speech-to-text request is unchanged.

The preview analyzes the last eight seconds of the already-submitted recording in a same-origin, single-threaded worker. It does not open a microphone, delay transcription, change endpoints, or interrupt playback. A bounded diagnostic on the existing voice-event route contains only silence milliseconds, completion probability rounded to a whole percent, and inference milliseconds. A decode error, missing support, or timeout does not affect the recording. The worker terminates on close, mute, tab hide, or opt-out.

Build with the existing gateway Dockerfile. npm lock integrity pins the runtime; package-assets.py checks model and notice digests. The model, runtime and worker are fetched by a browser only when the preview is used, and voice-turn-LICENSES.txt is served with the assets. Ordinary accounts are not offered the test. Do not enable it for general calls or use the score to close a turn until tested on real Samsung Chrome and Safari audio.

Useful cases: Russian, Turkish or code-switching, a genuine end, a long mid-sentence pause, a self-correction, and low-level background noise. Compare the measurements to the known human boundary; treat quiet_ms as time between the last accepted speech frame and manual stop, not end-to-end conversational latency.
