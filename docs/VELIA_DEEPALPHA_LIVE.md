# Initial public-site DeepAlpha release

On the normal Velia website, signed-in users open **DeepAlpha** in the
Finance/workspace menu, or say **Открой DeepAlpha** in chat.

This release enables **user CSV comparison, stress tests and portfolio risk**.
It calls no outside market API and never stores uploaded data, opens a wallet
or spends tokens. The sample dataset is synthetic and labelled as such. The
frontend validates and parses the CSV; the gateway computes metrics in memory
after origin and session/account checks. No account-authority deployment,
schema migration, paid library or additional service is needed.

CSV schema is `date,BTC,ETH` for 2 assets or `date,BTC,ETH,SOL` (up to 8) for
portfolios. Use contiguous completed UTC dates, dot decimals, and a single
quote currency. The stress model still requires 180 returns. Data and reports
are not saved. Market-feed execution and charging remain disabled until data
rights/access and the pricing decision are confirmed. Code for the latter
remains in the repository but is not exposed through the gateway.
