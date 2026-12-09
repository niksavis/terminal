from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

SESSION_ENVS = ("ORCH_SESSION_ID", "CLAUDE_CODE_SESSION_ID")
LIMIT = 200
PACE_BY = {"start": "claim", "done": "landing"}
KIT = Path(__file__).resolve().parents[1]
REFUSAL = "refusal"
REFUSAL_AT = "refusal_at"


def note(
    cwd: Path,
    environ: Mapping[str, str],
    *,
    item: str | None = None,
    last: str | None = None,
    ok: bool = True,
) -> bool:
    changes: dict[str, object] = {}
    if item:
        changes["item"] = item[:LIMIT]
    if last:
        changes["last"] = last
        changes["last_ok"] = ok
        if ok:
            changes[REFUSAL] = ""
    return _save(cwd, environ, changes, "last_at" if last else None)


def refuse(cwd: Path, environ: Mapping[str, str], source: str) -> bool:
    return bool(source) and _save(cwd, environ, {REFUSAL: source}, REFUSAL_AT)


def _save(
    cwd: Path, environ: Mapping[str, str], changes: dict[str, object], stamped: str | None
) -> bool:
    session = next((environ[key] for key in SESSION_ENVS if environ.get(key)), "")
    if not session or not changes:
        return False
    if str(KIT) not in sys.path:
        sys.path.insert(0, str(KIT))
    try:
        store = importlib.import_module("orch_state.store")
        base = store.find(cwd, dict(environ))
        if base is None:
            return False
        now = datetime.now(UTC)
        cleaned = {
            key: store.clean(value, LIMIT) if isinstance(value, str) else value
            for key, value in changes.items()
        }
        if stamped:
            cleaned[stamped] = now.isoformat(timespec="seconds")
        store.save(base, session, cleaned, lambda: now)
    except OSError, ValueError, ImportError:
        return False
    return True


def pace(
    cwd: Path,
    environ: Mapping[str, str],
    record: str,
    moment: str,
    comment: Callable[[str, str], None] | None = None,
) -> bool:
    session = next((environ[key] for key in SESSION_ENVS if environ.get(key)), "")
    if not session or not record or moment not in PACE_BY:
        return False
    if str(KIT) not in sys.path:
        sys.path.insert(0, str(KIT))
    try:
        store = importlib.import_module("orch_state.store")
        if store.find(cwd, dict(environ)) is None:
            print(
                f"pace note for {record} not kept: no orch state folder; set {store.ROOT_ENV}",
                file=sys.stderr,
            )
            return False
        commands = importlib.import_module("orch_pace.commands")
        args = argparse.Namespace(record=record, moment=moment, by=PACE_BY[moment])
        args.comment = comment
        return bool(commands.auto(cwd, dict(environ), args))
    except OSError, ValueError, ImportError:
        return False
