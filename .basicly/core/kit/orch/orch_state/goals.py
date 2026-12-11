from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import runner
from orch_lessons import log
from orch_lessons.log import RefusedError
from orch_relay import record

from orch_state import relay_guard, store

ADAPTER = Path("bin") / "confirm"
TIMEOUT = 30
LIMIT = 4096
TEXT_MAX = 600
REPLY_KEYS = frozenset({"state", "digest", "source", "at", "words"})
STATES = ("confirmed", "pending", "refused")
TOOLS = frozenset({"gh", "git", "basicly"})
BANNED = frozenset({"true", "echo"})
SHELL = re.compile(r"[;&|<>`$()\\]")
CONTROL = re.compile("[\x00-\x1f\x7f\x85\u2028\u2029]")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
HEAD = re.compile(
    r"\[goal (?P<day>\d{4}-\d{2}-\d{2}) (?P<repo>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?: replaces (?P<replaces>\S+))?\]"
)
PENDING = 2
TASK_MAX = 200
PREFIX = 12
USAGE = "orch goal set --repo NAME --goal TEXT --proof COMMAND [--replace]"
NO_SOURCE = (
    "orch goal set refuses: no confirmation source at {adapter}. The owner confirms each "
    "daily goal through a confirmation source, an executable the workspace installs there; "
    "the kit ships none. Install one, such as the handily board adapter, then run: {usage}"
)

Call = Callable[[list[str], float], runner.Done]


@dataclass(frozen=True)
class Goal:
    day: str
    repo: str
    text: str
    proof: str
    event: str
    replaces: str


class PendingError(RefusedError):
    pass


@dataclass(frozen=True)
class Entry:
    day: str
    repo: str
    goal: str
    proof: str
    sign: str
    replaces: str


@dataclass(frozen=True)
class Prepared:
    adapter: Path
    tracker: record.Tracker
    target: str
    entry: Entry


def add_parser(groups: argparse._SubParsersAction) -> None:
    goal = groups.add_parser("goal").add_subparsers(dest="action", required=True)
    put = goal.add_parser("set")
    put.add_argument("--repo", required=True, help="the workspace project the goal is for")
    put.add_argument("--goal", required=True, help="the goal of today, one line")
    put.add_argument("--proof", required=True, help="a gh, git or basicly command on the repo")
    put.add_argument("--replace", action="store_true", help="replace today's goal of the repo")
    check = goal.add_parser("check")
    check.add_argument("--repo", required=True, help="the workspace project the goal is for")
    check.add_argument("--goal", required=True, help="the goal of today, one line")
    check.add_argument("--proof", required=True, help="a gh, git or basicly command on the repo")
    check.add_argument("--replace", action="store_true", help="check a replacement of today's goal")


def _line(flag: str, text: str) -> str:
    flat = text.strip()
    if not flat or CONTROL.search(flat) or len(flat) > TEXT_MAX:
        raise RefusedError(
            f"{flag} needs one line of 1 to {TEXT_MAX} characters with no control "
            f"characters; run: {USAGE}"
        )
    return flat


def _names(argument: str, repo: str) -> bool:
    value = argument.partition("=")[2] if argument.startswith("-") else argument
    return value.rstrip("/") == repo or value.rstrip("/").endswith("/" + repo)


def _absolute(argument: str) -> bool:
    value = argument.partition("=")[2] if argument.startswith("-") else argument
    return value.startswith(("/", "~", "\\")) or bool(re.match("[A-Za-z]:", value))


