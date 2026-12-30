from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + file_name + " is missing from beside commands.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily.py", "basicly_tracker_kit_lazily").later
parent_progress = _load("parent_progress.py", "basicly_tracker_kit_parent_progress")
queries = _load("queries.py", "basicly_tracker_kit_queries")
label_shape = _load("label_shape.py", "basicly_tracker_kit_label_shape")
templates = _load("templates.py", "basicly_tracker_kit_templates")
writers = _load("writers.py", "basicly_tracker_kit_writers")
recurrence = _load("recurrence.py", "basicly_tracker_kit_recurrence")
values = _load("values.py", "basicly_tracker_kit_values")
holders = _load("holders.py", "basicly_tracker_kit_holders")
pin = _load("pin.py", "basicly_tracker_kit_pin")
forks = later("forks")
edges = later("edges")
review = _load("review.py", "basicly_tracker_kit_review")
claims = _load("claims.py", "basicly_tracker_kit_claims")
git_layout = _load("git_layout.py", "basicly_tracker_kit_git_layout")
vault_write = _load("vault_write.py", "basicly_tracker_kit_vault_write")
vault_hold = _load("vault_hold.py", "basicly_tracker_kit_vault_hold")
holder_writes = _load("holder_writes.py", "basicly_tracker_kit_holder_writes")
closing = later("closing")
process_write = _load("process_write.py", "basicly_tracker_kit_process_write")
fork_repair = _load("fork_repair.py", "basicly_tracker_kit_fork_repair")
differential = queries.differential
events = differential.events
ledger_keys = differential.ledger_keys
ids = events.ids

LABELS_FIELD = label_shape.LABELS_FIELD
LABEL_SEPARATOR = label_shape.LABEL_SEPARATOR
labels_of = label_shape.labels_of

CLOSED_STATUS = "closed"
CLOSE_REASON_FIELD = "close_reason"


class TrackerCommandError(events.LedgerError):
    pass


def environment() -> Mapping[str, str]:
    return os.environ


def _is_repository(path: Path) -> bool:
    return (path / ".git").exists() or (path / ".basicly").is_dir()


def _holds_ledger(path: Path) -> bool:
    return (
        any(path.glob(events.LOG_GLOB))
        or any(path.glob(events.PENDING_GLOB))
        or (path / templates.TEMPLATE_FILE).is_file()
    )


def resolve_ledger(directory: Path | str, *, starts: bool = False) -> Path:

    given = git_layout.shared_ledger(directory)
    _load("ledger_freeze.py", "basicly_tracker_kit_ledger_freeze").check_source(given)
    if _is_repository(given):
        raise TrackerCommandError(
            f"{given} is a repository, not a ledger; name the ledger directory inside it"
        )
    if starts:
        return given
    if vault_write.config_of(given) is not None:
        return given
    _ledger(given)
    if _holds_ledger(given) or not any(one.name != pin.PIN_FILE for one in given.iterdir()):
        return given
    raise TrackerCommandError(
        f"{given} holds no ledger ({events.LOG_GLOB} or {events.PENDING_GLOB}); "
        f"name the ledger directory"
    )


def _ledger(directory: Path | str) -> Path:

    ledger = Path(directory)
    if not ledger.is_dir():
        raise TrackerCommandError(str(ledger) + " is not a ledger directory")
    return ledger


@contextmanager
def writing(
    directory: Path | str, context: Any, needs: Any = None, *, starts: bool = False
) -> Iterator[Any]:
    admitted = vault_write.addressed(directory, context, environment())
    if admitted[2] is None and starts:
        admitted[0].mkdir(parents=True, exist_ok=True)
    elif admitted[2] is None:
        _ledger(admitted[0])
    with vault_hold.held(admitted, needs) as held:
        yield held


def _landed(held: Any, drafts: Sequence[Any], *, repeat: bool = False) -> list:
    return _append(held.ledger, drafts, held.context, held.lock, repeat=repeat)


def _needs(records: Sequence[str], **options: Any) -> Any:
    return vault_hold.Needs(tuple(records), **options)


PARENT_CHILD = values.record_types.PARENT_CHILD


def _update_needs(record: str, fields: Mapping[str, object], status: str) -> Any:
    refs = vault_hold.texts_of(fields.get(values.EXTERNAL_REF_FIELD))
    if refs is None:
        return None
    starts = status == holders.IN_PROGRESS
    return _needs(
        [record],
        around=bool(status) or values.record_types.TYPE_FIELD in fields,
        walk=(PARENT_CHILD, record) if starts else None,
        leaf=starts,
        texts=refs,
    )


def _create_needs(parents: Sequence[str], fields: Mapping[str, object], status: str) -> Any:
    refs = vault_hold.texts_of(fields.get(values.EXTERNAL_REF_FIELD))
    if refs is None or status == holders.IN_PROGRESS:
        return None
    return _needs(parents, names=True, texts=refs)


def _record_ids(ledger: Path) -> set[str]:
    held = vault_hold.vault_slice.names(ledger)
    return set(events.fold(events.read_events(ledger)[0]).records) if held is None else held


