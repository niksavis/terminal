from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(
            "the tracker kit's " + file_name + " is missing from beside ready_store.py"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


events = _load("events.py", "basicly_tracker_kit_events")
vault_clone = _load("vault_clone.py", "basicly_tracker_kit_vault_clone")

STORE_NAME = "ready.json"
TURN_NAME = "answer.{}.lock"
TURNS = 16
WAIT_S = 30.0
STORE_FORMAT = "1"
OTHERS = 3
VIEW_FILES = (
    "vault_aside.py",
    "events.py",
    "git_runner.py",
    "ids.py",
    "lazily.py",
    "ledger_files.py",
    "locking.py",
    "ready_store.py",
    "redact.py",
    "snapshot.py",
    "templates.py",
    "vault_chain.py",
    "vault_clone.py",
    "vault_config.py",
    "vault_copy.py",
    "vault_fold.py",
    "vault_grow.py",
    "vault_lists.py",
    "vault_pending.py",
    "vault_personal.py",
    "vault_queue.py",
    "vault_seen.py",
    "vault_shapes.py",
    "vault_sum.py",
    "vault_template.py",
    "vault_trouble.py",
    "vault_view.py",
)
_CODE: list[str] = []
_VIEW_CODE: list[str] = []

Result = dict[str, Any]


def _hashed(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        held = path.read_bytes() if path.is_file() else b"missing"
        digest.update(path.name.encode("utf-8") + b"\0" + held + b"\0")
    return digest.hexdigest()


def code_key() -> str:
    if not _CODE:
        _CODE.append(_hashed(sorted(_HERE.glob("*.py"))))
    return _CODE[0]


def view_key() -> str:
    if not _VIEW_CODE:
        _VIEW_CODE.append(_hashed(_HERE / name for name in VIEW_FILES))
    return _VIEW_CODE[0]


def base(marker: Path) -> str:
    try:
        view = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return f"{STORE_FORMAT} {code_key()} {view}" if view else ""


def answers(store: Path, base: str) -> dict[str, dict[str, Result]]:
    try:
        held = json.loads(store.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(held, dict):
        return {}
    others = held.get("others")
    bases = {held.get("base"): held.get("entries")} | (others if isinstance(others, dict) else {})
    view = base.split(" ", 2)[2]
    return {
        name: entries
        for name, entries in bases.items()
        if isinstance(name, str) and name.endswith(f" {view}") and isinstance(entries, dict)
    }


def stored(ledger: Path, marker_name: str, asked: object, compute: Callable[[], Result]) -> Result:
    marker = ledger / marker_name
    if not marker.is_file():
        return compute()
    with events.LedgerLock(ledger, timeout_s=WAIT_S):
        held_base = base(marker)
    if not held_base:
        return compute()
    wanted = json.dumps(asked, sort_keys=True)
    store = ledger / STORE_NAME
    hit = _hit(store, held_base, wanted)
    if hit is not None:
        return hit
    turn = events.LedgerLock(ledger, timeout_s=WAIT_S)
    turn.path = ledger / TURN_NAME.format(zlib.crc32(wanted.encode()) % TURNS)
    try:
        turn.acquire()
    except OSError, events.LedgerError:
        return compute()
    try:
        hit = _hit(store, held_base, wanted)
        return _computed(marker, held_base, wanted, compute) if hit is None else hit
    finally:
        turn.release()


def _hit(store: Path, held_base: str, wanted: str) -> Result | None:
    hit = answers(store, held_base).get(held_base, {}).get(wanted)
    return hit if isinstance(hit, dict) else None


def _computed(marker: Path, held_base: str, wanted: str, compute: Callable[[], Result]) -> Result:
    ledger, store = marker.parent, marker.parent / STORE_NAME
    result = compute()
    try:
        with events.LedgerLock(ledger):
            if base(marker) == held_base:
                others = answers(store, held_base)
                entries = {**others.pop(held_base, {}), wanted: result}
                kept = dict(list(others.items())[:OTHERS])
                text = json.dumps({"base": held_base, "entries": entries, "others": kept})
                vault_clone.durable(store, text)
    except OSError, events.LedgerError:
        return result
    return result
