from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO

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


vault_pending = _load("vault_pending")
vault_view = vault_pending.vault_view
vault_grow = vault_pending.vault_grow
vault_queue = vault_pending.vault_queue
vault_seen = vault_pending.vault_seen
vault_lists = vault_pending.vault_lists
vault_template = vault_view.vault_template
templates = vault_view.templates
events = vault_view.events
ids = vault_view.ids
NAMES_NAME = "record-names.json"
BLOCK = 2_000_000
TAIL_MAX = 2_000_000
RECORDS_MAX = 200
ROUNDS_MAX = 12
FEW = 8
_OWNER = re.compile(rb'^[^\n]*"record": "([^"]*)"', re.MULTILINE)
_NAMED = re.compile(rb'"record": "([^"]+)"')
_WRAPPER = re.compile(rb'"id": ("[0-9a-f]{32}")')
_HEX = re.compile(rb'"[0-9a-f]{32}"')
_ESCAPE = b"\\u00"
_WITHDRAWN = f'"{events.WITHDRAWN_FROM}"'.encode()
_FOLLOWS = b'"followup_of"'
_TEMPLATE = b"migration-template"
_IDENTITY = f'"{vault_template.IDENTITY}"'.encode()
_CARRIED = re.compile(_IDENTITY + rb': "([0-9a-f]{64})", "record": "([^"]*)"')
_EDGES = (events.KIND_EDGE, events.KIND_EDGE_RETRACTED)


@dataclass(frozen=True)
class Needs:
    records: tuple[str, ...]
    around: bool = False
    walk: tuple[str, str] | None = None
    names: bool = False
    texts: tuple[str, ...] = ()
    leaf: bool = False


class _WholeError(Exception):
    pass


@dataclass
class _Found:
    lines: dict[int, bytes] = field(default_factory=dict)
    linked: set[bytes] = field(default_factory=set)
    follows: list[bytes] = field(default_factory=list)
    names: set[bytes] = field(default_factory=set)
    named: bool = False
    held: set[str] = field(default_factory=set)
    carried: set[str] = field(default_factory=set)
    around: set[str] = field(default_factory=set)
    texts: set[str] = field(default_factory=set)
    wrappers: set[bytes] = field(default_factory=set)
    file: tuple[int, ...] = ()

    def lacks(self, records: Iterable[str]) -> set[bytes]:
        absent = {name for name in records if self.named and name.encode() not in self.names}
        return {name.encode() for name in set(records) - self.held - absent}

    def serves(self, needs: Needs) -> bool:
        linked = not needs.around or self.around.issuperset(needs.records)
        linked = linked and self.texts.issuperset(needs.texts)
        return linked and (self.named or not needs.names) and not self.lacks(needs.records)


class _Memory(threading.local):
    key: tuple[str, str, int] = ("", "", 0)
    found: _Found | None = None


_PROVED = _Memory()


@dataclass(frozen=True)
class _Store:
    handle: BinaryIO
    want: Any
    known: int
    digest: str
    template: dict[str, object]
    tail: bytes
    pending: Sequence[Mapping[str, object]]
    clock: Callable[[], float] | None = None

    def blocks(self) -> Iterator[tuple[int, bytes]]:
        self.handle.seek(0)
        at, left, rest = 0, self.known, b""
        while left:
            part = self.handle.read(min(BLOCK, left))
            if not part:
                raise _WholeError
            left -= len(part)
            end = part.rfind(b"\n") + 1
            if not end:
                rest += part
                continue
            block, rest = rest + part[:end], part[end:]
            yield at, block
            at += len(block)
        if rest:
            raise _WholeError


def _line_at(block: bytes, at: int) -> tuple[int, int]:
    end = block.find(b"\n", at)
    return block.rfind(b"\n", 0, at) + 1, len(block) if end < 0 else end + 1


