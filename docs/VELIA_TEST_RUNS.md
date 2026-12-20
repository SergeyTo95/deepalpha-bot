# VELIA Studio test evidence

**Manual only:** GitHub Actions → VELIA Studio tests → Run workflow → select the
branch to test. In VELIA the repository's Tests panel looks for
`.github/workflows/velia-tests.yml`; whether VELIA can dispatch depends on the
GitHub installation permissions. This repository already registers a legacy workflow on main. Do not test the PR
using that legacy ref: it checks other branches. Select the separate branch with
this pilot workflow and its fixtures. The VELIA button currently launches the
default branch; the pilot is launched directly in GitHub. This workflow never merges or opens pull requests.

The job summary identifies the exact tested Git SHA and shows JUnit results.
The first pilot runs the project's Node web suite and Chromium smoke scenarios
against synthetic data. It does not authenticate or consume VELIA model tokens.
Browser traces and screenshots are retained only for failed tests for three days.
Do not use production sessions, personal information, real account data, or
secrets in this public repository's fixture or artifacts.

## Tests in different languages

VELIA does not require a particular language. Each project's CI runs its own
tests, and the summary reads JUnit XML. Examples of test outputs a project can
place in its reports directory after configuring its own dependencies:

| Stack | Example |
| --- | --- |
| JavaScript / TypeScript | Node's `--test-reporter=junit` or Playwright's JUnit reporter |
| Python | `pytest --junitxml=reports/python.xml` |
| Java | Maven Surefire's `target/surefire-reports/TEST-*.xml` |
| Go | `gotestsum --junitfile reports/go.xml` |
| .NET | configure a JUnit XML logger; native TRX requires a distinct report format |

Keep browser runs in GitHub Actions rather than the Railway application.
These are integration examples, not automatically installed multi-language
runtimes. If a report cannot be associated with a PR's exact head commit,
the studio must show it as unconfirmed. No generic user-provided command,
automatic publishing, or scheduled CI run is introduced.
