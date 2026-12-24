from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + name + ".py is missing from beside it")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


vault_view = _load("vault_view")
events = vault_view.events
STATE_NAME = "pending-state.json"
TEXTS = ("key", "shape", "digest")
NUMBERS = ("known", "published_end", "real_end", "size")
FIELDS = frozenset({"at", "id", "kind", "record", "session", "writer"})
PLAIN_KINDS: Mapping[object, frozenset[str]] = {
    vault_view.LEDGER_KIND: frozenset({
        vault_view.LEDGER_FIELD,
        "migration-template",
        "migration-template-id",
    }),
    "claim": frozenset({"payload"}),
    "take": frozenset({"payload"}),
    "unassign": frozenset({"payload"}),
    "miss": frozenset({"payload"}),
}

Projection = Callable[[Any, Any, Any], tuple]


@dataclass(frozen=True)
class Source:
    want: Any
    shape: str
    raw: bytes
    pending: Sequence[Mapping[str, object]]
    projection: Projection


@dataclass(frozen=True)
class Built:
    data: bytes
    published_end: int
    real_end: int
    unshared: set[str]
    plain: bool


def _lines(raw: bytes) -> list[bytes]:
    return [line for line in raw.split(b"\n") if line.strip()]


def _id_in(line: bytes) -> bytes:
    return line.partition(b'"id": "')[2].partition(b'"')[0]


def _record_in(line: bytes) -> bytes:
    return line.rpartition(b'"record": "')[2].partition(b'"')[0]


def is_plain(line: Mapping[str, object]) -> bool:
    kind, name, record = line.get("kind"), line.get("id"), line.get("record")
    if not (isinstance(kind, str) and isinstance(name, str) and isinstance(record, str)):
        return False
    if kind not in PLAIN_KINDS or not FIELDS <= line.keys() <= FIELDS | PLAIN_KINDS[kind]:
        return False
    if not name or not name.isascii() or not vault_view.ids.is_record_id(record):
        return False
    if vault_view.vault_fold.time_of(line) is None:
        return False
    if kind != vault_view.LEDGER_KIND:
        return True
    body = line.get(vault_view.LEDGER_FIELD)
    return (
        isinstance(body, dict)
        and body.get("record") == record
        and str(body.get("id")).startswith(f"{record}#{events.EVENT_FAMILY}-")
    )


def _all_plain(raws: Sequence[bytes], lines: Sequence[Mapping[str, object]]) -> bool:
    return all(
        isinstance(line, dict)
        and is_plain(line)
        and _id_in(raw) == str(line["id"]).encode()
        and _record_in(raw) == str(line["record"]).encode()
        for raw, line in zip(raws, lines, strict=True)
    )


def _all_apart(raws: Iterable[bytes], pending: Iterable[Mapping[str, object]]) -> bool:
    found = [*map(_id_in, raws), *(str(line["id"]).encode() for line in pending)]
    return len(found) == len(set(found))


def _encoded(shown: Iterable[Any]) -> bytes:
    return "".join(events.to_json(event) + "\n" for event in shown).encode("utf-8")


def _distinct(lines: Iterable[dict]) -> list[dict]:
    found: dict[str, dict] = {}
    for line in lines:
        found.setdefault(str(line.get("id") or len(found)), line)
    return list(found.values())


def _parts(published: Sequence[dict], source: Source) -> tuple[list, list, list, set[str]]:
    want = source.want
    combined, held, unshared = source.projection(published, source.pending, want)
    found = vault_view.carried(combined, want)
    late = {event.id for event in vault_view.only_pending(published, source.pending, want)}
    shown = vault_view.renumbered(found, held)
    real, holders = shown[: len(found)], shown[len(found) :]
    first = [event for event in real if event.id not in late]
    waiting = [event for event in real if event.id in late]
    return first, waiting, holders, unshared


def _joined(
    first: bytes, waiting: Sequence[Any], holders: dict[str, bytes], unshared: Any, plain: bool
) -> Built:
    real = first + _encoded(waiting)
    ends = b"".join(holders[record] for record in sorted(holders))
    return Built(real + ends, len(first), len(real), unshared, plain)


def whole(source: Source) -> Built:
    raws = _lines(source.raw)
    lines = [json.loads(raw) for raw in raws]
    plain = (
        _all_plain(raws, lines)
        and all(map(is_plain, source.pending))
        and _all_apart(raws, source.pending)
    )
    if plain and not source.want.all_projects:
        mine = source.want.prefix + vault_view.ids.PREFIX_SEP
        lines = [line for line in lines if line["record"].startswith(mine)]
    first, waiting, holders, unshared = _parts(_distinct(lines), source)
    ends = {event.record: _encoded([event]) for event in holders}
    return _joined(_encoded(first), waiting, ends, unshared, plain)


def state_of(source: Source, built: Built, key: str) -> str:
    held = {
        "key": key,
        "shape": source.shape,
        "known": len(source.raw),
        "digest": hashlib.sha256(source.raw).hexdigest(),
        "published_end": built.published_end,
        "real_end": built.real_end,
        "size": len(built.data),
        "pending": sorted({str(line["record"]) for line in source.pending}),
    }
    return json.dumps(held, sort_keys=True) + "\n"


def _is_state(held: object) -> bool:
    if not isinstance(held, dict):
        return False
    pending = held.get("pending")
    return (
        all(type(held.get(name)) is str for name in TEXTS)
        and all(type(held.get(name)) is int for name in NUMBERS)
        and isinstance(pending, list)
        and all(type(name) is str for name in pending)
        and held["known"] >= 0
        and 0 <= held["published_end"] <= held["real_end"] <= held["size"]
    )


def _state(folder: Path, key: str, source: Source) -> dict[str, Any] | None:
    try:
        held = json.loads((folder / STATE_NAME).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    if not _is_state(held) or (held["key"], held["shape"]) != (key, source.shape):
        return None
    known = source.raw[: held["known"]]
    if len(known) != held["known"] or (known and not known.endswith(b"\n")):
        return None
    return held if hashlib.sha256(known).hexdigest() == held["digest"] else None


def _stored(folder: Path, size: int) -> bytes | None:
    try:
        data = (folder / events.INITIAL_LOG_NAME).read_bytes()
    except OSError:
        return None
    return data if len(data) == size else None


def grown(folder: Path, key: str, source: Source) -> Built | None:
    held = _state(folder, key, source)
    data = None if held is None else _stored(folder, held["size"])
    if held is None or data is None:
        return None
    known, new = _lines(source.raw[: held["known"]]), _lines(source.raw[held["known"] :])
    tail = [json.loads(raw) for raw in new]
    if not _all_plain(new, tail) or not all(map(is_plain, source.pending)):
        return None
    if not _all_apart([*known, *new], source.pending):
        return None
    touched = {*held["pending"], *(str(line["record"]) for line in (*tail, *source.pending))}
    marks = {record.encode() for record in touched}
    before = [json.loads(raw) for raw in known if _record_in(raw) in marks]
    first, waiting, holders, unshared = _parts([*before, *tail], source)
    old = {event.id for event in vault_view.carried(before, source.want)}
    fresh = _encoded(event for event in first if event.id not in old)
    ends = {}
    for raw in data[held["real_end"] :].splitlines(keepends=True):
        record = json.loads(raw)["record"]
        if record not in touched:
            ends[record] = raw
    ends.update({event.record: _encoded([event]) for event in holders})
    return _joined(data[: held["published_end"]] + fresh, waiting, ends, unshared, True)
