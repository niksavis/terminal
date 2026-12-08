from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from pathlib import Path

from orch_lessons import log
from orch_lessons.log import RefusedError
from orch_relay import record

from orch_state import goals

PURPOSES = ("repair", "stop")
DAILY = 3
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
HEAD = re.compile(
    r"\[exempt (?P<day>\d{4}-\d{2}-\d{2}) (?P<repo>[A-Za-z0-9][A-Za-z0-9._-]*) "
    r"(?P<purpose>repair|stop) (?P<record>[A-Za-z0-9][A-Za-z0-9._-]*)\]"
)
SET_GOAL = "orch goal set --repo {repo} --goal TEXT --proof COMMAND"
NO_GOAL = (
    "{command} refuses {repo}: it has no goal of today. The owner confirms a goal first: "
    + SET_GOAL
    + ". Only the repair of a red CI run or a stop order passes without one: add "
    "--purpose repair|stop --purpose-record ID, at most {daily} times a day"
)
NO_REPO = (
    "{command} refuses: name the project with --repo NAME; it must have a goal of today "
    "(" + SET_GOAL.format(repo="NAME") + ")"
)


def add_flags(parser: argparse.ArgumentParser, required: bool) -> None:
    parser.add_argument(
        "--repo", required=required, help="the workspace project; it needs a goal of today"
    )
    parser.add_argument(
        "--purpose",
        choices=PURPOSES,
        help=f"repair or stop passes with no goal of today, at most {DAILY} times a day",
    )
    parser.add_argument(
        "--purpose-record", default="", help="the open record of the red CI run or stop order"
    )


def _head(note: dict[str, object]) -> re.Match[str] | None:
    text = note.get("text")
    return HEAD.fullmatch(text.split("\n", 1)[0]) if isinstance(text, str) else None


def used(notes: Sequence[dict[str, object]], day: str) -> list[tuple[str, re.Match[str]]]:
    found = [(str(note.get("id", "")), _head(note)) for note in notes]
    return [(event, head) for event, head in found if head is not None and head["day"] == day]


def brief_lines(notes: Sequence[dict[str, object]], day: str) -> list[str]:
    return [
        f"- {head['repo']}: {head['purpose']} for {head['record']} ({event})"
        for event, head in used(notes, day)
    ]


def _open(roots: Sequence[Path], name: str) -> bool:
    for root in roots:
        try:
            shown = record.Tracker(root).show(name)
        except RefusedError:
            continue
        if shown.get("status") in record.ACTIVE:
            return True
    return False


def _exempt(purpose: str | None, named: str, command: str, refusal: str) -> str:
    if purpose is None:
        raise RefusedError(refusal)
    if not RECORD_ID.fullmatch(named):
        raise RefusedError(
            f"{command} refuses --purpose {purpose} without --purpose-record: name the open "
            "record of the red CI run or the stop order, such as --purpose-record app-12"
        )
    return purpose


def check(command: str, args: argparse.Namespace, cwd: Path) -> str:
    return _gate(command, args, cwd, None)


def spend(command: str, args: argparse.Namespace, cwd: Path, refusal: str) -> str:
    return _gate(command, args, cwd, refusal)


def _gate(command: str, args: argparse.Namespace, cwd: Path, refusal: str | None) -> str:
    if not args.repo:
        raise RefusedError(NO_REPO.format(command=command))
    workspace = log.repo_root(cwd)
    repo = goals.check_repo(workspace, args.repo, f"{command} --repo NAME")
    tracker = record.Tracker(workspace)
    target = record.find(tracker)
    notes = tracker.notes(target)
    day = log.utc_now().date().isoformat()
    if refusal is None and any(goal.repo == repo for goal in goals.of_day(notes, day)):
        return ""
    refused = refusal or NO_GOAL.format(command=command, repo=repo, daily=DAILY)
    purpose = _exempt(args.purpose, args.purpose_record.strip(), command, refused)
    spent = used(notes, day)
    if len(spent) >= DAILY:
        events = ", ".join(event for event, _ in spent)
        raise RefusedError(
            f"{command} refuses a fourth exempt use today: {DAILY} were used ({events}). "
            f"The owner confirms a goal of today first: {SET_GOAL.format(repo=repo)}"
        )
    named = args.purpose_record.strip()
    if not _open([goals.project_root(workspace, repo), workspace], named):
        raise RefusedError(
            f"{command} refuses --purpose-record {named}: it is no open record of {repo} "
            "or of the workspace ledger"
        )
    text = "\n".join([
        f"[exempt {day} {repo} {purpose} {named}]",
        f"Command: {command}",
        f"Use: {len(spent) + 1} of {DAILY}",
    ])
    log.check_text(log.scanner(workspace), [text])
    tracker.comment(target, text)
    return text
