# Company site agents

Company → More → Site agents. The owner can create up to eight agents,
start from the florist template or an empty form, save up to 20 question/answer
pairs, preview them privately, review the exact public copy, and publish one
snapshot to one exact HTTPS origin. Draft edits do not replace the live snapshot
until explicitly republished. Pause hides the frame and invalidates its API key.
This is a closed-answer FAQ adapter, not a model: no private Company data or
tools, no browsing, no input retention, no paid requests. Browser history is
in-memory in the iframe only.

## Integration

* **Widget:** paste the provided iframe markup. The customer site's CSP, if
  present, must allow the VELIA origin via frame-src. VELIA restricts the permitted
  ancestor via response CSP. The widget uses no cookies and carries no API key.
* **Server:** POST `/api/v1/company/{company}/agents/{agent}/message` with
  Authorization Bearer and JSON `{"message":"..."}`. Return `answer`,
  `matched`, and `credits_used` (always zero in this release).
  The caller stores the key server-side. Issue or rotate keys after publishing;
  the cleartext key is returned once. Browser CORS for the secret API is not
  enabled. 400/401/404/413/415/429/503 are possible, and errors contain stable
  machine-readable identifiers.
* Stats are aggregate over the current and prior 29 UTC days. Quotas are
  shared between widget and API, at most 150 accepted exchanges per agent per
  UTC day. Browser origin checks and the embed allowlist are not authentication
  for machine clients; the widget handles public facts only and the database
  cap remains authoritative. No sensitive content should be published.

## Open-source shortlist

* [Deep Chat (MIT)](https://github.com/OvidijusParsiunas/deep-chat) is the
  best candidate for richer chat or streaming over the existing VELIA API.
  Treat it as UI only: no direct browser credentials or automatic media capture.
* [Floating UI (MIT)](https://github.com/floating-ui/floating-ui/blob/master/LICENSE)
  would help if a later launcher needs viewport-aware placement; not necessary
  for a plain iframe.
* [Hey API (MIT)](https://github.com/hey-api/hey-api) can generate client
  SDKs after the API schema stabilizes. Run as a development tool, not a service.

This release uses native browser primitives, does not copy third-party
code, and requires no new service or runtime package.

Before connecting a model: implement company-only credit reservation,
idempotent settlement and failure release; add durable per-agent spend caps
and request deduplication; bind published public knowledge as the only
retrieval scope; test exhaustion, assistant failures, renewals and concurrent
requests across two tenants. The personal model routes and payment providers
are not reused. This release does not accept payments, including USDT.
