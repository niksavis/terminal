from __future__ import annotations

import shlex
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pace_hosts
import pace_plan as plan
from pace_text import UNKNOWN, when
from pace_windows import CLOCK_S, CYCLE_APART_S, DAY_MIN, label

if TYPE_CHECKING:
    from collections.abc import Callable

    from pace_plan import Pace
    from pace_settings import Settings
    from pace_text import Host

SCHEMA = "basicly.pace.resume.v1"
NO_SOURCE = "no-source"
NO_SHORT = "no-short-window"
WEEKLY = "weekly-window"
WHY = {
    NO_SOURCE: "the host has no reading on this machine",
    NO_SHORT: "the host reports no window of at most one day",
    WEEKLY: "a window longer than one day also stops the work",
    plan.NO_RESET: "the host gave no reset time",
    plan.PAST_RESET: "the window is over and has no newer reading",
}
MINUTE_S = 60
EARLY_MINUTES = (0, 30)
GRACE_S = 10
AGAIN_S = 5
LATE_S = 300
STEP_S = 30
WARM_S = 50 * MINUTE_S
COLD_S = 55 * MINUTE_S
MOST_TURNS = 19
FARTHEST_S = DAY_MIN * 60 + CYCLE_APART_S
GO_ON, NOT_YET = 0, 3


def is_full(p: Pace, now: int, settings: Settings) -> bool:
    if p.advice == plan.FINISH:
        return True
    runs = (p.window.resets_at or 0) > now and p.window.read_at <= now + CLOCK_S
    return runs and p.window.used >= plan.stop_at(p.long, settings)


def find(host: Host, now: int, settings: Settings) -> tuple[Pace | None, str | None]:
    short = [p for p in host.paces if not p.long]
    stops = [p for p in short if stopped(p, host)]
    only_long = not stops and host.decision.advice in {plan.HOLD, plan.FINISH}
    if only_long or any(p.long and is_full(p, now, settings) for p in host.paces):
        return None, WEEKLY
    if not short:
        return None, NO_SHORT if host.paces else NO_SOURCE
    found = stops or [p for p in short if (p.window.resets_at or 0) > now]
    if any(p.window.resets_at is None for p in found or short):
        return None, plan.NO_RESET
    if not found:
        return None, plan.PAST_RESET
    return max(found, key=lambda p: p.window.resets_at or 0), None


def stopped(p: Pace, host: Host) -> bool:
    return not p.long and p in host.decision.binding and p.advice not in {plan.START, plan.STEADY}


