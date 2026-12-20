# VELIA IT Studio

Entry: **Workspace → IT Studio**, or a repository card in Projects. Existing
GitHub grants still control repository selection; ordinary chat and Media Studio
are unchanged. The client loads one repository list and opens the selected
repository's task queue. Tests and PR review are loaded on demand, not on entry.
The existing public-repository Cloud Shell entry requires a second click.

The task queue still owns the permitted paths, step/file limits, execution, and
PR draft. Planner, developer, and reviewer are editable task templates, not
separate workers or enforced permission roles. Creating a draft in the UI
does not call the model or start execution. No new billing, provider, or service
is added by this release.

Comparison accepts two to five user-provided Git patches against the same base.
It shows file lists, additions/deletions, binary files and shared paths,
including both names of a renamed file. It never applies patches, saves or sends
their content, calls a model, or claims that a shared file will conflict.

The next step is a small, isolated-runner pilot for owned repositories. Pin the
base commit; use a disposable per-run execution sandbox with a task-specific
checkout, scoped credentials, no production secrets, time/cost cap, and explicit
review before publishing. A Git worktree alone is not process or credential
isolation. Enable competing implementations separately and only after measuring
cost and showing that the ordinary single-run path works reliably.

[NovaCode](https://github.com/neuralforgeone/Nova-Code) informed the product layout.
No NovaCode source, desktop binary, or dependencies are included.

The AI Team tab observes the existing Software Factory rather than running a
second agent system. It uses authenticated GET routes for role catalog, rollout
status and recent workspace runs. It shows workspaces containing the selected
repository and at most five recent runs for the chosen workspace, displaying
only runs containing tasks for the current repository. Dates use device time.
The screen does not create jobs, enable execution flags, publish, or poll.
