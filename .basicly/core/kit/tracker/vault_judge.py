from __future__ import annotations

import importlib.util
import shlex
import sys
import time
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + name + ".py is missing from beside vault_judge.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner")
vault_clone = _load("vault_clone")
events = vault_clone.events
vault_copy = vault_clone.vault_copy
vault_sum = vault_copy.vault_sum

TIMEOUT = git_runner.DEFAULT_TIMEOUT
POLL = 0.1
_BUSY = (
    "another command brings the local copy of the shared events up to date and did not end "
    "within {:.0f} s; run this command again"
)


class DamagedError(events.LedgerError):
    pass


class BusyError(events.LockUnavailableError):
    pass


def _repair_command(clone: Any) -> str:
    state = str(clone.folder.parent.parent)
    return shlex.join(["fsck", "--repair", "--vault", clone.url, "--state", state])


def _covers(clone: Any) -> str:
    return vault_copy.read(clone.folder / vault_copy.COVERS_NAME).strip()


def _vouched(clone: Any) -> tuple[bytes, Any]:
    held = vault_sum.read(clone.folder)
    raw = vault_copy.raw_events(clone)
    whole = held is not None and held.head == _covers(clone) and vault_sum.fits(held, raw)
    return raw, held if whole else None


def _vouch(clone: Any, head: str, raw: bytes, *, plain: bool) -> None:
    vault_sum.write(clone.folder, vault_sum.of(head, raw, plain=plain))


def _found(clone: Any, commits: list[str], parents: dict, stop: dict | None) -> tuple:
    _ids, _held, stop, found = vault_copy.verdicts(clone, commits, stop, parents)
    return found, vault_copy.lines_of(found).encode("utf-8"), stop


def _grown(clone: Any, base: str, raw: bytes, chain: list[str], parents: dict) -> bool:
    held = vault_sum.read(clone.folder)
    if held is None or held.head not in chain or not vault_sum.starts(held, raw):
        return False
    if chain.index(held.head) > chain.index(base):
        return False
    new = chain[chain.index(held.head) + 1 : chain.index(base) + 1]
    found, lines, _stop = _found(clone, new, parents, None)
    if raw[held.size :] != lines:
        return False
    _vouch(clone, base, raw, plain=held.plain and vault_sum.plain(found))
    return True


def _compare(clone: Any, covers: str, seen: str, raw: bytes, head: str) -> bool:
    parents = vault_clone.vault_shapes.first_parent_entries(clone.bare, head)
    if seen not in parents:
        parents = vault_clone.vault_shapes.first_parent_entries(clone.bare, seen)
    chain = list(parents)
    base = vault_copy.base(covers, seen, chain)
    if base == covers and _grown(clone, base, raw, chain, parents):
        return True
    begins = chain.index(base) + 1
    found, lines, stop = _found(clone, chain[:begins], parents, None)
    if raw == lines and base == covers:
        _vouch(clone, base, raw, plain=vault_sum.plain(found))
        return True
    _later, more, _stop = _found(clone, chain[begins:], parents, stop)
    if vault_copy.lost(raw, lines, more):
        raise DamagedError(
            "the local copy of the shared events differs from Git: lines are missing, changed "
            "or not in Git; "
            f"run {_repair_command(clone)}, then run this command again"
        )
    return False


def _judged(clone: Any) -> tuple[bytes, Any]:
    raw, good = _vouched(clone)
    if good is not None or not (clone.bare / "HEAD").is_file():
        return raw, good
    head = vault_clone.ref(clone, vault_clone.HEAD_REF, git_runner.run, TIMEOUT)
    if not head:
        return raw, None
    seen = vault_clone.ref(clone, vault_clone.SEEN_REF, git_runner.run, TIMEOUT)
    covers = _covers(clone)
    if not seen or not covers or not _compare(clone, covers, seen, raw, head):
        vault_clone.restore(clone, git_runner.run, TIMEOUT)
    return _vouched(clone)


def lines(clone: Any, *, wait: float | None = None, locked: bool = False) -> tuple[bytes, Any]:
    limit = vault_clone.LOCK_WAIT if wait is None else wait
    end = time.monotonic() + limit
    while True:
        raw, good = _vouched(clone)
        if good is not None or not clone.folder.is_dir():
            return raw, good
        if locked:
            return _judged(clone)
        try:
            with events.LedgerLock(clone.folder / "fetch", timeout_s=0):
                return _judged(clone)
        except events.LockUnavailableError:
            left = end - time.monotonic()
        if left <= 0:
            raise BusyError(_BUSY.format(limit))
        time.sleep(min(POLL, left))
