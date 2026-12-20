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

**Preview** opens a local HTML file (up to 256 KiB) or pasted markup and shows
the static layout at 390, 768 or 1280 px. It retains standard markup and inline
CSS, plus embedded raster images. It is not a live app test: source scripts,
external resources, links and form submissions do not run. The input crosses
only a browser message channel to a first-party sandbox; the server serves the
fixed renderer and never receives the HTML. Changing projects clears the file
and the preview. No browser agent or paid service is required.

**Ready to merge?** is a read-only summary of existing evidence, not a GitHub
merge decision. It compares full PR head SHA with the latest available project
test run and PR head/base with the last VELIA review. An old or unidentified
commit cannot be marked as tested. Follow the PR link for required checks,
approvals, comments and merge requirements. The comparison is loaded on demand.

**Compare before and after** opens two static HTML previews at one shared width.
**Turn a screenshot into a task** is shown above the task form for a paused
mission. The screenshot is a local reference only; just the editable observations
and reproduction steps can be added to the task text, with no model or automatic
submission.

## Local tests without CI

In IT Studio, open **Local tests · JUnit** above the repository selector (no
GitHub connection needed for import). Open a JUnit XML report up to 1 MiB and
paste the full SHA of the revision to check. Use a root attribute `commit_sha`
or a suite property such as `velia.commit_sha` recorded by the test runner.
The report stays in this tab. Imported files never change the PR's merge
status: a matching SHA is a metadata comparison, not a signature or trusted CI.

For this repository, in a clean checkout with Node 24 and Python 3.12:

```sh
python3 desktop/scripts/local-studio-junit.py /tmp/velia-junit.xml
git rev-parse HEAD
```

Other languages can import their native JUnit XML. A file with no test-run
revision still shows counts, but does not confirm the revision. Keep the
original runner's test result, even when it exits non-zero.
