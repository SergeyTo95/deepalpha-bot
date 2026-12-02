# End-of-turn detection in VELIA calls

On supported signed-in browsers, enable "Умные паузы (бета)" in Voice settings, then start the regular voice call. It is off by default, including for users who enabled the former recording-only test. The existing voice catalog capability and global deployment switch still gate the mode.

At startup the call prepares a single local inference worker and audio worklet. The existing MediaRecorder captures the same microphone stream handed to the worklet; it closes when the turn is submitted and remains closed during recognition and playback. Only the existing authenticated transcription route receives the submitted recording. No new supplier, background microphone, service, or billing route. The existing free transcription limits still apply.

A classifier score augments conservative speech activity and silence windows. New speech clears older classifications, stale worker responses do not submit, and no speech does not send an utterance. An existing manual Send action is available during capture. Worker, browser, microphone, or transcription failure falls back for that call to ordinary recognition, or manual recording if browser recognition is not supported.

Validate on Android Chrome and Safari before making the setting the default. Test natural pauses, self-corrections, short replies, background noise, mute, close, and repeat turns. The four voice stages and Google flows are otherwise unchanged.
