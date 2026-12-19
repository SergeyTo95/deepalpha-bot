# Company workshop
Owners can start the workshop from **Create and configure with Velia**, or **Company → More → Team agents → Build a company with Velia** for an existing workspace. The first action creates only the ordinary workspace. Preview is read-only; the second explicit action creates a project, selected tasks, and only missing team agent recipes, which are disabled initially.

The workshop uses the existing 12 industry types, defaults to a work-process focus when a priority cannot be inferred, shows what agents, existing workflow rules, and people should each do, and accepts a manual priority override. The development playbook puts customer discovery, source-linked comparison and a small test into actual work items. The Growth skill reports those tagged items from the company's records; it does not research competitors on the internet or manufacture findings. Inputs are manual and results are drafts. The checklist is extracted from a pasted description/list/transcript into up to six editable steps; it does not transcribe audio. Assignment and deadlines are optional and explicit. Checklist text survives reassignment but completed marks reset.

Role checks and limits are enforced by the server. Confirmation uses a request ID and normalized content; retries cannot create duplicate records. Created projects, tasks, receipts and agents use the existing company transaction. Only project/task creation and internal assignment notifications are possible; nothing is published or sent externally. The workflow makes no model calls or background requests and does not touch credit balances.

## Design references
- [Paperclip Company Creator](https://github.com/paperclipai/companies#company-creator): original shared skill under MIT; templates from other sources retain upstream licenses.
- [Agentic Business Analysis](https://github.com/AlekseiUL/agentic-business-analysis): MIT; process-to-automation triage.
- [Marketing Skills](https://github.com/coreyhaines31/marketingskills): MIT; customer discovery, competitor comparison, launch experiments.
- [SOP Generator](https://github.com/fullREFIT/skills/tree/main/skills/sop-generator): MIT; checklist drafting.

The above were design references. No third-party scripts, skill files, or packages were copied, installed or executed. Unreviewed external skills cannot be loaded through this UI.
