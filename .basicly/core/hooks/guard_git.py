from __future__ import annotations

import json
import re
import shlex
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import takewhile
from pathlib import Path

from guard_shell import (
    RULES,
    Outcome,
    flat,
    nesting_refusal,
    refuse,
    segment_tokens,
    split_pipeline_segments,
    strip_heredocs,
)

DG_GIT_VALUE_FLAGS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
DG_ALIAS_PREFIX = "alias."
DG_STASH_READS = frozenset({"list", "show"})
DG_CLEAN_DRY = re.compile(r"^-[A-Za-z]*n[A-Za-z]*$")
DG_APPROVAL = re.compile(
    r"^BASICLY_APPROVAL=([a-z][a-z0-9]*-[a-z0-9.]+)@(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z)$"
)
DG_APPROVAL_AGE = timedelta(minutes=60)
DG_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
DG_FORCE = frozenset(RULES["force_push"]["flags"])
DG_AFTER = (
    " After an approval, name it as a prefix "
    "of the same command: BASICLY_APPROVAL=<record>@<entry stamp, UTC, under 60 minutes "
    "old> git ...; the use is logged to .basicly/usage/approvals.jsonl. The owner can run "
    "it himself with ! <command>. Reading forms pass: git restore --staged, git stash "
    "list, git stash show, git clean -n."
)
DG_ADVICE = (
    "this discards uncommitted work and is an ask-first item; undo your own edit by "
    "editing the file back, or ask the Orchestrator." + DG_AFTER
)
DG_STASH_ADVICE = (
    "all worktrees of a repository share one list of stashes, so a pop or an apply can take the "
    "entry of another session, and a drop or a clear deletes entries. This is an ask-first item. "
    "To keep unfinished work, commit it on your own branch, or ask the Orchestrator." + DG_AFTER
)
DG_FORCE_ADVICE = (
    "a force-push rewrites a pushed branch and stays with the owner; no approval prefix "
    "passes it. After a rebase, push the new head to a new branch instead and open a pull "
    "request from it. "
    "The owner runs a force-push himself, outside an agent session, in his own terminal "
    "or with ! <command> in his window."
)


def dg_alias_words(value: str) -> list[str]:
    try:
        words = shlex.split(value.removeprefix("!"))
    except ValueError:
        words = value.removeprefix("!").split()
    if not value.startswith("!"):
        return words
    return dg_git_words(words) if words and Path(words[0]).name == "git" else []


def dg_git_words(tokens: list[str]) -> list[str]:
    at = 1
    aliases: dict[str, str] = {}
    while at < len(tokens) and tokens[at].startswith("-"):
        if tokens[at] == "-c" and at + 1 < len(tokens):
            key, sep, value = tokens[at + 1].partition("=")
            if sep and key.lower().startswith(DG_ALIAS_PREFIX):
                aliases[key[len(DG_ALIAS_PREFIX) :].lower()] = value
        at += 2 if tokens[at] in DG_GIT_VALUE_FLAGS else 1
    rest = tokens[at:]
    value = aliases.get(rest[0].lower()) if rest else None
    return rest if value is None else [*dg_alias_words(value), *rest[1:]]


def dg_restores_files(args: list[str]) -> bool:
    staged = any(arg in {"--staged", "-S"} for arg in args)
    return not staged or any(arg in {"--worktree", "-W"} for arg in args)


DG_TESTS: dict[str, Callable[[list[str]], bool]] = {
    "checkout": lambda args: "--" in args,
    "restore": dg_restores_files,
    "stash": lambda args: not args or args[0] not in DG_STASH_READS,
    "reset": lambda args: "--hard" in args,
    "clean": lambda args: not any(arg == "--dry-run" or DG_CLEAN_DRY.match(arg) for arg in args),
}
DG_RULES = {name: DG_TESTS[name] for name in RULES["discard"]["subcommands"]}


def dg_forces(words: list[str]) -> bool:
    return (
        bool(words)
        and words[0] == "push"
        and any(
            arg in DG_FORCE
            or arg.startswith("--force-with-lease=")
            or (arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:])
            or (arg.startswith("+") and len(arg) > 1)
            for arg in words[1:]
        )
    )


