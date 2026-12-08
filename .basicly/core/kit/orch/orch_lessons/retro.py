from __future__ import annotations

import argparse
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from orch_relay import record
from orch_state import relay_guard, start_steps, store

from orch_lessons import log
from orch_lessons.log import RefusedError

PREFIX = "[retro "
LABEL = "orchestration-kit"
LIMIT = 4096
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
USAGE = (
    "orch retro add --repo NAME --improvements ID,ID --refusals N [--record ID] [--for-session S]"
)
LOCKED = (
    "orch {group} refuses: the previous Orchestrator session {short} has no retro event on "
    "{record}; run: orch retro add --record {record} --for-session {session} --repo NAME "
    "--improvements ID,ID --refusals N"
)
NO_RETRO = (
    "this Orchestrator session has no retro event on {record}; run: orch retro add "
    "--record {record} --repo NAME --improvements ID,ID --refusals N, "
    "then orch lessons end-session again"
)

Show = Callable[[str], dict[str, object] | None]


def add_parser(groups: argparse._SubParsersAction) -> None:
    retro = groups.add_parser("retro").add_subparsers(dest="action", required=True)
    add = retro.add_parser("add")
    add.add_argument("--record", help="default: the orchestration record")
    add.add_argument("--repo", required=True, help="the workspace project that holds the ids")
    add.add_argument("--improvements", required=True, help="record ids, comma separated")
    add.add_argument("--refusals", type=int, required=True)
    add.add_argument("--for-session", default="", help="a previous Orchestrator session")


def ids(text: str) -> list[str]:
    found = [part.strip() for part in text.split(",") if part.strip()]
    if not found:
        raise RefusedError(f"--improvements names no record id; run: {USAGE}")
    for name in found:
        if not RECORD_ID.fullmatch(name):
            raise RefusedError(f"--improvements: {name!r} is not a record id; run: {USAGE}")
    return list(dict.fromkeys(found))


def _why_not(shown: dict[str, object] | None, started: datetime, before: datetime | None) -> str:
    if not shown:
        return "no such record"
    fields = shown.get("fields")
    labels = fields.get("labels") if isinstance(fields, dict) else None
    if not isinstance(labels, list) or LABEL not in labels:
        return f"it has no label {LABEL}"
    dates = shown.get("dates")
    created = start_steps.when(dates.get("created")) if isinstance(dates, dict) else None
    if created is None or created < started:
        return "it was created before this session started"
    if before is not None and created >= before:
        return "it was created after the calling session started"
    return ""


def check_ids(
    names: list[str], show: Show, started: datetime, before: datetime | None = None
) -> None:
    for name in names:
        if why := _why_not(show(name), started, before):
            raise RefusedError(
                f"orch retro add refuses {name}: {why}; name improvement records of this "
                f"session that carry the label {LABEL}"
            )


def text(stamp: str, session_line: str, repo: str, names: list[str], refusals: int) -> str:
    return "\n".join([
        f"{PREFIX}{stamp}] Orchestrator retrospective.",
        session_line,
        f"Improvements: {repo}: {', '.join(names)}",
        f"Refusals: {refusals}",
    ])


def has_retro(comments: list[str], session_line: str, started: datetime) -> bool:
    for comment in comments:
        lines = comment.splitlines()
        if not lines or not lines[0].startswith(PREFIX) or session_line not in lines:
            continue
        stamped = start_steps.when(lines[0][len(PREFIX) :].partition("]")[0])
        if stamped is not None and stamped >= started:
            return True
    return False


def _orchestrator(
    cwd: Path, environ: dict[str, str]
) -> tuple[str, datetime, datetime | None] | None:
    root = store.find(cwd, environ)
    session = relay_guard.caller(environ)
    if root is None or not session:
        return None
    found = store.read(store.session_path(root, session))
    if not relay_guard.reserved(found.get("name")):
        return None
    own = start_steps.last_run(root, session)
    if own is None:
        raise RefusedError(
            "this Orchestrator session has no start time in the orch store; run orch brief "
            "from its SessionStart hook first"
        )
    return relay_guard.SESSION_LINE.format(short=session[:8]), own.start, own.end


