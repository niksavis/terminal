from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from orch_lessons.log import RefusedError

from orch_state import relay_guard, store

OVERSEER = "Overseer"
ROLE = "overseer"
NAMES = (relay_guard.ORCHESTRATOR, OVERSEER)
SEAT = "overseer.json"
LOCK = "overseer.lock"
STOPS = "overseer-stops.jsonl"
RENEW = timedelta(minutes=15)
COLD_MARGIN = timedelta(minutes=15)
WAIT = timedelta(minutes=10)
POLL_S = 5.0
LOCK_TRIES = 100
LOCK_PAUSE_S = 0.05
LOCK_STALE_S = 30.0
RULES = Path(".basicly-local") / "overseer" / "rules.md"
CADENCE = re.compile(r"^(?P<count>\d+)\s*(?P<unit>[mh])$")
FIELD = re.compile(r"^(?P<key>[a-z_]+):\s*(?P<value>.*?)\s*$", re.MULTILINE)
START_LINE = "orch start --vendor claude --role overseer --name Overseer"
WAKE = "orch overseer: stop_request"
TICK = "orch overseer: cadence tick"
HANDOVER = re.compile(r"^[a-z][a-z0-9]*-[a-z0-9]+(?:\.\d+)*#ev-[0-9a-f]+$")

Alive = Callable[[int, int], bool | None]
Sleep = Callable[[float], None]


@dataclass(frozen=True)
class Place:
    alive: Alive
    here: str


