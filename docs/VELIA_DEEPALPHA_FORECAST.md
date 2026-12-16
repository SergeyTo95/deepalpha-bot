# DeepAlpha in Velia

DeepAlpha is an event forecaster for Polymarket, not the asset CSV tool.
Authenticated users open DeepAlpha from navigation or write `Открой DeepAlpha`
in chat; an explicit `DeepAlpha разбери https://polymarket.com/event/...`
prefills the reference without starting a model call. Finance → Investments →
Compare assets by CSV preserves the previous independent CSV calculator.

Provide the exact event question, YES resolution condition and a future UTC
closing date. The external search receives only the public event question.
A single Flash request considers the resolution rule and public source excerpts,
never the optional user-entered quote. The server accepts a numeric result only
when the model cites at least two separately sourced arguments. Missing evidence
does not turn into 50%, an estimate from the market quote or synthetic data.
This is an uncalibrated estimate, not trading or betting advice.

The gateway does not contact Polymarket, acquire market data, expose trading,
write reports to storage or debit users. The reference link is optional; the
quote is supplied by the user and is labeled accordingly. Do not enable automatic
acquisition or display of Polymarket data in this product until commercial use
and audience are cleared. Existing web search and Flash configuration are
reused. Per gateway process, up to three concurrent runs, 12/hour, 60/day,
and a 90-second interval per account protect existing search/model capacity.
