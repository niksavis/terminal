from __future__ import annotations

import contextlib
import importlib.util
import re
import sys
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


ready_store = _load("ready_store")
events = ready_store.events
PENDING = "pending"
VIEW = "view"
USED_NAME = "used.at"
KEY_SUFFIX = ".key"
KEEP_S = 3 * 24 * 3600.0
OPEN_S = 10.0
SPARE = 3
LIST_PATTERN = re.compile(rf"^((?:{PENDING}|{VIEW})(?:\.all|-[^.]+))(?:\.[0-9a-f]{{12}})?$")


def _name(kind: str, prefix: str) -> str:
    return f"{kind}-{prefix}" if prefix else f"{kind}.all"


def folder(root: Path, kind: str, prefix: str) -> Path:
    return root / f"{_name(kind, prefix)}.{ready_store.view_key()[:12]}"


def use(held: Path) -> None:
    (held / USED_NAME).touch()


def _used(held: Path) -> float:
    stamp = held / USED_NAME
    if stamp.is_file():
        return stamp.stat().st_mtime
    written = [one.stat().st_mtime for one in held.iterdir() if one.name != events.LOCK_NAME]
    return max(written, default=held.stat().st_mtime)


def _lists(root: Path) -> list[tuple[str, Path]]:
    found = ((LIST_PATTERN.match(path.name), path) for path in root.iterdir())
    return [(name[1], path) for name, path in found if name is not None and path.is_dir()]


def _remove(held: Path, used: float) -> None:
    with events.LedgerLock(held, timeout_s=0.0):
        if _used(held) != used:
            return
        for path in sorted(held.iterdir(), key=lambda one: one.suffix != KEY_SUFFIX):
            if path.name != events.LOCK_NAME:
                path.unlink()
    (held / events.LOCK_NAME).unlink()
    held.rmdir()


def sweep(mine: Path) -> None:
    now = _used(mine)
    current = mine.name.rpartition(".")[2]
    others: dict[str, list[tuple[float, Path]]] = {}
    for name, path in _lists(mine.parent):
        if path.name.rpartition(".")[2] != current:
            with contextlib.suppress(OSError):
                others.setdefault(name, []).append((_used(path), path))
    for group in others.values():
        for newer, (used, path) in enumerate(sorted(group, reverse=True)):
            if now - used > KEEP_S or (newer >= SPARE and now - used > OPEN_S):
                with contextlib.suppress(OSError, events.LedgerError):
                    _remove(path, used)


def answered(root: Path, prefix: str) -> Path:
    mine = folder(root, PENDING, prefix)
    if (mine / ready_store.STORE_NAME).is_file() or not root.is_dir():
        return mine
    held = [
        path
        for name, path in _lists(root)
        if name == _name(PENDING, prefix) and (path / ready_store.STORE_NAME).is_file()
    ]
    return max(held, key=_used, default=mine)
