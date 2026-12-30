from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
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
        raise ImportError("the tracker kit's " + name + ".py is missing from beside it")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


events = _load("events")
templates = _load("templates")
vault_config = _load("vault_config")
vault_view = _load("vault_view")
vault_write = _load("vault_write")
vault_slice = _load("vault_slice")
Needs = vault_slice.Needs
_PLAIN_REF = re.compile(r"[A-Za-z][A-Za-z0-9]*[-:/#._][A-Za-z0-9-:/#._?=&%+~]*")


def texts_of(ref: object) -> tuple[str, ...] | None:
    if not ref:
        return ()
    return (ref,) if isinstance(ref, str) and _PLAIN_REF.fullmatch(ref) else None


@dataclass(frozen=True)
class Held:
    ledger: Path
    context: Any
    lock: Any


@contextmanager
def held(admitted: tuple[Path, Any, Any], needs: Any) -> Iterator[Held]:
    source, given, target = admitted
    if target is None:
        with events.LedgerLock(source) as lock:
            yield Held(source, given, lock)
        return
    with ExitStack() as stack:
        cut = None if needs is None else _sliced(stack, target, source, needs)
        if cut is not None:
            yield Held(cut[0], given, cut[1])
            return
    view = vault_write.view_of(target, source)
    with events.LedgerLock(view, timeout_s=vault_view.VIEW_LOCK_WAIT_S) as lock:
        vault_write.renew(target, source, view)
        yield Held(view, given, lock)


def _sliced(stack: ExitStack, target: Any, source: Path, needs: Any) -> tuple[Path, Any] | None:
    want = vault_write.want_of(target, source)
    wait = vault_view.VIEW_LOCK_WAIT_S
    try:
        with vault_write.unread():
            shared = vault_slice.ready(target.clone, want, target.clock)
            vault_slice.ahead(target.clone, want, needs, target.clock)
            if needs.leaf:
                vault_write.vault_claim.holder(target.clone, needs.records[0], target.clock)
        lock = stack.enter_context(events.LedgerLock(shared, timeout_s=wait))
        vault_slice.vault_lists.use(shared)
        scratch = stack.enter_context(tempfile.TemporaryDirectory(dir=target.clone.folder))
    except OSError:
        return None
    folder = Path(scratch)
    if not vault_slice.cut(folder, target.clone, want, needs):
        return None
    if vault_config.applied(source, templates.load(folder)).overseer_check:
        return None
    return folder, lock


def answered(
    found: tuple[Any, Any] | None,
    record: str,
    read: Callable[[Path, str], Any],
    whole: Callable[[], Path],
) -> Any:
    if found is not None and vault_view.settled_head(found[0]):
        with tempfile.TemporaryDirectory(dir=found[0].folder) as scratch:
            if vault_slice.cut(Path(scratch), *found, Needs((record,))):
                return read(Path(scratch), record)
    return read(whole(), record)
