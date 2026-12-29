from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pace_plan as plan
import pace_resume
import pace_state
from pace_text import by_week, fit, meaning, when
from pace_windows import CYCLE_APART_S, label

if TYPE_CHECKING:
    from collections.abc import Callable

    from pace_plan import Pace
    from pace_settings import Settings
    from pace_text import Host

PROMPT, TOOL = "UserPromptSubmit", "PostToolUse"
EVENTS = (PROMPT, TOOL)
FOLDER = "sessions"
STEP_S = 60
KEEP_S = 8 * 24 * 3600
WAIT_S = 1.0
STALE_S = 10
AT_WORK_S = 900

Memory = dict[str, Any]


def session(data: bytes) -> tuple[str, str] | None:
    try:
        given = json.loads(data.decode("utf-8"))
    except ValueError, RecursionError:
        return None
    if not isinstance(given, dict) or given.get("agent_id"):
        return None
    name, event = given.get("session_id"), given.get("hook_event_name")
    if not isinstance(name, str) or not name or event not in EVENTS:
        return None
    return name, event


def place(where: Path, host: str, name: str) -> Path:
    digest = hashlib.sha256(name.encode("utf-8", "surrogatepass")).hexdigest()[:32]
    return where / FOLDER / f"{host}-{digest}.json"


def recall(target: Path) -> Memory:
    found = pace_state.load(target)
    return found if isinstance(found, dict) else {}


def waits(memory: Memory, event: str, now: int) -> bool:
    checked = memory.get("checked_at")
    recent = isinstance(checked, int) and 0 <= now - checked < STEP_S
    return event == TOOL and recent


def state(p: Pace, now: int) -> str:
    used = f"{label(p.window.minutes)}: {p.window.used:.1f}% used"
    if p.projected is not None:
        used += f", {p.projected:.1f}% at the reset"
    resets = p.window.resets_at
    return used if resets is None else f"{used}, resets {when(resets, now)}"


def is_new(p: Pace, kept: Memory) -> bool:
    before, resets = kept.get(str(p.window.minutes)), p.window.resets_at
    if not isinstance(before, int):
        return True
    return bool(before and resets) and abs((resets or 0) - before) > CYCLE_APART_S


def guard(host: Host, seen: object, now: int, settings: Settings) -> tuple[list[str], Memory]:
    kept = dict(seen) if isinstance(seen, dict) else {}
    parts = []
    for p in host.paces:
        if not p.long or p.used is None:
            continue
        name = str(p.window.minutes)
        if p.used < settings.weekly_guard:
            kept.pop(name, None)
            continue
        if is_new(p, kept):
            at = f"reached the weekly guard of {settings.weekly_guard:g}%"
            parts.append(f"the {label(p.window.minutes)} window {at} ({state(p, now)})")
        kept[name] = p.window.resets_at or kept.get(name) or 0
    return parts, kept


def shared(host: Host) -> int | None:
    return fit(host) if host.working > 1 else None


def is_order(host: Host, memory: Memory) -> bool:
    if host.decision.advice != (memory.get("advice") or plan.START):
        return True
    if by_week(host) != (memory.get("by_week") is True):
        return True
    fits, heard = shared(host), memory.get("fit")
    return fits is not None and not (isinstance(heard, int) and heard <= fits)


def compare(host: Host, memory: Memory, now: int, settings: Settings) -> tuple[str, Memory]:
    chosen = host.decision
    before = memory.get("advice")
    told = {name: memory.get(name) for name in ("advice", "by_week", "fit")}
    parts = []
    if chosen.advice is not None and chosen.by is not None and is_order(host, memory):
        changed = f" (before: {before})" if before not in {None, chosen.advice} else ""
        parts.append(f"{chosen.advice}{changed}: {meaning(host)} ({state(chosen.by, now)})")
        told = {"by_week": by_week(host), "fit": shared(host)}
    if chosen.advice is not None and chosen.by is not None:
        told["advice"] = chosen.advice
    reached, kept = guard(host, memory.get("guard"), now, settings)
    parts += reached
    again, noted = pace_resume.note(host, memory.get("resume"), now, settings)
    parts += [again] if again else []
    line = f"Usage pace of {host.name}: {'; '.join(parts)}" if parts else ""
    return line, {**told, "guard": kept, "resume": noted}


def _age(path: Path) -> float:
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return 0.0


def at_work(where: Path, host: str, now: int) -> int:
    found = set()
    try:
        held = list((where / FOLDER).glob(f"{host}-*"))
    except OSError:
        return 0
    for path in held:
        checked = recall(path).get("checked_at") if path.suffix == ".json" else None
        recent = isinstance(checked, int) and 0 <= now - checked <= AT_WORK_S
        if recent or (path.suffix == ".lock" and _age(path) <= STALE_S):
            found.add(path.stem)
    return len(found)


def prune(where: Path) -> None:
    try:
        old = [p for p in (where / FOLDER).iterdir() if _age(p) > KEEP_S]
        for path in old:
            path.unlink(missing_ok=True)
    except OSError:
        return


def claim(lock: Path, wait_s: float) -> bool:
    end = time.monotonic() + wait_s
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return True
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            if _age(lock) > STALE_S:
                lock.unlink(missing_ok=True)
            elif time.monotonic() >= end:
                return False
            else:
                time.sleep(0.02)
        except OSError:
            return True
        else:
            return True


def free(lock: Path) -> None:
    with contextlib.suppress(OSError):
        lock.unlink(missing_ok=True)


def answer(event: str, line: str) -> str:
    found = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": line}}
    return json.dumps(found) + "\n"


def save(target: Path, memory: Memory) -> bool:
    try:
        pace_state.write(target, memory)
    except OSError:
        return False
    return True


def run(
    data: bytes,
    host: str,
    where: Path,
    look: Callable[[int], tuple[Host, Settings]],
    now: int | None = None,
) -> str:
    asked = session(data)
    if asked is None:
        return ""
    now = int(time.time()) if now is None else now
    name, event = asked
    target = place(where, host, name)
    if waits(recall(target), event, now):
        return ""
    lock = target.with_suffix(".lock")
    if not claim(lock, WAIT_S if event == PROMPT else 0.0):
        return ""
    try:
        memory = recall(target)
        if waits(memory, event, now):
            return ""
        seen, settings = look(now)
        line, fresh = compare(seen, memory, now, settings)
        if not memory:
            prune(where)
        saved = save(target, {**fresh, "checked_at": now})
    finally:
        free(lock)
    return answer(event, line) if line and (saved or event == PROMPT) else ""