def resume_at(resets_at: int) -> int:
    full = -(-resets_at // MINUTE_S) * MINUTE_S
    return full + MINUTE_S if time.localtime(full).tm_min in EARLY_MINUTES else full


def cron(epoch: int) -> str:
    at = time.localtime(epoch)
    return f"{at.tm_min} {at.tm_hour} {at.tm_mday} {at.tm_mon} *"


def command(host: str, resets_at: int, platform: str = sys.platform) -> str:
    parts = [pace_hosts.interpreter(), (Path(__file__).resolve().parent / "cli.py").as_posix()]
    quoted = [f'"{p}"' if " " in p else p for p in parts]
    if platform != "win32":
        quoted = [shlex.quote(p) for p in parts]
    return " ".join([*quoted, f"resume --host {host} --wait {resets_at}"])


def warm_turns(host: str, resets_at: int, now: int) -> list[int]:
    if host != "claude":
        return []
    until, found = resume_at(resets_at), [now]
    while until - found[-1] > COLD_S:
        found.append(found[-1] + WARM_S)
    turns = found[1:]
    return turns if len(turns) < MOST_TURNS else []


def keep_warm(host: str, resets_at: int, now: int) -> str:
    turns = warm_turns(host, resets_at, now)
    if not turns:
        return ""
    each = ", ".join(f'"{cron(at)}"' for at in turns)
    return (
        ". If you rest until then, the prompt cache ends after 60 minutes: plan also one "
        f'CronCreate for each of {each}, recurring false, with the prompt "answer only: ok"'
    )


def ask(host: str, resets_at: int, now: int) -> str:
    run = command(host, resets_at)
    start = "resume: if you stop with work left for after the reset, save its state and "
    if host == "claude":
        return (
            f'{start}plan one resume now: CronCreate with cron "{cron(resume_at(resets_at))}", '
            f"recurring false, and a prompt that first runs `{run}` and, on exit 0, goes on with "
            f"the saved work{keep_warm(host, resets_at, now)}. Without work left, plan none"
        )
    return (
        f"{start}then run `{run}`. It ends after the reset. On exit 0 go on with the saved work. "
        "Without work left, do not run it"
    )


def note(host: Host, noted: object, now: int, settings: Settings) -> tuple[str, dict[str, int]]:
    seen = noted if isinstance(noted, dict) else {}
    kept = {k: v for k, v in seen.items() if isinstance(v, int) and v + CYCLE_APART_S > now}
    found, _ = find(host, now, settings)
    if found is None or found.window.resets_at is None or not stopped(found, host):
        return "", kept
    name, resets = str(found.window.minutes), found.window.resets_at
    if name in kept and abs(resets - kept[name]) <= CYCLE_APART_S:
        return "", kept
    return ask(host.name, resets, now), {**kept, name: resets}


def document(host: Host, now: int, settings: Settings) -> dict[str, Any]:
    found, reason = find(host, now, settings)
    resets = found.window.resets_at if found is not None else None
    at = None if resets is None else resume_at(resets)
    return {
        "schema": SCHEMA,
        "host": host.name,
        "state": UNKNOWN if resets is None else "known",
        "reason": reason,
        "window": None if found is None else label(found.window.minutes),
        "resets_at": resets,
        "resets_at_utc": None
        if resets is None
        else datetime.fromtimestamp(resets, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "resume_at": at,
        "cron": None if at is None else cron(at),
        "keep_warm": []
        if resets is None
        else [{"at": turn, "cron": cron(turn)} for turn in warm_turns(host.name, resets, now)],
    }


def text(host: Host, now: int, settings: Settings) -> str:
    found, reason = find(host, now, settings)
    if found is None or found.window.resets_at is None:
        return f"{host.name}: {UNKNOWN}: {WHY[reason or NO_SOURCE]}\n"
    resets = found.window.resets_at
    return (
        f"{host.name}: the {label(found.window.minutes)} window resets at {when(resets, now)}\n"
        f"{ask(host.name, resets, now)}\n"
    )


def runs(host: Host, until: int, now: int) -> bool:
    ends = [p.window.resets_at for p in host.paces if not p.long and p.window.resets_at is not None]
    return any(end > now and abs(end - until) <= CYCLE_APART_S for end in ends)


def not_yet(host: Host, why: str, now: int, settings: Settings) -> tuple[int, str]:
    found, reason = find(host, now, settings)
    if found is not None and found.window.resets_at is not None:
        then = ask(host.name, found.window.resets_at, now)
    else:
        then = f"plan no other resume: {WHY[reason or NO_SOURCE]}"
    return NOT_YET, f"{host.name}: {why}; do not go on yet\n{then}\n"


def wait(
    until: int,
    look: Callable[[int], Host],
    settings: Settings,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, str]:
    while (left := until + GRACE_S - clock()) > 0:
        sleep(min(left, STEP_S))
    end = clock() + LATE_S
    while runs(host := look(int(clock())), until, int(clock())):
        if clock() >= end:
            return not_yet(host, "the window still runs, its reset moved", int(clock()), settings)
        sleep(AGAIN_S)
    now = int(clock())
    full = next((p for p in host.paces if is_full(p, now, settings)), None)
    if full is not None:
        return not_yet(
            host, f"the {label(full.window.minutes)} window is at its limit", now, settings
        )
    careful = " and start no other task" if host.decision.advice == plan.HOLD else ""
    over = f"{host.name}: the window that ended at {when(until, now)} is over"
    fresh = "" if host.decision.advice else ". The advice is unknown until the next reading, go on"
    return GO_ON, f"{over}; go on with the saved work{careful}{fresh}\n"
