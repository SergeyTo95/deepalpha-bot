# Private Company work agents

**Company → More → Team agents** is distinct from **Site agents**. Only the owner can
configure and enable internal agents. Owners choose a purpose, which tasks the agent
can run, and who can launch it. Four starter recipes: workday secretary, dispatcher,
team coordinator, and payments assistant. The same constructor can combine multiple
actions in one report. Public widgets and their keys cannot read or run these agents.

- **Tasks:** requested local date range and overdue assignments, with shortcuts to records.
- **Dispatch:** time-filtered bookings, overlapping confirmed work, and missing assignments
  or dates. A schedule summary is not an external availability check.
- **Approvals:** current help requests, pending deadline changes and review submissions.
- **Payments:** current open recorded balances, grouped by currency; no bank access or payment.
- **Permissions:** employee-scoped agents only see the runner's own assignments; approvals
  and payments require owner/manager access on every run. Guests and observers cannot read
  or execute them. The draft preview does not enable the agent or count as usage.
- **Controls:** edit resets to draft, activate/pause explicitly; no writes to tasks/payments,
  no background jobs, no tool or arbitrary URL execution. Enabled runs record aggregate
  statistics. Reports are returned to the runner, not posted to any public channel.

## Optional paid model summarizer (disabled by default)

The deterministic report and private UI work without a model or token debit. An optional
single model call can suggest priorities from anonymized counters only (no tasks, names,
notes, amounts, contact details or access to tools). Requires a separately authorized
HTTPS inference endpoint, service key and model ID under the VELIA_COMPANY_AGENT_MODEL_*
settings, an explicit administrative price via VELIA_COMPANY_AGENT_RUN_CREDITS, a verified
active Company allowance, and a positive per-agent cap set by the owner. No personal API,
credits, external tools or payment provider is used. The charge requires the caller to
acknowledge the exact current price. Scope/role are checked again before completing.

The company lock serializes reservations, and the same reference cannot debit twice
within the retained window. One call per reservation, capped output and 14-second
deadline. Failure/changed scope releases the reservation; in the event of process loss,
pending holds expire after 90 seconds and are recovered on the next report run. Storage
retention is 24 hours for completed holds. No model endpoint or price was enabled during
this release and no real charge was attempted. USDT integration is a separate workstream.

## Reviewed design references
[LangGraph](https://github.com/langchain-ai/langgraph) provides durable workflows and
review interruptions for later multi-step operations. [React JSON Schema Form (Apache
2.0)](https://github.com/rjsf-team/react-jsonschema-form/blob/main/LICENSE.md) is useful
if future skills need many dynamically generated parameter forms. The current release
reuses Company storage and native browser controls rather than adding either dependency.
