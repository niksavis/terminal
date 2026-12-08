from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from orch_lessons.log import RefusedError
from orch_state import overseer

from orch_pace import costs, snapshot

if TYPE_CHECKING:
    from orch_relay import record

DONE = re.compile(
    r"^\[pace done\] five_hour=[0-9.]+ resets_at=(?P<resets>[0-9]+)"
    r" change=(?P<change>-?[0-9.]+|unknown_crossed_reset)(?: |$)"
)
KEY = "five_hour_share"
HEAD = "overseer share"


def _labelled(entry: dict[str, object]) -> bool:
    held = entry.get("fields")
    found = held.get("labels") if isinstance(held, dict) else None
    if isinstance(found, str):
        found = found.split(",")
    return isinstance(found, list) and overseer.ROLE in [str(f).strip() for f in found]


def spent(entries: list[object], resets: int) -> tuple[float, list[str]]:
    total, names = 0.0, []
    for entry in entries:
        if not isinstance(entry, dict) or not _labelled(entry):
            continue
        found = [m for t in costs.texts(entry) if (m := DONE.match(t)) is not None]
        here = [m for m in found if abs(int(m["resets"]) - resets) <= snapshot.CYCLE_APART_S]
        if here and here[-1]["change"] != "unknown_crossed_reset":
            total += float(here[-1]["change"])
            names.append(str(entry.get("record")))
    return total, sorted(names)


def line(
    cwd: Path,
    resets: int,
    root: Path | None,
    tracker: record.Tracker | None = None,
    fetch: Callable[[], list[object]] | None = None,
) -> str:
    cap = overseer.rules_value(root, KEY) if root is not None else ""
    try:
        share = float(cap)
    except ValueError:
        return f"{HEAD}: no {KEY} in {overseer.RULES} front matter"
    try:
        total, names = spent((fetch or costs.once(cwd, tracker))(), resets)
    except (RefusedError, OSError, ValueError) as error:
        return f"{HEAD}: not read ({error})"
    state = "over its share; the Overseer starts no new record" if total > share else "within"
    shown = f" ({', '.join(names)})" if names else ""
    return f"{HEAD}: {total:.1f} of {share:g} five_hour points this window, {state}{shown}"
