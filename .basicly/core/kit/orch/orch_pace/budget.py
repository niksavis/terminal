from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from typing import TYPE_CHECKING

from orch_lessons.log import RefusedError

from orch_pace import plan
from orch_pace.snapshot import PREVIOUS

if TYPE_CHECKING:
    from orch_pace.snapshot import Window

DAY_S = 24 * plan.HOUR_S
ACTIVE_SPAN_S = 3 * plan.HOUR_S
ACTIVE_MIN_S = 15 * 60
MIN_RISE = 2.0
IDLE_GAP_S = 15 * 60
SHORT_S = 30 * 60
SHORT_MIN_S = 10 * 60
HOLD_MARGIN = 2.0
STOPS = "stops"
ACTIVE = "active work"


@dataclass(frozen=True)
class Stop:
    percent: float
    source: str


@dataclass(frozen=True)
class Today:
    start: float
    since: str
    used: float
    budget: float
    computed: float
    stop: float
    source: str

    @property
    def over(self) -> bool:
        if self.source == "budget":
            return self.used > self.budget
        return self.start + self.used > self.stop


def _value_at(readings: list[tuple[float, float]], moment: float) -> tuple[float, float]:
    before = [r for r in readings if r[0] <= moment]
    return before[-1] if before else readings[0]


def _rises(found: list[tuple[float, float]], since: float) -> list[float]:
    steps = [r for r in found if r[0] >= since]
    return [b[0] for a, b in pairwise(steps) if b[1] > a[1]]


def active_rate(seven: Window, five: Window | None, now: int) -> tuple[float | None, float]:
    if five is None:
        return None, 0.0
    since = now - ACTIVE_SPAN_S
    rises = sorted(
        stamp for key in (PREVIOUS, "readings") for stamp in _rises(plan.readings(five, key), since)
    )
    active = sum(b - a for a, b in pairwise(rises) if b - a <= IDLE_GAP_S)
    marks = plan.readings(seven)
    if active < ACTIVE_MIN_S or not marks:
        return None, active
    rise = marks[-1][1] - _value_at(marks, since)[1]
    if rise < MIN_RISE:
        return None, active
    return rise * plan.HOUR_S / active, active


def short_burn(five: Window, now: int) -> float | None:
    recent = [r for r in plan.readings(five) if now - r[0] <= SHORT_S]
    if len(recent) < 2 or recent[-1][0] - recent[0][0] < SHORT_MIN_S:
        return None
    return (recent[-1][1] - recent[0][1]) * plan.HOUR_S / (recent[-1][0] - recent[0][0])


def stored_stop(config: object, day: str, path: str) -> Stop | None:
    stops = config.get(STOPS) if isinstance(config, dict) else None
    if stops is None:
        return None
    entry = stops.get(day) if isinstance(stops, dict) else None
    if not isinstance(stops, dict) or (entry is None and day in stops):
        raise RefusedError(f"{path}: {STOPS} must map a UTC day to a stop; {EXAMPLE}")
    if entry is None:
        return None
    percent = entry.get("percent") if isinstance(entry, dict) else None
    source = entry.get("source") if isinstance(entry, dict) else None
    if (
        isinstance(percent, bool)
        or not isinstance(percent, int | float)
        or not 0 < percent <= 100
        or not isinstance(source, str)
        or not source.strip()
    ):
        raise RefusedError(f"{path}: the stop of {day} needs a percent and a source; {EXAMPLE}")
    return Stop(float(percent), source.strip())


EXAMPLE = 'for example {"stops": {"2026-11-30": {"percent": 97, "source": "owner 21:08 UTC"}}}'


def today(seven: Window, now: int, stored: Stop | None) -> Today | None:
    used, resets = plan.number(seven, "used_percentage"), plan.number(seven, "resets_at")
    marks = plan.readings(seven)
    if resets <= now or not marks:
        return None
    midnight = now - now % DAY_S
    at, start = _value_at(marks, midnight)
    since = "00:00 UTC" if at <= midnight else f"{plan.clock(int(at))}, the first reading"
    budget = (100.0 - used) * DAY_S / (resets - now)
    computed = start + budget
    if stored is None:
        return Today(start, since, used - start, budget, computed, computed, "budget")
    return Today(start, since, used - start, budget, computed, stored.percent, stored.source)


def advise(used: float, found: Today | None) -> str:
    if used >= plan.USED_CLOSE_AT or (found is not None and used >= found.stop):
        return "close idle"
    if found is not None and used >= found.stop - HOLD_MARGIN:
        return "hold"
    return "start"


def seven_line(seven: Window, five: Window | None, now: int, advice: str) -> str:
    used, resets = plan.number(seven, "used_percentage"), int(plan.number(seven, "resets_at"))
    found, active = active_rate(seven, five, now)
    if found is not None:
        burn = f"{found:.1f}%/h ({ACTIVE}: {plan.span(active)} of the last 3 h)"
    elif active >= ACTIVE_MIN_S:
        burn = (
            f"too few readings ({ACTIVE}: {plan.span(active)} of the last 3 h, under "
            f"{MIN_RISE:.0f} points of seven_day rise)"
        )
    else:
        average, _ = plan.rate("seven_day", seven, now)
        shown = f"{average:.1f}%/h" if average is not None else "unknown"
        burn = f"{shown} ({plan.AVERAGE}; under 15 min of {ACTIVE} in the last 3 h)"
    read = int(plan.number(seven, "read_at"))
    return (
        f"seven_day: used {used:.1f}%, resets {plan.when(resets)} (in {plan.span(resets - now)}), "
        f"burn {burn}, read {plan.span(now - read)} ago; {advice}"
    )


def today_line(found: Today | None) -> str:
    if found is None:
        return "seven_day today: unknown (the window reset and has no reading yet)"
    source = (
        "budget stop"
        if found.source == "budget"
        else f"{found.source}; budget stop {found.computed:.1f}%"
    )
    noun = "daily budget" if found.source == "budget" else "today's stop"
    state = f"over {noun}" if found.over else f"under {noun}"
    return (
        f"seven_day today: used {found.used:.1f} since {found.since}, budget "
        f"{found.budget:.1f}/day ((100 - used) / days to reset), stop at {found.stop:.1f}% "
        f"({source}), {state}"
    )


def sessions_hold(used: float, found: Today | None, advice: str) -> str | None:
    if advice == "start":
        return None
    stop = f"{found.stop:.1f}%" if found is not None else "none"
    return f"sessions: no new session (seven_day at {used:.1f}%, today's stop {stop})"


def guard_line(used: float, guard: float, binds: bool, owner: bool = False) -> str:
    if owner and used < guard:
        return (
            f"weekly guard: binds by the owner stop of the day (at {used:.1f}%, guard {guard:g}%)"
        )
    if binds:
        return f"weekly guard: binds from {guard:g}% seven_day used; at {used:.1f}% the stop rules"
    return (
        f"weekly guard: not binding under {guard:g}% seven_day used (at {used:.1f}%); "
        "the five_hour window rules"
    )


def day(now: int) -> str:
    return datetime.fromtimestamp(now, UTC).date().isoformat()
