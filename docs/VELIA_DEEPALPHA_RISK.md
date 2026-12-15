# DeepAlpha: crypto risk reports in VELIA

This release adds **DeepAlpha** to the signed-in web sidebar and as an entry from
**Finance → Investments**. The explicit chat command `DeepAlpha сравни BTC и ETH за 90 дней`
opens a prefilled form without charging or contacting a market provider. The original DeepAlpha Telegram code and Projects
research conversation remain independent; neither is replaced or charged by
this feature.

Compare two supported USDT spot pairs (BTC, ETH, SOL, TON, BNB, XRP), across 30
or 90 completed UTC days. Reports include return, maximum close-to-close
drawdown, sample standard deviation of daily returns (not annualized), worst
daily return, last close, Pearson correlation of arithmetic daily returns, and
a chart indexed to 100 for both assets. Closing price is a historical
observation, not a real-time or executable price. No leverage, taxes, fees,
holding allocation, order placement, wallets or custody. Missing or malformed
data produces no report and incurs no token charge.

## Open source and data

- [uPlot v1.6.32, MIT](https://github.com/leeoniya/uPlot/tree/e995b061e9fc5476a6d862cd2fb2ebc7452ca012)
  is vendored from that exact commit with its license, loaded only when a
  report's chart is opened. No external asset CDN. The notice also includes
  the MIT terms for the Chartist interpolation credited in uPlot.
- [Chart.js, MIT](https://github.com/chartjs/Chart.js/blob/master/LICENSE.md)
  is an alternative; loading a second chart engine would add no value here.
- [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts/blob/master/LICENSE)
  uses Apache-2.0, not MIT; it was not added.
- Market data uses the fixed [Binance Spot Klines API](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints#klinecandlestick-data).
  The MIT license applies to uPlot, not market data. Check data-provider terms
  and verify production-region access before enabling public billing. No paid
  model or new service is used; standard infrastructure usage still applies.

## Billing and rollout

Backend setting: `VELIA_DEEPALPHA_RISK_PRICE_TOKENS` (integer 1–9999). With
no valid setting, new reports are disabled; old paid reports remain readable.
No price is assumed by default. Set on the existing account authority only
after agreeing on the actual price. The UI shows the current balance and
explicitly offers the server price. A changed price requires a new click.

The authority uses the same `users.token_balance` that backs VELIA's
`economy/me`. It never accepts an amount set by a client; the client price is
only an acknowledgement of the current server-set price. The balance debit and
receipt commit together. A user's idempotency key is tied to both assets,
interval and accepted amount; replay yields the same paid receipt without
fetching or debiting again. A browser tab remembers unknown outcomes under the
signed-in account until it receives a verified response. Read history is free.
There is one in-flight request per owner and at most three per authority
process. The authority reads at most two small responses per execution and
limits attempts to twelve per owner per 24 hours and 1,000 retained attempts.
Expired in-flight jobs cannot finish or debit. The Web write relay checks
same-origin, the current session and a matching VELIA account fingerprint.

Deploy the account code to the existing authority first, with price blank;
then the web code to the existing gateway. Validate auth, configured price,
success/persistence, insufficient balance, stale/missing data and a duplicate
request with a test balance before enabling customer charges. A code deployment
does not itself create a new service or turn on customer charging. Do not turn
on new charges without a documented live smoke test and a verified price.

The newer stress panel, portfolio CSV calculator and MIT qualification tools
are described in [DeepAlpha analytical qualification](VELIA_DEEPALPHA_ANALYSIS.md).