def _require(ledger: Path, record: str) -> Any:

    state = events.fold(events.read_events(ledger)[0]).records.get(record)
    if state is None or state.tombstoned:
        raise TrackerCommandError("the ledger holds no record " + record)
    return state


def _append(
    ledger: Path,
    drafts: Sequence[Any],
    context: Any,
    lock: Any,
    *,
    repeat: bool = False,
) -> list:
    write = vault_write.Write(ledger, context, lock, os.environ)
    return vault_write.land(write, drafts, repeat=repeat)


def update(  # noqa: PLR0913 — one argument per thing an update can set
    directory: Path | str,
    record: str,
    *,
    fields: Mapping[str, object] | None = None,
    status: str = "",
    add_labels: Sequence[str] = (),
    remove_labels: Sequence[str] = (),
    context: Any = None,
    if_seq: int | None = None,
    claimant: str = "",
) -> list:

    named = dict(fields or {})
    needs = _update_needs(record, named, status)
    with writing(directory, context, needs) as held:
        ledger = held.ledger
        if not named and not status and not add_labels and not remove_labels:
            raise TrackerCommandError("update " + record + " asks for no change")
        state = _require(ledger, record)
        if if_seq is not None:
            touched = {*named, *([LABELS_FIELD] if add_labels or remove_labels else [])}
            _refuse_stale(ledger, record, if_seq, touched | ({STATUS_NAME} if status else set()))
        drafts = [
            events.Draft(record, events.KIND_FIELD, {"name": name, "value": value})
            for name, value in sorted(named.items())
        ]
        if add_labels or remove_labels:
            resolved = label_shape.resolved_labels(state, add_labels, remove_labels)
            drafts.append(
                events.Draft(record, events.KIND_FIELD, {"name": LABELS_FIELD, "value": resolved})
            )
        if status:
            drafts.append(events.Draft(record, events.KIND_STATUS, {"status": status}))
        if not isinstance(held.context, vault_write.WriteContext) or held.context.target is None:
            drafts = holders.claimed_by({record: state}, drafts, claimant)
        return _landed(held, drafts)


STATUS_NAME = "status"


def _refuse_stale(ledger: Path, record: str, if_seq: int, touched: set[str]) -> None:

    changed = sorted(
        {
            STATUS_NAME if event.kind == events.KIND_STATUS else str(event.payload.get("name"))
            for event in events.read_events(ledger)[0]
            if event.record == record
            and event.seq > if_seq
            and event.kind in (events.KIND_FIELD, events.KIND_STATUS)
        }
        & touched
    )
    if changed:
        raise TrackerCommandError(
            f"{record} changed {', '.join(changed)} after you read it at seq {if_seq}; "
            f"reload it and apply your edit again"
        )


def close(
    directory: Path | str,
    records: Sequence[str],
    *,
    reason: str = "",
    resolution: str = "completed",
    context: Any = None,
) -> list:
    ending = closing.Ending(reason=reason, resolution=resolution)
    return close_with(directory, records, ending=ending, context=context)


def close_with(
    directory: Path | str, records: Sequence[str], *, ending: Any, context: Any = None
) -> list:

    replacing = [ending.superseded_by] if ids.is_record_id(ending.superseded_by) else []
    needs = _needs([*records, *replacing], around=True)
    resolution = ending.resolution
    extra: dict[str, object] = {}
    with writing(directory, context, needs) as held:
        ledger = held.ledger
        if not records:
            raise TrackerCommandError("close names no record")
        if ending.superseded_by:
            folded = events.fold(events.read_events(ledger)[0]).records
            extra[closing.SUPERSEDED_FIELD] = closing.superseded(folded, ending.superseded_by)
            resolution = "cancelled"
        drafts = []
        for record in records:
            _require(ledger, record)
            drafts += [
                events.Draft(
                    record,
                    events.KIND_FIELD,
                    {"name": name, "value": value}
                    | (
                        {review.process.VERSION_FIELD: review.process.VERSION}
                        if name in review.process.MANAGED_FIELDS
                        else {}
                    ),
                )
                for name, value in extra.items()
            ]
            if ending.reason:
                drafts.append(
                    events.Draft(
                        record,
                        events.KIND_FIELD,
                        {"name": CLOSE_REASON_FIELD, "value": ending.reason},
                    )
                )
            drafts.append(
                events.Draft(
                    record, events.KIND_FIELD, {"name": "close_resolution", "value": resolution}
                )
            )
            drafts.append(events.Draft(record, events.KIND_STATUS, {"status": CLOSED_STATUS}))
        return _landed(held, drafts)


def comment(
    directory: Path | str,
    record: str,
    text: str,
    *,
    context: Any = None,
) -> list:

    with writing(directory, context, _needs([record])) as held:
        ledger = held.ledger
        if not text:
            raise TrackerCommandError("a comment on " + record + " needs a body")
        _require(ledger, record)
        return _landed(held, [events.Draft(record, events.KIND_NOTE, {"text": text})])


