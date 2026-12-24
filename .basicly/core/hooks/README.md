# .basicly/core/hooks

Git hook scripts — the deterministic, gating half of the harness. Fragments and
skills are the suggestive, non-deterministic guidance an agent reads; these scripts
are what actually blocks a bad commit/push regardless of whether the agent read or
followed the guidance. Both halves are first-class catalog citizens (see
[`docs/architecture/architecture.md`](../../../docs/architecture/architecture.md) §10, §13).

Scripts are invoked through the bundled [Lefthook](https://lefthook.dev/) runner.
`hooks.yaml` projects into shared `.basicly/lefthook.yml`, extended by the
consumer's `lefthook.yml`. Native Git and agent hooks call `lefthook-runtime.py`.
One dispatcher per event replays stdin to matched scripts and preserves agent
stdout, stderr and blocking exit codes through a private result channel.
Codex uses a separate Windows command and asks you to review new hook definitions
with `/hooks` before it runs them.

Git launchers verify that the managed dispatcher completed. If Lefthook skips
it because its native file selection is empty, the launcher runs only the
managed job once; foreign job filters still apply. The launcher forwards the
original Git argument list to Lefthook and to the managed dispatcher.

Git pre-commit runs against an isolated index snapshot. Successful mechanical
fixes update the index while preserving partially staged working files. Pre-push
never stashes ledger writes or ordinary unstaged edits.
Unchanged dotenv entries stay outside the snapshot; staged dotenv changes are
refused before materialization.
When the repository has a prepared `.venv`, snapshot checks reuse it with
`UV_NO_SYNC=1` to avoid rebuilding the project at every temporary path. When a
staged `uv.lock` exists, uv first checks lock freshness and installed dependencies
without installing the temporary project. Run
`uv sync --group dev` in the repository after changing its Python dependencies.

The table below is generated from [`hooks.yaml`](hooks.yaml) and each script's own
module docstring, and gated by `.scripts/docs_claims.py`.

<!-- docs-claims:begin catalog-hooks -->

| Hook | Stage | Manager | Script | Purpose |
| --- | --- | --- | --- | --- |
| `tracker-fold` | `post-merge` | `git` | [`tracker-fold.py`](tracker-fold.py) | Report pending tracker shards after a merge without changing the repository. |
| `lane-cleanup` | `post-merge` | `git` | [`lane-cleanup.py`](lane-cleanup.py) | Remove merged, clean lanes of no open record after a pull moves main, local only. |
| `orch-commit-note` | `post-commit` | `git` | [`orch-commit-note.py`](orch-commit-note.py) | Write the new commit's record and subject to the orchestrator session state. |
| `tier-injection` | `pretooluse` | `claude` | [`../kit/tier/claude_tier_hook.py`](../kit/tier/claude_tier_hook.py) | Resolve a Claude spawn's declared model tier. |
| `protect-generated-codex` | `pretooluse` | `codex` | [`guard.py`](guard.py) | Block every generated-file path affected by a Codex patch. |
| `session-start-codex` | `sessionstart` | `codex` | [`session-start.py`](session-start.py) | Put the ledger's orientation in Codex's context at session open. |
| `markdownlint` | `pre-commit` | `git` | [`markdownlint.py`](markdownlint.py) | Run markdownlint-cli2 through a node this script resolves itself (basicly-jr0l.14). |
| `identity-guard` | `pre-commit` | `git` | [`identity-guard.py`](identity-guard.py) | Block commits made with an unconfigured or auto-derived git identity. |
| `hook-contracts` | `pre-commit` | `git` | [`hook-contracts.py`](hook-contracts.py) | Check shipped Python hook syntax and subprocess encodings before commit. |
| `pre-commit-script` | `pre-commit` | `git` | [`pre-commit.py`](pre-commit.py) | Run the configured fast checks before a commit. |
| `catalog-lint` | `pre-commit` | `git` | [`catalog-lint.py`](catalog-lint.py) | Pre-commit hook: validate catalog YAML sources via ``basicly catalog lint``. |
| `secret-scan` | `pre-commit` | `git` | [`secret-scan.py`](secret-scan.py) | Block a commit that stages a likely secret (basicly-yzyd). |
| `tracker-path-scan` | `pre-commit` | `git` | [`tracker-path-scan.py`](tracker-path-scan.py) | Block a commit that stages a machine-specific path in the tracker export or in this repository's queued vault events (basicly-vkh0.5, basicly-ndlzlv6). |
| `internal-info-scan` | `pre-commit` | `git` | [`internal-info-scan.py`](internal-info-scan.py) | Block a commit that stages a private fact, from the shipped phrases, or an internal-only identifier (basicly-0n3d, basicly-c5a0tde). |
| `no-comments` | `pre-commit` | `git` | [`no-comments.py`](no-comments.py) | Enforce the selected comment policy; strict no-comments is the default. |
| `kit-boundary` | `pre-commit` | `git` | [`kit-boundary.py`](kit-boundary.py) | Fail when a kit module reaches back into basicly (basicly-vkh0.16). |
| `git-env-check` | `pre-commit` | `git` | [`git-env-check.py`](git-env-check.py) | Refuse an added test line that runs git with the inherited GIT_ variables (basicly-qpr2xmr.3.26). |
| `commit-msg-script` | `commit-msg` | `git` | [`commit-msg.py`](commit-msg.py) | Validate the conventional commit message format and refuse a line that credits an AI tool as author. |
| `internal-info-scan-commit-msg` | `commit-msg` | `git` | [`internal-info-scan.py`](internal-info-scan.py) | Block a commit message that holds a private fact or an internal-only identifier (basicly-c5a0tde). |
| `tracker-commit-msg-script` | `commit-msg` | `git` | [`tracker-commit-msg.py`](tracker-commit-msg.py) | Validate that a commit message references an issue id the tracker holds. |
| `tracker-claim-script` | `commit-msg` | `git` | [`tracker-claim.py`](tracker-claim.py) | Refuse a commit that changes files outside the ledger unless the committer holds a named record in progress. In a repository with no record, a commit with only the files that `basicly install` wrote passes. |
| `pre-push-script` | `pre-push` | `git` | [`pre-push.py`](pre-push.py) | Run the fast checks for the pushed files before a push (the full checks under CI). |
| `protect-generated` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Block agent edits to basicly-generated files (Claude Code PreToolUse hook). |
| `unsplit-loop-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a for-loop over an unsplit scalar (Claude Code PreToolUse hook, basicly-m2g3). |
| `pipe-status-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse reading a pipeline's exit status when a filter ends it (PreToolUse, xkqxp9). |
| `pkill-self-match` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse pkill -f or pgrep -f whose pattern matches the command's own shell (PreToolUse, pm1dzrp). |
| `lefthook-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a bare lefthook run or install that rewrites the shared git hooks (PreToolUse, qpr2xmr.3.32). |
| `bare-var-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a command whose head is a bare `$VAR` that same command assigned a phrase. |
| `rg-replace-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse an `rg` short-flag cluster that swallows `-r`'s replacement value. |
| `discard-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a shell command that discards uncommitted work unless it names a fresh approval (basicly-qpr2xmr.3.24), and refuse any force-push and name the pr/ branch route (basicly-0xbq6hb). |
| `credential-read-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a Bash command, Read or Grep that reads a credential store such as ~/.copilot/config.json, and name the safe login checks (basicly-i0yyjj1). |
| `credential-read-guard-codex` | `pretooluse` | `codex` | [`guard.py`](guard.py) | Refuse a Codex shell command that reads a credential store (basicly-i0yyjj1). |
| `credential-read-guard-copilot` | `pretooluse` | `copilot` | [`guard.py`](guard.py) | Refuse a Copilot shell command or file view that reads a credential store (basicly-i0yyjj1). |
| `local-test-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a local test set, a repeated run and artificial load: a whole suite of pytest, unittest, cargo, go, node, vitest or npm, a test file of pytest that is not changed, planned or of a changed module, more than 5 test files of another runner when one is not changed, a test in a loop, a third run of the same tests, a repeat flag, more than 4 workers, stress, a loop that does nothing, basicly verify --mode full and basicly consumer-proof (basicly-1513mc2, basicly-4gtwwsw.38909, basicly-wqju0f6). |
| `local-test-guard-codex` | `pretooluse` | `codex` | [`guard.py`](guard.py) | Refuse a local test set in a Codex session, whose shell tool hooks see as Bash (basicly-1co00la). |
| `local-test-guard-copilot` | `pretooluse` | `copilot` | [`guard.py`](guard.py) | Refuse a local test set in a Copilot session; the script reads its bash or powershell tool (basicly-1co00la). |
| `github-delete-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a delete of a repository, a release, a tag or a branch through gh api, in each spelling of the method (basicly-t7gbmh7). |
| `github-delete-guard-codex` | `pretooluse` | `codex` | [`guard.py`](guard.py) | Refuse the same delete through gh api in a Codex session (basicly-t7gbmh7). |
| `github-delete-guard-copilot` | `pretooluse` | `copilot` | [`guard.py`](guard.py) | Refuse the same delete through gh api in a Copilot session (basicly-t7gbmh7). |
| `windows-program-guard` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Refuse a start of powershell.exe, pwsh.exe or cmd.exe from WSL with a bypassed execution policy, an encoded command, a hidden window or a script file (basicly-m35p16z). |
| `windows-program-guard-codex` | `pretooluse` | `codex` | [`guard.py`](guard.py) | Refuse the same start of a Windows program in a Codex session (basicly-m35p16z). |
| `windows-program-guard-copilot` | `pretooluse` | `copilot` | [`guard.py`](guard.py) | Refuse the same start of a Windows program in a Copilot session (basicly-m35p16z). |
| `step-nudge` | `pretooluse` | `claude` | [`guard.py`](guard.py) | Before the first edit of a test, or of code in a bug session, add one line that names the skill for that step, once per session and kind. Before the first edit in a repository with a tracker, name the claim command once, unless the session ran it; never refuses (basicly-ptohg9o, basicly-693m1du). |
| `headroom-guard` | `pretooluse` | `claude` | [`headroom-guard.py`](headroom-guard.py) | Put a Python module's remaining ratchet room in context before it is edited. |
| `protect-generated-commit` | `pre-commit` | `git` | [`protect-generated-commit.py`](protect-generated-commit.py) | Block a commit that stages a hand-edited basicly-generated file (git backstop). |
| `tool-usage` | `posttooluse` | `claude` | [`tool-usage.py`](tool-usage.py) | Count which terminal tools and skills the agent actually invokes (PostToolUse hook). |
| `token-redaction` | `posttooluse` | `claude` | [`token-redaction.py`](token-redaction.py) | Replace each GitHub token in Bash output with [redacted:github-token] before the agent reads it (basicly-i0yyjj1). |
| `step-record` | `posttooluse` | `claude` | [`guard.py`](guard.py) | Record which skills and agents a session used, for the step nudges (basicly-ptohg9o). |
| `step-failure` | `posttoolusefailure` | `claude` | [`guard.py`](guard.py) | Count failed shell commands per session by a hash of the command, for the step check at Stop (basicly-ptohg9o). |
| `step-prompt` | `userpromptsubmit` | `claude` | [`guard.py`](guard.py) | Mark a session as a bug task when its prompt names the bug type or has a Steps to Reproduce section, for the root-cause line (basicly-ptohg9o). |
| `step-stop` | `stop` | `claude` | [`guard.py`](guard.py) | At the first Stop of a session that skipped a step, block once with one line naming the reviewer agent, validate-as-consumer, root-cause, or correct and session-finish (basicly-ptohg9o). After a review, each new edit makes the next Stop ask for each acceptance criterion again (basicly-lczl8kq). Files in the temporary folder or a scratchpad folder, the ledger and the memory of the agent do not count as an edit. |
| `tool-usage-copilot` | `posttooluse` | `copilot` | [`tool-usage.py`](tool-usage.py) | Count which terminal tools and skills the agent actually invokes (PostToolUse hook). |
| `session-start` | `sessionstart` | `claude` | [`session-start.py`](session-start.py) | Put the ready count and the top 3 ready records in Claude's context at session open, from the stored answer (basicly-6sr35wk). |
| `session-brief` | `userpromptsubmit` | `claude` | [`session-brief.py`](session-brief.py) | Keep the prompts of a session on this machine, for the next session of the clone (basicly-gtb19bg.43991). |
| `session-start-copilot` | `sessionstart` | `copilot` | [`session-start.py`](session-start.py) | Put the ledger's orientation in an agent's context at session open (basicly-yru8eu). |

<!-- docs-claims:end catalog-hooks -->

`check_runner.py` is shared by the pre-commit and pre-push checks.
`lefthook-runtime.py` and `staged-snapshot.py` provide orchestration and index isolation.
`guard.py` runs the Claude tool-call checks of the table above, except `headroom-guard`, in one
standard-library process. The `guard_*.py` modules beside it hold the checks.
The checks that `hooks.yaml` marks `dispatch: guard` run only in `guard.py`.
Each check of a tool call reads at most 2,000,000 letters of a command, with the values of variables written out. A check that fails or needs more refuses a shell command, and the other checks still run. There is no limit of time: a command with a single word of 400,000 letters took 11 seconds, and Copilot lets a call run after 30 seconds. Write such a text to a file.
Claude Code calls it on PreToolUse for Bash, Edit, Write, MultiEdit, NotebookEdit, Read and Grep, and `lefthook-runtime.py` skips those checks.
Codex calls `guard.py codex pre` on PreToolUse for `Bash` and `apply_patch`, and `guard.py codex start` at session start; `python3 guard.py --fixtures codex` replays the fixtures in the Codex shape.
Copilot reads one generated file, `.github/hooks/basicly.json`. Its preToolUse calls `guard.py copilot pre`, which turns the Copilot payload into the shape the checks read and denies with one `permissionDecision` object; PowerShell calls run only the credential, local-test and GitHub delete checks. Its postToolUse and sessionStart still call `lefthook-runtime.py`. `python3 guard.py --fixtures copilot` replays the fixtures as Copilot payloads.
`local-test-guard` has two steps. The first check in `guard_tests.py` judges each `pytest`, `npm` and `basicly` command: each `pytest` file must be changed, planned or of a changed module. The second step in `guard_runs.py` only adds refusals. It reads `bash -c`, a heredoc, and a shell or Python script that Git does not hold and that the command starts, and it finds other runners, loops, repeated runs, too many workers and artificial load.
Three exceptions in `guard_plain.py` lift a refusal of the first check: a call that only asks for help, a changed file by its absolute path, and more than 5 files when each is changed or a test named exactly after a changed module. They hold only when the whole Bash call is one plain `pytest` command, with at most one `cd` to a path before it, no `..`, no link and only common options, and `head` or `tail` after it. Everything else keeps the refusal, and PowerShell has no exception.
For `unittest` the file rule holds from the sixth file on, and for the other runners each file must then be changed, because a short run of unchanged files is normal in a review. The guard sees one call at a time: the same tests in many separate calls pass, and only the agent can stop that. The second step follows `cd`, `pushd`, `popd`, `uv --directory` and `env -C`. It does not judge a test file whose name a Python script computes or a shell function gets as an argument, and it does not follow a shell function or a Python method that a loop calls.
`github-delete-guard` reads `gh api` calls in the command text, with its quotes, variables, substitutions, loops, wrappers and heredocs. It refuses a delete of a repository, a release, a release asset, a tag or a branch, and a delete whose full target the command does not show. It does not read a script file that the same command did not write, `curl`, a GraphQL call, the arguments that a function passes on, or text that `echo` gives to a shell through a pipe.
`windows-program-guard` reads the command text, `bash -c`, a heredoc and a shell script file that the same call runs. Native Windows is not affected, because PowerShell is the normal shell there. To refuse every start of the three programs, set this in `basicly.toml`:

```toml
[hooks.windows-programs]
refuse_every_start = true
```

The guard has a limit: a program that starts the `.exe` by itself, such as a Python script, gets past it.
`python3 guard.py --bench` times it against the cases in `fixtures/`.

## Installation

`basicly hooks-build` projects and activates the hooks. `basicly hooks-check`
checks the shared configuration, scripts, binary and native projections, and fails
when a git hook is not the basicly launcher. Existing
Git hooks are chained and restored on uninstall. A git hook that calls Lefthook and
that basicly did not write stops the build until `--back-up` or `--keep` names it. Consumer Lefthook jobs and
comments remain in the root configuration. Foreign pre-commit configurations
require migration to Lefthook before basicly removes the old managed wiring.

The immutable release archives, checksums, source archive and MIT license live
under `../vendor/lefthook/2.2.3`. The selected binary and license materialize in
`.basicly/bin` without a download. The Python runtime and uv are still required.
