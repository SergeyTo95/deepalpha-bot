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

The next step is a small, isolated-runner pilot for owned repositories. Pin the
base commit; use a disposable per-run execution sandbox with a task-specific
checkout, scoped credentials, no production secrets, time/cost cap, and explicit
review before publishing. A Git worktree alone is not process or credential
isolation. Enable competing implementations separately and only after measuring
cost and showing that the ordinary single-run path works reliably.

[NovaCode](https://github.com/neuralforgeone/Nova-Code) informed the product layout.
No NovaCode source, desktop binary, or dependencies are included.
