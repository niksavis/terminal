from __future__ import annotations

import importlib.util
import json
import re
import subprocess  # nosec B404
import sys
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Any


def _project_root() -> Path:

    cwd = Path.cwd()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / ".git").exists():
            return candidate
    return cwd


def _candidate_ids(message: str, known_ids: set[str]) -> set[str]:

    prefixes = {pid.split("-", 1)[0] for pid in known_ids if "-" in pid}
    if not prefixes:
        return set()
    alternation = "|".join(re.escape(prefix) for prefix in sorted(prefixes))
    pattern = re.compile(rf"\b(?:{alternation})-[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[0-9]+)*\b")
    return {_longest_known(token, known_ids) for token in pattern.findall(message)}


def _longest_known(token: str, known_ids: set[str]) -> str:

    parts = token.split("-")
    for end in range(len(parts), 1, -1):
        if "-".join(parts[:end]) in known_ids:
            return "-".join(parts[:end])
    return "-".join(parts[:2])


NO_ID_MESSAGE = """ERROR: Commit message does not reference a tracked issue id.

This repo requires every commit to reference an issue the tracker holds.

Reference an id as a parenthetical after the description, e.g.:
  feat(basicly): add fragment loader (basicly-idr)

If no task exists yet, make one with this command (type task, bug or chore) and follow the
command that it prints:
  python3 .basicly/core/kit/tracker/cli.py start .basicly/ledger --type task \\
    --title "..." --why "..." --check "When ..., ... shall ..."

The `conventional-commits`
skill covers the message format this gate expects.
"""

UNKNOWN_ID_MESSAGE_TEMPLATE = """ERROR: Commit message references an unknown issue id: {ids}

None of the referenced id(s) were found in the staged {source}.

If you created the record in this checkout, its ledger change is not staged.
this hook reads the staged ledger, so stage the ledger and commit again:
  git add .basicly/ledger

If the record was created in another checkout, it reaches this gate only once that
checkout's tracker state is committed and pulled.
"""

REDIRECT_NAME = "redirect"
VAULT_SOURCE = "the vault view"

LEDGER_DIR = Path(".basicly") / "ledger"
LEDGER_GLOBS = ("events-*.jsonl", "pending-*.jsonl")


def _tracker_root() -> Path:

    root = _project_root()
    redirect = root / LEDGER_DIR / REDIRECT_NAME
    if redirect.is_file():
        try:
            target = Path(redirect.read_text(encoding="utf-8").strip())
        except OSError:
            return root
        if target.is_dir():
            return target
    return root


def _ids_from_jsonl(path: Path, key: str) -> set[str]:
    return _ids_from_text(path.read_text(encoding="utf-8"), key)


def _ids_from_text(text: str, key: str) -> set[str]:
    known_ids: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        value = record.get(key)
        if isinstance(value, str):
            known_ids.add(value)
    return known_ids


def _git(root: Path, *args: str) -> str | None:

    completed = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return completed.stdout if completed.returncode == 0 else None


def _staged_ledger_ids(root: Path) -> set[str] | None:

    listed = _git(root, "ls-files", "-z", "--", LEDGER_DIR.as_posix())
    if listed is None:
        return None
    ids: set[str] = set()
    for name in filter(None, listed.split("\0")):
        if any(fnmatch(Path(name).name, glob) for glob in LEDGER_GLOBS):
            ids |= _ids_from_text(_git(root, "show", f":{name}") or "", "record")
    return ids


def _unstaged_holders(ids: set[str]) -> list[tuple[str, str]]:

    root = _project_root()
    ledger_dir = root / LEDGER_DIR
    return [
        (record, log.relative_to(root).as_posix())
        for log in sorted(f for glob in LEDGER_GLOBS for f in ledger_dir.glob(glob))
        for record in sorted(ids & _ids_from_jsonl(log, "record"))
    ]


def _vault_view(root: Path) -> Path | None:
    source = Path(__file__).resolve().parent.parent / "kit/tracker/locate.py"
    if not source.is_file():
        raise ImportError("the tracker kit is missing; reinstall with `basicly install --force`")
    spec = importlib.util.spec_from_file_location("basicly_tracker_kit_locate", source)
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit is missing; reinstall basicly")
    module: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory: Any = getattr(module, "harness", None)
    if not callable(factory):
        raise ImportError(
            "the tracker kit lacks vault harness support; reinstall with `basicly install --force`"
        )
    harness: Any = factory()
    return harness.harness_ledger(root, time.time)


def _vault_ids(root: Path) -> tuple[set[str], str] | None:
    view = _vault_view(root)
    if view is None:
        return None
    ids: set[str] = set()
    for log in sorted(view.glob("*.jsonl")):
        ids |= _ids_from_jsonl(log, "record")
    return ids, VAULT_SOURCE


def _known_ids_with_source() -> tuple[set[str], str] | None:

    root = _project_root()
    if (root / ".basicly-tracker.toml").is_file():
        return _vault_ids(root)
    if _tracker_root() == root:
        staged = _staged_ledger_ids(root)
        if staged:
            return staged, "staged ledger (" + " or ".join(LEDGER_GLOBS) + ")"
    ledger_dir = _tracker_root() / LEDGER_DIR
    ledger_ids: set[str] = set()
    for log in sorted(f for glob in LEDGER_GLOBS for f in ledger_dir.glob(glob)):
        ledger_ids |= _ids_from_jsonl(log, "record")
    if ledger_ids:
        return ledger_ids, " or ".join(str(LEDGER_DIR / glob) for glob in LEDGER_GLOBS)
    return None


def _load_known_issue_ids() -> set[str] | None:
    found = _known_ids_with_source()
    return None if found is None else found[0]


def validate(
    message: str, known_ids: set[str] | None, source: str = "the tracker"
) -> tuple[bool, str]:

    first_line = message.splitlines()[0] if message else ""
    if first_line.startswith(("Merge ", 'Revert "')):
        return True, ""

    if known_ids is None:
        return True, ""

    candidates = _candidate_ids(message, known_ids)
    if not candidates:
        return (True, "") if source == VAULT_SOURCE else (False, NO_ID_MESSAGE)

    matched_ids = candidates & known_ids
    if not matched_ids:
        hint = "".join(
            f"\n  {record} is in {path}, which is not staged: git add {path}"
            for record, path in _unstaged_holders(candidates)
        )
        message = UNKNOWN_ID_MESSAGE_TEMPLATE.format(
            ids=", ".join(sorted(candidates)), source=source
        )
        return False, message + hint

    return True, ""


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: tracker-commit-msg.py <commit-msg-file>", file=sys.stderr)
        return 1

    commit_msg_file = Path(sys.argv[1])
    message = commit_msg_file.read_text(encoding="utf-8").strip()

    try:
        found = _known_ids_with_source()
    except (ValueError, OSError, ImportError) as exc:
        print(f"tracker-commit-msg: cannot read the vault view: {exc}", file=sys.stderr)
        return 1
    known_ids, source = (None, "") if found is None else found
    is_valid, error_message = validate(message, known_ids, source or "the tracker")

    if is_valid:
        print("Issue id reference is valid.")
        return 0

    print(error_message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
