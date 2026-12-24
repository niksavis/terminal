from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType, ModuleType


class LedgerError(Exception):
    pass


class InvalidEventError(LedgerError):
    pass


class FrozenLedgerError(LedgerError):
    exit_code = 2


class LockUnavailableError(LedgerError):
    retryable = True


class RecordsInCIError(LedgerError):
    pass


_HERE = Path(__file__).resolve().parent
_IDS_MODULE_NAME = "basicly_tracker_kit_ids"


def _load_sibling(file_name: str, module_name: str) -> ModuleType:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise LedgerError(f"the tracker kit's {file_name} is missing from beside events.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


ids = _load_sibling("ids.py", _IDS_MODULE_NAME)
locking = _load_sibling("locking.py", "basicly_tracker_kit_locking")
ledger_files = _load_sibling("ledger_files.py", "basicly_tracker_kit_ledger_files")
RECORDS_GUARD = "BASICLY_CI_NO_RECORDS"
_GUARD_SOURCE = (
    _load_sibling("git_runner.py", "basicly_tracker_kit_git_runner")
    if (_HERE / "git_runner.py").is_file()
    else None
)


def records_guard_roots() -> tuple[Path, ...]:
    named = "" if _GUARD_SOURCE is None else _GUARD_SOURCE.environment_value(RECORDS_GUARD)
    return tuple(Path(part).resolve() for part in named.split(os.pathsep) if part)


def refuse_records_in_ci(path: Path | str) -> None:
    target = Path(path).resolve()
    if any(target.is_relative_to(root / ".basicly") for root in records_guard_roots()):
        raise RecordsInCIError("CI never reads tracker records; run this check locally, outside CI")


LOG_GLOB = ledger_files.LOG_GLOB
INITIAL_LOG_NAME = ledger_files.INITIAL_LOG_NAME

PENDING_GLOB = ledger_files.PENDING_GLOB
_PENDING_PREFIX, _, _PENDING_SUFFIX = PENDING_GLOB.partition("*")
WRITER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

GIT_DIR_NAME = ".git"
_GIT_HEAD = "HEAD"
_GIT_REF_MARK = "ref:"
_GIT_DIR_MARK = "gitdir:"
_GIT_BRANCH_PREFIX = "refs/heads/"
DETACHED_WRITER = "detached"
_BRANCH_WRITER = "branch"
_SLUG_DIGEST = 16
_SLUG_KEPT = 64 - _SLUG_DIGEST - 1
_HASHED_WRITER = re.compile(rf"^.+-[0-9a-f]{{{_SLUG_DIGEST}}}$")

LOCK_NAME = locking.LEDGER_LOCK_NAME

TRUNCATABLE_KEYS = frozenset({"text", "value", "output", "detail"})

FOLD_READ_KEYS = frozenset({
    "approved_by",
    "artifact",
    "asserted_at",
    "asserted_by",
    "body",
    "checkpoint",
    "edge_type",
    "from",
    "gate",
    "import_digest",
    "imported_from",
    "name",
    "passed",
    "provenance",
    "provider",
    "source_id",
    "spend_micros",
    "status",
    "target",
    "to",
    "type",
    "value",
})

BUFFER_CHUNK_BYTES = 8192
MAX_TEXT_BYTES = 4096

DEFAULT_LOCK_TIMEOUT_S = 5.0
LOCK_POLL_S = 0.01


KIND_CREATED = "created"
KIND_FIELD = "field"
KIND_STATUS = "status"
KIND_NOTE = "note"
KIND_COMMENT = "comment"
KIND_DISPATCH = "dispatch"
KIND_TOMBSTONE = "tombstone"
KIND_EDGE = "edge"
KIND_EDGE_RETRACTED = "edge_retracted"
KIND_GATE = "gate"
KIND_CHECKPOINT = "checkpoint"
KIND_ARTIFACT = "artifact"
KIND_WITHDRAWN = "withdrawn"

KNOWN_KINDS = frozenset({
    KIND_CREATED,
    KIND_FIELD,
    KIND_STATUS,
    KIND_NOTE,
    KIND_COMMENT,
    KIND_DISPATCH,
    KIND_TOMBSTONE,
    KIND_EDGE,
    KIND_EDGE_RETRACTED,
    KIND_GATE,
    KIND_CHECKPOINT,
    KIND_ARTIFACT,
    KIND_WITHDRAWN,
})

KIND_TEXT_BYTES = MappingProxyType({
    KIND_CREATED: None,
    KIND_ARTIFACT: None,
    KIND_FIELD: MAX_TEXT_BYTES,
    KIND_STATUS: MAX_TEXT_BYTES,
    KIND_NOTE: MAX_TEXT_BYTES,
    KIND_COMMENT: MAX_TEXT_BYTES,
    KIND_DISPATCH: MAX_TEXT_BYTES,
    KIND_TOMBSTONE: MAX_TEXT_BYTES,
    KIND_EDGE: MAX_TEXT_BYTES,
    KIND_EDGE_RETRACTED: MAX_TEXT_BYTES,
    KIND_GATE: MAX_TEXT_BYTES,
    KIND_CHECKPOINT: MAX_TEXT_BYTES,
    KIND_WITHDRAWN: MAX_TEXT_BYTES,
})

PROSE_KINDS = frozenset({KIND_NOTE, KIND_COMMENT})

APPLIED = "applied"
DELEGATED = "delegated"
UNKNOWN = "unknown"

DELEGATED_KINDS = MappingProxyType({
    KIND_EDGE: "provenance.fold_edges",
    KIND_EDGE_RETRACTED: "differential.views_from_events",
    KIND_GATE: "gates.fold_gates",
})

KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

EVENT_FAMILY = "ev"

KNOWN_FIELDS = frozenset({"id", "record", "seq", "kind", "actor", "ts", "payload", "totals"})

WITHDRAWN_PLACEHOLDER = ""
WITHDRAWN_SUFFIX = "_withdrawn"
WITHDRAWN_FROM = "withdrawn_from"

WITHDRAWN_TARGET = "target"
WITHDRAWN_REASON = "reason"

UNATTRIBUTED_ACTOR = "unattributed:no-actor-supplied"

DATE_CREATED = "created"
DATE_UPDATED = "updated"
DATE_CLOSED = "closed"
DATE_ASSIGNED = "assigned"
CLOSING_STATUS = "closed"
HOLDER_FIELD = "assignee"
TAKE_KEY = "taken"
IMPORT_MARK_KEY = "imported_from"
IMPORTED_TIME_KEYS = MappingProxyType({
    DATE_CREATED: "created_at",
    DATE_UPDATED: "updated_at",
    DATE_CLOSED: "closed_at",
})
ASSERTED_AT_KEY = "asserted_at"


@dataclass(frozen=True)
class Totals:
    events: int = 0
    attempts: int = 0
    spend_micros: int = 0
    status: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "events": self.events,
            "attempts": self.attempts,
            "spend_micros": self.spend_micros,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Totals:

        values = {}
        for name in ("events", "attempts", "spend_micros"):
            value = raw.get(name, 0)
            if not _is_int(value):
                raise InvalidEventError(f"totals.{name} must be an integer, got {value!r}")
            values[name] = int(value)  # type: ignore[arg-type]
        status = raw.get("status")
        if status is not None and not isinstance(status, str):
            raise InvalidEventError(f"totals.status must be a string or null, got {status!r}")
        return cls(status=status, **values)


def accumulate(previous: Totals, kind: str, payload: Mapping[str, object]) -> Totals:

    spend = payload.get("spend_micros", 0)
    if not _is_int(spend):
        raise InvalidEventError(
            f"spend_micros must be an integer number of micro-units, got {spend!r}: "
            f"a float sum is exact only for the order it was taken in"
        )
    status = previous.status
    if kind == KIND_STATUS:
        recorded = payload.get("status")
        if not isinstance(recorded, str):
            raise InvalidEventError(
                f"a {KIND_STATUS} event needs a string status, got {recorded!r}"
            )
        status = recorded
    return Totals(
        events=previous.events + 1,
        attempts=previous.attempts + (1 if kind == KIND_DISPATCH else 0),
        spend_micros=previous.spend_micros + int(spend),  # type: ignore[arg-type]
        status=status,
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class Draft:
    record: str
    kind: str
    payload: Mapping[str, object] = field(default_factory=dict)
    actor: str = ""
    generation: int = 1


@dataclass(frozen=True)
class Event:
    id: str
    record: str
    seq: int
    kind: str
    actor: str
    ts: str
    payload: Mapping[str, object] = field(default_factory=dict)
    totals: Totals = field(default_factory=Totals)
    extra: Mapping[str, object] = field(default_factory=dict)


def canonical_key(event: Event) -> tuple[str, int, str]:

    return (event.record, event.seq, event.id)


def canonical_order(events: Iterable[Event]) -> list[Event]:

    collected = list(events)
    if len(collected) < MEMO_MIN_EVENTS:
        return _ordered(collected)
    held = _memo(collected)
    with _MEMO_LOCK:
        if held.ordered is None:
            held.ordered = _ordered(held.events)
    return list(held.ordered)


def _ordered(events: list[Event]) -> list[Event]:
    seen: set[str] = set()
    ordered = []
    for event in sorted(events, key=canonical_key):
        if event.id in seen:
            continue
        seen.add(event.id)
        ordered.append(event)
    return ordered


def event_id_for(
    record: str, kind: str, payload: Mapping[str, object], *, generation: int = 1
) -> str:

    content = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return ids.evidence_id(  # type: ignore[attr-defined]
        record, kind, content, family=EVENT_FAMILY, generation=generation
    )


def generation_bounds(existing: Sequence[Event]) -> dict[str, int]:
    bounds: dict[str, int] = {}
    for event in canonical_order(existing):
        bounds[event.record] = bounds.get(event.record, 0) + 1
    return bounds


def generation_of(event: Event, bound: int) -> int | None:
    for generation in range(1, bound + 1):
        if event.id == event_id_for(event.record, event.kind, event.payload, generation=generation):
            return generation
    return None


def retired_ids(existing: Iterable[Event]) -> set[str]:
    return {
        retired
        for event in existing
        if isinstance(retired := event.payload.get(WITHDRAWN_FROM), str)
    }


def reserved_ids(existing: Sequence[Event]) -> set[str]:
    return {event.id for event in existing} | retired_ids(existing)


def available_generation(
    record: str, kind: str, payload: Mapping[str, object], taken: set[str]
) -> int:
    generation = 1
    while event_id_for(record, kind, payload, generation=generation) in taken:
        generation += 1
    return generation


def to_json(event: Event) -> str:

    obj: dict[str, object] = dict(event.extra)
    obj.update({
        "id": event.id,
        "record": event.record,
        "seq": event.seq,
        "kind": event.kind,
        "actor": event.actor,
        "ts": event.ts,
        "payload": dict(event.payload),
        "totals": event.totals.as_dict(),
    })
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return ledger_files.one_line(encoded)


def from_json(line: str) -> Event:

    try:
        raw = json.loads(line)
    except ValueError as exc:
        raise InvalidEventError(f"not JSON: {exc}") from exc
    return from_raw(raw)


def from_raw(raw: object) -> Event:
    if not isinstance(raw, dict):
        raise InvalidEventError(f"not a JSON object: {type(raw).__name__}")
    for name in ("id", "record", "kind", "actor", "ts"):
        if not isinstance(raw.get(name), str):
            raise InvalidEventError(f"{name} must be a string, got {raw.get(name)!r}")
    if not _is_int(raw.get("seq")):
        raise InvalidEventError(f"seq must be an integer, got {raw.get('seq')!r}")
    payload = raw.get("payload", {})
    if not isinstance(payload, dict):
        raise InvalidEventError(f"payload must be an object, got {type(payload).__name__}")
    totals = raw.get("totals", {})
    if not isinstance(totals, dict):
        raise InvalidEventError(f"totals must be an object, got {type(totals).__name__}")
    return Event(
        id=raw["id"],
        record=raw["record"],
        seq=int(raw["seq"]),
        kind=raw["kind"],
        actor=raw["actor"],
        ts=raw["ts"],
        payload=payload,
        totals=Totals.from_dict(totals),
        extra={key: value for key, value in raw.items() if key not in KNOWN_FIELDS},
    )


@dataclass(frozen=True)
class Withdrawal:
    record: str
    target: str
    reason: str
    at: str


@dataclass
class RecordState:
    record: str
    status: str | None = None
    fields: dict[str, object] = field(default_factory=dict)
    comments: list[str] = field(default_factory=list)
    checkpoints: dict[str, str] = field(default_factory=dict)
    artifacts: dict[str, object] = field(default_factory=dict)
    tombstoned: bool = False
    totals: Totals = field(default_factory=Totals)
    max_seq: int = 0
    dates: dict[str, str | None] = field(
        default_factory=lambda: dict.fromkeys((
            DATE_CREATED,
            DATE_UPDATED,
            DATE_CLOSED,
            DATE_ASSIGNED,
        ))
    )
    contested: list[str] = field(default_factory=list)


@dataclass
class FoldResult:
    records: dict[str, RecordState] = field(default_factory=dict)
    delegated_kinds: dict[str, int] = field(default_factory=dict)
    unknown_kinds: dict[str, int] = field(default_factory=dict)
    duplicate_ids: list[str] = field(default_factory=list)
    forked: list[str] = field(default_factory=list)
    mismatched_totals: list[str] = field(default_factory=list)
    withdrawals: list[Withdrawal] = field(default_factory=list)


LABELS_FIELD = "labels"
LABEL_SEPARATOR = ","


def labels_of(value: object) -> tuple:

    if isinstance(value, str):
        return tuple(part for part in (raw.strip() for raw in value.split(LABEL_SEPARATOR)) if part)
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    return ()


def settled_field(name: str, value: object) -> object:
    return list(labels_of(value)) if name == LABELS_FIELD else value


def _apply_created(state: RecordState, payload: Mapping[str, object]) -> None:
    state.fields.update({name: settled_field(name, value) for name, value in payload.items()})


def _apply_field(state: RecordState, payload: Mapping[str, object]) -> None:
    name = payload.get("name")
    if not isinstance(name, str):
        raise InvalidEventError(f"a {KIND_FIELD} event needs a string name, got {name!r}")
    state.fields[name] = settled_field(name, payload.get("value"))


def _apply_status(state: RecordState, payload: Mapping[str, object]) -> None:
    state.status = payload["status"]  # type: ignore[assignment]


def _apply_note(state: RecordState, payload: Mapping[str, object]) -> None:
    text = payload.get("text", "")
    if not isinstance(text, str):
        raise InvalidEventError(f"a {KIND_NOTE} event needs string text, got {text!r}")
    state.comments.append(text)


def _apply_checkpoint(state: RecordState, payload: Mapping[str, object]) -> None:

    name = payload.get("checkpoint")
    if not isinstance(name, str) or not name:
        raise InvalidEventError(f"a {KIND_CHECKPOINT} event needs a checkpoint name, got {name!r}")
    approver = payload.get("approved_by", "")
    if not isinstance(approver, str):
        raise InvalidEventError(
            f"a {KIND_CHECKPOINT} event needs a string approved_by, got {approver!r}"
        )
    state.checkpoints[name] = approver


def _apply_artifact(state: RecordState, payload: Mapping[str, object]) -> None:

    kind = payload.get("artifact")
    if not isinstance(kind, str) or not kind:
        raise InvalidEventError(f"an {KIND_ARTIFACT} event needs an artifact kind, got {kind!r}")
    state.artifacts[kind] = payload.get("body")


def _withdrawal_facts(payload: Mapping[str, object]) -> tuple[str, str]:

    target = payload.get(WITHDRAWN_TARGET)
    reason = payload.get(WITHDRAWN_REASON)
    if not isinstance(target, str) or not target:
        raise InvalidEventError(
            f"a {KIND_WITHDRAWN} event needs the {WITHDRAWN_TARGET} event id, got {target!r}"
        )
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidEventError(
            f"a {KIND_WITHDRAWN} event needs a {WITHDRAWN_REASON}, got {reason!r}"
        )
    return target, reason


def _apply_withdrawn(result: FoldResult, event: Event) -> None:
    target, reason = _withdrawal_facts(event.payload)
    result.withdrawals.append(
        Withdrawal(record=event.record, target=target, reason=reason, at=event.ts)
    )


def _apply_tombstone(state: RecordState, payload: Mapping[str, object]) -> None:  # noqa: ARG001
    state.tombstoned = True


_HANDLERS: dict[str, Callable[[RecordState, Mapping[str, object]], None]] = {
    KIND_CREATED: _apply_created,
    KIND_FIELD: _apply_field,
    KIND_STATUS: _apply_status,
    KIND_NOTE: _apply_note,
    KIND_COMMENT: _apply_note,
    KIND_TOMBSTONE: _apply_tombstone,
    KIND_CHECKPOINT: _apply_checkpoint,
    KIND_ARTIFACT: _apply_artifact,
}

APPLIED_KINDS = frozenset(_HANDLERS) | {KIND_DISPATCH, KIND_WITHDRAWN}


def classify_kind(kind: str) -> str:

    if kind in APPLIED_KINDS:
        return APPLIED
    if kind in DELEGATED_KINDS:
        return DELEGATED
    return UNKNOWN


def copy_state(state: RecordState) -> RecordState:
    return RecordState(
        record=state.record,
        status=state.status,
        fields=dict(state.fields),
        comments=list(state.comments),
        checkpoints=dict(state.checkpoints),
        artifacts=dict(state.artifacts),
        tombstoned=state.tombstoned,
        totals=state.totals,
        max_seq=state.max_seq,
        dates=dict(state.dates),
        contested=list(state.contested),
    )


def _instant_key(stamp: str) -> tuple[str, str]:
    whole, _, fraction = stamp.rstrip("Z").partition(".")
    return whole, fraction.ljust(9, "0")


def _asserted(event: Event, value: object) -> str:

    if event.payload.get(IMPORT_MARK_KEY) and isinstance(value, str) and value:
        return value
    return event.ts


def _date(state: RecordState, event: Event) -> None:

    dates = state.dates
    payload = event.payload
    if event.kind == KIND_CREATED:
        created = _asserted(event, payload.get(IMPORTED_TIME_KEYS[DATE_CREATED]))
        dates[DATE_CREATED] = dates[DATE_CREATED] or created
        moment = _asserted(event, payload.get(IMPORTED_TIME_KEYS[DATE_UPDATED]))
    elif event.kind == KIND_STATUS:
        closing = payload.get("status") == CLOSING_STATUS
        held = state.fields.get(IMPORTED_TIME_KEYS[DATE_CLOSED])
        moment = _asserted(
            event, held if closing else payload.get(IMPORTED_TIME_KEYS[DATE_UPDATED])
        )
        dates[DATE_CLOSED] = moment if closing else None
    else:
        moment = _asserted(event, payload.get(ASSERTED_AT_KEY))
    latest = dates[DATE_UPDATED]
    imported = bool(payload.get(IMPORT_MARK_KEY))
    if not imported or latest is None or _instant_key(moment) > _instant_key(latest):
        dates[DATE_UPDATED] = moment


def _holder_change(state: RecordState, event: Event) -> tuple[str, str] | None:

    payload = event.payload
    if event.kind == KIND_FIELD and payload.get("name") == HOLDER_FIELD:
        return str(state.fields.get(HOLDER_FIELD) or ""), str(payload.get("value") or "")
    if event.kind == KIND_CREATED and HOLDER_FIELD in payload:
        return "", str(payload.get(HOLDER_FIELD) or "")
    return None


def _hold(state: RecordState, event: Event) -> None:

    change = _holder_change(state, event)
    if change is None:
        return
    before, after = change
    taken = bool(event.payload.get(TAKE_KEY))
    if before and after and before != after and not taken:
        state.contested = sorted({*state.contested, before, after})
    elif taken or not after:
        state.contested = []
    if after != before:
        state.dates[DATE_ASSIGNED] = event.ts if after else None


MEMO_ENTRIES = 16
MEMO_MIN_EVENTS = 64
_MEMO_LOCK = threading.RLock()


@dataclass
class _Memo:
    events: list[Event]
    ordered: list[Event] | None = None
    folded: FoldResult | None = None
    grouped: Mapping[str, tuple[Event, ...]] | None = None
    fields: Mapping[str, Mapping[str, object]] | None = None


_MEMOS: dict[tuple[int, ...], _Memo] = {}


def _memo(collected: list[Event]) -> _Memo:

    key = tuple(map(id, collected))
    with _MEMO_LOCK:
        held = _MEMOS.pop(key, None) or _Memo(collected)
        _MEMOS[key] = held
        while len(_MEMOS) > MEMO_ENTRIES:
            del _MEMOS[next(iter(_MEMOS))]
    return held


def _copied(result: FoldResult) -> FoldResult:
    return FoldResult(
        records={name: copy_state(state) for name, state in result.records.items()},
        delegated_kinds=dict(result.delegated_kinds),
        unknown_kinds=dict(result.unknown_kinds),
        duplicate_ids=list(result.duplicate_ids),
        forked=list(result.forked),
        mismatched_totals=list(result.mismatched_totals),
        withdrawals=list(result.withdrawals),
    )


def _shared_fold(collected: list[Event]) -> FoldResult:
    if len(collected) < MEMO_MIN_EVENTS:
        return _folded(collected)
    held = _memo(collected)
    with _MEMO_LOCK:
        if held.folded is None:
            held.folded = _folded(held.events)
    return held.folded


def fold(events: Iterable[Event], *, seed: Mapping[str, RecordState] | None = None) -> FoldResult:

    collected = list(events)
    if seed is not None or len(collected) < MEMO_MIN_EVENTS:
        return _folded(collected, seed)
    return _copied(_shared_fold(collected))


def _grouped(ordered: list[Event]) -> Mapping[str, tuple[Event, ...]]:
    grouped: dict[str, list[Event]] = {}
    for event in ordered:
        grouped.setdefault(event.record, []).append(event)
    return MappingProxyType({record: tuple(held) for record, held in grouped.items()})


def _fields(folded: FoldResult) -> Mapping[str, Mapping[str, object]]:
    return MappingProxyType({
        name: MappingProxyType(state.fields) for name, state in folded.records.items()
    })


def record_index(
    events: Iterable[Event],
) -> tuple[Mapping[str, Mapping[str, object]], Mapping[str, tuple[Event, ...]]]:

    collected = list(events)
    if len(collected) < MEMO_MIN_EVENTS:
        return _fields(_folded(collected)), _grouped(_ordered(collected))
    held = _memo(collected)
    with _MEMO_LOCK:
        if held.fields is None:
            if held.folded is None:
                held.folded = _folded(held.events)
            held.fields = _fields(held.folded)
        if held.grouped is None:
            if held.ordered is None:
                held.ordered = _ordered(held.events)
            held.grouped = _grouped(held.ordered)
    return held.fields, held.grouped


def fields_by_record(events: Iterable[Event]) -> Mapping[str, Mapping[str, object]]:
    return record_index(events)[0]


def _folded(collected: list[Event], seed: Mapping[str, RecordState] | None = None) -> FoldResult:
    result = FoldResult()
    if seed is not None:
        result.records = {name: copy_state(state) for name, state in seed.items()}
    counts: dict[str, int] = {}
    for event in collected:
        counts[event.id] = counts.get(event.id, 0) + 1
    result.duplicate_ids = sorted(key for key, count in counts.items() if count > 1)
    ordered = canonical_order(collected)
    claimed: dict[str, set[int]] = {}
    for event in ordered:
        state = result.records.setdefault(event.record, RecordState(record=event.record))
        sequences = claimed.setdefault(event.record, set())
        if event.seq in sequences and event.record not in result.forked:
            result.forked.append(event.record)
        sequences.add(event.seq)
        state.max_seq = max(state.max_seq, event.seq)
        state.totals = accumulate(state.totals, event.kind, event.payload)
        if event.totals != state.totals:
            result.mismatched_totals.append(event.id)
        _date(state, event)
        _hold(state, event)
        if event.kind == KIND_WITHDRAWN:
            _apply_withdrawn(result, event)
            continue
        handler = _HANDLERS.get(event.kind)
        if handler is not None:
            handler(state, event.payload)
            continue
        classified = classify_kind(event.kind)
        if classified == DELEGATED:
            result.delegated_kinds[event.kind] = result.delegated_kinds.get(event.kind, 0) + 1
        elif classified == UNKNOWN:
            result.unknown_kinds[event.kind] = result.unknown_kinds.get(event.kind, 0) + 1
    return result


@dataclass(frozen=True)
class Quarantine:
    path: Path
    line_number: int
    line: str
    reason: str


def log_paths(directory: Path | str) -> list[Path]:

    return ledger_files.log_paths(directory)


def pending_paths(directory: Path | str) -> list[Path]:

    return ledger_files.pending_paths(directory)


def ledger_paths(directory: Path | str) -> list[Path]:

    return log_paths(directory) + pending_paths(directory)


def pending_path(directory: Path | str, writer: str) -> Path:

    if not WRITER_PATTERN.match(writer):
        raise LedgerError(
            f"writer {writer!r} must match {WRITER_PATTERN.pattern}: it becomes a file name, "
            f"so a slash or a leading dot would escape the ledger directory"
        )
    return Path(directory) / f"{_PENDING_PREFIX}{writer}{_PENDING_SUFFIX}"


def writer_of(path: Path | str) -> str:

    name = Path(path).name
    if not name.startswith(_PENDING_PREFIX) or not name.endswith(_PENDING_SUFFIX):
        raise LedgerError(f"{name} is not a pending shard")
    return name[len(_PENDING_PREFIX) : -len(_PENDING_SUFFIX)]


def _git_dir(start: Path) -> Path | None:

    for directory in (start, *start.parents):
        candidate = directory / GIT_DIR_NAME
        if candidate.is_dir():
            return candidate
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8").strip()
            if text.startswith(_GIT_DIR_MARK):
                linked = Path(text[len(_GIT_DIR_MARK) :].strip())
                return linked if linked.is_absolute() else (directory / linked).resolve()
    return None


def _slug(text: str) -> str:

    if WRITER_PATTERN.match(text) and not _HASHED_WRITER.match(text):
        return text
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-._")[:_SLUG_KEPT].rstrip("-._")
    return f"{cleaned or _BRANCH_WRITER}-{_digest_of(text)}"


def _digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:_SLUG_DIGEST]


def derive_writer(directory: Path | str) -> str | None:

    git_dir = _git_dir(Path(directory).resolve())
    if git_dir is None:
        return None
    try:
        head = (git_dir / _GIT_HEAD).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not head.startswith(_GIT_REF_MARK):
        return f"{DETACHED_WRITER}-{_digest_of(git_dir.resolve().as_posix())}"
    ref = head[len(_GIT_REF_MARK) :].strip()
    branch = ref.removeprefix(_GIT_BRANCH_PREFIX)
    return _slug(branch)


Stamp = tuple[int, int, int, int]


def file_stamp(path: Path) -> Stamp | None:
    try:
        held = path.stat()
    except FileNotFoundError:
        return None
    return held.st_dev, held.st_ino, held.st_size, held.st_mtime_ns


def _decoded(data: bytes) -> str:
    if not data.endswith(b"\n"):
        begin, kept, _torn = ledger_files.last_line(data)
        data = data[:begin] + kept
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


class StampedFiles:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._held: dict[Path, tuple[Stamp, str | bytes, object]] = {}
        self._lock = threading.Lock()

    def held(self, path: Path, stamp: Stamp, content: str | bytes) -> object | None:
        entry = self._held.get(path.absolute())
        if entry is None or entry[0] != stamp or entry[1] != content:
            return None
        return entry[2]

    def keep(self, path: Path, stamp: Stamp, content: str | bytes, value: object) -> None:
        key = path.absolute()
        with self._lock:
            self._held.pop(key, None)
            self._held[key] = (stamp, content, value)
            while len(self._held) > self.limit:
                del self._held[next(iter(self._held))]


PARSED_LOGS = 32


@dataclass(frozen=True)
class _Parsed:
    events: tuple[Event, ...]
    quarantined: tuple[Quarantine, ...]


_PARSED = StampedFiles(PARSED_LOGS)


def read_log(path: Path | str) -> tuple[list[Event], list[Quarantine]]:

    refuse_records_in_ci(path)
    file_path = Path(path)
    stamp = file_stamp(file_path)
    if stamp is None:
        return [], []
    try:
        data = file_path.read_bytes()
    except FileNotFoundError:
        return [], []
    parsed = _PARSED.held(file_path, stamp, data)
    if not isinstance(parsed, _Parsed):
        found, quarantined = _parse_log(file_path, _decoded(data))
        parsed = _Parsed(tuple(found), tuple(quarantined))
        _PARSED.keep(file_path, stamp, data, parsed)
    return list(parsed.events), [replace(bad, path=file_path) for bad in parsed.quarantined]


def _parse_log(file_path: Path, text: str) -> tuple[list[Event], list[Quarantine]]:
    complete = text.endswith("\n")
    lines = ledger_files.lines(text)
    events: list[Event] = []
    quarantined: list[Quarantine] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            events.append(from_json(line))
        except InvalidEventError as exc:
            torn = number == len(lines) and not complete
            if not torn:
                quarantined.append(Quarantine(file_path, number, line, str(exc)))
    return events, quarantined


def read_events_from(paths: Sequence[Path]) -> tuple[list[Event], list[Quarantine]]:
    events: list[Event] = []
    quarantined: list[Quarantine] = []
    for path in paths:
        found, bad = read_log(path)
        events.extend(found)
        quarantined.extend(bad)
    return events, quarantined


def read_events(directory: Path | str) -> tuple[list[Event], list[Quarantine]]:
    refuse_records_in_ci(directory)
    return read_events_from(ledger_paths(directory))


def append_target(directory: Path | str, *, writer: str | None = None) -> Path:

    chosen = writer if writer is not None else derive_writer(directory)
    if chosen:
        return pending_path(directory, chosen)
    paths = log_paths(directory)
    return paths[-1] if paths else Path(directory) / INITIAL_LOG_NAME


class LedgerLock:
    def __init__(
        self,
        directory: Path | str,
        *,
        timeout_s: float = DEFAULT_LOCK_TIMEOUT_S,
        poll_s: float = LOCK_POLL_S,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.path = Path(directory) / LOCK_NAME
        self._timeout_s = timeout_s
        self._poll_s = poll_s
        self._monotonic = monotonic
        self._sleep = sleep
        self._handle: int | None = None

    @property
    def held(self) -> bool:
        return self._handle is not None

    def acquire(self) -> LedgerLock:
        if self.held:
            raise LedgerError(
                f"this writer already owns {self.path}; release it before acquiring again"
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = os.open(str(self.path), os.O_CREAT | os.O_RDWR, 0o600)
        deadline = self._monotonic() + self._timeout_s
        acquired = False
        try:
            while not locking.try_exclusive(handle):
                if self._monotonic() >= deadline:
                    break
                self._sleep(self._poll_s)
            else:
                acquired = True
        finally:
            if not acquired:
                os.close(handle)
        if not acquired:
            raise LockUnavailableError(f"another writer holds {self.path} after {self._timeout_s}s")
        self._handle = handle
        return self

    def release(self) -> None:
        if self._handle is None:
            return
        handle, self._handle = self._handle, None
        os.close(handle)

    def __enter__(self) -> LedgerLock:
        return self.acquire()

    def __exit__(self, *_exc: object) -> None:
        self.release()


def _stamp(seconds: float) -> str:

    return (
        datetime
        .fromtimestamp(seconds, tz=timezone.utc)  # noqa: UP017 — 3.11+ alias
        .isoformat()
        .replace("+00:00", "Z")
    )


def _truncate(text: str, max_bytes: int) -> tuple[str, int]:

    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text, len(encoded)
    return encoded[:max_bytes].decode("utf-8", errors="ignore"), len(encoded)


def _redacted(value: object, redact: Callable[[str], str] | None) -> object:
    if isinstance(value, str):
        return value if redact is None else redact(value)
    if isinstance(value, dict):
        return {key: _redacted(item, redact) for key, item in value.items()}
    if isinstance(value, list):
        return [_redacted(item, redact) for item in value]
    return value


def _text_bound(kind: str | None, max_text_bytes: int) -> tuple[int | None, int | None]:

    if kind is None:
        return None, None
    if kind not in KIND_TEXT_BYTES:
        return None, max_text_bytes
    declared = KIND_TEXT_BYTES[kind]
    return (None if declared is None else min(declared, max_text_bytes)), None


def _text_size(value: object) -> int:

    if isinstance(value, str):
        return len(value.encode("utf-8"))
    if isinstance(value, dict):
        return sum(_text_size(key) + _text_size(item) for key, item in value.items())
    if isinstance(value, list):
        return sum(_text_size(item) for item in value)
    return 0


def _refuse_unbounded(kind: str, payload: Mapping[str, object], refuse_over: int) -> None:

    for key, value in payload.items():
        if key in FOLD_READ_KEYS:
            continue
        size = _text_size(value)
        if size > refuse_over:
            raise InvalidEventError(
                f"kind {kind!r} declares no free-text bound, so {key!r} at {size} bytes would be "
                f"stored unbounded: declare {kind!r} in KIND_TEXT_BYTES"
            )


def _prepare_entry(
    key: str,
    value: object,
    redact: Callable[[str], str] | None,
    cut_at: int | None,
    *,
    refuse_cut: bool = False,
) -> dict[str, object]:

    if key in TRUNCATABLE_KEYS and isinstance(value, (dict, list)):
        raise InvalidEventError(
            f"payload key {key!r} is capped free text and must be a string, "
            f"got {type(value).__name__}"
        )
    prepared = _redacted(value, redact)
    if cut_at is None or key in FOLD_READ_KEYS or not isinstance(prepared, str):
        return {key: prepared}
    cut, original = _truncate(prepared, cut_at)
    if cut == prepared:
        return {key: prepared}
    if refuse_cut:
        raise InvalidEventError(
            f"prose text is {original} bytes after redaction; limit is {cut_at}: "
            "shorten the note or store the detail in an artifact and link it"
        )
    return {
        key: cut,
        f"{key}_truncated": True,
        f"{key}_original_length_bytes": original,
    }


def prepare_payload(
    payload: Mapping[str, object],
    *,
    kind: str | None = None,
    redact: Callable[[str], str] | None = None,
    max_text_bytes: int = MAX_TEXT_BYTES,
    historical_prose: bool = False,
) -> dict[str, object]:

    cut_at, refuse_over = _text_bound(kind, max_text_bytes)
    prepared: dict[str, object] = {}
    for key, value in payload.items():
        prepared.update(
            _prepare_entry(
                key,
                value,
                redact,
                None if historical_prose and kind in PROSE_KINDS and key == "text" else cut_at,
                refuse_cut=kind in PROSE_KINDS and key == "text",
            )
        )
    if kind is not None and refuse_over is not None:
        _refuse_unbounded(kind, prepared, refuse_over)
    return prepared


def _stops_inside_a_line(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("rb") as stream:
        if not stream.seek(0, os.SEEK_END):
            return False
        stream.seek(-1, os.SEEK_END)
        return stream.read(1) != b"\n"


def end_last_line(path: Path) -> None:
    if not _stops_inside_a_line(path):
        return
    begin, kept, torn = ledger_files.last_line(path.read_bytes())
    with path.open("r+b") as stream:
        stream.seek(begin)
        stream.write(kept)
        stream.truncate()
    if not torn:
        return
    print(
        f"tracker: dropped the last line of {path.name}, because an interrupted write left it "
        f"incomplete ({len(torn)} bytes that begin with {torn[:80].decode('utf-8', 'replace')!a}). "
        "Every complete event before it is kept. Run the interrupted command again if its "
        "change is missing.",
        file=sys.stderr,
    )


def append_lines(path: Path, lines: Sequence[str]) -> None:

    end_last_line(path)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        for line in lines:
            stream.write(line + "\n")


def wall_clock(clock: Callable[[], float] | None = None) -> Callable[[], float]:
    return time.time if clock is None else clock


def append(  # noqa: PLR0913 — every keyword is an injected dependency the kit may not read
    directory: Path | str,
    drafts: Iterable[Draft],
    *,
    actor: str = "",
    clock: Callable[[], float] | None = None,
    redact: Callable[[str], str] | None = None,
    max_text_bytes: int = MAX_TEXT_BYTES,
    held_lock: LedgerLock | None = None,
    lock_timeout_s: float = DEFAULT_LOCK_TIMEOUT_S,
    writer: str | None = None,
    historical_prose: bool = False,
    session: str = "",
) -> list[Event]:

    frozen = _load_sibling("ledger_freeze.py", "basicly_tracker_kit_ledger_freeze")
    try:
        frozen.refuse_append(Path(directory))
    except frozen.FreezeError as exc:
        raise FrozenLedgerError(str(exc)) from exc
    pending = list(drafts)
    if not pending:
        return []
    for draft in pending:
        ids.validate_record_id(draft.record)  # type: ignore[attr-defined]
        if not KIND_PATTERN.match(draft.kind):
            raise InvalidEventError(f"kind {draft.kind!r} must match {KIND_PATTERN.pattern}")
    ledger = Path(directory)
    ledger.mkdir(parents=True, exist_ok=True)
    now = wall_clock(clock)
    lock = held_lock if held_lock is not None else LedgerLock(ledger, timeout_s=lock_timeout_s)
    acquired = held_lock is None
    if acquired:
        lock.acquire()
    try:
        existing, _ = read_events(ledger)
        state = fold(existing)
        seen = {event.id for event in existing}
        retired = retired_ids(existing)
        minted: list[Event] = []
        for draft in pending:
            payload = prepare_payload(
                draft.payload,
                kind=draft.kind,
                redact=redact,
                max_text_bytes=max_text_bytes,
                historical_prose=historical_prose,
            )
            event_id = event_id_for(draft.record, draft.kind, payload, generation=draft.generation)
            if event_id in retired:
                raise InvalidEventError(
                    f"{event_id} is retired by a withdrawal; "
                    "resolve a fresh generation before append"
                )
            if event_id in seen:
                continue
            item = state.records.setdefault(draft.record, RecordState(record=draft.record))
            item.totals = accumulate(item.totals, draft.kind, payload)
            handler = _HANDLERS.get(draft.kind)
            if handler is not None:
                handler(item, payload)
            item.max_seq += 1
            minted.append(
                Event(
                    id=event_id,
                    record=draft.record,
                    seq=item.max_seq,
                    kind=draft.kind,
                    actor=draft.actor or actor or UNATTRIBUTED_ACTOR,
                    ts=_stamp(now()),
                    payload=payload,
                    totals=item.totals,
                    extra={"session": session} if session else {},
                )
            )
            seen.add(event_id)
        if minted:
            append_lines(append_target(ledger, writer=writer), [to_json(event) for event in minted])
        return minted
    finally:
        if acquired:
            lock.release()


def _withdrawn_payload(event: Event, ledger: Path) -> dict[str, object]:

    prose_value = False
    name = event.payload.get("name")
    if (
        event.kind == KIND_FIELD
        and isinstance(name, str)
        and isinstance(event.payload.get("value"), str)
    ):
        fields = _load_sibling("fields.py", "basicly_tracker_kit_fields")
        template = None
        if fields.known_field(name) is None:
            templates = _load_sibling("templates.py", "basicly_tracker_kit_templates")
            template = templates.load(ledger)
        prose_value = fields.permits_text_withdrawal(name, template)

    payload: dict[str, object] = {WITHDRAWN_FROM: event.id}
    for key, value in event.payload.items():
        if key in FOLD_READ_KEYS and not (key == "value" and prose_value):
            payload[key] = value
            continue
        payload[key] = WITHDRAWN_PLACEHOLDER
        payload[key + WITHDRAWN_SUFFIX] = True
    return payload


def _find_line(ledger: Path, event_id: str) -> tuple[Path, str, int, Event]:

    found = None
    for path in ledger_paths(ledger):
        text = path.read_text(encoding="utf-8")
        for index, line in enumerate(ledger_files.lines(text)):
            try:
                raw = json.loads(line)
            except ValueError:
                continue
            if not isinstance(raw, dict) or raw.get("id") != event_id:
                continue
            if found is not None:
                raise InvalidEventError(
                    f"{event_id} has duplicate stored copies; run `compact {ledger}` "
                    "before withdrawing it so no disclosed copy can remain"
                )
            found = path, text, index, from_json(line)
    if found is not None:
        return found
    raise InvalidEventError(f"no event in the log carries the id {event_id!r}")


REPLACE_ATTEMPTS = 20
REPLACE_BACKOFF_S = 0.01


def windows_busy_retry(
    action: Callable[[], object], *, sleep: Callable[[float], None] = time.sleep
) -> object:

    for attempt in range(1, REPLACE_ATTEMPTS):
        try:
            return action()
        except PermissionError:
            sleep(REPLACE_BACKOFF_S * attempt)
    return action()


def replace_file(
    temporary: Path, target: Path, *, sleep: Callable[[float], None] = time.sleep
) -> None:
    windows_busy_retry(lambda: temporary.replace(target), sleep=sleep)


def read_published(path: Path, *, sleep: Callable[[float], None] = time.sleep) -> str:
    return str(windows_busy_retry(lambda: path.read_text(encoding="utf-8"), sleep=sleep))


def temporary_beside(path: Path) -> Path:
    return path.with_name(f"{path.name}.{os.getpid()}.{os.urandom(6).hex()}.tmp")


def _publish_text(path: Path, text: str) -> None:

    temporary = temporary_beside(path)
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        replace_file(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def withdraw(  # noqa: PLR0913 - `append`'s injected seams, plus which event and why
    directory: Path | str,
    event_id: str,
    *,
    reason: str,
    actor: str = "",
    clock: Callable[[], float] | None = None,
    redact: Callable[[str], str] | None = None,
    lock_timeout_s: float = DEFAULT_LOCK_TIMEOUT_S,
) -> Event:

    _withdrawal_facts({WITHDRAWN_TARGET: event_id, WITHDRAWN_REASON: reason})
    ledger = Path(directory)
    with LedgerLock(ledger, timeout_s=lock_timeout_s) as lock:
        path, text, index, target = _find_line(ledger, event_id)
        if target.kind == KIND_WITHDRAWN:
            raise InvalidEventError(
                f"{event_id} is the {KIND_WITHDRAWN} trail of another withdrawal, and "
                f"withdrawing that would leave the first one unaccounted for"
            )
        if WITHDRAWN_FROM in target.payload:
            raise InvalidEventError(f"{event_id} has already been withdrawn")
        payload = _withdrawn_payload(target, ledger)
        if len(payload) == len(target.payload) + 1:
            raise InvalidEventError(
                f"every key on {event_id} is one the fold reads by name, so there is no free "
                f"text to withdraw and the trail would claim a removal that removed nothing"
            )
        minted = event_id_for(target.record, target.kind, payload)
        stored, _ = read_events(ledger)
        if any(event.id == minted for event in stored):
            raise InvalidEventError(
                f"withdrawing {event_id} would mint {minted}, which the log already holds"
            )
        audit = prepare_payload(
            {WITHDRAWN_TARGET: minted, WITHDRAWN_REASON: reason}, kind=KIND_WITHDRAWN, redact=redact
        )
        _withdrawal_facts(audit)
        if audit[WITHDRAWN_TARGET] != minted:
            raise InvalidEventError(
                "the redactor changed the withdrawal target; nothing was rewritten"
            )
        lines = ledger_files.lines(text)
        lines[index] = to_json(replace(target, id=minted, payload=payload))
        _publish_text(path, "\n".join(lines) + ("\n" if text.endswith("\n") else ""))
        recorded = append(
            ledger,
            [
                Draft(
                    target.record,
                    KIND_WITHDRAWN,
                    audit,
                )
            ],
            actor=actor,
            clock=clock,
            held_lock=lock,
        )
        return recorded[0]
