# Worktree lifecycle

## Contents

- [Steps](#steps)
- [Hooks](#hooks)
- [Claude Code](#claude-code)
- [Protected destinations](#protected-destinations)

## Steps

1. **Create.** The worktree gets the branch `harness/<name>`, from `[worktree].base_branch` in `basicly.toml` or the current branch.
   It gets its own `.venv` (`uv sync`) and its own `node_modules`.
   The `node_modules` tree is copied from a checkout with an identical `package-lock.json`, else it comes from `npm install`.
   Neither tree is a symlink to the main checkout, so cleanup is safe.
   The command installs the repository's git hooks for every stage and refuses success when provisioning fails.
   It never reads or copies dotenv files. Names must be one portable path component.
   Failed provisioning retains the checkout, branch and session: inspect them, preserve any work, then use `cleanup` before recreating the lane.
   It refuses when `[worktree].concurrency` is reached. Read the configured value.
2. **Work.** Do the change in the worktree. Its hooks gate each commit as on the main checkout.
3. **Deliver.** Push the branch, open a pull request and merge it with `gh pr merge` once CI is green on its head.
   `basicly worktree merge` no longer lands a lane; it refuses and names this route.
4. **Clean up.** `cleanup` removes the worktree, prunes the registry, and deletes `harness/<name>` when it is merged.
   It keeps an unmerged branch unless you pass `--force`. It never touches the base branch.
   It lifts the lock of basicly and, on Linux, the lock of an ended Claude Code session. It refuses every other lock even with `--force`, and names the unlock command. On Linux it also refuses while another process works in the folder, and names that process.
   When the folder holds another branch, `cleanup` proves that branch. It removes a merged and clean lane without `--force`. It refuses any other one with the branch and the reason, also with `--force`. A merged branch whose commits are not all in the base stays.
   An untracked file that git does not ignore, and a tracked change under a dependency path, stop ordinary cleanup.
   A symlink, and a `__pycache__` file that is not bytecode of a source beside it, also stop it.
   Rebuildable content is deleted with no copy: bytecode, recognized `.pytest_cache`, `.ruff_cache` and `.import_linter_cache` content, and the bundled Lefthook files in `build/` and `.basicly/bin` whose bytes match the pinned hashes.
   Cleanup copies every file in `.basicly/usage`, each unrecognized file in those folders and any other git-ignored file (`*.basicly-bak` backups, local config) to `.git/basicly-preserved/<lane>-<id>/` with a manifest. It checks each copy by size and hash, then removes the worktree. Dependency directories keep their own rules.
   Cleanup refuses to copy more when `.git/basicly-preserved` holds over 500 MB. Each archive is registered, and `basicly worktree prune-merged` removes it 7 days after its lane merged. Archives made before the registry existed are not registered: inspect them and remove the ones you no longer need.
   For temporary files of a record, run `basicly worktree scratch RECORD` and use the folder it prints. The cleanup removes that folder once the ledger shows the record closed, so no agent deletes it.
   Cleanup deletes `origin/harness/<name>` when the base on `origin` holds each commit of it. After a squash or a rebase the branch stays, and the message gives the command that shows its commits. Cleanup also keeps a branch whose head is still the commit the lane started from, and the base of a lane.
   It can reclaim a worktree whose directory is gone.
5. **Sweep.** `basicly worktree prune --dry-run` lists every harness branch with its owner record and its class. Without `--dry-run` it removes the finished lanes this session made. It bundles unmerged work to `<repo>.worktrees/.bundles` first and names the bundle on the record. A bundle holds only the commits that origin's default branch lacks, so a restore needs a clone that holds the base commit the record names. The command exits 1 when an action did not complete. Another session's lane, or a branch made before lane metadata existed, waits for `--approve BRANCH`. Closing a record runs the same sweep for that record's own lanes, so close it from the main checkout after the merge. With gh present, that close makes one GitHub call per branch to find a squash merge.

## Hooks

A linked worktree's `.git` is a file. Git resolves its hooks to the shared common directory.
Provisioning installs the hooks there, so a plain `git commit` in the worktree runs every gate.

A relative override such as `git -c core.hooksPath=.git/hooks commit` resolves inside the worktree.
There `.git/hooks` does not exist, so git skips pre-commit, commit-msg and the record id check.
The commit looks clean, and the defect shows only on a later commit.
To see where hooks resolve, read the path:

```sh
git rev-parse --git-path hooks
```

## Claude Code

By default Claude Code refuses a background session's edits in the main checkout until the session enters a worktree. Setting `worktree.bgIsolation` to `"none"` lets background sessions edit the working copy without a worktree (Claude Code settings reference and worktrees page, checked 2026-11-07).
That default conflicts with sibling worktrees. Run this once per repository to set it to `none`:

```sh
basicly worktree bg-isolation
```

The command writes the committed `.claude/settings.json`, so it asks for consent. `--yes` gives that consent.

Codex and Copilot have no equivalent setting.

## Protected destinations

An agent sandbox can allow source edits while protecting `.codex`, `.agents` or the Git hook directory.
Install preflights planned changes before updating the catalog, committing tracker state or rebasing.
An access refusal names the destination and the ordinary command to retry; unchanged protected outputs need no write.

For an already-authorized upgrade, request task-scoped execution review for that exact command in the named checkout.
The CLI cannot escalate itself. Preserve dotenv denials, normal hooks, signing and loop checkpoints; do not broaden a machine profile.
Read the retry result and verify the repository state before continuing the loop.
