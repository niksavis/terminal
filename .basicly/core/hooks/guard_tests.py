from __future__ import annotations

import json
import os
import re
import shlex
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path

from guard_plain import lifted
from guard_related import Present, Related, judged, module_test
from guard_runs import ADVICE, WORTH, Facts, added_refusal
from guard_shell import (
    Outcome,
    deny_json,
    flat,
    nesting_refusal,
    refuse,
    segment_tokens,
    split_pipeline_segments,
    strip_heredocs,
    tool_arguments,
)

LT_PYTEST_VALUE_FLAGS = frozenset({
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
LT_HELD_STATUSES = ("open", "in_progress")
LT_HOLDER_VARIABLE = "BASICLY_HOLDER"
LT_RUNNERS = frozenset({"uv", "uvx", "python", "python3", "env", "timeout", "nice"})
LT_NPM = frozenset({"npm", "pnpm", "yarn"})
LT_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
LT_REDIRECT = re.compile(r"^(?:\d+|&)?(?:>>?|<|>&|<&)(?P<target>.*)$")
LT_SHELL_TOOLS = frozenset({"bash", "powershell"})
LT_LEADING_CD = re.compile(r"^\s*cd\s+(?P<dir>'[^']*'|\"[^\"]*\"|[^\s;&|]+)\s*&&")
LT_FULL_MODE = re.compile(r"--mode[ =]full\b")

Changed = Callable[[], "frozenset[str] | None"]
Planned = Callable[[], "frozenset[str]"]


def lt_taskset(tokens: list[str]) -> list[str]:
    rest, given = tokens[1:], False
    while rest and rest[0].startswith("-"):
        given = rest.pop(0).startswith("--cpu-list=") or given
    return rest if given else rest[1:]


def lt_runner(tokens: list[str]) -> list[str]:
    tokens = tokens[1:]
    while tokens and (tokens[0] in {"run", "-m", "--"} or tokens[0].startswith("-")):
        skip = 2 if tokens[0] in {"--with", "--from", "--python", "-k", "-s"} else 1
        tokens = tokens[skip:]
    return tokens[1:] if tokens and tokens[0].isdigit() else tokens


def lt_strip(tokens: list[str]) -> list[str]:
    while tokens:
        if LT_ASSIGN.match(tokens[0]):
            tokens = tokens[1:]
        elif Path(tokens[0]).name == "taskset":
            tokens = lt_taskset(tokens)
        elif Path(tokens[0]).name in LT_RUNNERS:
            tokens = lt_runner(tokens)
        else:
            break
    return tokens


def lt_paths(args: list[str]) -> list[str]:
    found, rest = [], list(args)
    while rest:
        head = rest.pop(0)
        redirect = LT_REDIRECT.match(head)
        if redirect:
            rest = rest[1:] if not redirect["target"] else rest
        elif head in LT_PYTEST_VALUE_FLAGS:
            rest = rest[1:]
        elif not head.startswith("-") and "=" not in head:
            found.append(head.split("::", 1)[0])
    return found


def lt_pytest(
    args: list[str],
    changed_of: Changed,
    planned: Planned | None = None,
    related: Related | None = None,
    present: Present | None = None,
) -> str | None:
    paths = [path.removeprefix("./") for path in lt_paths(args)]
    if not paths:
        return "pytest with no test file runs the whole suite"
    folders = [path for path in paths if not path.endswith(".py")]
    if folders:
        return f"pytest over the folder {folders[0]} runs a test set"
    changed = changed_of()
    unchanged = [path for path in dict.fromkeys(paths) if path not in (changed or frozenset())]
    if changed is None:
        if len(set(paths)) > 1 and unchanged:
            count = len(set(paths))
            return f"pytest over {count} test files, {len(unchanged)} unchanged, is a test set"
        return None
    return judged(paths, unchanged, planned, related, present)


def lt_npm(tokens: list[str]) -> str | None:
    words = tokens[1:]
    if words[:1] == ["run"]:
        words = words[1:]
    if not words or words[0] != "test":
        return None
    files = [word for word in words[1:] if word != "--" and not word.startswith("-")]
    return None if files else f"{tokens[0]} test with no test file runs the whole suite"


def lt_basicly(words: list[str]) -> str | None:
    if words[:1] == ["consumer-proof"]:
        return "basicly consumer-proof runs the consumer proof, which CI runs"
    if words[:1] == ["verify"] and LT_FULL_MODE.search(" ".join(words)):
        return "basicly verify --mode full runs the full suite"
    return None


def lt_segment_refusal(
    tokens: list[str],
    changed_of: Changed,
    planned: Planned | None = None,
    related: Related | None = None,
    present: Present | None = None,
) -> str | None:
    tokens = lt_strip(tokens)
    if not tokens:
        return None
    head = Path(tokens[0]).name
    if head in {"pytest", "py.test"}:
        return lt_pytest(tokens[1:], changed_of, planned, related, present)
    if head in LT_NPM:
        return lt_npm(tokens)
    if head == "basicly":
        return lt_basicly(tokens[1:])
    return None


def lt_refusal(
    command: str,
    changed_of: Changed,
    planned: Planned | None = None,
    related: Related | None = None,
    present: Present | None = None,
) -> str | None:
    for segment in split_pipeline_segments(strip_heredocs(command)):
        found = lt_segment_refusal(segment_tokens(segment), changed_of, planned, related, present)
        if found:
            return f"{found}: {segment.strip()!r}"
    return None


def lt_run(cwd: Path, argv: list[str], timeout: int = 5) -> str | None:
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


def lt_git(cwd: Path, *args: str) -> str | None:
    return lt_run(cwd, ["git", "--no-optional-locks", *args])


def lt_relative(top: str, cwd: Path, paths: list[str]) -> set[str]:
    return {os.path.relpath(Path(top) / path, cwd).replace(os.sep, "/") for path in paths if path}


def lt_changed_files(cwd: Path) -> frozenset[str] | None:
    status = lt_git(cwd, "status", "--porcelain", "--untracked-files=all")
    top = (lt_git(cwd, "rev-parse", "--show-toplevel") or "").strip()
    if status is None or not top:
        return None
    listed = [line[3:].split(" -> ")[-1] for line in status.splitlines() if line]
    for base in ("origin/HEAD", "origin/main"):
        fork = (lt_git(cwd, "merge-base", "HEAD", base) or "").strip()
        if fork:
            listed += (lt_git(cwd, "diff", "--name-only", fork) or "").splitlines()
            break
    return frozenset(lt_relative(top, cwd, listed))


def lt_json(text: str | None) -> dict:
    try:
        found = json.loads(text or "")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def lt_planned_commands(review: object) -> list[str]:
    held = lt_json(review) if isinstance(review, str) else review
    checks = held.get("checks") if isinstance(held, dict) else None
    listed = checks if isinstance(checks, list) else []
    parts = [
        str(part).split("::", 1)[0]
        for check in listed
        if isinstance(check, dict)
        for part in check.get("command") or []
    ]
    return [part for part in parts if part.endswith(".py")]


def lt_planned_files(cwd: Path) -> frozenset[str]:
    holder = (
        os.environ.get(LT_HOLDER_VARIABLE, "").strip()
        or (lt_git(cwd, "config", "basicly.holder") or "").strip()
    )
    top = (lt_git(cwd, "rev-parse", "--show-toplevel") or "").strip()
    cli = Path(top) / ".basicly" / "core" / "kit" / "tracker" / "cli.py"
    if not holder or not top or not cli.is_file():
        return frozenset()
    ledger = str(Path(top) / ".basicly" / "ledger")
    tracker = [sys.executable, str(cli)]
    statuses = [part for status in LT_HELD_STATUSES for part in ("--status", status)]
    listed = lt_json(lt_run(cwd, [*tracker, "list", ledger, *statuses], 20))
    found: list[str] = []
    records = listed.get("records")
    for record in records if isinstance(records, list) else []:
        fields = record.get("fields") if isinstance(record, dict) else None
        if isinstance(fields, dict) and fields.get("assignee") == holder:
            found += lt_planned_commands(fields.get("process_review"))
    return frozenset(lt_relative(top, cwd, found))


def lt_directory(command: str, cwd: Path) -> Path:
    rest = command
    while found := LT_LEADING_CD.match(rest):
        try:
            named = shlex.split(found["dir"])
        except ValueError:
            return cwd
        if named:
            cwd = cwd / Path(named[0]).expanduser()
        rest = rest[found.end() :]
    return cwd


def lt_command(payload: dict) -> str | None:
    tool = str(payload.get("tool_name") or payload.get("toolName") or "").lower()
    if tool not in LT_SHELL_TOOLS:
        return None
    args = tool_arguments(payload)
    command = args.get("command") if isinstance(args, dict) else None
    return command if isinstance(command, str) else None


def remembered(compute: Changed) -> Changed:
    held: list[frozenset[str] | None] = []

    def once() -> frozenset[str] | None:
        if not held:
            held.append(compute())
        return held[0]

    return once


def lt_facts() -> Facts:
    return Facts(
        cache(lt_changed_files),
        cache(lt_planned_files),
        lambda folder, name: bool(lt_git(folder, "ls-files", "--error-unmatch", "--", name)),
    )


def lt_lifted(command: str, cwd: Path, facts: Facts) -> bool:
    def asked(arguments: list[str], grown: frozenset[str]) -> str | None:
        return lt_pytest(
            arguments,
            lambda: grown,
            lambda: facts.planned(cwd),
            lambda path: module_test(cwd, path, facts.changed(cwd) or frozenset()),
            lambda path: (cwd / path).is_file(),
        )

    try:
        return lifted(command, cwd, lambda: facts.changed(cwd), lt_paths, asked)
    except OSError, ValueError:
        return False


def local_test_guard_could_fire(payload: dict) -> bool:
    text = flat(lt_command(payload) or "")
    return bool(WORTH.search(text)) or (
        "pytest" in text
        or "py.test" in text
        or (("npm" in text or "yarn" in text) and "test" in text)
        or ("basicly" in text and ("consumer-proof" in text or "full" in text))
    )


def local_test_guard(payload: dict) -> Outcome | None:
    command = lt_command(payload)
    if command is None:
        return None
    if nested := nesting_refusal(command):
        return nested
    start = Path(str(payload.get("cwd") or "."))
    cwd, facts, advice = lt_directory(command, start), lt_facts(), ADVICE
    changed = remembered(lambda: facts.changed(cwd))
    found = lt_refusal(
        command,
        changed,
        lambda: facts.planned(cwd),
        lambda path: module_test(cwd, path, changed() or frozenset()),
        lambda path: (cwd / path).is_file(),
    )
    tool = str(payload.get("tool_name") or payload.get("toolName") or "").lower()
    if not found or (tool == "bash" and lt_lifted(command, cwd, facts)):
        found, advice = added_refusal(command, tool == "powershell", start, facts)
    if not found:
        return None
    reason = f"local-test-guard: refusing {found}. {advice}"
    return refuse(reason, deny_json(payload, reason))
