from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable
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
STORE_FORMAT = "1"
_CODE: list[str] = []

Result = dict[str, Any]


def code_key() -> str:
    if not _CODE:
        digest = hashlib.sha256()
        for path in sorted(_HERE.glob("*.py")):
            digest.update(path.name.encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
        _CODE.append(digest.hexdigest())
    return _CODE[0]


def base(marker: Path) -> str:
    try:
        view = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return f"{STORE_FORMAT} {code_key()} {view}" if view else ""


def _held(store: Path, base: str) -> dict[str, Result]:
    try:
        held = json.loads(store.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(held, dict) or held.get("base") != base:
        return {}
    entries = held.get("entries")
    return entries if isinstance(entries, dict) else {}


def stored(ledger: Path, marker_name: str, asked: object, compute: Callable[[], Result]) -> Result:
    marker = ledger / marker_name
    if not marker.is_file():
        return compute()
    with events.LedgerLock(ledger):
        held_base = base(marker)
    if not held_base:
        return compute()
    wanted = json.dumps(asked, sort_keys=True)
    store = ledger / STORE_NAME
    hit = _held(store, held_base).get(wanted)
    if isinstance(hit, dict):
        return hit
    result = compute()
    try:
        with events.LedgerLock(ledger):
            if base(marker) == held_base:
                entries = {**_held(store, held_base), wanted: result}
                vault_clone.durable(store, json.dumps({"base": held_base, "entries": entries}))
    except OSError, events.LedgerError:
        return result
    return result