def _with(block: bytes, needle: bytes) -> Iterator[tuple[int, bytes]]:
    at = block.find(needle)
    while at >= 0:
        start, end = _line_at(block, at)
        yield start, block[start:end]
        at = block.find(needle, end)


def _own(block: bytes, records: set[bytes]) -> Iterator[tuple[int, bytes]]:
    if len(records) <= FEW:
        for record in records:
            for start, line in _with(block, b'"record": "' + record + b'"'):
                if vault_grow._record_in(line) == record:
                    yield start, line
        return
    for match in _OWNER.finditer(block):
        if match[1] in records:
            start, end = _line_at(block, match.start())
            yield start, block[start:end]


def _quoted(text: str) -> bytes:
    return f'"{text}"'.encode()


def _gather(found: _Found, at: int, block: bytes, records: set[bytes], needs: Needs) -> None:
    found.lines.update((at + start, line) for start, line in _own(block, records))
    found.linked.update(vault_grow._record_in(line) for _, line in _with(block, _WITHDRAWN))
    if needs.names:
        found.names.update(_NAMED.findall(block))
    for text in needs.texts:
        found.linked.update(vault_grow._record_in(line) for _, line in _with(block, _quoted(text)))
    if needs.around:
        found.follows += [line for _, line in _with(block, _FOLLOWS)]
        for record in needs.records:
            linked = _with(block, _quoted(record))
            found.linked.update(vault_grow._record_in(line) for _, line in linked)


def _body(line: Mapping[str, object]) -> Mapping[str, object]:
    body = line.get(vault_view.LEDGER_FIELD)
    return body if isinstance(body, dict) else {}


def _targets(lines: Iterable[Mapping[str, object]], kind: str = "") -> set[str]:
    found: set[str] = set()
    for body in map(_body, lines):
        payload = body.get("payload")
        if body.get("kind") not in _EDGES or not isinstance(payload, dict):
            continue
        texts = {value for value in payload.values() if isinstance(value, str)}
        if not kind or kind in texts:
            found |= {text for text in texts if ids.is_record_id(text)}
    return found


def _state(folder: Path) -> dict[str, Any]:
    try:
        held = json.loads((folder / vault_grow.STATE_NAME).read_text(encoding="utf-8"))
        marker = (folder / vault_pending.KEY_NAME).read_text(encoding="utf-8")
    except OSError, ValueError:
        raise _WholeError from None
    if not vault_grow._is_state(held) or held["key"] != marker or not held["known"]:
        raise _WholeError
    return held


def _template(shape: str) -> dict[str, object]:
    view, _, text = shape.partition("\0")
    if view != vault_view.ready_store.view_key():
        raise _WholeError
    return json.loads(text)


def _carried(store: _Store, block: bytes) -> set[str]:
    name = vault_template.identity(store.template)
    usual = f': "{name}", "record": "{store.want.prefix}{ids.PREFIX_SEP}'.encode()
    every = block.count(_IDENTITY)
    if every == block.count(_IDENTITY + usual):
        return {name} if every else set()
    pairs = _CARRIED.findall(block)
    if len(pairs) != every:
        raise _WholeError
    return {
        name.decode()
        for name, record in set(pairs)
        if vault_view._in_scope(record.decode(), store.want)
    }


def _same_template(store: _Store, carried: set[str]) -> bool:
    if carried:
        return carried == {vault_template.identity(store.template)}
    local = store.want.template_from
    held = templates.read(local) if local else {}
    return store.template == {**held, "prefix": store.want.prefix}


def _tail(handle: BinaryIO, known: int) -> bytes:
    handle.seek(known)
    tail = handle.read(TAIL_MAX + 1)
    if len(tail) > TAIL_MAX or (tail and not tail.endswith(b"\n")) or _TEMPLATE in tail:
        raise _WholeError
    return tail


