from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

SETTLED_NS = 100_000_000
COARSE_NS = 3_000_000_000
SECOND_NS = 1_000_000_000

Identity = tuple[int, ...]


class _Memory(threading.local):
    path: Path | None = None
    file: Identity = ()

    def __init__(self) -> None:
        self.facts: dict[str, Any] = {}


_SEEN = _Memory()


def identity(at: os.stat_result) -> Identity:
    return at.st_dev, at.st_ino, at.st_size, at.st_mtime_ns, at.st_ctime_ns


def settled(changed: int, clock: Callable[[], float]) -> bool:
    wait = SETTLED_NS if changed % SECOND_NS else COARSE_NS
    return int(clock() * SECOND_NS) - changed >= wait


def _same(path: Path) -> bool:
    if not _SEEN.file or _SEEN.path != path:
        return False
    try:
        return identity(path.stat()) == _SEEN.file
    except OSError:
        return False


def begin(path: Path, clock: Callable[[], float]) -> None:
    _SEEN.path, _SEEN.file, _SEEN.facts = path, (), {}
    try:
        at = path.stat()
    except OSError:
        return
    if settled(at.st_mtime_ns, clock):
        _SEEN.file = identity(at)


def note(path: Path, name: str, fact: Any) -> None:
    if _same(path):
        _SEEN.facts[name] = (fact,)


def recall(path: Path, name: str) -> tuple[Any] | None:
    return _SEEN.facts.get(name) if _same(path) else None
