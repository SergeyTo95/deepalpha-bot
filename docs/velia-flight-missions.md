# Flight search and booking handoff — VELIA Agent

The account-scoped mission tool `flight.prepare` collects a city or airport
code, local departure and optional return date, adult/child counts, cabin,
direct-flight preference, baggage preference and optional total budget/currency.
It validates typed fields and current dates, runs at most one existing public
web search for indicative leads and returns a fixed-domain flight search handoff
with Google Flights plus a KAYAK fallback. Search availability failure still
returns the handoff. For explicit IATA codes, economy and adult-only itineraries, the KAYAK link includes dates and adult count; the AYT–IST test returned HTTP 200 and the requested route/date. Google Flights returned an unsupported-region redirect from the test machine, so the KAYAK fallback remains visible. No new API key, database, service, polling or model is added.
Existing search and planning costs still apply.

The user's itinerary is not a live offer. No price, flight times, baggage
allowance or availability is certified from web snippets. The comparison page
may not prefill in every region; the card retains all parameters to re-enter there.
The traveller verifies final dates, passenger requirements, bag charges, refunds
and price on the seller's site and completes booking there. No order or ticket
is issued, no passport/identity/card fields are collected, no checkout clicked.
Search gets only route/dates/counts/class/directness. No background search.

Natural-language action in Agent mode routes to the existing mission planner;
the user can also open the flight template in Tasks → Missions. A flight
mission is exactly one read-only action, not an unconfirmed calendar reservation.

## Real inventory / hold orders — not enabled

- [Duffel documentation: search](https://duffel.com/flights/search),
  [hold and pay later](https://duffel.com/docs/guides/holding-orders-and-paying-later),
  [pricing](https://duffel.com/pricing): real seats are possible only with an
  approved provider account, suitable offers and the provider's commercial
  terms. Quote expiry, accurate total including baggage and payment charges,
  explicit traveller confirmation and ambiguous-order reconciliation are
  mandatory. Not every offer supports free holds. No new account or payment
  integration was made.
- [Skyscanner referral API](https://developers.skyscanner.net/docs/referrals/overview)
  and [KAYAK affiliate deep links](https://affiliates.kayak.com/deeplinks)
  are candidates for a commercial referral path after onboarding. Public
  web search is not a licensed live inventory API.
- [OctoTrip flights](https://github.com/octotrip/flights) advertises a free
  public search MCP; no confirmed commercial redistribution/service guarantees.
  Do not connect customer searches or claim its data as bookable inventory.

## Optional airline preference

Any carrier name or two-character IATA airline code is accepted. A named
carrier defaults to required unless the traveller requests alternatives.
The selected name is included in the one existing public search and Google
Flights search text; actual provider filter/operating carrier must be checked.
When strict, the UI does not silently offer the general KAYAK fallback.

A local 654-carrier directory uses [Wikidata CC0](https://www.wikidata.org/wiki/Wikidata:Licensing),
snapshot 2026-12-23, direct instance of airline Q46970, official website P856,
IATA code P229, English/Russian labels. Entries with ambiguous website hosts
or non-HTTPS URLs were excluded; the directory is not complete or a real-time
operating-status source. Exact normalized name or two-character code must
uniquely match, and the domain must be corroborated in the existing public
search results before handing the user a direct website link. Otherwise the
card provides a named official-site search link and explicitly says the
address could not be corroborated. No model-supplied URLs, arbitrary requests,
reservations or API charges are added. Useful example: Белавиа / Belavia / B2
maps to https://belavia.by/ in the directory, which was independently confirmed
in its public GDS policy. Site match does not confirm fare inventory.

## Automatic recommendation pilot (disabled)

A deterministic ranker prepares a recommendation from authorized live Duffel
search quotes only. It rejects expired/test quotes, wrong operating carrier
when strict, route/date/party/class/stop mismatches, budget currency mismatches
and unconfirmed required bags. It compares total fare for all travellers in
one currency, cheapest first, ties by stops and duration. It reflects the
offer's expiry and the scope of examined quotes, not a guaranteed final price,
seat hold or ticket. There is no order/payment method in this integration.

The offline airport directory is derived from [OurAirports public-domain
data](https://ourairports.com/data/) dated 2026-12-23: 3,244 scheduled large/medium
airport codes, municipalities, countries and coordinates. Exact airport codes
or uniquely matching cities are supported. For explicit destination country code
the pilot can compare up to three scheduled large airports closest to the
departure point (medium if none); it reveals the searched route set and does
not claim a national optimum. This bounded sample is deliberately not a full
country sweep.

Activation requires an approved live Duffel key and explicit settings
`VELIA_FLIGHT_DUFFEL_LIVE_ENABLED=true`,
`VELIA_FLIGHT_DUFFEL_API_KEY`, and `VELIA_FLIGHT_DUFFEL_QA_USER_IDS`.
`VELIA_FLIGHT_DUFFEL_MAX_SEARCHES` defaults to 1 and is clamped to 3;
country comparison requires at least 2. These are pilot-only controls, not a
production-wide spend budget. No credentials, activation, order, sandbox
call, or paid provider usage were performed. Mock tests exercise the
ranking, strict constraints, disabled/allowlisted scope and test-mode refusal.
Actual provider prices, availability, and legal/seller suitability require a
real approved connection and controlled QA first. When no live provider is
connected, Velia explicitly does not select a cheapest flight from web leads.
