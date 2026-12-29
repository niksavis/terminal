from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pace_plan as plan
from pace_windows import label

if TYPE_CHECKING:
    from pace_plan import Decision, Pace

SCHEMA = "basicly.pace.v1"
WINDOW_LINES = 4
UNKNOWN = "unknown"
DAY_S = 24 * 3600
MEANING = {
    plan.START: "one more session or helper fits",
    plan.STEADY: "go on and take the next task, start nothing beside it",
    plan.HOLD: "go on with small tasks, start nothing beside them",
    plan.FEWER: "too many work at the same time",
    plan.FINISH: "save the work first, then go on in small steps while percent is left",
}
HOLD_LONG = "complete the running task, start nothing new"
REFRESH = {
    "claude": "send one message in Claude Code",
    "codex": "run one Codex turn",
}


@dataclass(frozen=True)
class Host:
    name: str
    paces: tuple[Pace, ...]
    decision: Decision
    max_age_s: int
    missing: str = ""
    fix: str = ""
    working: int = 0


def crowd(p: Pace, working: int) -> str:
    fit = plan.sessions_fit(p, working)
    if working == 1:
        return "one session works, it goes on without helpers"
    if fit is None:
        return "a session that works alone goes on without helpers"
    verb = "fits" if fit == 1 else "fit"
    return f"{fit} of {working} sessions {verb}, the others end their item and rest"


def by_week(host: Host) -> bool:
    by = host.decision.by
    return host.decision.advice == plan.HOLD and by is not None and by.long


def fit(host: Host) -> int | None:
    chosen = host.decision
    if chosen.crowd is None or chosen.advice == plan.FINISH:
        return None
    return plan.sessions_fit(chosen.crowd, host.working)


def meaning(host: Host) -> str:
    chosen = host.decision
    if chosen.advice is None or chosen.by is None:
        return UNKNOWN
    weekly = by_week(host)
    told = HOLD_LONG if weekly else MEANING[chosen.advice]
    if chosen.crowd is None or chosen.advice == plan.FINISH:
        return told
    if weekly and (host.working == 1 or fit(host) is None):
        return told
    return f"{told}: {crowd(chosen.crowd, host.working)}"


def span(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days}d{hours:02d}h"
    return f"{hours}h{mins:02d}m" if hours else f"{mins}m"


def when(epoch: int, now: int) -> str:
    near = abs(epoch - now) < DAY_S
    shown = datetime.fromtimestamp(epoch, UTC).strftime(
        "%H:%M UTC" if near else "%Y-%m-%d %H:%M UTC"
    )
    gap = span(abs(epoch - now))
    return f"{shown} (in {gap})" if epoch > now else f"{shown} ({gap} ago)"


def why(p: Pace, now: int, max_age_s: int) -> str:
    window = p.window
    if p.reason == plan.PAST_RESET and window.resets_at is not None:
        return f"the window reset at {when(window.resets_at, now)} and has no newer reading"
    if p.reason == plan.OLD_READING:
        return (
            f"the last reading is {span(now - window.read_at)} old, the limit is {span(max_age_s)}"
        )
    if p.reason == plan.CLOCK:
        return "the reading is from the future"
    if p.reason == plan.NO_RESET:
        return "the host gave no reset time"
    if p.reason == plan.TOO_YOUNG and window.minutes is not None:
        return f"the window is younger than {span(plan.young_s(window.minutes))}"
    return ""


def repair(p: Pace, host: str) -> str:
    if p.used is not None or p.reason is None:
        return ""
    return "correct the clock of this machine" if p.reason == plan.CLOCK else REFRESH[host]


