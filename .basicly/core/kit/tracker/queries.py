from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + file_name + " is missing from beside queries.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily.py", "basicly_tracker_kit_lazily").later
differential = _load("differential.py", "basicly_tracker_kit_differential")
scheduler = later("scheduler")
snapshot = _load("snapshot.py", "basicly_tracker_kit_snapshot")
holders = _load("holders.py", "basicly_tracker_kit_holders")
templates = _load("templates.py", "basicly_tracker_kit_templates")
values = _load("values.py", "basicly_tracker_kit_values")
vault_pending = _load("vault_pending.py", "basicly_tracker_kit_vault_pending")
ready_store = _load("ready_store.py", "basicly_tracker_kit_ready_store")
events = differential.events


def ledger_dir(directory: Path | str) -> Path:

    ledger = Path(directory)
    if not ledger.is_dir():
        raise events.LedgerError(str(ledger) + " is not a ledger directory")
    return ledger


def folded(directory: Path | str) -> dict[str, Any]:
    return snapshot.load(ledger_dir(directory)).records


def read_record(directory: Path | str, record: str) -> dict[str, object] | None:
    state = folded(directory).get(record)
    return (
        None if state is None else vault_pending.annotate(directory, snapshot.record_to_dict(state))
    )


def query_records(
    directory: Path | str,
    *,
    status: str | Sequence[str] | None = None,
    limit: int | None = None,
    query: str = "",
    summary: bool = False,
) -> list[dict[str, object]]:

    wanted = None if status is None else {status} if isinstance(status, str) else set(status)
    for each in sorted(wanted or ()):
        values.require_status(each)
    records = folded(directory)
    views, _ = views_and_children(directory)
    matched = [
        {
            **(_summary(records[key]) if summary else snapshot.record_to_dict(records[key])),
            "dependencies": _edges_of(views, key),
        }
        for key in sorted(records)
        if not records[key].tombstoned
        and (wanted is None or records[key].status in wanted)
        and matches(records[key], query)
    ]
    return vault_pending.annotate(directory, matched if limit is None else matched[:limit])


def listed(args: Any) -> list[dict[str, object]]:
    if getattr(args, "ready_for_delivery", False):
        return ready_for_delivery(args.directory, args.limit)
    return query_records(
        args.directory, status=args.status, limit=args.limit, query=args.query, summary=args.summary
    )


def ready_for_delivery(directory: Path | str, limit: int | None = None) -> list[dict[str, object]]:

    records = folded(directory)
    marked_at: dict[str, str] = {}
    for event in snapshot.events.read_events(ledger_dir(directory))[0]:
        if event.payload.get("name") == holders.READY_FIELD:
            marked_at[event.record] = event.ts if event.payload.get("value") else ""
    rows = [
        {**_summary(records[record]), holders.READY_FIELD: since}
        for record, since in marked_at.items()
        if since and record in records and not records[record].tombstoned
    ]
    ordered = sorted(rows, key=lambda row: str(row[holders.READY_FIELD]))
    return ordered if limit is None else ordered[:limit]


def matches(state: Any, query: str) -> bool:
    phrase = query.casefold().strip()
    if not phrase:
        return True
    text = _search_text(state)
    return phrase in text or all(
        re.search(rf"(?<![^\W_])v?{re.escape(word)}", text) for word in phrase.split()
    )


def _search_text(state: Any) -> str:
    held = [state.record, state.status, *state.fields.values(), *state.comments]
    return "\n".join(
        each if isinstance(each, str) else json.dumps(each, ensure_ascii=False) for each in held
    ).casefold()


def _summary(state: Any) -> dict[str, object]:
    names = (
        "title",
        "issue_type",
        "priority",
        "labels",
        "assignee",
        "close_resolution",
        holders.READY_FIELD,
    )
    return {
        "record": state.record,
        "status": state.status,
        "fields": {name: state.fields[name] for name in names if name in state.fields},
        "dates": dict(state.dates),
        "max_seq": state.max_seq,
        "contested": list(state.contested),
    }


def _edges_of(views: Mapping[str, Any], record: str) -> list[dict[str, object]]:
    view = views.get(record)
    held = view.dependencies if view is not None else ()
    vocabulary = differential.DEFAULT_VOCABULARY
    return [
        {"id": edge.target, "dependency_type": edge.type}
        | (
            {"holds": differential.blocker_holds(views.get(edge.target), vocabulary)}
            if edge.type in vocabulary.blocking_types
            else {}
        )
        for edge in held
    ]


