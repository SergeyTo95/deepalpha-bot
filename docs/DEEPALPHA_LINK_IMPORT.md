# DeepAlpha: user-requested Polymarket link import

An authenticated user submits a Polymarket event or market link, including
when they send the link alone from Velia chat. DeepAlpha loads draft rules;
the user still confirms and explicitly starts the forecast. The import
does not call the model, search for news, accept payments, place trades,
or return prices, wallet data, order books, or unrelated response fields.
If the parent contains different contracts, select the exact market.
Only explicitly non-augmented, complete, mutually exclusive groups of
at most 12 validated labels are sent as a single multi-outcome forecast.
An augmented group can expose active exact contracts for selection, not
pretend to model all candidates after dropping placeholders. An API end
date is a draft timestamp, not a substitute for the settlement rules.
If a deadline is unavailable or ambiguous, the user can supply it manually.

The server switch is off by default. For a closed, eligible pilot, set
VELIA_POLYMARKET_LINK_IMPORT=pilot and its dedicated
VELIA_POLYMARKET_LINK_IMPORT_TESTER_IDS allowlist (comma-separated VELIA
account IDs), or VELIA_POLYMARKET_LINK_IMPORT_TESTER_ACCOUNTS (comma-separated
24-character Velia invitation profile codes). A profile code is compared
against the server-derived identity from an authenticated session, never
accepted as a credential or from the untrusted request body. Empty or
missing allowlists deny all. Pilot reviewers should
verify an actual link from the gateway and a non-allowlisted account.
Keep broad availability (VELIA_POLYMARKET_LINK_IMPORT=1) off until the
intended use and audience have been reviewed against
the provider's data terms and both requests have been tested from the
Velia gateway's network in an authorized pilot. Do not grant access to
market-data distributors or capital markets clients on the basis of these
public endpoints. No scraper/geo workaround. A timeout, oversized payload,
incomplete clarifications, or unavailable rules gives a manual fallback.
In staging, turn the switch off to disable all outbound requests immediately
on restart. The established manual forecast remains available.

- [Get event by slug](https://docs.polymarket.com/api-reference/events/get-event-by-slug)
- [Get market by slug](https://docs.polymarket.com/api-reference/markets/get-market-by-slug)
- [List market clarifications](https://docs.polymarket.com/api-reference/markets/list-market-clarifications)
- [Terms of Use](https://polymarket.com/tos)
