from __future__ import annotations

from dataclasses import dataclass
from typing import TypeIs

WEEK_MIN = 7 * 24 * 60
DAY_MIN = 24 * 60
YEAR_MIN = 366 * DAY_MIN
CYCLE_APART_S = 600
LOWER_AFTER_S = 600
CLOCK_S = 60
ROUNDING = 1.0
LARGEST = 1e15

Reading = tuple[float, float]


@dataclass(frozen=True)
class Window:
    minutes: int | None
    used: float
    resets_at: int | None
    read_at: int
    readings: tuple[Reading, ...]


def is_number(value: object) -> TypeIs[int | float]:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return -LARGEST < value < LARGEST


def percent(value: object) -> float | None:
    return min(100.0, float(value)) if is_number(value) and value >= 0 else None


def positive(value: object) -> int | None:
    return int(value) if is_number(value) and value >= 1 else None


def reset_at(value: object, read_at: float, minutes: int | None) -> int | None:
    resets = positive(value)
    longest = (min(minutes or YEAR_MIN, YEAR_MIN) + DAY_MIN) * 60
    return resets if resets is not None and resets <= read_at + longest else None


def label(minutes: int | None) -> str:
    if minutes is None:
        return "window of unknown length"
    if minutes == WEEK_MIN:
        return "weekly"
    if minutes % DAY_MIN == 0:
        return f"{minutes // DAY_MIN}-day"
    if minutes % 60 == 0:
        return f"{minutes // 60}-hour"
    return f"{minutes}-minute"


def is_long(minutes: int | None) -> bool:
    return minutes is not None and minutes > DAY_MIN


def same_cycle(one: Window, other: Window) -> bool:
    if one.resets_at is None or other.resets_at is None:
        return one.resets_at == other.resets_at
    return abs(one.resets_at - other.resets_at) <= CYCLE_APART_S


def rising(marks: list[Reading], wait_s: int | None) -> list[Reading]:
    kept: list[Reading] = []
    for at, used in marks:
        top = kept[-1][1] if kept else 0.0
        if used > top - ROUNDING:
            kept.append((at, max(used, top)))
        elif wait_s is not None and at - kept[-1][0] > wait_s:
            kept = [(at, used)]
    return kept


def combine(found: list[Window], now: int, wait_s: int | None = None) -> Window:
    found = [w for w in found if w.read_at <= now + CLOCK_S] or found
    live = [w for w in found if w.resets_at is None or w.resets_at > now]
    newest = max(live or found, key=lambda w: w.read_at)
    cycle = [w for w in found if same_cycle(w, newest)]
    marks = {r for w in cycle for r in w.readings} | {(float(w.read_at), w.used) for w in cycle}
    kept = rising(sorted(marks), 0 if newest.resets_at is None else wait_s)
    read_at, used = kept[-1]
    return Window(newest.minutes, used, newest.resets_at, int(read_at), tuple(kept))


def by_length(found: list[Window], now: int, wait_s: int | None = None) -> list[Window]:
    lengths = sorted({w.minutes for w in found}, key=lambda m: (m is None, m or 0))
    return [combine([w for w in found if w.minutes == m], now, wait_s) for m in lengths]