def views_and_children(directory: Path | str) -> tuple:
    found = differential.read_ledger(ledger_dir(directory))
    views = differential.views_from_events(found)
    return views, differential.children_of(views, differential.DEFAULT_VOCABULARY)


def ready(directory: Path | str, limit: int | None = None, mine: str = "") -> dict[str, object]:

    ledger = ledger_dir(directory)
    return ready_store.stored(
        ledger, vault_pending.KEY_NAME, [limit, mine], lambda: computed_ready(ledger, limit, mine)
    )


def computed_ready(ledger: Path, limit: int | None, mine: str) -> dict[str, object]:

    order = scheduler.ranking(ledger, limit=None if mine else limit)
    states = events.fold(events.read_events(ledger)[0]).records
    stale_days = templates.load(ledger).stale_days
    now = holders.newest(states)
    rows = []
    for row in order.records:
        state = states.get(row.record)
        held = holders.holding(state, stale_days, now) if state is not None else None
        if mine and (held is None or held["name"] != mine):
            continue
        rows.append({
            "rank": row.rank,
            "score": row.score,
            "record": row.record,
            "title": row.title,
            "holder": held,
        })
    rows = rows if limit is None else rows[:limit]
    return vault_pending.annotate(
        ledger, {"schema": order.schema, "sort": order.sort, "count": len(rows), "records": rows}
    )


def blocked(directory: Path | str) -> dict[str, object]:

    vocabulary = differential.DEFAULT_VOCABULARY
    found = differential.read_ledger(ledger_dir(directory))
    views = differential.views_from_events(found)
    children = differential.children_of(views, vocabulary)
    states = events.fold(found).records
    rows = []
    for record in sorted(views):
        view = views[record]
        if view.tombstoned or not differential.is_dispatchable(view.status, vocabulary):
            continue
        adrift = scheduler.elsewhere(states[record])
        if differential.is_ready(view, views, children, vocabulary) and not adrift:
            continue
        rows.append({
            "record": record,
            "title": str(states[record].fields.get("title") or ""),
            "status": view.status,
            "blocked_by": _open_blockers(view, views, vocabulary),
            "children": differential.open_children(record, views, children, vocabulary),
            **(_elsewhere(directory, record, found) if adrift else {}),
        })
    return vault_pending.annotate(directory, {"count": len(rows), "records": rows})


def _elsewhere(directory: Path | str, record: str, found: Any) -> dict[str, object]:
    since = ""
    for event in found:
        if event.record == record and event.kind == "status":
            started = event.payload.get("status") == "in_progress"
            since = str(event.payload.get("updated_at") or event.ts) if started else ""
    return {
        "in_progress_elsewhere": {
            "since": since,
            "adopt": f"claim {vault_pending.typed_ledger(directory)} {record}",
        }
    }


def _open_blockers(view: Any, views: Mapping[str, Any], vocabulary: Any) -> list:
    found = []
    for edge in view.dependencies:
        if edge.type not in vocabulary.blocking_types:
            continue
        target = views.get(edge.target)
        if differential.blocker_holds(target, vocabulary):
            status = "unknown" if target is None else target.status or ""
            found.append({"record": edge.target, "status": status})
    return sorted(found, key=lambda row: row["record"])


def stats(directory: Path | str) -> dict[str, object]:
    ledger = ledger_dir(directory)
    folded = events.fold(events.read_events(ledger)[0]).records
    by_status: dict[str, int] = {}
    tombstoned = 0
    by_resolution: dict[str, int] = {}
    for state in folded.values():
        if state.tombstoned:
            tombstoned += 1
            continue
        key = state.status or "unset"
        by_status[key] = by_status.get(key, 0) + 1
        if state.status == "closed":
            resolution = str(state.fields.get("close_resolution") or "historical")
            by_resolution[resolution] = by_resolution.get(resolution, 0) + 1
    return vault_pending.annotate(
        ledger,
        {
            "records": len(folded) - tombstoned,
            "tombstoned": tombstoned,
            "by_status": dict(sorted(by_status.items())),
            "by_resolution": dict(sorted(by_resolution.items())),
            "ready": ready(ledger)["count"],
            "blocked": blocked(ledger)["count"],
        },
    )
