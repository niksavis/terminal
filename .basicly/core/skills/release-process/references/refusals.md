# Release refusals

## Missing release machinery

The command also needs a single-sourced `__version__ = "X.Y.Z"` line and the release scripts. The dry run refuses without them, with one of these messages:

- `no __version__ = "X.Y.Z" line found in ...`
- `changelog generator missing: ...`
- `release-note gate missing: ...`

On any of these, stop and follow the repository's own release document.

## Notes

The command refuses before the first write, and names the file, when it finds:

- an empty fragment;
- a file name that is not `<record-id>.<category>.md`;
- fragments and no `## [Unreleased]` heading;
- an `[Unreleased]` section that `carries no summary above its first ### heading`.

## Dry run

The dry run writes nothing and reports every refusal at once. It lists the fragments in the order they assemble. It refuses on:

- a dirty tree;
- a version that does not move forward, except a merged release with no tag, which the command resumes (see Resume after the merge);
- a tag that already exists;
- a `--date` that is not `YYYY-MM-DD`;
- an `--issue` id that the committed ledger does not hold;
- a linked worktree, because tags are shared with the primary checkout.

## Resume after the merge

When `__version__` already is the version and `CHANGELOG.md` has its `## vX.Y.Z` section with the date, the command tags HEAD and prints `git push origin vX.Y.Z`. It refuses when:

- origin already publishes the tag;
- it cannot read the tags of origin, so it cannot tell whether the tag is published;
- HEAD is not on the main branch of origin: merge the release pull request and run `git pull` first;
- a local tag of that version points at another commit and origin does not hold it. The refusal names `git tag -d vX.Y.Z`. The command never deletes or moves a tag itself.

## Consumer proof

When `.github/workflows/consumer-proof.yml` exists, a nightly job proves main in each public consumer on a GitHub runner. It installs the wheel and runs the consumer's own CI commands. It installs the Claude Code CLI at the version that handily's own CI pins, so move that pin when handily moves it. It does not cover a tracker commit through the consumer's hooks with its vault; each consumer's own install pull request covers that, after the release.

A failed run opens one issue with the label `consumer-proof`, and the next green run closes it. `basicly release` refuses while that issue is open, and when gh cannot read the issues. To prove main now, run `gh workflow run consumer-proof.yml` and wait for it to pass.

## Record checks

When `basicly.toml` declares a `local_only` check, the cut refuses until `uv run basicly release-checks` passed on the exact HEAD. The run records its result for HEAD only on a clean tree. A new commit needs a new run. The refusal names the command.