def dg_force_pushing(command: str) -> list[str]:
    found = []
    for segment in split_pipeline_segments(strip_heredocs(command)):
        tokens = segment_tokens(segment)
        while tokens and DG_ASSIGNMENT.match(tokens[0]):
            tokens = tokens[1:]
        if tokens and Path(tokens[0]).name == "git" and dg_forces(dg_git_words(tokens)):
            found.append(segment.strip())
    return found


def dg_discards(words: list[str]) -> bool:
    rule = DG_RULES.get(words[0]) if words else None
    return bool(rule and rule(words[1:]))


def dg_given(stamp: str) -> datetime | None:
    try:
        return datetime.fromisoformat(
            stamp if stamp.count(":") == 2 else stamp.replace("Z", ":00Z")
        )
    except ValueError:
        return None


def dg_wrong_date(segment: str) -> str:
    if "BASICLY_APPROVAL=" not in flat(segment):
        return ""
    assigned = takewhile(DG_ASSIGNMENT.match, segment_tokens(segment))
    stamps = [match[2] for match in map(DG_APPROVAL.match, assigned) if match]
    wrong = [stamp for stamp in stamps if dg_given(stamp) is None]
    return f"the approval date {wrong[0]} does not exist; " if wrong else ""


def dg_approval_of(tokens: list[str], now: datetime) -> str | None:
    for token in tokens:
        match = DG_APPROVAL.match(token)
        if match is None:
            continue
        given = dg_given(match[2])
        if given is None:
            return None
        if timedelta(minutes=-5) <= now - given <= DG_APPROVAL_AGE:
            return f"{match[1]}@{match[2]}"
    return None


def dg_discarding(
    command: str, now: datetime | None = None
) -> list[tuple[str, str | None, list[str]]]:
    found = []
    moment = now or datetime.now(UTC)
    for segment in split_pipeline_segments(strip_heredocs(command)):
        tokens = segment_tokens(segment)
        assigned = []
        while tokens and DG_ASSIGNMENT.match(tokens[0]):
            assigned.append(tokens[0])
            tokens = tokens[1:]
        words = dg_git_words(tokens) if tokens and Path(tokens[0]).name == "git" else []
        if dg_discards(words):
            found.append((segment.strip(), dg_approval_of(assigned, moment), words))
    return found


def dg_log(cwd: str, approval: str, command: str) -> bool:
    for folder in [Path(cwd), *Path(cwd).parents]:
        usage = folder / ".basicly" / "usage"
        if (folder / ".basicly").is_dir():
            usage.mkdir(exist_ok=True)
            entry = {
                "at": datetime.now(UTC).isoformat(),
                "approval": approval,
                "command": command,
            }
            with (usage / "approvals.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(entry) + "\n")
            return True
    return False


def dg_command(payload: dict) -> str | None:
    if str(payload.get("tool_name", "")).lower() != "bash":
        return None
    args = payload.get("tool_input") or {}
    command = args.get("command") if isinstance(args, dict) else None
    return command if isinstance(command, str) else None


def discard_guard_could_fire(payload: dict) -> bool:
    command = dg_command(payload)
    return command is not None and "git" in flat(command)


def discard_guard(payload: dict) -> Outcome | None:
    command = dg_command(payload)
    if command is None:
        return None
    if nested := nesting_refusal(command):
        return nested
    forced = dg_force_pushing(command)
    found = dg_discarding(command)
    refused = [(segment, words) for segment, approval, words in found if approval is None]
    if forced or refused:
        shown, words = refused[0] if refused else ("", [])
        advice = DG_STASH_ADVICE if words[:1] == ["stash"] else DG_ADVICE
        advice = dg_wrong_date(shown) + advice
        shown, advice = (forced[0], DG_FORCE_ADVICE) if forced else (shown, advice)
        return refuse(f"discard-guard: refusing {shown!r}: {advice}")
    cwd = str(payload.get("cwd") or ".")
    for segment, approval, _words in found:
        if approval is not None and not dg_log(cwd, approval, segment):
            return refuse("discard-guard: cannot log the approval; no .basicly folder")
    return None
