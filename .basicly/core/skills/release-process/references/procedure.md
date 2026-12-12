# Release procedure in detail

## Contents

- Notes
- Tutorial pages
- Dry run
- What the cut does
- Publication
- Record checks before the cut
- Pushes

### 2. Write the notes

- Each change leaves its entry in `changelog.d/<record-id>.<category>.md`. The categories are `added`, `changed`, `deprecated`, `removed`, `fixed` and `security`. One file per change means that two lanes never collide on one anchor.
- A hand-written body under `### [Unreleased]` also publishes, beside the fragments.
- Write a summary under `### [Unreleased]`, above its first `###` heading. Write one paragraph on what the release changes for a user, then themed bullets. Name the record id of a fragment in each highlight.

The release folds each fragment into `### [Unreleased]` under its Keep a Changelog heading, sorted by category and then by file name. It moves that body into the dated `### vX.Y.Z - <date>` section, deletes the fragments in the same commit, and leaves `[Unreleased]` empty.

### 3. Wait for green CI

Cut only from a commit whose CI run on the release branch passed. A red or still running build is a stop.

### 4. Choose the version and run the dry run

Choose major, minor or patch yourself. The command refuses a version that does not move forward, but it does not choose one.

```sh
uv run basicly release <version> --issue <record-id> --dry-run
```

The dry run writes nothing and reports every refusal at once, each with the file or value it names. [refusals](references/refusals.md) lists them.

A page under `docs/tutorial/` that names the current version as the one it was recorded against is rewritten to the new version by the release. A page that names any other version refuses: walk it against a build of this checkout and fix it first.

The dry run assembles the release in a temporary checkout and runs its actual commit hooks. It reports failing gates or the verify runner's gate count without changing this checkout. It copies the prepared Python environment and uses the same hook configuration. Find out whether the tag workflow runs the full checks before publication; when it does not, run required full checks on the release commit before pushing the tag.

### 5. Cut the release

```sh
uv run basicly release <version> --issue <record-id>
```

It bumps `__version__`, regenerates the projections, rewrites the `vX.Y.Z` install pins in `README.md` and the other pin files, assembles the changelog and commits. It makes no tag. Add `--date YYYY-MM-DD` to set the changelog date. The default is today.

Required release gates must still pass. Use `--shipping <node>` when the verified shipping node differs from the root.
Keep publication inside the version and scope the user requested.

### 6. Push and confirm

Push the release branch, open a pull request and merge it once CI is green on its head. Then, on main after `git pull`, run `uv run basicly release-checks` on the merge commit and the same release command again. The tag step skips the cut-only checks (notes, fragments and pins) and keeps the release-checks pass. It tags the merge commit and prints the push:

```sh
uv run basicly release <version> --issue <record-id>
git push origin vX.Y.Z
```

The second run applies every refusal of the cut except the version and tag checks, so a record check needs its `release-checks` pass on the merge commit too.

When a workflow publishes from the tag push, it reads `CHANGELOG.md` from the tagged commit. Confirm that the workflow run is green and that the release page matches the summary. Never edit the release page after publication. A page that disagrees with its changelog section is a defect.

When a tag push is blocked by the Claude auto-mode classifier, read [auto-mode](references/auto-mode.md).

### 7. Report what the release took

After the release workflow is green, report each record of the release:

```sh
basicly usage release vX.Y.Z
```

It prints each record's dispatches, agent time and tokens since the previous tag, and the release window from the previous tag to the tag. `unknown` means that no source recorded the value. Report it as unknown, never as zero.

## Record checks before the cut

CI reads no tracker record (the Quality Gate rule), so run the record checks alone before the cut:

```sh
uv run basicly release-checks
```

It runs each `local_only` record check alone and prints its time. It runs the live-ledger tests only when one of their inputs changed since the newest release tag that origin publishes, and prints whether they ran or were skipped. When the repository has `.scripts/tutorial_walk.py`, it builds the wheel and runs the tutorial walk on it, so a stale tutorial fails before the tag and not in the tag workflow. A local tag that origin does not hold is not a base. When origin cannot be read, every input counts as changed. It runs no full suite. A waiver marker added to a source file outside those inputs does not count as a change, so name such a commit in the release record and run the live-ledger tests for it.

On a clean tree it stores the lines it printed, with the pass, in the result file for HEAD in the git folder of this clone (`basicly-release-checks/<HEAD>.json`, field `lines`). The cut session quotes the `live-ledger tests:` line in its release record comment, so that a record which names the live-ledger tests as its evidence can be confirmed from the tracker.

## Pushes

The command never pushes. Deliver the release commit by pull request. After the merge, the same command tags the merge commit; push that tag under the publication rule of the skill.
