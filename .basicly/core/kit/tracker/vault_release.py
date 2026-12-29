from __future__ import annotations

import importlib.util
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
        raise ImportError(f"the tracker kit's {file_name} is missing from beside vault_release.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily.py", "basicly_tracker_kit_lazily").later
events = _load("events.py", "basicly_tracker_kit_events")
git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
vault_clone = _load("vault_clone.py", "basicly_tracker_kit_vault_clone")
vault_queue = _load("vault_queue.py", "basicly_tracker_kit_vault_queue")
vault_hooks = _load("vault_hooks.py", "basicly_tracker_kit_vault_hooks")
vault_claim = later("vault_claim")

Clock = Callable[[], float]
Target = Any
_UNREACHED = (vault_clone.CloneError, git_runner.GitRunnerError, events.LockUnavailableError)


def _fetched(clone: Any, clock: Clock) -> bool:
    try:
        shown = vault_clone.fetch(clone, clock=clock, timeout=vault_claim.PROBE)
    except _UNREACHED:
        return False
    return bool(shown.get("fetched"))


def release(target: Target, record: str, *, take: bool) -> dict[str, object]:

    clone = target.clone
    if not target.session:
        fix = vault_claim.name_session("unassign", record)
        return {"exit": vault_claim.FIX, "fix": fix}
    if not _fetched(clone, target.clock):
        return {
            "exit": vault_claim.UNREACHABLE,
            "record": record,
            "check": f"git fetch {clone.url} refs/heads/main",
        }
    mine = (vault_queue.writer_of(target.state), target.session)
    held = vault_claim.holder(clone, record)
    if held is None:
        return {"exit": vault_claim.FIX, "record": record, "fix": f"{record} has no holder"}
    if held != mine and not take:
        return {
            "exit": vault_claim.LOST,
            "record": record,
            "holder": {"writer": held[0], "session": held[1]},
            "next": f"unassign {record} --take",
        }
    kinds = (vault_claim.vault_fold.TAKE,) if held != mine else ()
    drafts = [
        {"kind": kind, "record": record} for kind in (*kinds, vault_claim.vault_fold.UNASSIGN)
    ]
    queued = vault_queue.write(clone, drafts, state=target.state, origin=target.origin())
    shared = vault_hooks.due_share(clone, target.state, target.clock, now=True)
    made = queued["events"]
    return {"exit": vault_claim.LANDED, "record": record, "unassign": made[-1], "shared": shared}