def add_dependency(
    directory: Path | str,
    record: str,
    target: str,
    *,
    edge_type: str = "",
    context: Any = None,
) -> list:

    if not edge_type:
        edge_type = differential.DEFAULT_VOCABULARY.parent_child_type
    needs = _needs([record, target], walk=(edge_type, target))
    with writing(directory, context, needs) as held:
        ledger = held.ledger
        _require(ledger, record)
        _require(ledger, target)
        edges.refuse_edge(ledger, record, target, edge_type)
        edges.refuse_cycle(ledger, record, target, edge_type)
        payload = {
            ledger_keys.EDGE_FROM: record,
            ledger_keys.EDGE_TO: target,
            ledger_keys.EDGE_TYPE: edge_type,
        }
        return _landed(held, [events.Draft(record, events.KIND_EDGE, payload)])


def remove_dependency(
    directory: Path | str,
    record: str,
    target: str,
    *,
    edge_type: str = "blocks",
    context: Any = None,
) -> list:

    with writing(directory, context, _needs([record, target])) as held:
        ledger = held.ledger
        _require(ledger, record)
        edges.refuse_retraction(queries.views_and_children(ledger)[0], record, target, edge_type)
        payload = {
            ledger_keys.EDGE_FROM: record,
            ledger_keys.EDGE_TO: target,
            ledger_keys.EDGE_TYPE: edge_type,
        }
        drafts = [events.Draft(record, events.KIND_EDGE_RETRACTED, payload)]
        return _landed(held, drafts)


def reparent(
    directory: Path | str,
    record: str,
    parent: str,
    *,
    context: Any = None,
) -> list:

    needs = _needs([record, parent], walk=(PARENT_CHILD, parent))
    with writing(directory, context, needs) as held:
        ledger = held.ledger
        _require(ledger, record)
        _require(ledger, parent)
        drafts = edges.move_drafts(ledger, record, parent)
        return _landed(held, drafts, repeat=True)


def delete(
    directory: Path | str,
    record: str,
    *,
    context: Any = None,
) -> list:

    with writing(directory, context, _needs([record])) as held:
        ledger = held.ledger
        _require(ledger, record)
        return _landed(held, [events.Draft(record, events.KIND_TOMBSTONE, {})])


def create_root(
    directory: Path | str,
    fields: Mapping[str, object],
    *,
    prefix: str,
    status: str = "open",
    context: Any = None,
) -> list:

    prefix = vault_write.prefix(directory, prefix)
    needs = _create_needs([], fields, status)
    with writing(directory, context, needs, starts=True) as held:
        ledger = held.ledger
        record = ids.mint_root_id(prefix, ids.minted_ever(_record_ids(ledger)))
        drafts = [
            events.Draft(record, events.KIND_CREATED, dict(fields)),
            events.Draft(record, events.KIND_STATUS, {"status": status}),
        ]
        return _landed(held, drafts)


def create_child(
    directory: Path | str,
    parent: str,
    fields: Mapping[str, object],
    *,
    status: str = "open",
    context: Any = None,
) -> list:

    needs = _create_needs([parent], fields, status)
    with writing(directory, context, needs) as held:
        ledger = held.ledger
        _require(ledger, parent)
        record = ids.next_child_id(parent, _record_ids(ledger))
        edge = {
            ledger_keys.EDGE_FROM: record,
            ledger_keys.EDGE_TO: parent,
            ledger_keys.EDGE_TYPE: differential.DEFAULT_VOCABULARY.parent_child_type,
        }
        drafts = [
            events.Draft(record, events.KIND_CREATED, dict(fields)),
            events.Draft(record, events.KIND_STATUS, {"status": status}),
            events.Draft(record, events.KIND_EDGE, edge),
        ]
        return _landed(held, drafts)


def migrate_fields(directory: Path | str, *, context: Any = None) -> list:

    shaping = values.fields.shaping
    with writing(directory, context) as held:
        ledger = held.ledger
        states = events.fold(events.read_events(ledger)[0]).records
        drafts = []
        for record, state in sorted(states.items()):
            if state.tombstoned or state.status == CLOSED_STATUS:
                continue
            body = state.fields.get(shaping.DESCRIPTION_FIELD)
            text = body if isinstance(body, str) else ""
            for heading, name in shaping.SECTIONS:
                before = state.fields.get(name)
                entries = shaping.section_entries(text, heading) or tuple(
                    line for line in shaping.section_text(text, heading).splitlines() if line
                )
                if entries and not (isinstance(before, str) and before.strip()):
                    value = "\n".join(f"- {entry}" for entry in entries)
                    payload = {"name": name, "value": value}
                    drafts.append(events.Draft(record, events.KIND_FIELD, payload))
        return _landed(held, drafts) if drafts else []


record_process = process_write.record_process
assign = holder_writes.assign
claim = holder_writes.claim
unassign = holder_writes.unassign
mark_ready = holder_writes.mark_ready
resolve = fork_repair.resolve
