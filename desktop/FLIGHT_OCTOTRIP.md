# OctoTrip restricted pilot
The public client documentation at https://github.com/OctoTrip/flights describes
a free hosted MCP service with a one-request-per-second limit. MIT applies to
the published client materials, not necessarily commercial use of hosted data.
A single synthetic IST–BER request received HTTP 403 ua_blocked on Dec 23,
2026. No retries or alternate identities. Do not enable until the provider
explicitly permits the integration and confirms response price semantics,
coverage, caching and required affiliate attribution. No charges or new service.

Both VELIA_FLIGHT_OCTOTRIP_ENABLED=1 and
VELIA_FLIGHT_OCTOTRIP_PROVIDER_APPROVED=1 plus explicit
VELIA_FLIGHT_OCTOTRIP_QA_USER_IDS are required; leave unset now. The original
Duffel pilot remains independent and disabled.

The queue uses the existing PostgreSQL database, one shared gate, FIFO by
admission time, 32 outstanding distinct searches, local singleflight and 90s
cache bounded to 256 rows. Only a hash of normalized non-identifying inputs and
sanitized flight rows are stored; no seller URLs, names, emails or account IDs.
Serial outbound calls with 1.1s after completion, not parallel requests; this
is intentionally conservative. Slow responses lower throughput. A 35s durable
lease prevents immediate restart duplication after worker failure. Waiters have
a 12s deadline, then fall back to public seller search. A 429 applies at least
60s global cooldown (honor Retry-After); 403 requires manual provider review
and deliberate reset of the gate, never automatic retries.
The SQLite mode is for local tests only; production refuses a missing DB.
The published schema does not establish per-passenger price, full baggage or
operating carrier semantics. Pilot only one adult, no specified baggage, Y/C
class. Strict airline requires explicit operating carrier evidence; otherwise
no recommendation. No booking/payment or arbitrary affiliate URLs in this
pilot. A provider selection is only the lowest matched returned quote, never
the entire market. External data integration and exact seller links require
separate validation before public launch.