def _wrappers(store: _Store) -> set[bytes]:
    raws = vault_grow._lines(store.tail)
    try:
        lines = [json.loads(raw) for raw in raws]
    except ValueError:
        raise _WholeError from None
    plain = vault_grow._all_plain(raws, lines) and all(map(vault_grow.is_plain, store.pending))
    if not plain or not vault_grow._all_apart(raws, store.pending):
        raise _WholeError
    return {json.dumps(line["id"]).encode() for line in (*lines, *store.pending)}


def _apart(block: bytes, wanted: set[bytes]) -> set[bytes]:
    held = set(_WRAPPER.findall(block))
    other = [one for one in wanted if not _HEX.fullmatch(one)]
    if not wanted.isdisjoint(held) or any(b'"id": ' + one in block for one in other):
        raise _WholeError
    return held


def _queued(store: _Store) -> bytes:
    lines = (json.dumps(line, sort_keys=True, ensure_ascii=False) for line in store.pending)
    return "".join(line + "\n" for line in lines).encode("utf-8", vault_queue.KEEP_BYTES)


def _proved(store: _Store, needs: Needs) -> _Found:
    key = (store.digest, store.want.prefix, store.known)
    known = _PROVED.found if _PROVED.key == key else None
    known = known if known is not None and known.serves(needs) else None
    wanted, seen = _wrappers(store), hashlib.sha256()
    file = vault_seen.identity(os.fstat(store.handle.fileno()))
    settled = store.clock is not None and vault_seen.settled(file[3], store.clock)
    same = all(map(_HEX.fullmatch, wanted))
    if known is not None and same and known.file == file:
        if not wanted.isdisjoint(known.wrappers) or not _same_template(store, known.carried):
            raise _WholeError
        return known
    fresh, around = known is None, set(needs.records) if needs.around else set()
    found = known or _Found(named=needs.names, held=set(needs.records), around=around)
    found.texts.update(needs.texts)
    records = {record.encode() for record in needs.records}
    wrappers: set[bytes] = set()
    for at, block in store.blocks():
        seen.update(block)
        wrappers |= _apart(block, wanted)
        if not fresh:
            continue
        if _ESCAPE in block and vault_template.hides(block):
            raise _WholeError
        found.carried |= _carried(store, block)
        _gather(found, at, block, records, needs)
    if seen.hexdigest() != store.digest or not _same_template(store, found.carried):
        raise _WholeError
    found.wrappers, found.file = wrappers, file if settled else ()
    _PROVED.key, _PROVED.found = key, found
    return found


def _later(store: _Store, needs: Needs) -> _Found:
    found = _Found()
    records = {record.encode() for record in needs.records}
    _gather(found, store.known, store.tail, records, needs)
    _gather(found, 0, _queued(store), set(), needs)
    return found


def _joined(proved: _Found, later: _Found) -> _Found:
    return _Found(
        {**proved.lines, **later.lines},
        proved.linked | later.linked,
        proved.follows + later.follows,
        proved.names | later.names,
    )


def _more(store: _Store, proved: _Found, found: _Found, records: set[str]) -> None:
    if absent := proved.lacks(records):
        for at, block in store.blocks():
            proved.lines.update((at + start, line) for start, line in _own(block, absent))
        proved.held.update(name.decode() for name in absent)
    wanted = {record.encode() for record in records}
    found.lines.update(proved.lines)
    tail = _own(store.tail, wanted)
    found.lines.update((store.known + start, line) for start, line in tail)


def _parsed(store: _Store, found: _Found, records: set[str]) -> list[Any]:
    lines = [json.loads(found.lines[at]) for at in sorted(found.lines)]
    return [line for line in (*lines, *store.pending) if line["record"] in records]


