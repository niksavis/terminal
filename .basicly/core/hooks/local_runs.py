from __future__ import annotations

import json
import os
import re
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shell_tokens import segment_tokens, split_pipeline_segments, strip_heredocs

ALLOWED = (
    "run the one test file you changed, for example uv run pytest tests/test_x.py -q, "
    "or the staged checks: uv run basicly verify --mode staged --affected; "
    "CI runs the full suite on the pull request"
)
_PYTEST_VALUE_FLAGS = frozenset({
    "-k",
    "-m",
    "-n",
    "-p",
    "-c",
    "-o",
    "-W",
    "-r",
    "--rootdir",
    "--deselect",
    "--ignore",
    "--maxfail",
    "--tb",
    "--durations",
    "--basetemp",
    "--confcutdir",
    "--dist",
})
HELD_STATUSES = ("open", "in_progress")
_RUNNERS = frozenset({"uv", "uvx", "python", "python3", "env", "timeout", "nice"})
_NPM = frozenset({"npm", "pnpm", "yarn"})
_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
_REDIRECT = re.compile(r"^(?:\d+|&)?(?:>>?|<|>&|<&)(?P<target>.*)$")


def _taskset(tokens: list[str]) -> list[str]:
    rest, listed = tokens[1:], False
    while rest and rest[0].startswith("-"):
        flag = rest.pop(0)
        if flag in {"-c", "--cpu-list"}:
            listed, rest = True, rest[1:]
        elif flag.startswith("--cpu-list="):
            listed = True
    return rest if listed else rest[1:]


def _strip(tokens: list[str]) -> list[str]:
    while tokens and _ASSIGN.match(tokens[0]):
        tokens = tokens[1:]
    while tokens and Path(tokens[0]).name == "taskset":
        tokens = _strip(_taskset(tokens))
    while tokens and Path(tokens[0]).name in _RUNNERS:
        tokens = tokens[1:]
        while tokens and (tokens[0] in {"run", "-m", "--"} or tokens[0].startswith("-")):
            skip = 2 if tokens[0] in {"--with", "--from", "--python", "-k", "-s"} else 1
            tokens = tokens[skip:]
        if tokens and tokens[0].isdigit():
            tokens = tokens[1:]
    return tokens


def _paths(args: list[str]) -> list[str]:
    found, rest = [], list(args)
    while rest:
        head = rest.pop(0)
        redirect = _REDIRECT.match(head)
        if redirect:
            rest = rest[1:] if not redirect["target"] else rest
        elif head in _PYTEST_VALUE_FLAGS:
            rest = rest[1:]
        elif not head.startswith("-") and "=" not in head:
            found.append(head.split("::", 1)[0])
    return found


Planned = Callable[[], frozenset[str]]


def _unplanned(paths: list[str], planned: Planned | None) -> list[str]:
    if not paths or planned is None:
        return paths
    held = planned()
    return [path for path in paths if path not in held]


def _pytest(
    args: list[str], changed: frozenset[str] | None, planned: Planned | None = None
) -> str | None:
    paths = [path.removeprefix("./") for path in _paths(args)]
    if not paths:
        return "pytest with no test file runs the whole suite"
    folders = [path for path in paths if not path.endswith(".py")]
    if folders:
        return f"pytest over the folder {folders[0]} runs a test set"
    unchanged = [path for path in dict.fromkeys(paths) if path not in (changed or frozenset())]
    if len(set(paths)) > 1 and unchanged:
        count = len(set(paths))
        return f"pytest over {count} test files, {len(unchanged)} of them unchanged, is a test set"
    if changed is not None and (unchanged := _unplanned(unchanged, planned)):
        return (
            f"pytest over the unchanged test file {unchanged[0]}: a local run names a test "
            "file this branch changed or staged, or one that a record you hold plans in review"
        )
    return None


def _npm(tokens: list[str]) -> str | None:
    words = tokens[1:]
    if words[:1] == ["run"]:
        words = words[1:]
    if not words or words[0] != "test":
        return None
    files = [word for word in words[1:] if word != "--" and not word.startswith("-")]
    return None if files else f"{tokens[0]} test with no test file runs the whole suite"