def _predecessor(
    cwd: Path, environ: dict[str, str], name: str, caller: datetime
) -> tuple[str, datetime, datetime]:
    root = store.find(cwd, environ)
    found = store.read(store.session_path(root, name)) if root is not None else {}
    if not relay_guard.reserved(found.get("name")):
        raise RefusedError(f"--for-session {name}: no Orchestrator session of that id in the store")
    if root is not None and name in relay_guard.live_orchestrators(root):
        raise RefusedError(f"--for-session {name}: that session is live; it writes its own retro")
    run = start_steps.last_run(root, name, caller) if root is not None else None
    if run is None:
        raise RefusedError(f"--for-session {name}: it did not start before this session")
    ended = run.end if run.end is not None else caller
    return relay_guard.SESSION_LINE.format(short=name[:8]), run.start, ended


def _project(workspace: Path, name: str) -> Path:
    if not NAME.fullmatch(name):
        raise RefusedError(f"--repo {name!r} is not a project name; run: {USAGE}")
    root = workspace if name == workspace.name else workspace / name
    if not (root / ".git").exists():
        raise RefusedError(f"--repo {name}: {root} is not a git repository of the workspace")
    return root


def shower(tracker: record.Tracker) -> Show:
    def show(name: str) -> dict[str, object] | None:
        try:
            return tracker.show(name)
        except RefusedError as refused:
            if record.NO_RECORD in str(refused):
                return None
            raise

    return show


def run(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    if args.refusals < 0:
        raise RefusedError(f"--refusals is a count, 0 or more; run: {USAGE}")
    session_line = relay_guard.check("retro", cwd, environ)
    found = _orchestrator(cwd, environ)
    if found is None:
        raise RefusedError("orch retro add runs only in the session named Orchestrator")
    _, started, before = found
    if args.for_session:
        session_line, started, before = _predecessor(cwd, environ, args.for_session, started)
    workspace = log.repo_root(cwd)
    names = ids(args.improvements)
    check_ids(names, shower(record.Tracker(_project(workspace, args.repo))), started, before)
    tracker = record.Tracker(workspace)
    target = args.record or record.find(tracker)
    stamp = log.utc_now().isoformat(timespec="seconds")
    comment = text(stamp, session_line, args.repo, names, args.refusals)
    if len(comment.encode("utf-8")) > LIMIT:
        raise RefusedError(
            f"the retro comment is over the tracker limit of {LIMIT} bytes; "
            "name fewer improvements in one retro"
        )
    log.check_text(log.scanner(workspace), [comment])
    tracker.comment(target, comment)
    print(comment)
    return 0


def require(
    cwd: Path, environ: dict[str, str], named: str | None, tracker: record.Tracker | None = None
) -> None:
    found = _orchestrator(cwd, environ)
    if found is None:
        return
    session_line, started, _ = found
    tracker = tracker or record.Tracker(log.repo_root(cwd))
    target = named or record.find(tracker)
    if not has_retro(tracker.comments(target), session_line, started):
        raise RefusedError(NO_RETRO.format(record=target))


def lock(
    group: str, cwd: Path, environ: dict[str, str], tracker: record.Tracker | None = None
) -> None:
    if group not in start_steps.GATED:
        return
    root = store.find(cwd, environ)
    session = relay_guard.caller(environ)
    if root is None or not session:
        return
    own = store.read(store.session_path(root, session))
    if not relay_guard.reserved(own.get("name")):
        return
    found = start_steps.previous(root, session)
    if found is None:
        return
    run, _ = found
    name = run.session
    checked = start_steps.checked_key(run)
    if own.get(start_steps.RETRO_CHECKED) == checked:
        return
    tracker = tracker or record.Tracker(log.repo_root(cwd))
    target = record.find(tracker)
    line = relay_guard.SESSION_LINE.format(short=name[:8])
    if not has_retro(tracker.comments(target), line, run.start):
        raise RefusedError(LOCKED.format(group=group, short=name[:8], record=target, session=name))
    store.save(root, session, {start_steps.RETRO_CHECKED: checked}, store.utc_now)
