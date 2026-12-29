from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + name + ".py is missing from beside vault_sum.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


events = _load("events")

NAME = "valid.sum"
_NAMES = ("id", "kind", "record")


class Sum(NamedTuple):
    head: str
    size: int
    digest: str
    plain: bool


def plain(found: Iterable[Mapping[str, Any]]) -> bool:
    return all(
        event.get("id") and all(isinstance(event.get(name, ""), str) for name in _NAMES)
        for event in found
    )


def of(head: str, raw: bytes, *, plain: bool) -> Sum:
    return Sum(head, len(raw), hashlib.sha256(raw).hexdigest(), plain)


def read(folder: Path) -> Sum | None:
    try:
        found = Sum(**json.loads(events.read_published(folder / NAME)))
    except OSError, ValueError, TypeError:
        return None
    kinds = [type(value) for value in found]
    return found if kinds == [str, int, str, bool] and found.size >= 0 else None


def write(folder: Path, held: Sum) -> None:
    events._publish_text(folder / NAME, json.dumps(held._asdict(), sort_keys=True) + "\n")


def starts(held: Sum, raw: bytes) -> bool:
    if len(raw) < held.size:
        return False
    return hashlib.sha256(memoryview(raw)[: held.size]).hexdigest() == held.digest


def fits(held: Sum, raw: bytes) -> bool:
    return len(raw) == held.size and starts(held, raw)
