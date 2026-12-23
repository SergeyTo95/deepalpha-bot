# Free flight provider pilots
WhentoFly: https://whentofly.io/terms and /integrators, checked Dec 23.
A tagged synthetic one-way IST–BER request returned HTTP 200 with live Kiwi
observations (5.6s). Public app integration permitted by terms; provider requests
an email before public launch to arrange live quota. Keep book_url unchanged.
No monthly stated cap; underlying live source has daily/short-term limits and
can return cached observations. Queue is separate from OctoTrip, max one
outbound at a time, 90s cache, backoff, no user IDs sent. Never treat stale
observations as confirmed sale. Strict airline is a reported-carrier match,
not a verification of operator; baggage, children and operator claims fail
closed. No link that is not whentofly.io's tagged booking path.

LetsFG: https://letsfg.co/developers/docs/mcp/index.html and /en/terms.
Use free per-user OAuth MCP only, not the paid Developer API. Registered
public OAuth client with exact HTTPS callback as documented; client ID is
configured server-side. Scope flights:search only, PKCE S256, account/session
bound state, encrypted persistence, single-use refresh token and data deletion
on disconnect. No booking/payments/profile access or passport fields. One
search per user request plus bounded read-only polling, no shared credential
or cross-account caches. Shape validation fails closed; actual signed-in
provider response and refresh still need qualification. Booking links only
if returned on provider's verified HTTPS booking path. No booking or revenue
agreement has been made. To earn share of bookings the provider requires
separate confirmation of client attribution by email; no correspondence sent.

Pilot flags:
- VELIA_FLIGHT_WHENTOFLY_ENABLED=1 permits authenticated owner console role
  or explicit VELIA_FLIGHT_WHENTOFLY_QA_USER_IDS. VELIA_FLIGHT_WHENTOFLY_PUBLIC_READY
  only after provider notification and testing.
- VELIA_LETSFG_ENABLED=1 with VELIA_LETSFG_CLIENT_ID permits owner or explicit
  VELIA_LETSFG_QA_USER_IDS. VELIA_LETSFG_PUBLIC_READY only after live OAuth/search
  quality, privacy, and quota checks.
OctoTrip/Duffel stay disabled. No new services or paid API calls.
