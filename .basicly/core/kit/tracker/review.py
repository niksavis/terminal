from __future__ import annotations

import importlib.util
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
        raise ImportError(f"the tracker kit's {file_name} is missing from beside review.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily.py", "basicly_tracker_kit_lazily").later
events = _load("events.py", "basicly_tracker_kit_events")
shaping = _load("shaping.py", "basicly_tracker_kit_shaping")
label_shape = _load("label_shape.py", "basicly_tracker_kit_label_shape")
writers = _load("writers.py", "basicly_tracker_kit_writers")
process = _load("process_evidence.py", "basicly_tracker_kit_process_evidence")
closing_ = later("closing")

REVIEW_LABEL = shaping.REFINE_LABEL
IN_PROGRESS = "in_progress"


class UnreviewedError(process.evidence_checks.NextStepsError, events.LedgerError):
    pass


def _after(state: Any, drafts: Sequence[Any], record: str) -> dict[str, object]:

    fields = dict(state.fields) if state is not None else {}
    for draft in drafts:
        if draft.record == record and draft.kind == events.KIND_CREATED:
            fields.update(draft.payload)
        if draft.record == record and draft.kind == events.KIND_FIELD:
            fields[str(draft.payload.get("name"))] = draft.payload.get("value")
    return fields


def _labels(fields: Mapping[str, object]) -> set:
    return set(label_shape.labels_of(fields.get(label_shape.LABELS_FIELD)))


def _starts(drafts: Sequence[Any], record: str) -> bool:
    return any(
        draft.record == record
        and draft.kind == events.KIND_STATUS
        and draft.payload.get("status") == IN_PROGRESS
        for draft in drafts
    )


def _type_step(record: str, fields: Mapping[str, object]) -> str:
    if fields.get(shaping.TYPE_FIELD):
        return ""
    tool = _load("locate.py", "basicly_tracker_kit_locate").typed_in(_HERE / "cli.py", Path.cwd())
    command = f"{tool} update <ledger> {record} --field issue_type=task"
    return f"; it has no type: `{command}` sets it"


def _unreviewed(record: str, owed: Sequence[str], debt: Sequence[str]) -> str:

    shape = [heading for heading in owed if heading not in debt]
    review = [heading for heading in owed if heading in debt]
    told = f"{record} still owes {', '.join(owed)}, so the review is not done; "
    if not review:
        return told + f"fill them in the same update that removes {REVIEW_LABEL}"
    steps = [f"fill {', '.join(shape)} with update"] if shape else []
    steps.append(f"record {', '.join(review)} with `review <ledger> {record} --evidence <json>`")
    return told + ", then ".join(steps) + f", then remove {REVIEW_LABEL}"


def _closing_steps(missing: Sequence[str]) -> tuple[str, ...]:
    owes_review = any(heading != process.COMPLETION_HEADING for heading in missing)
    return ("review", "confirm", "close") if owes_review else ("confirm", "close")


def refuse(
    states: Mapping[str, Any],
    drafts: Sequence[Any],
    writer: str,
    template=None,
    *,
    found: Sequence[Any] = (),
) -> None:

    for record in sorted({draft.record for draft in drafts}):
        state = states.get(record)
        before = _labels(state.fields) if state is not None else set()
        fields = _after(state, drafts, record)
        marked = REVIEW_LABEL in _labels(fields)
        debt = process.readiness(found, record, fields, drafts, template=template)
        owed = shaping.refused(fields, template=template, process=debt)
        if REVIEW_LABEL in before and not marked:
            if not writer.startswith(writers.AGENT):
                raise UnreviewedError(
                    f"{record} waits for an agent review: only an agent removes the "
                    f"{REVIEW_LABEL} label, after it fills the missing detail"
                )
            if owed:
                raise UnreviewedError(_unreviewed(record, owed, debt))
        if _starts(drafts, record) and (marked or owed):
            why = f"it waits for an agent review ({REVIEW_LABEL})" if marked else "it owes "
            why += "" if marked else ", ".join(owed)
            note = (
                ""
                if marked or not debt
                else process.review_note(found, record, fields, drafts, template=template)
            )
            why += f" ({note})" if note else ""
            why += _type_step(record, fields)
            raise UnreviewedError(
                f"{record} cannot start: {why}; an agent reviews it and fills the missing "
                f"detail first",
                record,
                ("review", "claim"),
            )

        closing = any(
            draft.record == record
            and draft.kind == events.KIND_STATUS
            and draft.payload.get("status") == "closed"
            for draft in drafts
        )
        changed_resolution = any(
            draft.record == record
            and draft.kind == events.KIND_FIELD
            and draft.payload.get("name") == process.RESOLUTION_FIELD
            for draft in drafts
        )
        if changed_resolution and not closing:
            raise UnreviewedError(
                "set close_resolution only with closed status; use close --resolution --reason"
            )
        historical = state is not None and state.status == "closed" and not changed_resolution
        if closing and not historical:
            if waiting := closing_.open_followups(states, closing_.children(found), record):
                raise UnreviewedError(
                    f"{record} cannot close while a child has an open follow-up: "
                    f"{', '.join(waiting)}; add the missing tests and close them first"
                )
            resolution = fields.get(process.RESOLUTION_FIELD, "completed")
            if resolution not in ("completed", "cancelled"):
                raise UnreviewedError("close_resolution must be completed or cancelled")
            if not process._text(fields.get("close_reason")):
                raise UnreviewedError(
                    "closing requires a filled delivered reason; use close --reason"
                )
            if resolution == "completed":
                missing = (
                    *shaping.refused(fields, template=template),
                    *process.closing_owed(found, record, fields, drafts, template=template),
                )
                if missing:
                    note = (
                        process.review_note(found, record, fields, drafts, template=template)
                        if process.PLAN_HEADING in missing
                        else ""
                    )
                    raise UnreviewedError(
                        f"{record} cannot complete: it owes {', '.join(missing)}; "
                        f"{shaping.remedy(missing)}" + (f" ({note})" if note else ""),
                        record,
                        _closing_steps(missing),
                    )
