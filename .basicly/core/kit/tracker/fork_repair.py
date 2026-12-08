from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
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


events = _load("events")
holders = _load("holders")
vault_write = _load("vault_write")
forks = _load("forks")
snapshot = _load("snapshot")


def _restated(record: str, state: Any, key: str) -> list:

    commands = _load("commands")
    if key == forks.STATUS_KEY:
        drafts = [events.Draft(record, events.KIND_STATUS, {"status": state.status})]
        if state.status == commands.CLOSED_STATUS:
            name = commands.CLOSE_REASON_FIELD
            reason = {"name": name, "value": state.fields.get(name)}
            drafts.insert(0, events.Draft(record, events.KIND_FIELD, reason))
        return drafts
    payload: dict[str, object] = {"name": key, "value": state.fields.get(key)}
    if key == holders.HOLDER_FIELD:
        payload[holders.TAKE_KEY] = True
    return [events.Draft(record, events.KIND_FIELD, payload)]


def _without_id(event: Any) -> str:
    return events.to_json(replace(event, id=""))


def _age(event: Any) -> tuple[int, str, str]:
    return event.seq, event.ts, _without_id(event)


def _author(event: Any) -> str:
    session = event.extra.get("session")
    return f"{event.actor} in session {session}" if session else event.actor


def _split_copies(ledger: Path, record: str) -> list[str]:

    stored = {
        path: path.read_bytes().splitlines(keepends=True) for path in events.ledger_paths(ledger)
    }
    copies: dict[str, list[tuple[Any, Path, int]]] = {}
    for path, lines in stored.items():
        for index, line in enumerate(lines):
            try:
                event = events.from_json(line.decode("utf-8"))
            except ValueError, events.LedgerError:
                continue
            if event.record == record:
                copies.setdefault(event.id, []).append((event, path, index))
    taken = events.reserved_ids(events.read_events(ledger)[0])
    told, changed = [], set()
    for ident, held in sorted(copies.items()):
        if len({stored[path][index] for _, path, index in held}) < 2:
            continue
        held.sort(key=lambda one: _age(one[0]))
        kept = held[0][0]
        if any((one.kind, one.payload) != (kept.kind, kept.payload) for one, _, _ in held):
            continue
        known = {
            _without_id(one): other
            for other, same in copies.items()
            if other != ident
            for one, _, _ in same
        }
        known[_without_id(kept)] = ident
        authors: dict[str, str] = {}
        for event, path, index in held:
            content = _without_id(event)
            authors[content] = _author(event)
            if content not in known:
                parts = record, event.kind, event.payload
                generation = events.available_generation(*parts, taken)
                known[content] = events.event_id_for(*parts, generation=generation)
                taken.add(known[content])
            text = events.to_json(replace(event, id=known[content]))
            stored[path][index] = text.encode("utf-8") + b"\n"
            changed.add(path)
        told.append(f"{len(authors)} equal {kept.kind} events by {', '.join(authors.values())}")
    for path in sorted(changed):
        snapshot._publish_compacted(path, b"".join(stored[path]))
    return told


def _moved(before: Any, after: Any) -> set[str]:
    moved = {name for name, value in before.fields.items() if after.fields.get(name) != value}
    return moved | ({forks.STATUS_KEY} if before.status != after.status else set())


def resolve(directory: Path | str, record: str, *, context: Any = None) -> list:

    commands = _load("commands")
    admitted, context = vault_write.admission(directory, context, commands.environment())
    ledger = commands._ledger(admitted)
    with events.LedgerLock(ledger) as lock:
        state = commands._require(ledger, record)
        found = forks.of_record(events.canonical_order(events.read_events(ledger)[0]), record)
        told = _split_copies(ledger, record)
        keys = {str(one["key"]) for one in found} | _moved(state, commands._require(ledger, record))
        if not keys and not told:
            raise commands.TrackerCommandError(f"{record} has no unresolved conflict to resolve")
        for one in found:
            if one["key"] == holders.HOLDER_FIELD:
                values = " and ".join(str(value) for value in one["values"])
                told.append(f"assignee {state.fields.get(one['key'])}; the branches set {values}")
        drafts = [draft for key in sorted(keys) for draft in _restated(record, state, key)]
        if told:
            note = {"text": f"resolve kept {'; '.join(told)}"}
            drafts.append(events.Draft(record, events.KIND_COMMENT, note))
        appended = commands._append(ledger, drafts, context, lock, repeat=True)
        if not appended:
            raise commands.TrackerCommandError(
                f"resolve {record} appended nothing, so the fork stays"
            )
        return appended
