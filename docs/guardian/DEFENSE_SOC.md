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
