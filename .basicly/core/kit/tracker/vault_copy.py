from __future__ import annotations

import bisect
import importlib.util
import json
import os
import sys
from collections.abc import Collection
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
        raise ImportError("the tracker kit's " + name + ".py is missing from beside vault_copy.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


events = _load("events")
vault_shapes = _load("vault_shapes")
vault_chain = _load("vault_chain")
vault_sum = _load("vault_sum")

VALID_NAME = "valid.ids"
EVENTS_NAME = "valid.jsonl"
COVERS_NAME = "valid.at"
QUARANTINE_NAME = "quarantine.jsonl"
ENDED_NAME = "ended.json"
WRITERS_NAME = "writers.json"
AFTER_ENDED = "ended: nothing after a valid end counts"


def durable(path: Path, text: str, *, append: bool = False, errors: str = "strict") -> None:

    target = path if append else events.temporary_beside(path)
    try:
        mode = "a" if append else "w"
        with target.open(mode, encoding="utf-8", errors=errors, newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if not append:
            events.replace_file(target, path)
    except BaseException:
        if not append:
            target.unlink(missing_ok=True)
        raise


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def ended(clone: Any) -> dict[str, object] | None:
    text = read(clone.folder / ENDED_NAME)
    return json.loads(text) if text else None


def writers(clone: Any) -> dict[str, dict]:
    text = read(clone.folder / WRITERS_NAME)
    return json.loads(text) if text else {}


def _latest(found: list) -> dict[str, dict]:
    return {
        str(event.get("writer")): {key: event.get(key) for key in ("id", "kind", "at")}
        for event in found
        if event.get("writer")
    }


def valid_events(clone: Any) -> list[dict]:
    found: dict[str, dict] = {}
    for line in read(clone.folder / EVENTS_NAME).splitlines():
        event = json.loads(line) if line else {}
        found.setdefault(str(event.get("id") or len(found)), event)
    return list(found.values())


def valid_ids(clone: Any) -> set[str]:
    return set(read(clone.folder / VALID_NAME).split())


def landed(clone: Any, names: Collection[str]) -> set[str]:
    return vault_shapes.listed(clone.folder / VALID_NAME, names)


def quarantine(clone: Any) -> list[dict[str, object]]:
    found = [json.loads(line) for line in read(clone.folder / QUARANTINE_NAME).splitlines()]
    return list({entry["commit"]: entry for entry in found}.values())


def verdicts(
    clone: Any, commits: list[str], stop: dict | None, parents: dict[str, list[str]]
) -> tuple:

    ids: list[str] = []
    found: list[dict] = []
    held: list[dict[str, object]] = []
    source = vault_chain.source(clone.bare, parents, commits)
    for commit in commits:
        verdict = (
            None
            if stop
            else vault_shapes.classify(clone.bare, commit, parents=parents[commit], source=source)
        )
        if verdict is None or not verdict.valid:
            held.append({"commit": commit, "rule": verdict.rule if verdict else AFTER_ENDED})
            continue
        ids += [str(event["id"]) for event in verdict.events if event.get("id")]
        found += list(verdict.events)
        stop = next((e for e in verdict.events if e.get("kind") == vault_shapes.STOP_KIND), None)
    return ids, held, stop, found


@dataclass(frozen=True)
class Before:
    whole: bool = False
    raw: bytes = b""
    held: Any = None
    lead: str = ""


def raw_events(clone: Any) -> bytes:
    path = clone.folder / EVENTS_NAME
    return bytes(events.windows_busy_retry(path.read_bytes)) if path.exists() else b""


def lines_of(found: list[dict]) -> str:
    return "".join(json.dumps(event, sort_keys=True) + "\n" for event in found)


def base(covers: str, seen: str, chain: list[str]) -> str:
    if not covers or covers == seen or covers not in chain:
        return seen if covers else ""
    ahead = seen not in chain or chain.index(covers) > chain.index(seen)
    return covers if ahead else seen


def _begins_one_of(part: bytes, lines: list[bytes]) -> bool:
    at = bisect.bisect_left(lines, part)
    return at < len(lines) and lines[at].startswith(part)


def lost(raw: bytes, known: bytes, more: bytes) -> bool:
    present = {line.removesuffix(b"\r") for line in raw.split(b"\n")}
    held = {*known.split(b"\n")}
    every = held | {*more.split(b"\n")}
    if held - present - {b""}:
        return True
    lines = sorted(every)
    return not all(_begins_one_of(line, lines) for line in present - every - {b""})


def before(clone: Any, known: str, chain: list[str], parents: dict[str, list[str]]) -> Before:
    raw, held = raw_events(clone), vault_sum.read(clone.folder)
    begins, torn = chain.index(known) + 1, not raw.endswith(b"\n")
    ahead = held is not None and held.head not in chain[:begins]
    if held is not None and vault_sum.fits(held, raw):
        if held.head == known:
            return Before(raw=raw, held=held)
        if ahead:
            return Before(whole=True)
    if not raw or not (torn or ahead):
        return Before()
    _ids, _held, stop, old = verdicts(clone, chain[:begins], None, parents)
    new = verdicts(clone, chain[begins:], stop, parents)[3]
    whole = not lost(raw, lines_of(old).encode("utf-8"), lines_of(new).encode("utf-8"))
    return Before(whole=whole, lead="\n" if torn and not whole else "")


def write(
    clone: Any, new: list[str], parents: dict[str, list[str]], before: Before
) -> list[dict[str, object]]:

    whole, folder = before.whole, clone.folder
    if whole:
        (folder / COVERS_NAME).unlink(missing_ok=True)
        (folder / vault_sum.NAME).unlink(missing_ok=True)
    ids, held, stop, found = verdicts(clone, new, None if whole else ended(clone), parents)
    lines, head = lines_of(found), next(reversed(parents))
    durable(folder / EVENTS_NAME, before.lead + lines, append=not whole)
    if whole or before.held:
        plain = vault_sum.plain(found) and (whole or before.held.plain)
        vault_sum.write(folder, vault_sum.of(head, before.raw + lines.encode("utf-8"), plain=plain))
    durable(folder / VALID_NAME, "".join(f"{i}\n" for i in ids), append=not whole)
    lines = "".join(json.dumps(entry, sort_keys=True) + "\n" for entry in held)
    durable(folder / QUARANTINE_NAME, lines, append=not whole)
    if stop is not None or whole:
        durable(folder / ENDED_NAME, json.dumps(stop) if stop else "")
    known = {} if whole else writers(clone)
    durable(folder / WRITERS_NAME, json.dumps({**known, **_latest(found)}, sort_keys=True))
    durable(folder / COVERS_NAME, f"{head}\n")
    return held
