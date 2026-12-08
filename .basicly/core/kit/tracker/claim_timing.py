from __future__ import annotations

import time
from typing import Any

SLOW_S = 0.5
PARTS = ("claim_s", "note_s", "pace_s")


def add_total(report: Any, started: float) -> None:
    timing = report.get("timing") if isinstance(report, dict) else None
    if not isinstance(timing, dict):
        return
    total = time.monotonic() - started
    spent = {name: float(timing.get(name, 0.0)) for name in PARTS if name in timing}
    spent["other_s"] = max(total - sum(spent.values()), 0.0)
    timing["other_s"] = round(spent["other_s"], 3)
    timing["total_s"] = round(total, 3)
    report["slow"] = sorted(name for name, value in spent.items() if value > SLOW_S)