def check_proof(proof: str, repo: str) -> str:
    flat = _line("--proof", proof)
    if SHELL.search(flat):
        raise RefusedError(
            "--proof holds a shell operator or a substitution; give one gh, git or basicly "
            f"command, run as an argument list; run: {USAGE}"
        )
    try:
        argv = shlex.split(flat)
    except ValueError as broken:
        raise RefusedError(
            f"--proof does not parse as a command ({broken}); run: {USAGE}"
        ) from None
    tool = Path(argv[0]).name if argv else ""
    if tool in BANNED:
        raise RefusedError(f"--proof starts with {tool}, which proves nothing; run: {USAGE}")
    if tool not in TOOLS:
        raise RefusedError(
            f"--proof runs {tool or 'nothing'}; a goal proof runs gh, git or basicly; run: {USAGE}"
        )
    if any(_absolute(part) for part in argv):
        raise RefusedError(
            "--proof names an absolute path; the tracker redacts machine paths, so the stored "
            f"proof would differ from the confirmed one; name the project instead, as git -C {repo}"
        )
    if not any(_names(part, repo) for part in argv[1:]):
        raise RefusedError(
            f"--proof does not name the repository {repo}; pass it as an argument, such as "
            f"git -C {repo} ..., gh ... --repo OWNER/{repo} or basicly ... {repo}"
        )
    return flat


def digest(repo: str, day: str, goal: str, proof: str, replaces: str = "") -> str:
    shown = json.dumps([repo, day, goal, proof, replaces])
    return hashlib.sha256(shown.encode("utf-8")).hexdigest()


