# Agentix release qualification — 2026-12-14

## Deployed baselines (Railway read-only inspection)
- Web gateway, PR577: e817c272ef98c35ce76b4c22b0c3e07bac7be527, SLEEPING.
  Includes guided Teams and stable moderation submission retries. The named
  GitHub branch was 27 commits behind the deployed commit at inspection.
- Account authority, production: 3f5e61d1b4c44d3084e8822e48c559b2ffd69936, SUCCESS.
- Existing payment worker deployment was SUCCESS in PR577; this proves only
  deployment health, not enabled live acceptance, fresh heartbeat, credentials,
  matching wallet configuration, or successful payment processing.

## Release branches
- release/agentix-economy-web-qualification, based on deployed web SHA.
  Retains Teams, moderation, and Creem. Uses only canonical USDT catalog,
  intents, intent status, and history. Draft alternate TRON API is not relayed.
- release/agentix-economy-authority-qualification, based on deployed backend SHA.
  Ports experimental economy/treasury/marketplace modules and test fixtures,
  preserves canonical services/payments and existing product catalogue.
  The alternate draft topup/treasury paths are not registered or enabled.
  Canonical TRON checkout adds a default-off VELIA_TRON_RELEASE_QUALIFIED
  gate, valid address check, and fresh successful worker-state requirement.
  Other payment rails and Creem are not replaced. History is account scoped;
  QR encodes the address only. No new quotes or real money moved during QA.

## Admin and finance
- /admin/agentix-finance is an optional read-only page behind existing owner
  admin guard, registered only if VELIA_AGENTIX_FINANCIAL_REPORT_ENABLED=true.
  No startup migrations. The report reads fulfilled canonical TRON intent and
  fulfillment records, not the experimental payment ledger; sums are recorded
  fulfilled purchase totals, not wallet holdings or audited revenue.
- The new Agentix finance/usage tables still require an explicit tested
  migration. No global paid-credit provenance adapter or actual marketplace
  ownership/execution integration has been enabled.
- No payout rights, signing, withdrawals, new services, or live payment flags.

## Test evidence
- 55 named Python test methods across the qualification suite.
- 22 passed locally: 6 economy primitives, 12 finance/HTTP tests, 4 gate tests.
  Synthetic SQLite and HTTP/cursor fixtures; the relevant source and test
  Git blob hashes were checked. The gate tests verify its query/branch logic,
  not a real worker heartbeat or PostgreSQL execution.
- 33 remaining tests are not verified, including 2 new disposable PostgreSQL
  integration methods. The dedicated GitHub Actions qualification workflow
  was triggered; run 49243794078 failed before any reported job steps, job
  log retrieval returned 404. Cause unconfirmed; no green CI claimed.
- Local direct GitHub clone remains blocked by DNS. No actual browser or live
  checkout test, no production DB migration, no test deployment.

## Release gates (do not enable acceptance before these pass)
1. Execute complete isolated suite with local disposable PostgreSQL and the
   real gateway/authority route integration tests. Verify browser/UI/CSP.
2. Verify the canonical TRON worker's actual deployment, identical configured
   deposit destination and database, confirmation semantics, and durable
   reconciliation. Existing adapter reads recent confirmed TRC-20 history
   and uses a derived transfer identity; independent solidified receipt
   verification, event identity migration/replay safety, pagination/recovery
   and late/ambiguous transfer handling need end-to-end qualification.
   A fresh heartbeat is necessary, not sufficient.
3. Integrate paid/bonus provenance across every issuance, reservation and debit;
   reconcile chargebacks and provider cost. Verify actual moderation ownership
   and paid execution lifecycle. Keep developer payout requests disabled.
4. Only after all gates and owner-approved custody/payment settings, use an
   existing approved staging environment and a controlled payment test.
   Do not create additional Railway environments automatically.
