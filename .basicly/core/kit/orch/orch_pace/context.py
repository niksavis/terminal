from __future__ import annotations

import json
from pathlib import Path

from orch_state import relay_guard, store

ADVISE_ABOVE = 150_000
TAIL_BYTES = 4_194_304
READ_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
UNKNOWN = "Orchestrator context: unknown (its transcript could not be read)"


def _size(line: str) -> int | None:
    if '"usage"' not in line:
        return None
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    if not isinstance(entry, dict) or entry.get("type") != "assistant" or entry.get("isSidechain"):
        return None
    message = entry.get("message")
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return None
    read = [usage.get(key) for key in READ_KEYS]
    total = sum(v for v in read if isinstance(v, int))
    return total or None


def tokens(path: object) -> int | None:
    if not isinstance(path, str) or not path:
        return None
    try:
        with Path(path).open("rb") as handle:
            handle.seek(max(0, handle.seek(0, 2) - TAIL_BYTES))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return None
    for line in reversed(text.splitlines()):
        if '"compact_boundary"' in line and '"system"' in line:
            return None
        found = _size(line)
        if found is not None:
            return found
    return None


def lines(root: Path | None) -> list[str]:
    if root is None:
        return []
    shown = []
    for session in relay_guard.live_orchestrators(root):
        size = tokens(store.read(store.session_path(root, session)).get("transcript"))
        if size is None:
            shown.append(UNKNOWN)
            continue
        advice = (
            f"; above {ADVISE_ABOVE}, hand over to a new session" if size > ADVISE_ABOVE else ""
        )
        shown.append(f"Orchestrator context: {size} tokens read per turn{advice}")
    return shown
