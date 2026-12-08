from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from orch_lessons.log import RefusedError

from orch_state import relay_guard, store

BRIEFED = "briefed_at"
STARTED = "started_at"
STARTED_BY = "started_by"
RESTARTED = "restarted_at"
STARTS = "starts.jsonl"
RETRO_REQUIRED = "retro_required"
RETRO_CHECKED = "retro_checked"
GATED = frozenset({"decide", "approve", "send", "report", "start", "void"})
OPEN = (
    "orch status",
    "orch state set",
    "orch record",
    "orch accept",
    "orch brief",
    "ListAgents",
    "the read-only tracker commands",
)
REFUSAL = (
    "orch {group} refuses: this Orchestrator session has not run its start steps. "
    "Run orch brief first; it reads the orchestration record, its newest handover and "
    "the owner items. Open before it: {open}"
)
VOIDED = (
    "orch {group} refuses: a {source} at {started} voided the brief of {briefed}; "
    "run: orch brief. Open before it: {open}"
)
PROMPT_LINE = (
    "Start steps not done in this Orchestrator session: run orch brief before you answer "
    "the owner or relay anything, then read the orchestration rules and set the hourly "
    "flow check. orch decide, approve, send, report and start refuse until orch brief ran."
)


def latest_start(record: dict[str, object]) -> object:
    restarted = record.get(RESTARTED)
    return restarted if isinstance(restarted, str) and restarted else record.get(STARTED)


def briefed(record: dict[str, object]) -> bool:
    done, began = record.get(BRIEFED), latest_start(record)
    if not isinstance(done, str):
        return False
    return not isinstance(began, str) or done >= began


def pending(record: dict[str, object]) -> bool:
    return relay_guard.reserved(record.get("name")) and not briefed(record)


def _caller(cwd: Path, environ: dict[str, str]) -> tuple[Path, str] | None:
    root = store.find(cwd, environ)
    session = relay_guard.caller(environ)
    if root is None or not session:
        return None
    return root, session


def gate(group: str, cwd: Path, environ: dict[str, str]) -> None:
    if group not in GATED:
        return
    found = _caller(cwd, environ)
    if found is None:
        return
    root, session = found
    record = store.read(store.session_path(root, session))
    if not pending(record):
        return
    opened = ", ".join(OPEN)
    if isinstance(record.get(BRIEFED), str):
        source = record.get(STARTED_BY)
        raise RefusedError(
            VOIDED.format(
                group=group,
                source=source if isinstance(source, str) and source else "session start",
                started=latest_start(record),
                briefed=record.get(BRIEFED),
                open=opened,
            )
        )
    raise RefusedError(REFUSAL.format(group=group, open=opened))


def mark(cwd: Path, environ: dict[str, str], clock: store.Clock = store.utc_now) -> None:
    found = _caller(cwd, environ)
    if found is None:
        return
    root, session = found
    if relay_guard.reserved(store.read(store.session_path(root, session)).get("name")):
        store.save(root, session, {BRIEFED: store.stamp(clock), RETRO_REQUIRED: True}, clock)


def when(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def first_start(record: dict[str, object]) -> datetime | None:
    began = when(record.get(STARTED))
    done = when(record.get(BRIEFED))
    if began is None or done is None:
        return began
    return min(began, done)


def last_start(record: dict[str, object]) -> datetime | None:
    return when(latest_start(record))


@dataclass(frozen=True)
class Run:
    session: str
    start: datetime
    end: datetime | None


def log_start(root: Path, session: str, moment: datetime) -> None:
    path = root / STARTS
    line = json.dumps({"at": moment.isoformat(timespec="microseconds"), "session": session})
    try:
        with path.open("a+b") as target:
            size = target.seek(0, 2)
            torn = False
            if size:
                target.seek(size - 1)
                torn = target.read(1) != b"\n"
            target.write((("\n" if torn else "") + line + "\n").encode("utf-8"))
    except OSError as failed:
        sys.stderr.write(f"orch: {STARTS}: start of {session} not logged: {failed.strerror}\n")


def _warn(text: str) -> None:
    sys.stderr.write(f"orch: {STARTS}: {text}; runs fall back to the session records\n")


def _logged(root: Path, named: dict[str, dict[str, object]]) -> list[tuple[datetime, str]]:
    try:
        lines = (root / STARTS).read_text(encoding="utf-8").splitlines()
    except OSError:
        if any(RESTARTED in record for record in named.values()):
            _warn("the start log is missing")
        return []
    found: list[tuple[datetime, str]] = []
    skipped = 0
    for line in lines:
        try:
            entry = json.loads(line) if line.strip() else None
        except ValueError:
            entry = None
        session = entry.get("session") if isinstance(entry, dict) else None
        moment = when(entry.get("at")) if isinstance(entry, dict) else None
        if isinstance(session, str) and moment is not None:
            if session in named:
                found.append((moment, session))
        elif line.strip():
            skipped += 1
    if skipped:
        _warn(f"skipped {skipped} damaged line(s)")
    return found


def runs(root: Path) -> list[Run]:
    folder = root / store.SESSIONS
    named: dict[str, dict[str, object]] = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = store.read(path)
        if relay_guard.reserved(record.get("name")):
            named[path.stem] = record
    points = _logged(root, named)
    seconds = {(m.replace(microsecond=0), s) for m, s in points}
    for session, record in named.items():
        for began in (first_start(record), when(latest_start(record))):
            if began is not None and (began.replace(microsecond=0), session) not in seconds:
                points.append((began, session))
                seconds.add((began.replace(microsecond=0), session))
    blocks: list[Run] = []
    for moment, session in sorted(points, key=lambda point: point[0]):
        if blocks and blocks[-1].session == session:
            continue
        if blocks:
            blocks[-1] = Run(blocks[-1].session, blocks[-1].start, moment)
        blocks.append(Run(session, moment, None))
    return blocks


def last_run(root: Path, session: str, before: datetime | None = None) -> Run | None:
    mine = [r for r in runs(root) if r.session == session and (before is None or r.start < before)]
    return mine[-1] if mine else None


def previous(root: Path, session: str) -> tuple[Run, dict[str, object]] | None:
    blocks = runs(root)
    mine = [n for n, r in enumerate(blocks) if r.session == session]
    if not mine or mine[-1] == 0:
        return None
    run = blocks[mine[-1] - 1]
    record = store.read(store.session_path(root, run.session))
    return (run, record) if record.get(RETRO_REQUIRED) is True else None


def checked_key(run: Run) -> str:
    return f"{run.session}@{run.start.isoformat()}"


def prompt_line(root: Path, session: str) -> str | None:
    return PROMPT_LINE if pending(store.read(store.session_path(root, session))) else None
