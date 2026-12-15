# Velia Agent: voice browser entry

Opening the signed-in Velia Agent from the web header requests the existing microphone path immediately. A recognized utterance is a local preview, never a browser job. Leaving, hiding the tab, Escape, or Stop clears the session, releases capture, cancels pending public lookup, and suppresses late outputs. Search uses the existing configured public search backend (no model call); result links stay on screen and the existing Velvet synth reads the first two titles.

The explicit next option stages the exact utterance into the existing Browser Agent composer without sending. This first release does not promise step-level approval or rollback from the live browser engine. In particular the current agent run is detached from browser HTTP polling and its actions are not restricted to read-only primitives. Do not wire voice transcripts to that endpoint automatically until a server-side approval and cancellation boundary is qualified. No Freefall component or external dependency is included.

QA: sign in on a test account; click Velia Agent and grant microphone access if requested; dictate a harmless public lookup; check review, links and audio; repeat and Stop before the search resolves; check browser handoff only fills the draft and the normal microphone still works. Use a real Android browser before a rollout.
