from __future__ import annotations

import importlib.util
import statistics
import sys
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + file_name + " is missing from beside flow.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


queries = _load("queries.py", "basicly_tracker_kit_queries")
holders = _load("holders.py", "basicly_tracker_kit_holders")

DEFAULT_DAYS = 7
HOUR = timedelta(hours=1)
UTC = timezone(timedelta(0))
CLAIM_KINDS = frozenset({"claim", "take"})
RESOLUTION = "close_resolution"
COMPLETED = "completed"


def _moment(stamp: str) -> datetime:
    normalized = stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp
    parsed = datetime.fromisoformat(normalized)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def at(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC)


def vault_starts(vault_events: Iterable[Mapping[str, object]]) -> dict[str, datetime]:
    starts: dict[str, datetime] = {}
    for line in vault_events:
        record, stamp = line.get("record"), line.get("at")
        if line.get("kind") not in CLAIM_KINDS or not isinstance(record, str):
            continue
        if not isinstance(stamp, (int, float)):
            continue
        moment = at(stamp)
        starts[record] = min(moment, starts.get(record, moment))
    return starts


def _timelines(ledger_events: Iterable[Any]) -> dict[str, dict[str, datetime]]:
    lines: dict[str, dict[str, datetime]] = {}
    for event in ledger_events:
        line = lines.setdefault(event.record, {})
        moment = _moment(event.ts)
        status = event.payload.get("status") if event.kind == "status" else None
        if status == "in_progress":
            line.setdefault("started", moment)
        elif status == "closed":
            line["closed"] = moment
    return lines


def _delivered(
    directory: Path | str, starts: Mapping[str, datetime]
) -> list[tuple[str, datetime, float | None]]:
    records = queries.folded(directory)
    ledger_events = queries.snapshot.events.read_events(queries.ledger_dir(directory))[0]
    found = []
    for record, line in _timelines(ledger_events).items():
        state = records.get(record)
        closed = line.get("closed")
        if state is None or state.tombstoned or state.status != "closed" or closed is None:
            continue
        if state.fields.get(RESOLUTION) != COMPLETED:
            continue
        begun = [moment for moment in (line.get("started"), starts.get(record)) if moment]
        start = min(begun) if begun else None
        hours = None if start is None or start > closed else (closed - start) / HOUR
        found.append((record, closed, hours))
    return found


def _day(day: str, rows: list[tuple[str, datetime, float | None]]) -> dict[str, object]:
    leads = [hours for _, _, hours in rows if hours is not None]
    return {
        "day": day,
        "delivered": len(rows),
        "records": sorted(record for record, _, _ in rows),
        "median_lead_hours": round(statistics.median(leads), 2) if leads else None,
        "without_start": len(rows) - len(leads),
    }


def _waiting(directory: Path | str, now: datetime) -> dict[str, object]:
    rows = [
        row
        for row in queries.ready_for_delivery(directory)
        if row["status"] not in {"closed", "tombstone"}
    ]
    if not rows:
        return {"waiting": 0, "oldest_waiting": None}
    oldest = rows[0]
    since = str(oldest[holders.READY_FIELD])
    fields = oldest["fields"]
    return {
        "waiting": len(rows),
        "oldest_waiting": {
            "record": oldest["record"],
            "title": fields.get("title", "") if isinstance(fields, Mapping) else "",
            "since": since,
            "age_hours": round((now - _moment(since)) / HOUR, 2),
        },
    }


def claim_starts() -> dict[str, datetime]:
    vault_cli = _load("vault_cli.py", "basicly_tracker_kit_vault_cli")
    config = vault_cli.vault_config.load(Path.cwd().resolve())
    if config is None:
        return {}
    clone = vault_cli.vault_clone.locate(vault_cli._state_root(), config.vault)
    return vault_starts(vault_cli.vault_clone.valid_events(clone))


def report(
    directory: Path | str,
    *,
    now: datetime,
    starts: Mapping[str, datetime] | None = None,
    days: int = DEFAULT_DAYS,
) -> dict[str, object]:
    if days < 1:
        raise ValueError(f"--days takes 1 or more, not {days}; run flow DIRECTORY --days 7")
    today = now.astimezone(UTC).date()
    window = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
    binned: dict[str, list[tuple[str, datetime, float | None]]] = {day: [] for day in window}
    for row in _delivered(directory, starts or {}):
        day = row[1].astimezone(UTC).date().isoformat()
        if day in binned:
            binned[day].append(row)
    return {
        "days": [_day(day, binned[day]) for day in window],
        "window_days": days,
        **_waiting(directory, now),
    }