def canonical(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    return next((n for n in NAMES if n.casefold() == name.strip().casefold()), None)


def reserved(name: object) -> bool:
    return canonical(name) is not None


def when(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def seat(root: Path) -> dict[str, object]:
    return store.read(root / SEAT)


def _put(root: Path, value: dict[str, object]) -> None:
    path = root / SEAT
    temp = path.with_name(f".{SEAT}.tmp")
    temp.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    temp.replace(path)


@contextlib.contextmanager
def locked(root: Path, pause: Sleep = time.sleep) -> Iterator[None]:
    path = root / LOCK
    for _ in range(LOCK_TRIES):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - path.stat().st_mtime > LOCK_STALE_S:
                    path.unlink()
            pause(LOCK_PAUSE_S)
            continue
        os.close(handle)
        try:
            yield
        finally:
            path.unlink(missing_ok=True)
        return
    raise RefusedError(
        f"the Overseer seat is locked by another call; remove {path} if stale. "
        "Run: orch overseer check"
    )


def live(record: dict[str, object], now: datetime, alive: Alive, here: str) -> bool:
    until = when(record.get("lease_until"))
    if until is None or until <= now:
        return False
    pid, began = record.get("pid"), record.get("pid_start")
    if record.get("host") != here or not isinstance(pid, int) or not isinstance(began, int):
        return True
    return alive(pid, began) is not False


def orchestrators(root: Path, alive: Alive, here: str) -> list[str]:
    found = relay_guard.live_orchestrators(root, alive)
    return [s for s in found if store.read(store.session_path(root, s)).get("host") == here]


def ended(record: dict[str, object]) -> bool:
    return bool(
        record.get("released_at") or record.get("stopped_at") or not record.get("lease_until")
    )


def _short(session: object) -> str:
    return str(session or "?")[:8]


def admit(
    root: Path, session: str, now: datetime, place: Place, process: dict[str, object]
) -> str | None:
    alive, here = place.alive, place.here
    with locked(root):
        current = seat(root)
        mine = current.get("session") == session
        if mine and ended(current):
            when_ended = current.get("released_at") or current.get("stopped_at") or "?"
            return (
                f"Overseer refused: session {_short(session)} was stopped or released at "
                f"{when_ended}; a stopped Overseer does not restart. Run: orch overseer check"
            )
        if not mine and live(current, now, alive, here):
            return (
                f"Overseer refused: Overseer {_short(current.get('session'))} on host "
                f"{current.get('host')} holds the seat until {current.get('lease_until')}; "
                "one Overseer at a time. Run: orch overseer check"
            )
        if not here:
            return (
                "Overseer refused: this machine has no machine id to bind the seat to. "
                "Run: orch overseer check"
            )
        parents = orchestrators(root, alive, here)
        if len(parents) != 1:
            return (
                f"Overseer refused: {len(parents)} live Orchestrator session(s) on host {here}; "
                "an Overseer starts only under exactly one. Run: orch overseer check"
            )
        stamp = now.isoformat(timespec="seconds")
        _put(
            root,
            {
                "v": store.FORMAT,
                "session": session,
                "name": OVERSEER,
                "host": here,
                "parent_session": parents[0],
                "admitted_at": current.get("admitted_at") if mine else stamp,
                "lease_until": (now + RENEW).isoformat(timespec="seconds"),
                **process,
            },
        )
    return None


def renew(root: Path, session: str, now: datetime, span: timedelta = RENEW) -> str | None:
    with locked(root):
        current = seat(root)
        until = when(current.get("lease_until"))
        if current.get("session") != session or until is None:
            return (
                f"Overseer refused: session {_short(session)} holds no Overseer seat; "
                "it was stopped or never admitted. Run: orch overseer check"
            )
        longest = max(until, now + span)
        _put(root, {**current, "lease_until": longest.isoformat(timespec="seconds")})
    return None


def _stop_line(root: Path, entry: dict[str, object]) -> None:
    with (root / STOPS).open("a", encoding="utf-8") as out:
        out.write(json.dumps(entry, sort_keys=True) + "\n")


def clear(root: Path, now: datetime, reason: str, **extra: object) -> dict[str, object]:
    with locked(root):
        current = seat(root)
        _put(root, {**current, "lease_until": "", "stopped_at": now.isoformat(timespec="seconds")})
    entry = {
        "at": now.isoformat(timespec="seconds"),
        "kind": "stop_the_line",
        "reason": reason,
        "session": current.get("session"),
        "parent_session": current.get("parent_session"),
        **extra,
    }
    _stop_line(root, entry)
    return entry


def _parent_live(root: Path, record: dict[str, object], alive: Alive) -> bool:
    return record.get("parent_session") in relay_guard.live_orchestrators(root, alive)


def check(root: Path, now: datetime, alive: Alive, here: str) -> str:
    current = seat(root)
    if not live(current, now, alive, here):
        return f"no Overseer is live; start one with: {START_LINE}"
    who = _short(current.get("session"))
    parent = _short(current.get("parent_session"))
    if not _parent_live(root, current, alive):
        clear(root, now, "parent Orchestrator not live")
        return (
            f"Overseer {who} stopped: its parent Orchestrator {parent} is not live; "
            f"stop_the_line written to {STOPS}; start a new one with: {START_LINE}"
        )
    asked_at = when(current.get("stop_request"))
    if asked_at is not None and now - asked_at >= WAIT:
        clear(root, now, "stop_request unread", stop_request=current.get("stop_request"))
        return (
            f"Overseer {who} stopped: its stop_request of {current['stop_request']} stayed unread "
            f"for {WAIT}; stop_the_line written to {STOPS}; start a new one with: {START_LINE}"
        )
    asked = f", stop requested at {current['stop_request']}" if current.get("stop_request") else ""
    return (
        f"one Overseer is live: session {who}, parent {parent}, host {current.get('host')}, "
        f"lease until {current.get('lease_until')}{asked}"
    )


def _gone(record: dict[str, object], alive: Alive) -> bool:
    pid, began = record.get("pid"), record.get("pid_start")
    return isinstance(pid, int) and isinstance(began, int) and alive(pid, began) is False


def stop(
    root: Path,
    args: argparse.Namespace,
    clock: store.Clock,
    place: Place,
    pause: Sleep = time.sleep,
) -> str:
    alive, here = place.alive, place.here
    now = clock()
    current = seat(root)
    who = _short(current.get("session"))
    if not live(current, now, alive, here):
        return "no Overseer is live; nothing to stop"
    if args.force:
        if _parent_live(root, current, alive):
            raise RefusedError(
                f"orch overseer stop --force is only for an Overseer whose parent is not live; "
                f"the parent of {who} is live. Run: orch overseer stop --wait"
            )
        clear(root, now, "forced stop, parent not live")
        return f"Overseer {who} lease cleared; stop_the_line written to {STOPS}"
    with locked(root):
        _put(root, {**seat(root), "stop_request": now.isoformat(timespec="seconds")})
    head = (
        f"stop_request written for Overseer {who}; wake it with the text {WAKE!r} "
        "(SendMessage in Claude, kit mail elsewhere)"
    )
    if not args.wait:
        return head
    deadline = now + WAIT
    while True:
        found = seat(root)
        if found.get("session") != current.get("session") or not found.get("lease_until"):
            handover = found.get("handover") or "not given"
            return f"{head}\nOverseer {who} released its seat; handover {handover}"
        if _gone(found, alive):
            clear(root, clock(), "exited without release", handover="missing")
            return f"{head}\nOverseer {who} exited without release; lease cleared, handover missing"
        if clock() >= deadline:
            raise RefusedError(
                f"Overseer {who} is still live {WAIT} after stop_request; "
                "ask it for its handover, then run orch overseer stop --wait again"
            )
        pause(POLL_S)


def _own(root: Path, environ: dict[str, str]) -> str:
    session = relay_guard.caller(environ)
    if not session or seat(root).get("session") != session:
        raise RefusedError(
            "only the session that holds the Overseer seat runs this; "
            "see who holds it with: orch overseer check"
        )
    return session


def rules_value(root: Path, key: str) -> str:
    try:
        text = (root.parent / RULES).read_text(encoding="utf-8")
    except OSError:
        return ""
    head = text.split("---", 2)[1] if text.startswith("---") and text.count("---") >= 2 else ""
    found = {m["key"]: m["value"].strip("\"'") for m in FIELD.finditer(head)}
    return found.get(key, "")


def cadence(root: Path) -> timedelta:
    path = root.parent / RULES
    found = CADENCE.match(rules_value(root, "cadence"))
    if found is None or int(found["count"]) == 0:
        raise RefusedError(
            f"{path} has no cadence in its front matter; add a line such as cadence: 2h"
        )
    count = int(found["count"])
    return timedelta(hours=count) if found["unit"] == "h" else timedelta(minutes=count)


def wake_step(wake: datetime, zone: tzinfo | None = None) -> str:
    local = wake.astimezone(zone)
    cron = f"{local.minute} {local.hour} {local.day} {local.month} *"
    return (
        f"Arm the wake now, in this turn: CronCreate with cron {cron!r} (local time "
        f"{local:%H:%M %Z}), recurring false, prompt {TICK!r}"
    )


def sleep(root: Path, environ: dict[str, str], now: datetime, zone: tzinfo | None = None) -> str:
    session = _own(root, environ)
    tick = cadence(root)
    refused = renew(root, session, now, tick + COLD_MARGIN)
    if refused:
        raise RefusedError(refused)
    until = seat(root).get("lease_until")
    wake = now + tick
    return (
        f"Overseer lease until {until}\nWake at {wake.isoformat(timespec='seconds')}\n"
        f"{wake_step(wake, zone)}"
    )


def release(root: Path, environ: dict[str, str], now: datetime, handover: str) -> str:
    _own(root, environ)
    if not HANDOVER.match(handover):
        raise RefusedError(
            f"orch overseer release needs --handover RECORD#ev-ID, the event id of the handover "
            f"comment on your own record, not {handover!r}; write the handover and send your done "
            "message to the Orchestrator first, because the seat hook refuses every call after "
            "the release"
        )
    with locked(root):
        stamp = now.isoformat(timespec="seconds")
        _put(root, {**seat(root), "lease_until": "", "released_at": stamp, "handover": handover})
    return f"Overseer seat released; handover {handover}. End the session now."


def require_stopped(root: Path | None, now: datetime, alive: Alive, here: str) -> None:
    if root is None:
        return
    current = seat(root)
    if live(current, now, alive, here):
        raise RefusedError(
            f"orch lessons end-session refuses: Overseer {_short(current.get('session'))} "
            f"holds a live lease until {current.get('lease_until')}. "
            "Run: orch overseer stop --wait"
        )


def add_parser(groups: argparse._SubParsersAction) -> None:
    over = groups.add_parser("overseer").add_subparsers(dest="action", required=True)
    over.add_parser("check")
    halt = over.add_parser("stop")
    halt.add_argument("--wait", action="store_true")
    halt.add_argument("--force", action="store_true")
    over.add_parser("sleep")
    over.add_parser("release").add_argument("--handover", default="")


def run(
    args: argparse.Namespace,
    root: Path,
    environ: dict[str, str],
    clock: store.Clock,
    alive: Alive = store.alive,
) -> str:
    here = store.host()
    if args.action == "check":
        return check(root, clock(), alive, here)
    if args.action == "stop":
        return stop(root, args, clock, Place(alive, here))
    if args.action == "sleep":
        return sleep(root, environ, clock())
    return release(root, environ, clock(), args.handover)