def _field(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or CONTROL.search(value):
        raise RefusedError(
            f"the confirmation source answered no usable {key}; it must be one line of text"
        )
    return value.strip()[:TEXT_MAX]


def read_reply(done: runner.Done, expected: str) -> tuple[str, str, str]:
    if done.code != 0:
        raise RefusedError(
            f"the confirmation source exited {done.code}: {done.err.strip()[:TEXT_MAX]}; "
            "no goal was written"
        )
    try:
        data = json.loads(done.out)
    except ValueError:
        data = None
    if not isinstance(data, dict) or set(data) != REPLY_KEYS:
        raise RefusedError(
            "the confirmation source answered no JSON object with exactly the keys "
            + ", ".join(sorted(REPLY_KEYS))
            + "; no goal was written"
        )
    state = data["state"]
    if state not in STATES:
        raise RefusedError(f"the confirmation source answered the state {state!r}; no goal written")
    if state == "pending":
        raise PendingError(
            "the owner has not confirmed this goal yet; no goal was written. Run the same "
            "command again after the owner confirms it on the board"
        )
    if state == "refused":
        raise RefusedError("the owner refused this goal; no goal was written")
    if data["digest"] != expected:
        raise RefusedError(
            "the confirmation source confirmed another goal text (the digest differs); "
            "no goal was written"
        )
    at = _field(data, "at")
    try:
        datetime.fromisoformat(at)
    except ValueError:
        raise RefusedError(f"the confirmation source answered the time {at!r}") from None
    return _field(data, "source"), at, _field(data, "words")


def parse(note: dict[str, object]) -> Goal | None:
    text = note.get("text")
    lines = text.split("\n") if isinstance(text, str) else []
    head = HEAD.fullmatch(lines[0]) if lines else None
    if head is None:
        return None
    fields: dict[str, str] = {}
    for line in lines[1:]:
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    return Goal(
        head["day"],
        head["repo"],
        fields.get("Goal", ""),
        fields.get("Proof", ""),
        str(note.get("id", "")),
        head["replaces"] or "",
    )


def of_day(notes: Sequence[dict[str, object]], day: str) -> list[Goal]:
    current: dict[str, Goal] = {}
    for note in notes:
        found = parse(note)
        if found is not None and found.day == day:
            current[found.repo] = found
    return list(current.values())


def brief_lines(notes: Sequence[dict[str, object]], day: str) -> list[str]:
    return [
        f"- {goal.repo}: {goal.text} | proof: {goal.proof} | state: set"
        for goal in of_day(notes, day)
    ]


def text(entry: Entry, reply: tuple[str, str, str]) -> str:
    source, at, words = reply
    tail = f" replaces {entry.replaces}" if entry.replaces else ""
    return "\n".join([
        f"[goal {entry.day} {entry.repo}{tail}]",
        f"Goal: {entry.goal}",
        f"Proof: {entry.proof}",
        f"Digest: {entry.sign}",
        f"Confirmed: {source} at {at}",
        f"Words: {words}",
    ])


def project_root(workspace: Path, name: str) -> Path:
    return workspace if name == workspace.name else workspace / name


def check_repo(workspace: Path, name: str, usage: str = USAGE) -> str:
    if not NAME.fullmatch(name):
        raise RefusedError(f"--repo {name!r} is not a project name; run: {usage}")
    if not (project_root(workspace, name) / ".git").exists():
        raise RefusedError(f"--repo {name}: it is not a git repository of the workspace")
    return name


def _replaced(found: list[Goal], repo: str, replace: bool) -> str:
    held = next((goal for goal in found if goal.repo == repo), None)
    if held is not None and not replace:
        raise RefusedError(
            f"orch goal set refuses: {repo} has a goal of today ({held.event}); one goal per "
            "repository per day. To change it, run the command with --replace; the owner "
            "confirms the new text"
        )
    if held is None and replace:
        raise RefusedError(f"--replace: {repo} has no goal of today to replace; run: {USAGE}")
    return held.event if held is not None else ""


def prepare(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> Prepared:
    relay_guard.check("goal", cwd, environ)
    root = store.find(cwd, environ)
    adapter = (root if root is not None else Path(".orchestrator")) / ADAPTER
    if root is None or not adapter.is_file():
        raise RefusedError(NO_SOURCE.format(adapter=adapter, usage=USAGE))
    workspace = log.repo_root(cwd)
    repo = check_repo(workspace, args.repo)
    goal = _line("--goal", args.goal)
    proof = check_proof(args.proof, repo)
    day = log.utc_now().date().isoformat()
    tracker = record.Tracker(workspace)
    target = record.find(tracker)
    replaces = _replaced(of_day(tracker.notes(target), day), repo, args.replace)
    sign = digest(repo, day, goal, proof, replaces)
    return Prepared(adapter, tracker, target, Entry(day, repo, goal, proof, sign, replaces))


def board_task(entry: Entry) -> tuple[str, str]:
    title = f"Goal {entry.day} {entry.repo} [{entry.sign[:PREFIX]}]: {entry.goal}"
    why = f"Confirms the {entry.repo} goal for {entry.day}; proof: {entry.proof}"
    return title[:TASK_MAX], why[:TASK_MAX]


def check_goal(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> str:
    entry = prepare(args, cwd, environ).entry
    tail = f" replaces {entry.replaces}" if entry.replaces else ""
    title, why = board_task(entry)
    return "\n".join([
        f"goal check passed for {entry.repo} on {entry.day}{tail}; no goal was written",
        f"Digest: {entry.sign}",
        f"next: add the board task for the owner: title: {title}",
        f"why: {why}",
        f"then, after the owner confirms it: {USAGE}",
    ])


def set_goal(args: argparse.Namespace, cwd: Path, environ: dict[str, str], call: Call) -> str:
    ready = prepare(args, cwd, environ)
    entry = ready.entry
    argv = [str(ready.adapter), "goal", "--repo", entry.repo, "--day", entry.day]
    argv += ["--goal", entry.goal, "--proof", entry.proof]
    argv += ["--replaces", entry.replaces] if entry.replaces else []
    try:
        reply = read_reply(call([*argv, "--digest", entry.sign], TIMEOUT), entry.sign)
    except PendingError as pending:
        title, _ = board_task(entry)
        raise PendingError(
            f"{pending}. The confirmation source found no confirmed board task whose title "
            f"holds [{entry.sign[:PREFIX]}] and names {entry.repo}; add the board task with "
            f"the title: {title}"
        ) from None
    comment = text(entry, reply)
    if len(comment.encode("utf-8")) > LIMIT:
        raise RefusedError(f"the goal event is over the tracker limit of {LIMIT} bytes")
    log.check_text(log.scanner(log.repo_root(cwd)), [comment])
    ready.tracker.comment(ready.target, comment)
    return comment


def run(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    if args.action == "check":
        print(check_goal(args, cwd, environ))
        return 0
    try:
        print(set_goal(args, cwd, environ, runner.bounded))
    except PendingError as pending:
        print(f"orch: {pending}", file=sys.stderr)
        return PENDING
    return 0
