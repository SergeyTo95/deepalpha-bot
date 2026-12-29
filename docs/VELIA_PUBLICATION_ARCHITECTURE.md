# VELIA IT Studio — application publication
Status: v1 preparation-only; no external publishing integration or infrastructure.

## Current implementation
The local UI builds a versioned publication plan and a human-readable task for the existing IT Studio/Agent. A repository is optional for a new app; the selected repository and branch scope an existing app's draft but do not assert a commit has been tested. Provider capabilities are explicit and disabled for direct deployment. The handoff opens a fixed official page without passing app data. Nothing is persisted or sent from this panel; model execution and submitting a task are existing separate actions. No new runtime, quota polling, credential fields or paid service.

The user can prepare a draft, paste it into the existing task workflow, inspect actual tests/PR review in IT Studio, and open the official provider interface. Only actual provider eligibility establishes free hosting; manual handoff does not promise an import feature for arbitrary code.

## Future provider integration contract
Implement behind a server-side authenticated service, not a browser-configurable endpoint. Keep Google-specific details behind a provider adapter with server-controlled capabilities. Do not implement hypothetical Google endpoints. Current Google Starter Tier is limited to eligible accounts and supported creation tools; re-check official documentation before enabling any external-agent API.

- Provider registry: stable provider ID, explicit capability map, documented account and billing prerequisites, availability status. Unknown capabilities fail closed. UI never grants capabilities.
- Durable deployment record: account owner, authorized project ID, immutable source SHA or artifact digest, versioned plan, provider ID, provider-owned application and release IDs (after confirmation), state, real verification evidence. Repository authorization must be resolved server-side at every step; don't transfer private content on the basis of client metadata.
- Pipeline: draft → planned → built → tests/review recorded → preview → awaiting approval → publishing → verifying → published / failed. Canceled work is distinct. Keep test status and publication status separate. Rebuilding or source changes invalidate previous evidence and approval. Latest test or review must match the exact revision; also require all applicable checks, secret/dependency/license and data/access review. A preview is not a verified live site.
- Provider operations (future internal contract, not public endpoints): inspectCapabilities(account), validateArtifact(revision, plan), estimateQuotaAndCost(account, plan), prepareRelease(artifact), publish(approvedRelease, idempotencyKey), getRelease(providerReleaseId), verifyLive(release), prepareRollback(previousReleaseId). Operations default to unavailable; no fallback to a paid provider. Separate confirmation for publication, charges, rollback or deletion. Bind approval to account, provider, source digest, public visibility, cost ceiling and destination.
- Credentials: official user-consented OAuth with least privilege, encrypted per owner, never raw credentials in logs, client plan, model context or artifact. External app code cannot access VELIA secrets or user account data. No service-account or IAM workaround for Starter Tier.
- Quotas: user-owned eligible accounts; do not bypass quota via multiple accounts. Pause on exhaustion. No automatic billing upgrade. Reconcile provider receipts, account-scoped costs, quotas and verified URLs. Use provider URLs only from authenticated receipts, do not follow arbitrary redirect destinations or expose unverified URLs as published.
- Isolation: existing tasks may prepare code, but actual runtime builds require a dedicated restricted sandbox with resource caps, no default production credentials, safe dependency handling and no untrusted code execution in VELIA Web. Test preview and production separately.
- Rollback: retain immutable previously published release references; do not delete live app or data as a failure handler. Make retry idempotent and cancellation observable.
- Security: provider integration and source transfer remain disabled until official API/auth/quota/billing rules are documented, validated in an eligible non-production account, and approved. Verify current provider terms, content policy/abuse reporting duties and app eligibility; don't transfer sensitive data to unsupported services.

Sources:
- https://aistudio.google.com/docs/aistudio-deploying
- https://docs.cloud.google.com/docs/starter-tier
- https://cloud.google.com/terms/starter-tier-additional-terms-of-service
- https://aistudio.google.com/docs/coding-agents.md
