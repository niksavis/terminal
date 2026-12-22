from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pace_windows import CLOCK_S, Reading, Window, is_long

if TYPE_CHECKING:
    from pace_settings import Settings

HOUR_S = 3600
RECENT_S = HOUR_S
MIN_SPAN_S = 900
LEAST_S = HOUR_S
YOUNG_SHORT = 10
YOUNG_LONG = 7
START, HOLD, FINISH = "start", "hold", "finish"
ADVICE = (START, HOLD, FINISH)
RECENT = "last 60 min"
AVERAGE = "window average"
PAST_RESET = "past-reset"
OLD_READING = "old-reading"
CLOCK = "clock"
NO_RESET = "no-reset-time"
TOO_YOUNG = "too-young"


@dataclass(frozen=True)
class Pace:
    window: Window
    used: float | None = None
    burn: float | None = None
    basis: str | None = None
    projected: float | None = None
    advice: str | None = None
    reason: str | None = None

    @property
    def long(self) -> bool:
        return is_long(self.window.minutes)


@dataclass(frozen=True)
class Decision:
    advice: str | None = None
    by: Pace | None = None
    binding: tuple[Pace, ...] = ()
    blocked: Pace | None = None


def young_s(minutes: int) -> int:
    return minutes * 60 // (YOUNG_LONG if is_long(minutes) else YOUNG_SHORT)


def last_hour(readings: tuple[Reading, ...], now: int) -> list[Reading]:
    edge = float(now - RECENT_S)
    recent = [r for r in readings if r[0] >= edge]
    before = [r for r in readings if r[0] < edge]
    if not recent or not before:
        return recent
    (old_at, old), (new_at, new) = before[-1], recent[0]
    return [(edge, old + (new - old) * (edge - old_at) / (new_at - old_at)), *recent]


def rate(window: Window, now: int) -> tuple[float | None, str | None]:
    if not is_long(window.minutes):
        recent = last_hour(window.readings, now)
        if recent and recent[-1][0] - recent[0][0] >= MIN_SPAN_S:
            taken = recent[-1][0] - recent[0][0]
            return (recent[-1][1] - recent[0][1]) * HOUR_S / taken, RECENT
    if window.minutes is None or window.resets_at is None:
        return None, None
    elapsed = now - (window.resets_at - window.minutes * 60)
    if elapsed < young_s(window.minutes):
        return None, None
    return window.used * HOUR_S / elapsed, AVERAGE


def stop_at(long: bool, settings: Settings) -> float:
    return min(settings.weekly_stop if long else settings.wrap_up, settings.target)


def near_limit(window: Window, burn: float | None, now: int, settings: Settings) -> bool:
    if not burn or burn < 0 or is_long(window.minutes):
        return False
    to_target_s = (settings.target - window.used) * HOUR_S / burn
    return to_target_s - (now - window.read_at) <= settings.save_s


def advise(
    used: float, projected: float | None, stop: float, near: bool, settings: Settings
) -> str:
    if used >= stop:
        return FINISH
    if projected is not None and projected >= settings.target and near:
        return FINISH
    return HOLD if max(used, projected or 0.0) >= settings.hold else START


def unusable(window: Window, now: int, max_age_s: int) -> str | None:
    if window.resets_at is not None and window.resets_at <= now:
        return PAST_RESET
    if window.read_at > now + CLOCK_S:
        return CLOCK
    return OLD_READING if now - window.read_at > max_age_s else None


def pace(window: Window, now: int, max_age_s: int, settings: Settings) -> Pace:
    reason = unusable(window, now, max_age_s)
    if reason is not None:
        return Pace(window, reason=reason)
    burn, basis = rate(window, now)
    projected = None
    if window.resets_at is None:
        reason = NO_RESET
    elif burn is None:
        reason = TOO_YOUNG
    else:
        projected = window.used + burn * (window.resets_at - now) / HOUR_S
    near = near_limit(window, burn, now, settings)
    advice = advise(
        window.used, projected, stop_at(is_long(window.minutes), settings), near, settings
    )
    return Pace(window, window.used, burn, basis, projected, advice, reason)


def at_least(p: Pace, now: int, settings: Settings) -> str | None:
    recent = now - p.window.read_at <= LEAST_S
    if p.reason != OLD_READING or p.window.resets_at is None or not recent:
        return None
    if p.window.used >= stop_at(p.long, settings):
        return FINISH
    return HOLD if p.long and p.window.used >= settings.weekly_guard else None


def hidden(p: Pace, settings: Settings) -> bool:
    running = p.reason in {OLD_READING, CLOCK} and p.window.resets_at is not None
    return running and (not p.long or p.window.used >= settings.weekly_guard)


def decide(paces: list[Pace], now: int, settings: Settings) -> Decision:
    known = [p for p in paces if p.used is not None]
    short = [p for p in known if not p.long]
    guarded = [p for p in known if p.long and (p.used or 0.0) >= settings.weekly_guard]
    binding = [*short, *guarded] if short else known
    if not binding:
        return Decision()
    found = [(p.advice or START, p) for p in binding]
    found += [(least, p) for p in paces if (least := at_least(p, now, settings)) is not None]
    advice, by = max(found, key=lambda pair: ADVICE.index(pair[0]))
    counted = tuple(p for _, p in found)
    blocked = next((p for p in paces if hidden(p, settings)), None)
    if advice == START and blocked is not None:
        return Decision(binding=counted, blocked=blocked)
    return Decision(advice, by, counted)
