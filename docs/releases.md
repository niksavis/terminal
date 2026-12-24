# Releases

Maintainer notes for publishing tagged releases. The proof of each basicly release in terminal is in [Consumer proof](consumer-proof.md).

## What users run

- Latest release (README):
  - `irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1 | iex`
  - `curl -LsSf https://github.com/niksavis/terminal/releases/latest/download/install.sh | sh`
- One fixed release (release page):
  - `irm https://github.com/niksavis/terminal/releases/download/vX.Y.Z/install.ps1 | iex`
  - `uvx --from https://github.com/niksavis/terminal/archive/vX.Y.Z.zip terminal-setup` (no git needed)

`releases/latest` skips drafts and pre-releases. A test (`tests/test_terminal_setup/test_bootstrap.py`) refuses a user doc that points at `main`.

## Test unreleased main

For maintainers only. These commands install code that no release has checked:

- `irm https://raw.githubusercontent.com/niksavis/terminal/main/install.ps1 | iex`
- `curl -LsSf https://raw.githubusercontent.com/niksavis/terminal/main/install.sh | sh`
- `uvx --refresh-package terminal --from https://github.com/niksavis/terminal/archive/main.zip terminal-setup`

The scripts in the repository default to `main`, so a clone and the e2e test run the code under test. Only the copies attached to a release default to the tag.

## Release workflow

- File: `.github/workflows/release.yml`
- Triggered on semantic tag push (`v*`).
- Uses the matching section in `CHANGELOG.md` as release notes source.
- Requires section heading format: `## vX.Y.Z - YYYY-MM-DD`.
- Appends the pinned install commands for that tag: PowerShell, `sh` and `uvx`.
- Writes `install.ps1` and `install.sh` with the default ref set to the tag (`.scripts/pin_bootstrap.py`), and attaches both to the release. The pin script refuses a tag that is not `vX.Y.Z`, and a script that does not hold exactly one default ref, so the release does not publish without them.
- Attaches the wheel `terminal-X.Y.Z-py3-none-any.whl` and `terminal-X.Y.Z-py3-none-any.whl.sha256`. The job `wheel` of the install test builds both, and the install test installs from that same wheel. The release does not publish when one of the two files is missing, has another version in its name, or does not match the other.
- Waits for the Linux jobs only. The macOS and Windows jobs do not run for a tag (user decision, 2026-12-16).
- Runs the Linux `quality-gates` suite against the tagged tree and will not publish unless it passes; neither gate workflow triggers on tags, so before this a tag inherited its green from `main` having been pushed first.
- Runs `.scripts/check_release_consistency.py` and fails the release when the tag disagrees with `pyproject.toml`, `terminal_setup/__init__.py`, `uv.lock` or the changelog heading. The pre-flight step below is the same check run earlier; this one is what makes skipping it harmless, since a tag cut on an unbumped tree cannot publish.

## Tests on macOS and Windows

No push, pull request, tag or schedule starts a macOS or Windows job. Start them by hand when you change code for one of these systems:

- macOS tests: `gh workflow run quality-gates-macos.yml --ref BRANCH`
- Windows tests: `gh workflow run quality-gates.yml --ref BRANCH`
- Install on macOS and Windows: `gh workflow run e2e-install.yml --ref BRANCH -f platforms=all`. Use `macos` or `windows` for one system. Without `platforms`, only the Linux jobs run

## End-to-end install test

- File: `.github/workflows/e2e-install.yml`
- Runs the real install, as a user runs it, on GitHub-hosted runners. A tag and the weekly schedule run only `linux` and `linux-container`. The macOS and Windows jobs run only when you start the workflow by hand and choose them with `platforms`:

  | Job | Runner | What it checks |
  | --- | --- | --- |
  | `wheel` | `ubuntu-latest` | builds the wheel of the commit and its `.sha256` file; `linux`, `linux-container` and `macos` install from it |
  | `linux` | `ubuntu-latest` | `install.sh --unattended --agents all --herdr`, then `install.sh --only report`, each exit with code 0 |
  | `macos` | `macos-latest` | the same, after `wget` is present |
  | `windows-wsl` | `windows-latest`, once with Ubuntu 24.04 and once with Debian 13 from `Vampire/setup-wsl`; the job installs the documented `git`, `curl` and `wget` in the distro when they are missing | `install.ps1 --unattended --agents all --herdr`, then `install.ps1 --only report`, each exit with code 0; the `cli-tools` skill on Windows equals the bundled projection, and the WSL copy equals the Windows copy |
  | `linux-container` | `ubuntu:24.04` and `debian:12` containers with only `curl`, `git`, `wget`, `ca-certificates` and `sudo` | `install.sh --unattended --agents all` installs uv, Python 3.14 and Node 26; a second run reports them as present and installs none again |
  | `windows-bare` | `windows-latest` with uv, Python and Node.js removed from `PATH`, and Ubuntu 24.04 from `Vampire/setup-wsl` | the same two runs with `install.ps1`; the job first names each tool it still finds, and fails when uv, Python or Node.js is still on `PATH` |
  | `windows-without-wsl` | `windows-latest`, no distro | setup stops at the prerequisite check and installs nothing |