def window_line(p: Pace, host: Host, now: int) -> str:
    head = f"  {label(p.window.minutes)}: "
    reason = why(p, now, host.max_age_s)
    if p.used is None:
        return f"{head}{UNKNOWN}: {reason}; fix: {repair(p, host.name)}"
    burn = f"{p.burn:.1f}%/h ({p.basis})" if p.burn is not None else UNKNOWN
    read = f"read {span(now - p.window.read_at)} ago"
    start = f"{head}{p.used:.1f}% used, burn {burn}, "
    if p.window.resets_at is None:
        return f"{start}at the reset {UNKNOWN} ({reason}), {read}"
    reset = when(p.window.resets_at, now)
    if p.projected is None:
        return f"{start}at the reset {UNKNOWN} ({reason}), resets {reset}, {read}"
    return f"{start}{p.projected:.1f}% at the reset {reset}, {read}"


def no_advice(decision: Decision) -> str:
    if decision.blocked is None:
        return "no window has a usable reading"
    return f"the {label(decision.blocked.window.minutes)} window has no fresh reading"


def advice_line(host: Host) -> str:
    chosen = host.decision
    if chosen.by is None or chosen.advice is None:
        return f"  advice: {UNKNOWN}: {no_advice(chosen)}"
    by = f"decided by the {label(chosen.by.window.minutes)}"
    by = by if chosen.by.window.minutes is None else f"{by} window"
    if chosen.by.used is None:
        alone = ", its last reading is old and its percent cannot fall before the reset"
    else:
        alone = ""
        if chosen.by.by_speed and chosen.advice == plan.FINISH:
            alone = ", its limit is minutes away"
        elif chosen.by.projected is None:
            alone = ", from the used percent alone"
    return f"  advice: {chosen.advice}: {meaning(host)} ({by}{alone})"


def text(hosts: list[Host], now: int) -> str:
    lines: list[str] = []
    for host in hosts:
        if host.missing:
            lines.append(f"{host.name}: {UNKNOWN}: {host.missing}; fix: {host.fix}")
            continue
        hidden = len(host.paces) - WINDOW_LINES
        lines.append(f"{host.name}" + (f" ({hidden} more with --json)" if hidden > 0 else ""))
        lines.extend(window_line(p, host, now) for p in host.paces[:WINDOW_LINES])
        lines.append(advice_line(host))
    return "\n".join(lines) + "\n"


def short(host: Host) -> str:
    known = [f"{label(p.window.minutes)} {p.used:.0f}%" for p in host.paces if p.used is not None]
    return " | ".join([f"pace: {host.decision.advice or UNKNOWN}", *known[:WINDOW_LINES]])


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _window(p: Pace, host: Host, now: int) -> dict[str, Any]:
    state = UNKNOWN if p.used is None else "used-only" if p.projected is None else "projected"
    return {
        "window": label(p.window.minutes),
        "minutes": p.window.minutes,
        "state": state,
        "reason": p.reason,
        "detail": why(p, now, host.max_age_s) or None,
        "fix": repair(p, host.name) or None,
        "used_percent": _rounded(p.used),
        "burn_percent_per_hour": _rounded(p.burn),
        "burn_basis": p.basis,
        "projected_percent": _rounded(p.projected),
        "resets_at": p.window.resets_at,
        "read_at": p.window.read_at,
        "advice": p.advice,
        "binds": p in host.decision.binding,
    }


def _host(host: Host, now: int) -> dict[str, Any]:
    chosen = host.decision
    by = chosen.by
    if by is None:
        basis = None
    elif by.used is None:
        basis = "old-reading"
    else:
        basis = "projection" if by.by_speed else "used-percent"
    return {
        "host": host.name,
        "state": UNKNOWN if by is None else "known",
        "reason": "no-source" if host.missing else None,
        "detail": host.missing or (no_advice(chosen) if by is None else None),
        "fix": host.fix or None,
        "advice": chosen.advice,
        "advice_basis": basis,
        "decided_by": label(by.window.minutes) if by is not None else None,
        "sessions_at_work": host.working or None,
        "sessions_fit": fit(host),
        "windows": [_window(p, host, now) for p in host.paces],
    }


def document(hosts: list[Host], now: int) -> dict[str, Any]:
    return {"schema": SCHEMA, "generated_at": now, "hosts": [_host(h, now) for h in hosts]}
