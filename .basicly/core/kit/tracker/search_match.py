from __future__ import annotations

import importlib.util
import re
import sys
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside search_match.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


events = _load("events.py", "basicly_tracker_kit_events")

WIDTH = 160
LEAD = 50
TITLE_FIELD = "title"
REMARKS = {
    events.KIND_NOTE: ("comment", "text"),
    events.KIND_COMMENT: ("comment", "text"),
    events.KIND_ARTIFACT: ("artifact", "body"),
}
OLD, REMARK, CURRENT, TITLE = range(4)
_ENCODED = re.compile(r"[A-Za-z0-9+/=]{200,}")
_WORD = re.compile(r"[^\W_]+")
_PLURAL = re.compile(r"^(\w{2,}?)(?:ies|(?<=ch|sh|ss|\wx)es|(?<=\w[^s])s)$")
_TERM = re.compile(r'"([^"]+)"(?=\s|$)|(\S+)')


def folded(text: str) -> str:
    plain = text if text.isascii() else unicodedata.normalize("NFC", text)
    return " ".join(plain.casefold().split())


def terms(words: Sequence[str]) -> tuple[str, ...]:
    asked = (folded(phrase or single) for phrase, single in _TERM.findall(" ".join(words)))
    return tuple(dict.fromkeys(term for term in asked if term))


def looser(wanted: Sequence[str]) -> tuple[str, ...]:
    words = [word for term in wanted for word in _WORD.findall(term)]
    return tuple(dict.fromkeys(_PLURAL.sub(r"\1", word) for word in words))


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _text(value: object) -> str:
    return value if isinstance(value, str) else " | ".join(_strings(value))


def _remark(kind: str, value: object) -> str:
    text = _text(value)
    return _ENCODED.sub("…", text) if kind == events.KIND_ARTIFACT else text


def _parts(kind: str, payload: Mapping[str, Any]) -> Iterator[tuple[str, str, int]]:
    if kind in REMARKS:
        name, key = REMARKS[kind]
        yield name, _remark(kind, payload.get(key)), REMARK
        return
    values: Mapping[str, object] = {}
    if kind == events.KIND_CREATED:
        values = payload
    elif kind == events.KIND_FIELD:
        values = {str(payload.get("name")): payload.get("value")}
    for name, value in values.items():
        yield name, _text(value), TITLE if name == TITLE_FIELD else CURRENT


class Said(NamedTuple):
    kind: str
    payload: Mapping[str, Any]
    ts: str


@dataclass(frozen=True)
class Match:
    record: str
    rank: tuple[Any, ...]
    text: str = ""
    name: str = ""
    at: str = ""
    term: str = ""


def names(record: str, term: str) -> bool:
    return term in (record, record.partition("-")[2])


def _whole(term: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text) is not None


def _last_set(found: Sequence[Said]) -> dict[str, int]:
    last: dict[str, int] = {}
    for index, said in enumerate(found):
        if said.kind not in REMARKS:
            last.update((name, index) for name, _text, _place in _parts(said.kind, said.payload))
    return last


def match(
    record: str, found: Sequence[Said], wanted: Sequence[str], *, exact: bool
) -> Match | None:
    named = {term for term in wanted if names(record, term)}
    held = set(named)
    last = _last_set(found) if exact else {}
    phrased = any(" " in term for term in wanted)
    best: tuple[Any, ...] = ()
    told: dict[str, str] = {}
    titled = False
    for index, said in enumerate(found):
        if said.kind == events.KIND_TOMBSTONE:
            return None
        for name, text, stands in _parts(said.kind, said.payload):
            plain = folded(text) if phrased or not text.isascii() else text.casefold()
            here = [term for term in wanted if term in plain]
            if not here:
                continue
            held.update(here)
            old = stands >= CURRENT and last.get(name, index) != index
            place = OLD if old else stands
            titled = titled or (place == TITLE and len(here) == len(wanted))
            whole = all(_whole(term, plain) for term in here)
            rank = (len(here), place, whole, said.ts)
            if rank > best:
                best = rank
                told = {
                    "text": text,
                    "name": f"old {name}" if old else name,
                    "at": said.ts,
                    "term": max(here, key=len),
                }
    if len(held) < len(wanted):
        return None
    return Match(record, (bool(named), titled, best), **told)


def best_first(found: Sequence[Match]) -> list[Match]:
    return sorted(sorted(found, key=lambda one: one.record), key=lambda one: one.rank, reverse=True)


def around(text: str, term: str) -> str:
    flat = " ".join(text.split())
    if len(flat) <= WIDTH:
        return flat
    low, high = 0, len(flat)
    while low < high:
        middle = (low + high) // 2
        if term in folded(flat[:middle]):
            high = middle
        else:
            low = middle + 1
    start = max(0, min(high - len(term) - LEAD, len(flat) - WIDTH))
    start = flat.find(" ", start, start + LEAD // 2) + 1 or start if start else 0
    end = start + WIDTH
    return ("… " if start else "") + flat[start:end].strip() + (" …" if end < len(flat) else "")
