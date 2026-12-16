# VELIA: qualify the basics before scaling agents

One interface and one accountable coordinator. Existing chat and voice entry
points should stay. Start by checking successful outcomes, not feature count.

## Core acceptance checks

1. **Guest chat:** a plain direct comparison stays in chat, regardless of
   length. One accepted turn costs one guest message. An explicit background
   action may still require sign-in; explain exactly why. Run in Russian and
   English without any stored session.
2. **File workflow on phone:** attach a known fixture, ask a question that can
   be checked against a page, and verify the answer and visible reference.
   The action row fits at 320px; TXT download and the editor remain reachable.
3. **Google Workspace:** use an owner-approved test account, not user data.
   Create a uniquely named Docs document with non-empty text, open the returned
   link, and verify the stored text. In an ambiguous timeout, report an
   unconfirmed outcome and reconcile the existing document before any retry.
   Existing-account Workspace and public onboarding/Google login are distinct.
4. **Voice:** run the same useful tasks on a real supported Android phone.
   Track when the microphone actually begins, end-of-speech to first audible
   response, cancellation, and whether the text/result is correct. A desktop
   browser simulation does not pass the on-device check.
5. **Cost and reliability:** track completion rate, false sign-in prompts,
   duplicates of external writes, time to useful result, and existing token and
   tool spend per completed task. Compare the exact same cases before and after;
   do not claim an improvement without evidence. Capture outcome codes and
   durations without storing user prompts, attachments, or document text in logs.

## First coordinated workflow, after the base checks

Use the existing account-bound mission queue, validated tool catalog, step
results and approvals. In the first recipe (public source brief), VELIA stays the
single conversational front door. A bounded search stage collects public
sources; a writing stage drafts a brief; a verifier checks referenced source IDs
and flags unsupported assertions; the existing artifact stage produces the
file. Linking a source is not the same as verifying its claim. Show result and
user-facing milestones, never private reasoning.

Use the existing selected model and no new services. Compare the same request
against the ordinary single-pass path; use a second model call only on explicit
deeper review or when a measured gain justifies it. Keep no recursive delegation
or unconstrained tools. Enforce account binding, explicit scope, cancellation,
time/cost limits, and durable recovery. Do not route external writes through the
pilot: preserve the current action-specific preview and approval process for
any later Google or mail workflow. A single turn should never quietly become a
background task just because the user's prompt is long.
