# DeepAlpha: find a market from an event description

- Open DeepAlpha and submit a public event to **Find market**. An explicit
  chat command such as `DeepAlpha прогноз на сегодня Арсенал против Ливерпуля`
  opens the same screen and starts the link lookup. Opening the screen does
  not start a search. Ordinary sports chat is not rerouted.
- The lookup is distinct from analysis. It calls the already-configured web
  search provider once, restricts the result domain, retains links only and
  uses local matching to eliminate weak / wrong-date candidates. It does not
  fetch Polymarket pages or APIs, extract prices, rules or snippets, start a
  model, debit VELIA tokens or run in the background. Search-provider
  requests still count against its existing quota. Market data and live
  status are not claimed verified.
- A parent event and a selected outcome are separate. An explicit child
  path or validated `marketSlug` is retained. Tracking and `outcomeIndex`
  are not copied. Same-label sibling contracts are not merged; equivalent
  link syntax for the same event and market can be deduplicated.
- A selected result fills only the link. The user verifies the exact
  contract text and deadline before requesting the forecast. A date in a
  sports slug is not used as the deadline. If the index cannot resolve
  a date or provides no suitable result, use the exact link manually.
- The gateway uses in-process caps (two in flight, eight lookups per minute,
  120 per day, 20-second per-account cooldown) separate from forecast
  limits. No catalog, cache, background crawler, or live data service was
  added. Review [Polymarket terms](https://polymarket.com/tos) before adding
  direct metadata or price feeds.