- Time limit: `e2e-install` is a release check and must finish within 10 minutes of wall time. Every workflow that runs on pull requests must finish within 5 minutes (principal decision, 2026-12-11).

- Triggers: `release.yml` runs it for each tag push (`v*`), next to `quality-gates`, and the weekly schedule and **Run workflow** on the Actions tab run it too. On demand, you can set the ref to install, the `--agents` value and the platforms.
- Its Linux jobs block a release. The `release` job waits for `quality-gates` and for this test, and publishes only when both pass. So the test runs on the tagged tree, and no separate run on `main` is needed before the tag.
- A failed test after a tag is fixed forward: fix the cause on `main` and cut the next patch tag. A pushed tag is never deleted or moved.
- It installs the commit under test: the bootstrap scripts come from the checkout. `TERMINAL_SETUP_WHEEL` gives `install.sh` the built wheel, and `install.sh` checks it against the `.sha256` file next to it. On Windows, `TERMINAL_SETUP_REF` points the archive download at the same commit.
- Most tools install their latest release, so a run can fail when a tool changes upstream, with no change in this repository.

## Maintainer steps

1. Ensure `main` is green and all release code changes are committed. File or claim the tracker record the release belongs to; every commit subject below ends with its id, for example `(term-abc12)`.
1. Bump `version` in `pyproject.toml` **and** `__version__` in `terminal_setup/__init__.py` to match the target tag, refresh `uv.lock` (`uv lock`), and commit them together, for example `git commit -m "chore(release): bump package version for next release (term-abc12)"`. The two must agree: `tests/test_version.py` fails when they drift, which is how `__version__` was caught sitting at 0.1.0 through every release up to v0.5.0.
1. Generate/update changelog for the target semantic tag and date with `uv run python .scripts/generate_release_changelog.py --tag vX.Y.Z --date YYYY-MM-DD`. It puts the body of each `changelog.d/<record-id>.<category>.md` fragment under `### Highlights`, in the order added, changed, deprecated, removed, fixed, security, and deletes the fragment. It refuses a fragment with another name or an empty body, and names the file. A second run keeps the Highlights already in the section.
1. Review `CHANGELOG.md`: rewrite the `### Highlights` section as concise user-facing bullets above the auto-generated commit delta.
1. Stage the changelog and the deleted fragments with `git add CHANGELOG.md changelog.d`, then commit it on its own with `git commit -m "docs(release): update changelog for vX-Y-Z (term-abc12)"`.
1. Push `main` with `git push origin main`.
1. Check the release is internally consistent with `uv run python .scripts/check_release_consistency.py --tag vX.Y.Z`. It compares the tag against `pyproject.toml`, `terminal_setup/__init__.py`, `uv.lock` and the `CHANGELOG.md` heading, and names every disagreement at once. Run it here so a mismatch is fixed before a tag exists to retract.
1. Create an annotated semantic version tag with the release date in the message using `git tag -a vX.Y.Z -m "vX.Y.Z (YYYY-MM-DD)"`.
1. Push the tag with `git push origin vX.Y.Z`.
1. Review the generated GitHub release page and verify notes were copied from `CHANGELOG.md`. Download the wheel and its `.sha256` file with `gh release download vX.Y.Z --pattern 'terminal-*'`, and run `sha256sum --check` on the `.sha256` file.

> **Note:** The commit-msg hook only allows lowercase letters, digits, spaces, and hyphens in the commit description - no dots or commas. Write versions as `v0-2-1` (not `v0.2.1`) in commit subjects; tags themselves keep the normal `vX.Y.Z` form. The tracker-commit-msg hook refuses a subject that does not end with a record id the ledger holds.
