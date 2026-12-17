# Consumer proof of basicly releases

terminal uses basicly as its harness. This page is the consumer proof of each basicly release in terminal: the install that terminal runs, the checks that prove the release works for a consumer, and who reports what to the Orchestrator.

- Epic: `term-rv9ucy` (consumer proof of each basicly release), for the portfolio goal `dev-texcu5`.
- Standing record: `term-p9q02t` (consumer proof of basicly releases). It stays in progress across releases.
- Record of an install: the lane and the install commit name the record in the order of the Orchestrator. That is `term-p9q02t`, or a child record of `term-rv9ucy` when the order names one. `RECORD` in the commands is this id.

In the commands, `X.Y.Z` is the basicly release, `kit-XYZ` is the lane name (the version without dots, for example `kit-0731` for 0.73.1), `N` is the pull request number, `SHA` is the merge commit on `main`, and `TAGSHA` is the full commit id of the release tag. Read it with `gh api repos/niksavis/basicly/commits/vX.Y.Z --jq .sha`.

## Install

The terminal session runs the install only on an order from the Orchestrator.

1. Check that no terminal pull request is open: `gh pr list -R niksavis/terminal --state open` prints `[]`.
2. Make the lane: `basicly worktree create kit-XYZ --record RECORD`.
3. Download the release wheel into an empty scratch folder: `gh release download vX.Y.Z -R niksavis/basicly -p basicly-X.Y.Z-py3-none-any.whl`.
4. In the lane, install from that wheel: `uvx --no-cache --from <wheel> basicly install`. Do not install from the git source. The git build of v0.73.0 failed with `Missing Lefthook artifact`.
5. `basicly worktree create` runs `npm install`, which writes the lane name into the `name` field of `package-lock.json`. Edit that line back to its value on `main`. It is not part of the install.
6. Write the changed paths to a list file and stage them by name: `git -C <lane> add --pathspec-from-file=<list>`. Never use `git add -A`.
7. Commit: `chore(basicly): install the released kit (RECORD)`, with `BASICLY_TRACKER_SESSION=terminal` set.

A breaking change in the release notes (for example a removed command) is reported to the Orchestrator with each caller in terminal before the install changes it.

## Checks

Each check is a command and its pass condition. A check that fails stops the proof. The terminal session reports the failing check and its cause. When check 1 or check 2 fails, no install starts. When a later check fails, the terminal session fixes forward in the same lane.

| # | When | Command | Pass condition |
| --- | --- | --- | --- |
| 1 | Before the install | `gh run list -R niksavis/basicly --workflow release.yml --limit 1 --json conclusion,headBranch` | `conclusion` is `success` and `headBranch` is `vX.Y.Z` |
| 2 | Before the install | `gh run list -R niksavis/basicly --workflow consumer-proof.yml --commit TAGSHA --limit 1 --json conclusion,headSha` and `gh issue list -R niksavis/basicly --label consumer-proof --state open --json number` | `conclusion` is `success`, `headSha` is `TAGSHA`, and the issue list is `[]` |
| 3 | After the install | `uvx --no-cache --from <wheel> basicly install`, then `uvx --no-cache --from <wheel> basicly check` in the lane | the install ends with `repo converged`, and the check prints `All generated files and manifest are up to date.` |
| 4 | At the commit | the commit hooks, and `uv run pyright <changed .py files>` in the lane | the hooks print `Summary: 0 error(s)`, and pyright reports `0 errors` |
| 5 | After the push | `gh pr checks N -R niksavis/terminal --watch` | exit 0, with every check `pass` or `skipping`. Only the Windows job `tests` can be `skipping` |
| 6 | After the merge | `git grep -q -F 'KIT_VERSION = "X.Y.Z"' origin/main -- .basicly/core/kit/tracker/pin.py` | exit 0 (the pin proof) |
| 7 | After the merge | `gh run list -R niksavis/terminal --branch main --commit SHA --json name,conclusion` | `basicly-gates` and `quality-gates` each have `conclusion` `success` |
| 8 | After the merge | `gh workflow run e2e-install.yml --ref main`, then `gh run list -R niksavis/terminal --workflow e2e-install.yml --limit 1 --json databaseId,headSha`, then `gh run view RUN -R niksavis/terminal --json jobs --jq '[.jobs[].name, .jobs[].conclusion]'` | `headSha` is `SHA`, and the three Linux jobs (`linux` and both `linux-container`) each have `conclusion` `success`. A run by hand starts the macOS and Windows jobs only with `-f platforms=all`; they do not decide the check |

Check 2 is basicly's own nightly proof: `consumer-proof.yml` clones terminal and runs `basicly consumer-proof --only handily --only terminal` against basicly `main`. It runs in basicly CI. Do not run `basicly consumer-proof` locally: the local test guard refuses it.

A run on another commit does not test the release, so it does not pass check 2. `[]` from the run list means that no run tested the tag commit. Start one by hand:

1. Check that basicly `main` is still the tag commit: `gh api repos/niksavis/basicly/commits/main --jq .sha` prints `TAGSHA`.
2. Start the run: `gh workflow run consumer-proof.yml -R niksavis/basicly --ref main`. The job runs only on `main`.
3. Run the command of check 2 again, and wait until the run ends. The run for v0.74.9 took 27 minutes.

When a run on the tag commit failed, a rerun tests the same commit again, also after basicly `main` has moved: `gh run rerun RUN -R niksavis/basicly`, where `RUN` is the run id. Find and remove the cause first. The rerun clones the newest `main` of the consumers, so it sees a fix in terminal. It does not see a fix in basicly, because it keeps the tag commit.

When no run tested the tag commit and basicly `main` has moved past the tag, a new run cannot test the release. Check 2 fails. Report it to the Orchestrator and do not install.

Check 8 is the consumer install of terminal itself. terminal setup installs the basicly `cli-tools` skill from the wheel that `.basicly/state/install.json` pins (`terminal_setup/harness.py`), so the end-to-end install exercises the new release on Linux. A run by hand also covers macOS and Windows. See [Releases](releases.md) for its jobs.

## Reports

The terminal session sends each report to the Orchestrator with `SendMessage`. The Orchestrator decides each push and each merge with an `orch decide` entry and relays it. The terminal session runs `git push` and `gh pr merge` only from a relayed decision.

| When | The terminal session reports | The Orchestrator answers |
| --- | --- | --- |
| Before the push | the head SHA, the changed files, the result of checks 1 to 4, and each pin change in CI or editor files | a push decision for that SHA |
| After check 5 passes | the pull request number, the head SHA and each check result | a merge decision for that head |
| After the merge | the merge commit SHA and the result of check 6 | |
| After checks 7 and 8 | each workflow and its conclusion | acceptance of the release |
| After the cleanup | the `basicly worktree cleanup kit-XYZ` result, and that the lane branch is gone locally and on `origin` | |
| At any refusal | the exact refused command and the refusal text | a decision, or a step for the principal |

A refusal by a hook or a permission check is never worked around. When a permission check refuses a step in the terminal session, the principal can run the same command with `!` in that session.
