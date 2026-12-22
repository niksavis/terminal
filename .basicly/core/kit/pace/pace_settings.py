from __future__ import annotations

from dataclasses import dataclass

PERCENTS = ("target", "hold", "wrap_up", "weekly_guard", "weekly_stop")
AGES = ("save_s", "max_age_s", "codex_max_age_s")
AGE_LIMIT_S = 7 * 24 * 3600
ORDER = (("hold", "target"), ("weekly_guard", "target"), ("weekly_guard", "weekly_stop"))


@dataclass(frozen=True)
class Settings:
    target: float = 100.0
    hold: float = 90.0
    wrap_up: float = 95.0
    weekly_guard: float = 50.0
    weekly_stop: float = 95.0
    save_s: int = 900
    max_age_s: int = 600
    codex_max_age_s: int = 6 * 3600

    def __post_init__(self) -> None:
        for name in PERCENTS:
            value = getattr(self, name)
            if not _number(value) or not 0 < value <= 100:
                raise ValueError(f"{name} must be a percent above 0 and at most 100, not {value!r}")
        for name in AGES:
            value = getattr(self, name)
            if not _number(value) or not 0 < value <= AGE_LIMIT_S:
                raise ValueError(
                    f"{name} must be seconds above 0 and at most {AGE_LIMIT_S}, not {value!r}"
                )
        for low, high in ORDER:
            small, big = getattr(self, low), getattr(self, high)
            if small > big:
                raise ValueError(f"{low} {small:g} must not be above {high} {big:g}")

    def age_limit(self, host: str) -> int:
        return self.codex_max_age_s if host == "codex" else self.max_age_s


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
