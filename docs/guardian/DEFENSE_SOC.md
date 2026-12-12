# VELIA Guardian: defensive SOC candidate

Base: the existing identity authority branch. No deployment, external services,
model downloads or credentials needed for the metadata-only runtime. Enable
VELIA_GUARDIAN_SOC_ENABLED=true only after acceptance (defaults false). Existing
Guardian policy is not changed; observations are aggregate per process and
minute, not distributed incident correlation. No IPs, bodies, chats, voice,
tool arguments, user IDs or raw logs are sent to this module. No remediation is
automatically performed. Operator logs carry fixed codes and recommendations.
An alert is not proof of compromise. The edge WAF remains essential.

## Component status and license gates

- Cyber Multi-Agent / Cyber-llm-agent: https://github.com/Robertise/cyber-multi-agent
  MIT declared upstream; external OpenAI/Pinecone defaults are incompatible with
  current budget/privacy. Only the general triage/correlation/recommendation
  pattern is independently implemented. No upstream code imported.
- OpenSOC-AI: https://github.com/chaitanyagarware/opensoc-ai
  MIT source, model and dependency licenses separately unverified. Evaluation
  candidate only. Do not download or run on the shared production CPU yet.
- ATR: https://github.com/Agent-Threat-Rule/agent-threat-rules
  MIT project. Optional local CLI wrapper for agent definitions only. No
  conversation inspection, no runtime enforcement, and no conformance claim.
  Pin and audit a revision and verify CLI verdict contract before enabling.
- Gitleaks CLI: https://github.com/gitleaks/gitleaks
  MIT CLI, not the separately licensed gitleaks-action. Optional local wrapper
  for operator-installed audited version. No raw scanner output or artifacts
  uploaded by wrapper. Git history scan only; review findings privately.
  No bundled external code or model weights; original license notices must be
  retained if later vendoring them.

## Acceptance

Run python -m unittest discover -s tests -p test_velia_guardian_soc.py.
Run existing Guardian tests in configured project test environment.
Use python scripts/guardian_static_scan.py gitleaks in a disposable checkout
with approved pinned CLI installed; exit 1 means findings, 2 unverified.
ATR wrapper deliberately cannot give a passing verdict until version-specific
exit behavior has been verified. No background scanner or network call.
Before enablement, test login flows, synthetic incident counts, no cross-user
data, CPU and false positives. Future work: integrate verified tool-policy
hooks, owner incident dashboard, optional LLM advisory with structured metadata,
WAF telemetry, approved response actions. Never attach to ordinary chat/voice.

## Owner console and manual CI

Read-only /admin/guardian and /admin/guardian/status are protected by the
existing admin guard plus owner verification. Runtime retains no more than
128 fixed-code incidents per process, visible for up to 24h, no user data.
The optional manual workflow guardian-manual-security.yml runs standalone
unit tests and downloads Gitleaks 8.30.1 for Linux x64 with a hardcoded
SHA-256 cross-checked against Microsoft hve-core's published tool manifest:
https://github.com/microsoft/hve-core/blob/main/scripts/security/tool-checksums.json
Release: https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1
No secret findings printed. The scan respects the checkout's Gitleaks config
and ignore files; a clean report is not proof of zero exposed secrets. This
workflow is manual only, may incur GitHub Actions minutes, and needs to be
registered on the default branch before dispatch. Not executed here.
ATR and OpenSOC remain unqualified. Browser agent policy belongs to a
different branch; no fake tool hook is added to this identity authority.

## Agent execution and Cloudflare
The actual Agent Core runtime now rechecks stored action risk against the
current tool registry and checks current mode and approval before invoking
a handler. It reports only the fixed tool_policy_denied code to SOC. Missing
or stale metadata fails closed. This does not cover independent desktop MCP,
browser runners, or direct connector paths; audit those separately.
Manual read-only edge summary: scripts/guardian_cloudflare_summary.py.
Configure VELIA_GUARDIAN_CF_ZONE_ID and a zone-scoped Analytics Read API token
in a trusted operator environment, never in source or chat. The script queries
only aggregate action counts from a fixed 15-minute WAF window; no IPs, paths,
headers, or user-agent strings are requested. Counts can be sampled estimates.
No scheduled polling, dashboard ingestion, WAF changes or live test yet.
Official reference: https://developers.cloudflare.com/analytics/graphql-api/tutorials/querying-firewall-events/
Bot identity cannot be inferred reliably from User-Agent; use verified edge
signals and validate trusted-proxy configuration before applying bot rules.
No automatic block of AI crawlers or new Cloudflare plan is enabled.

## Intelligence, Response and Recovery v1
Local rule-based triage groups fixed-code alerts over the most recent 15
minutes into edge, identity, agent and credentials domains. Deduplicate
signal types, prioritize possible replay/exposure, and present static manual
response and verification checklists in the existing owner-only dashboard and
status API. No LLM, forecasting, automated execution, credential rotation,
backup restoration or network actions. Alert groups are not verified attacks
or proof of a common attacker. Absence of an alert is not proof of safety.
All infrastructure changes require separate owner approval. The assessment
uses the same process-local bounded SOC history; no persistence or new service.
Six standalone unit tests cover the advisory engine. Admin route acceptance,
full CI, upstream AI agents and live integrations remain separate gates.

## Specialized ML qualification
KitNET upstream MIT code is vendored under third_party/guardian_kitnet at a
fixed revision with attribution and compatibility fixes. Run in an isolated
Python 3.11/3.12 CPU environment:
  python -m pip install -r requirements-guardian-ml.txt
  python -m unittest discover -s tests -p test_velia_guardian_anomaly.py
  python -m scripts.guardian_kitnet_qualify --synthetic
For operator-reviewed data, use --reviewed-data with JSON containing separate
training, calibration and evaluation arrays of complete fixed eight-counter
one-minute observations. All rows must have the same feature keys, normal
training and calibration independently reviewed, including known idle windows;
do not infer zero counters from missing telemetry. No automatic online training
from untrusted traffic, no data upload, no checkpoint loading, no production
threshold or automated blocking. Synthetic results are not real attack accuracy.
A representative baseline and independent incident-labelled evaluation, false
positive rate, drift and CPU/RAM acceptance are required before any live hook.
Kitsune requires packet-level access and is intentionally not installed here.
LogFormer needs training data and verified redistribution rights; no code/weights
integrated. SecureBERT2.0-NER Apache-2.0 (not MIT), candidate for public advisory
entity extraction only, no raw chats or logs; separate approval for non-MIT and
offline resource qualification before loading weights.

## Training runbook (RU)
See [TRAINING_RUNBOOK_RU.md](TRAINING_RUNBOOK_RU.md). Training is deferred until representative traffic and verified data coverage. The offline reviewed-data contract checks chronology, coverage and labels; no collector, scheduled training, artifact persistence or live inference has been enabled.
