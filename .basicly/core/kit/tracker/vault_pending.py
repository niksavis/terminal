from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable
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


vault_view = _load("vault_view")
vault_queue = _load("vault_queue")
vault_grow = _load("vault_grow")
vault_aside = _load("vault_aside")
vault_lists = vault_view.vault_lists
events = vault_view.events
KEY_NAME = "pending.key"
PENDING_NAME = "pending-records.json"
LEGACY_RECORD = "basicly-pvdo68d"
SLOW_FROM = 4_000_000
SLOW_LINE = "tracker: the stored list is built new once, this takes a few seconds"


def projection(published: Any, pending: Any, want: Any) -> tuple:
    legacy = {
        str(line.get("id") or f"unidentified-{index}")
        for index, line in enumerate([*published, *pending])
        if line.get("kind") == "comment"
        and (
            want.all_projects
            or not isinstance(line.get("record"), str)
            or not vault_view.ids.is_record_id(str(line["record"]))
            or str(line["record"]).partition("-")[0] == want.prefix
        )
    }
    if legacy:
        raise vault_view.ViewError(
            f"{len(legacy)} legacy vault comments are not shown; "
            f"see {LEGACY_RECORD} for legacy projection"
        )
    published_wrappers = {str(line.get("id", "")) for line in published}
    unshared = {event.record for event in vault_view.only_pending(published, pending, want)}
    unshared.update(
        str(line["record"])
        for line in pending
        if line.get("kind") != vault_view.LEDGER_KIND
        and str(line.get("id", "")) not in published_wrappers
        and isinstance(line.get("record"), str)
        and vault_view.ids.is_record_id(str(line["record"]))
        and (want.all_projects or str(line["record"]).partition("-")[0] == want.prefix)
    )
    combined = [
        *published,
        *(line for line in pending if line.get("kind") == vault_view.LEDGER_KIND),
    ]
    held = {
        record: (*state.holder, state.name, state.since)
        for record, state in vault_view.vault_fold.fold(combined).records.items()
        if state.holder is not None
    }
    return combined, held, unshared


def _shape(template: Any) -> str:
    return f"{vault_view.ready_store.view_key()}\0{json.dumps(template, sort_keys=True)}"


def _bytes(path: Path) -> bytes:
    return path.read_bytes() if path.is_file() else b""


def _write(folder: Path, built: Any, template: Any) -> None:
    durable = vault_view.vault_clone.durable
    vault_view.snapshot.snapshot_path(folder).unlink(missing_ok=True)
    durable(folder / events.INITIAL_LOG_NAME, built.data.decode("utf-8"))
    durable(
        folder / vault_view.templates.TEMPLATE_FILE, json.dumps(template, sort_keys=True) + "\n"
    )
    durable(folder / PENDING_NAME, json.dumps(sorted(built.unshared)) + "\n")


def _current(clone: Any, shape: str) -> tuple[str, bytes, list[dict[str, object]]]:
    queue = clone.folder / vault_queue.QUEUE_NAME
    queued = _bytes(queue)
    pending = vault_queue.pending(queue)
    raw = _bytes(clone.folder / vault_view.vault_clone.EVENTS_NAME)
    digest = hashlib.sha256()
    for part in (shape.encode(), queued, raw):
        digest.update(hashlib.sha256(part).digest())
    return digest.hexdigest(), raw, pending


def _whole(source: Any) -> Any:
    if len(source.raw) >= SLOW_FROM and sys.stderr is not None:
        print(SLOW_LINE, file=sys.stderr, flush=True)
    return vault_grow.whole(source)


def present(clone: Any, want: Any, *, clock: Callable[[], float], wait: bool = True) -> Path:
    prefix = "" if want.all_projects else want.prefix
    folder = vault_lists.folder(clone.folder, vault_lists.PENDING, prefix)
    try:
        return _stored(folder, clone, want, clock=clock, wait=wait)
    except OSError as error:
        if not vault_aside.covers(error) or not vault_view.settled_head(clone):
            raise
        return vault_aside.present(folder, error, lambda aside: _fill(aside, clone, want))


def _fill(folder: Path, clone: Any, want: Any) -> None:
    with vault_view.named_errors(clone):
        template = vault_view.template_in(want, clone)
        shape = _shape(template)
        key, raw, pending = _current(clone, shape)
        if _bytes(folder / KEY_NAME) != key.encode():
            built = vault_grow.whole(vault_grow.Source(want, shape, raw, pending, projection))
            _write(folder, built, template)
            vault_view.vault_clone.durable(folder / KEY_NAME, key)


def _stored(folder: Path, clone: Any, want: Any, *, clock: Callable[[], float], wait: bool) -> Path:
    template = vault_view.template_of(clone, want, clock=clock, wait=wait)
    shape = _shape(template)
    vault_view.vault_clone.private(folder)
    marker = folder / KEY_NAME

    key, raw, pending = _current(clone, shape)
    ready = bool(vault_view.settled_head(clone)) and _bytes(marker) == key.encode()
    if not ready:
        vault_view.ready_clone(clone)
    with events.LedgerLock(folder, timeout_s=vault_view.VIEW_LOCK_WAIT_S):
        vault_lists.use(folder)
        if not ready or _bytes(marker) != key.encode():
            key, raw, pending = _current(clone, shape)
        before = _bytes(marker).decode("utf-8")
        if before == key:
            return folder
        source = vault_grow.Source(want, shape, raw, pending, projection)
        with vault_view.named_errors(clone):
            built = vault_grow.grown(folder, before, source) or _whole(source)
        state = folder / vault_grow.STATE_NAME
        state.unlink(missing_ok=True)
        _write(folder, built, template)
        vault_view.vault_clone.durable(marker, key)
        if built.plain:
            vault_view.vault_clone.durable(state, vault_grow.state_of(source, built, key))
    vault_lists.sweep(folder)
    return folder


def typed_ledger(directory: Path | str) -> str:
    viewed = (Path(directory) / PENDING_NAME).is_file()
    return ".basicly/ledger" if viewed else Path(directory).as_posix()


def records(directory: Path | str) -> set[str]:
    marker = Path(directory) / PENDING_NAME
    if not marker.is_file():
        return set()
    try:
        found = json.loads(marker.read_text(encoding="utf-8"))
    except OSError:
        raise vault_view.ViewError(
            "pending view metadata is unreadable; run status and retry"
        ) from None
    except ValueError:
        raise vault_view.ViewError(
            "pending view metadata is unreadable; run status and retry"
        ) from None
    if not isinstance(found, list) or not all(
        isinstance(record, str) and vault_view.ids.is_record_id(record) for record in found
    ):
        raise vault_view.ViewError("pending view metadata is invalid; run status and retry")
    return set(found)


def annotate(directory: Path | str, report: Any) -> Any:
    waiting = records(directory)

    def marked(value: Any) -> Any:
        if isinstance(value, list):
            return [marked(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {key: marked(item) for key, item in value.items()}
        record = value.get("record", value.get("id"))
        if (isinstance(record, str) and record in waiting) or (waiting and "by_status" in value):
            result["sharing"] = "pending"
        return result

    return marked(report)