def _basicly(words: list[str]) -> str | None:
    if words[:1] == ["consumer-proof"]:
        return "basicly consumer-proof runs the consumer proof, which CI runs"
    if words[:1] == ["verify"]:
        joined = " ".join(words)
        if re.search(r"--mode[ =]full\b", joined):
            return "basicly verify --mode full runs the full suite"
    return None


def segment_refusal(
    tokens: list[str], changed: frozenset[str] | None, planned: Planned | None = None
) -> str | None:
    tokens = _strip(tokens)
    if not tokens:
        return None
    head = Path(tokens[0]).name
    if head in {"pytest", "py.test"}:
        return _pytest(tokens[1:], changed, planned)
    if head in _NPM:
        return _npm(tokens)
    if head == "basicly":
        return _basicly(tokens[1:])
    return None


def refusal(
    command: str, changed: frozenset[str] | None = None, planned: Planned | None = None
) -> str | None:
    for segment in split_pipeline_segments(strip_heredocs(command)):
        found = segment_refusal(segment_tokens(segment), changed, planned)
        if found:
            return f"{found}: {segment.strip()!r}"
    return None


def _run(cwd: Path, argv: list[str], timeout: int = 5) -> str | None:
    try:
        shown = subprocess.run(  # nosec B603 B607
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    return shown.stdout if shown.returncode == 0 else None


def _git(cwd: Path, *args: str) -> str | None:
    return _run(cwd, ["git", "--no-optional-locks", *args])


def _relative(top: str, cwd: Path, paths: list[str]) -> set[str]:
    return {os.path.relpath(Path(top) / path, cwd).replace(os.sep, "/") for path in paths if path}


def changed_files(cwd: Path) -> frozenset[str] | None:
    status = _git(cwd, "status", "--porcelain", "--untracked-files=all")
    top = (_git(cwd, "rev-parse", "--show-toplevel") or "").strip()
    if status is None or not top:
        return None
    listed = [line[3:].split(" -> ")[-1] for line in status.splitlines() if line]
    for base in ("origin/HEAD", "origin/main"):
        fork = (_git(cwd, "merge-base", "HEAD", base) or "").strip()
        if fork:
            listed += (_git(cwd, "diff", "--name-only", fork) or "").splitlines()
            break
    return frozenset(_relative(top, cwd, listed))


def _json(text: str | None) -> dict[str, object]:
    try:
        found = json.loads(text or "")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _planned_commands(review: object) -> list[str]:
    held = _json(review) if isinstance(review, str) else review
    checks = held.get("checks") if isinstance(held, dict) else None
    listed = checks if isinstance(checks, list) else []
    parts = [
        str(part).split("::", 1)[0]
        for check in listed
        if isinstance(check, dict)
        for part in check.get("command") or []
    ]
    return [part for part in parts if part.endswith(".py")]


def planned_files(cwd: Path) -> frozenset[str]:
    holder = (_git(cwd, "config", "basicly.holder") or "").strip()
    top = (_git(cwd, "rev-parse", "--show-toplevel") or "").strip()
    cli = Path(top) / ".basicly" / "core" / "kit" / "tracker" / "cli.py"
    if not holder or not top or not cli.is_file():
        return frozenset()
    ledger = str(Path(top) / ".basicly" / "ledger")
    tracker = [sys.executable, str(cli)]
    statuses = [part for status in HELD_STATUSES for part in ("--status", status)]
    listed = _json(_run(cwd, [*tracker, "list", ledger, *statuses], 20))
    found: list[str] = []
    records = listed.get("records")
    for record in records if isinstance(records, list) else []:
        fields = record.get("fields") if isinstance(record, dict) else None
        if isinstance(fields, dict) and fields.get("assignee") == holder:
            found += _planned_commands(fields.get("process_review"))
    return frozenset(_relative(top, cwd, found))