def _closed(store: _Store, proved: _Found, found: _Found, needs: Needs) -> set[str]:
    held = set(needs.records)
    asked = {record.decode() for record in found.linked}
    if needs.around:
        family = [b'"' + record.encode() + b'"' for record in asked]
        for line in found.follows:
            if any(name in line for name in family):
                asked.add(vault_grow._record_in(line).decode())
    asked |= _targets(_parsed(store, found, set(needs.records)))
    edge_type, start = needs.walk or ("", "")
    front = {start} if start else set()
    for _ in range(ROUNDS_MAX):
        if front:
            asked |= _targets(_parsed(store, found, front), edge_type)
        front = (asked - held) if start else set()
        if not asked - held:
            others = _parsed(store, found, held - {start}) if needs.leaf else []
            if start in _targets(others, edge_type):
                break
            return held
        if len(asked | held) > RECORDS_MAX:
            break
        _more(store, proved, found, asked - held)
        held |= asked
    raise _WholeError


def _chosen(store: _Store, needs: Needs) -> tuple[_Found, set[str]]:
    proved = _proved(store, needs)
    found = _joined(proved, _later(store, needs))
    closed = _closed(store, proved, found, needs)
    return found, {name for name in closed if vault_view._in_scope(name, store.want)}


def _written(folder: Path, store: _Store, needs: Needs) -> None:
    want = store.want
    found, held = _chosen(store, needs)
    lines = [json.loads(found.lines[at]) for at in sorted(found.lines)]
    published = [line for line in lines if line["record"] in held]
    waiting = [line for line in store.pending if line["record"] in held]
    source = vault_grow.Source(want, "", b"", waiting, vault_pending.projection)
    first, later, holders, unshared = vault_grow._parts(published, source)
    data = vault_grow._encoded([*first, *later, *sorted(holders, key=lambda one: one.record)])
    (folder / events.INITIAL_LOG_NAME).write_bytes(data)
    text = json.dumps(store.template, sort_keys=True) + "\n"
    (folder / templates.TEMPLATE_FILE).write_text(text, encoding="utf-8")
    text = json.dumps(sorted(unshared)) + "\n"
    (folder / vault_pending.PENDING_NAME).write_text(text, encoding="utf-8")
    if needs.names:
        names = sorted(
            name
            for name in (raw.decode() for raw in found.names)
            if vault_view._in_scope(name, want)
        )
        (folder / NAMES_NAME).write_text(json.dumps(names) + "\n", encoding="utf-8")


def ready(clone: Any, want: Any, clock: Callable[[], float]) -> Path:
    with vault_view.named_errors(clone):
        ids.validate_prefix(want.prefix)
        if vault_view._stale(clone, clock):
            vault_view._fetch(clone, clock, vault_view.git_runner.run)
    folder = vault_lists.folder(clone.folder, vault_lists.PENDING, want.prefix)
    vault_view.vault_clone.private(folder)
    vault_view.ready_clone(clone)
    return folder


def _read(
    clone: Any,
    want: Any,
    needs: Needs,
    use: Callable[[_Store, Needs], object],
    clock: Callable[[], float] | None = None,
) -> bool:
    if not all(map(ids.is_record_id, needs.records)):
        return False
    try:
        held = _state(vault_lists.folder(clone.folder, vault_lists.PENDING, want.prefix))
        template = _template(held["shape"])
        pending = vault_queue.pending(clone.folder / vault_queue.QUEUE_NAME)
        with (clone.folder / vault_view.vault_clone.EVENTS_NAME).open("rb") as handle:
            known = held["known"]
            tail = _tail(handle, known)
            store = _Store(handle, want, known, held["digest"], template, tail, pending, clock)
            use(store, needs)
    except OSError, ValueError, events.LedgerError, _WholeError:
        return False
    return True


def ahead(clone: Any, want: Any, needs: Needs, clock: Callable[[], float]) -> bool:
    return _read(clone, want, needs, _chosen, clock)


def cut(folder: Path, clone: Any, want: Any, needs: Needs) -> bool:
    return _read(clone, want, needs, partial(_written, folder))


def names(folder: Path) -> set[str] | None:
    path = folder / NAMES_NAME
    return set(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None
