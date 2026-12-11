from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

LABEL = "overseer"
LABELS_FIELD = "labels"
DESCRIPTION_FIELD = "description"
RESOLUTION_FIELD = "close_resolution"
WATCHED = (LABELS_FIELD, DESCRIPTION_FIELD, RESOLUTION_FIELD)
SECTIONS = (
    "## Failure",
    "## Evidence",
    "## Metric",
    "## Baseline",
    "## Target",
    "## Build cost",
    "## Revert plan",
    "## Check date",
)
FAILURE = SECTIONS[0]
AFTER = "## After measurement"
CANCELLED = "## Cancelled"
CANCELLED_RESOLUTION = "cancelled"
DECIDED_BY = re.compile(r"^Decided by:\s*(\S.*)$", re.MULTILINE)
DECIDED_AT = re.compile(r"^Decided at:\s*\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", re.MULTILINE)
NO_CHANGE = re.compile(r"^No change was built\.$", re.MULTILINE)
UNFILLED_WHO = frozenset({"who", "tbd", "todo", "unknown", "n/a"})
COMMIT = re.compile(r"\b[0-9a-f]{40}\b")
OWNER_ITEM = re.compile(r"classifier refusal|permission prompt", re.IGNORECASE)
IN_PROGRESS = "in_progress"
CLOSED = "closed"
LIMIT = 2
GUIDE = "the orchestration skill reference overseer.md shows the template"

Section = Callable[[str, str], str]
Says = Callable[[object], bool]


def _labels(value: object) -> list[str]:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [str(v) for v in value] if isinstance(value, list | tuple) else []


def _start(state: Any) -> dict[str, Any]:
    held = state.fields if state is not None else {}
    return {
        "labels": _labels(held.get(LABELS_FIELD)),
        "description": str(held.get(DESCRIPTION_FIELD) or ""),
        "status": state.status if state is not None else None,
        "moved": None,
        "resolution": str(held.get(RESOLUTION_FIELD) or ""),
    }


def views(events: Any, states: Mapping[str, Any], drafts: Sequence[Any]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for draft in drafts:
        payload = draft.payload
        named = draft.kind == events.KIND_FIELD and payload.get("name") in WATCHED
        if draft.kind not in (events.KIND_CREATED, events.KIND_STATUS) and not named:
            continue
        view = found.setdefault(draft.record, _start(states.get(draft.record)))
        if draft.kind == events.KIND_CREATED:
            view["labels"] = _labels(payload.get(LABELS_FIELD, view["labels"]))
            view["description"] = str(payload.get(DESCRIPTION_FIELD) or view["description"])
            view["status"] = payload.get("status", view["status"])
        elif draft.kind == events.KIND_FIELD and payload.get("name") == LABELS_FIELD:
            view["labels"] = _labels(payload.get("value"))
        elif draft.kind == events.KIND_FIELD and payload.get("name") == DESCRIPTION_FIELD:
            view["description"] = str(payload.get("value") or "")
        elif draft.kind == events.KIND_FIELD and payload.get("name") == RESOLUTION_FIELD:
            view["resolution"] = str(payload.get("value") or "")
        elif draft.kind == events.KIND_STATUS:
            view["status"] = view["moved"] = payload.get("status")
    return found


def _busy(states: Mapping[str, Any], record: str) -> list[str]:
    return sorted(
        key
        for key, state in states.items()
        if key != record
        and not state.tombstoned
        and state.status == IN_PROGRESS
        and LABEL in _labels(state.fields.get(LABELS_FIELD))
    )


def _cancelled_held(record: str, body: str) -> bool:
    who = DECIDED_BY.search(body)
    if who is None or who.group(1).strip().lower() in UNFILLED_WHO or who.group(1).startswith("<"):
        return False
    return (
        bool(DECIDED_AT.search(body))
        and re.search(rf"^Record:\s*{re.escape(record)}$", body, re.MULTILINE) is not None
        and bool(NO_CHANGE.search(body))
    )


def _cancelled_problem(record: str, text: str, section: Section) -> str:
    if _cancelled_held(record, section(text, CANCELLED)):
        return ""
    return (
        f"closing {record} as cancelled needs a {CANCELLED!r} section with 3 parts, each on its "
        "own line: 'Decided by: WHO', 'Decided at: UTC TIME like 2026-01-31T09:30:00Z' and "
        f"'Record: {record}', then the sentence 'No change was built.'"
    )


def problem(
    record: str, view: dict, states: Mapping[str, Any], section: Section, says: Says
) -> str:
    text = view["description"]
    missing = [h for h in SECTIONS if not says(section(text, h))]
    if missing:
        return (
            f"{record} is labelled {LABEL} and misses its value sections "
            f"{', '.join(missing)}; write each one in the description; {GUIDE}"
        )
    if OWNER_ITEM.search(section(text, FAILURE)):
        return (
            f"{record} names a classifier refusal or a permission prompt as its failure; that "
            "is an item for the person, not a defect to improve; report it to the orchestrator"
        )
    busy = _busy(states, record)
    if view["moved"] == IN_PROGRESS and len(busy) >= LIMIT:
        return (
            f"{record} would be the {LIMIT + 1}rd {LABEL} record in progress; at most {LIMIT} "
            f"run at once ({', '.join(busy)}); finish or release one first"
        )
    if view["moved"] == CLOSED and view.get("resolution") == CANCELLED_RESOLUTION:
        return _cancelled_problem(record, text, section)
    if view["moved"] == CLOSED and not COMMIT.search(section(text, AFTER)):
        return (
            f"closing {record} needs its after-measurement: a {AFTER!r} section with the "
            "script output and the full 40-character commit that recorded it"
        )
    return ""


def refuse(
    events: Any,
    states: Mapping[str, Any],
    drafts: Sequence[Any],
    shaping: Any,
    error: type[Exception],
) -> None:
    for record, view in views(events, states, drafts).items():
        if LABEL not in view["labels"] or (view["status"] == CLOSED and view["moved"] is None):
            continue
        found = problem(record, view, states, shaping.section_text, shaping.states_something)
        if found:
            raise error(found)
