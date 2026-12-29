from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pace_windows import CLOCK_S, Reading, Window, is_long

if TYPE_CHECKING:
    from pace_settings import Settings

HOUR_S = 3600
RECENT_S = 1800
MIN_SPAN_S = 900
LEAST_S = HOUR_S
SPAN_PARTS = 3
BAND = 5.0
YOUNG_SHORT = 10
YOUNG_LONG = 7
START, STEADY, FEWER, HOLD, FINISH = "start", "steady", "fewer", "hold", "finish"
ADVICE = (START, STEADY, FEWER, HOLD, FINISH)
RECENT = "last 30 min"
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
    by_speed: bool = False
    allowed: float | None = None
    over: bool = False

    @property
    def long(self) -> bool:
        return is_long(self.window.minutes)


@dataclass(frozen=True)
class Decision:
    advice: str | None = None
    by: Pace | None = None
    binding: tuple[Pace, ...] = ()
    blocked: Pace | None = None
    crowd: Pace | None = None


def young_s(minutes: int) -> int:
    return minutes * 60 // (YOUNG_LONG if is_long(minutes) else YOUNG_SHORT)


def last_half_hour(readings: tuple[Reading, ...], now: int) -> list[Reading]:
    edge = float(now - RECENT_S)
    recent = [r for r in readings if r[0] >= edge]
    before = [r for r in readings if r[0] < edge]
    if not recent or not before:
        return recent
    (old_at, old), (new_at, new) = before[-1], recent[0]
    return [(edge, old + (new - old) * (edge - old_at) / (new_at - old_at)), *recent]


def rate(window: Window, now: int) -> tuple[float | None, str | None]:
    if not is_long(window.minutes):
        recent = last_half_hour(window.readings, now)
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


def last_burn(window: Window, burn: float | None, settings: Settings) -> float | None:
    edge = window.read_at - settings.save_s
    recent = [r for r in window.readings if edge <= r[0] <= window.read_at]
    taken = recent[-1][0] - recent[0][0] if recent else 0
    if taken * SPAN_PARTS < settings.save_s:
        return burn
    return (recent[-1][1] - recent[0][1]) * HOUR_S / taken


def near_limit(window: Window, burn: float | None, now: int, settings: Settings) -> bool:
    if not burn or burn < 0:
        return False
    left_s = (settings.target - window.used) * HOUR_S / burn - (now - window.read_at)
    if window.resets_at is not None and window.resets_at - now < left_s:
        return False
    return left_s <= settings.save_s


def advise_short(used: float, projected: float | None, settings: Settings) -> str:
    if used >= settings.hold:
        return HOLD
    if projected is None or projected < settings.target - BAND:
        return START
    return FEWER if projected > settings.target + BAND else STEADY


def sessions_fit(p: Pace, working: int) -> int | None:
    if not (p.over and working and p.burn and p.allowed is not None):
        return None
    return max(1, int(working * p.allowed / p.burn))


def room(p: Pace) -> float:
    return (p.allowed or 0.0) / p.burn if p.burn else 0.0


def advise_long(used: float, projected: float | None, stop: float, settings: Settings) -> str:
    if used >= stop:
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
    projected = allowed = None
    if window.resets_at is None:
        reason = NO_RESET
    elif burn is None:
        reason = TOO_YOUNG
    else:
        hours = (window.resets_at - now) / HOUR_S
        projected = window.used + burn * hours
        allowed = max(0.0, settings.target - window.used) / hours
    used, long = window.used, is_long(window.minutes)
    stop = stop_at(long, settings)
    over = not long and projected is not None and projected > settings.target + BAND
    if long:
        advice, by_speed = (
            advise_long(used, projected, stop, settings),
            projected is not None and used < stop,
        )
    else:
        near = near_limit(window, last_burn(window, burn, settings), now, settings)
        advice = FINISH if near or used >= stop else advise_short(used, projected, settings)
        by_speed = near if used >= settings.hold else near or projected is not None
        by_speed = by_speed and used < stop
    return Pace(window, used, burn, basis, projected, advice, reason, by_speed, allowed, over)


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
    advice, by = max(
        found, key=lambda pair: (ADVICE.index(pair[0]), pair[0] == HOLD and pair[1].long)
    )
    counted = tuple(p for _, p in found)
    blocked = next((p for p in paces if hidden(p, settings)), None)
    if advice == START and blocked is not None:
        return Decision(binding=counted, blocked=blocked)
    crowd = min((p for p in counted if p.over), key=room, default=None)
    return Decision(advice, by, counted, crowd=crowd)
