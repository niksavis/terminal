from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import importlib.util
import json
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside vault_view.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
events = _load("events.py", "basicly_tracker_kit_events")
ids = _load("ids.py", "basicly_tracker_kit_ids")
templates = _load("templates.py", "basicly_tracker_kit_templates")
snapshot = _load("snapshot.py", "basicly_tracker_kit_snapshot")
vault_clone = _load("vault_clone.py", "basicly_tracker_kit_vault_clone")
vault_fold = _load("vault_fold.py", "basicly_tracker_kit_vault_fold")
vault_template = _load("vault_template.py", "basicly_tracker_kit_vault_template")
ready_store = _load("ready_store.py", "basicly_tracker_kit_ready_store")
vault_lists = _load("vault_lists.py", "basicly_tracker_kit_vault_lists")
vault_seen = _load("vault_seen.py", "basicly_tracker_kit_vault_seen")

LEDGER_KIND = "ledger"
LEDGER_FIELD = "ledger"
VIEW_FORMAT = "2"
TRIED_NAME = "view.tried"
PROBE_S = 5.0
KEY_NAME = "view.key"
VIEW_LOCK_WAIT_S = 30.0
HOLDER_ACTOR = "vault"
FRESH_S = 30.0
SYNC_COMMAND = "basicly tracker sync"
SHALLOW_PROBE = ["rev-parse", "--is-shallow-repository"]

Runner = Callable[..., str]


class ViewError(ValueError):
    pass


@dataclass(frozen=True)
class Want:
    prefix: str
    all_projects: bool = False
    template_from: Path | None = None


def holder_name(holder: Sequence[str] | None) -> str:

    if not holder:
        return ""
    if len(holder) > 2 and holder[2]:
        return str(holder[2])
    writer, session = holder[0], holder[1]
    return f"{writer}/{session}" if session else str(writer)


def unshallow_argv(clone: Any) -> list[str]:
    return ["git", "-C", str(clone.bare), "fetch", "--unshallow", "origin"]


def unshallow_command(clone: Any) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in unshallow_argv(clone))


def refuse_shallow(clone: Any, runner: Runner, timeout: float) -> None:

    if runner(SHALLOW_PROBE, clone.bare, timeout=timeout).strip() != "true":
        return
    (clone.folder / vault_clone.COVERS_NAME).unlink(missing_ok=True)
    raise ViewError(
        f"the vault clone at {clone.bare} is shallow, so its history is incomplete and the "
        f"tracker cannot read it; run `{unshallow_command(clone)}`, then run this again"
    )


def _in_scope(record: str, want: Want) -> bool:
    return want.all_projects or record.partition(ids.PREFIX_SEP)[0] == want.prefix


def carried(vault_events: Iterable[Mapping[str, object]], want: Want) -> list[Any]:

    found: list[Any] = []
    seen: set[str] = set()
    for line in vault_events:
        body = line.get(LEDGER_FIELD)
        if line.get("kind") != LEDGER_KIND or not isinstance(body, dict):
            continue
        try:
            event = events.from_raw(body)
            events.accumulate(events.Totals(), event.kind, event.payload)
        except events.InvalidEventError:
            continue
        if event.id in seen or not _in_scope(event.record, want):
            continue
        seen.add(event.id)
        found.append(event)
    return found


def only_pending(
    published: Iterable[Mapping[str, object]], pending: Iterable[Mapping[str, object]], want: Want
) -> list[Any]:
    waiting = carried(pending, want)
    names = {event.id for event in waiting}
    near = [
        line
        for line in (published if names else ())
        if isinstance(body := line.get(LEDGER_FIELD), dict)
        and isinstance(body.get("id"), str)
        and body["id"] in names
    ]
    known = {event.id for event in carried(near, want)}
    return [event for event in waiting if event.id not in known]


def _since(holder: Sequence[object] | None) -> str:
    at = holder[3] if holder is not None and len(holder) > 3 else None
    if not isinstance(at, (int, float)) or isinstance(at, bool):
        return ""
    whole = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at))
    return f"{whole}.{round((at % 1) * 1_000_000) % 1_000_000:06d}Z"


def renumbered(found: Sequence[Any], holders: Mapping[str, Sequence[str]]) -> list[Any]:

    seqs: dict[str, int] = {}
    totals: dict[str, Any] = {}
    stamps: dict[str, str] = {}

    def placed(event: Any) -> Any:
        seq = seqs.get(event.record, 0) + 1
        seqs[event.record] = seq
        total = events.accumulate(
            totals.get(event.record, events.Totals()), event.kind, event.payload
        )
        totals[event.record] = total
        stamps[event.record] = event.ts
        return dataclasses.replace(event, seq=seq, totals=total)

    shown = [placed(event) for event in found]
    states = events.fold(shown).records
    taken = {event.id for event in shown}
    for record in list(seqs):
        holder = holders.get(record)
        desired = holder_name(holder)
        current = states[record].fields.get(events.HOLDER_FIELD, "")
        if holder or current:
            since = _since(holder)
            payload = {"name": events.HOLDER_FIELD, "value": desired}
            if since:
                payload[events.IMPORT_MARK_KEY] = HOLDER_ACTOR
            generation = events.available_generation(record, events.KIND_FIELD, payload, taken)
            made = events.event_id_for(record, events.KIND_FIELD, payload, generation=generation)
            taken.add(made)
            stamp = since or stamps[record]
            shown.append(
                placed(
                    events.Event(made, record, 0, events.KIND_FIELD, HOLDER_ACTOR, stamp, payload)
                )
            )
    return shown


TEMPLATE_CACHE = "template-caches.json"
TEMPLATES_KEPT = 8


def _carried_template(clone: Any, prefix: str) -> Any:
    path = clone.folder / vault_clone.EVENTS_NAME
    raw = path.read_bytes() if path.is_file() else b""
    digest = hashlib.sha256(f"{ready_store.view_key()}\0{prefix}\0".encode())
    digest.update(raw)
    key = digest.hexdigest()
    cache = clone.folder / TEMPLATE_CACHE
    try:
        held = json.loads(cache.read_text(encoding="utf-8"))
    except OSError, ValueError:
        held = None
    held = held if isinstance(held, dict) else {}
    if key in held:
        vault_seen.note(path, prefix, held[key])
        return held[key]
    lines = vault_template.lines_of(raw, prefix)
    lines = vault_clone.valid_events(clone) if lines is None else lines
    found = vault_template.carried(lines, prefix)
    kept = dict([*held.items(), (key, found)][-TEMPLATES_KEPT:])
    with contextlib.suppress(OSError):
        vault_clone.durable(cache, json.dumps(kept))
    return found


def template_in(want: Want, clone: Any, *, again: bool = False) -> dict[str, object]:

    known = vault_seen.recall(clone.folder / vault_clone.EVENTS_NAME, want.prefix)
    try:
        held = known[0] if again and known else _carried_template(clone, want.prefix)
        if held is None:
            held = templates.read(want.template_from) if want.template_from else {}
    except (templates.TemplateError, vault_template.VaultTemplateError) as exc:
        raise ViewError(str(exc)) from None
    return {**held, "prefix": want.prefix}


def view_folder(clone: Any, want: Want) -> Path:
    prefix = "" if want.all_projects else want.prefix
    return vault_lists.folder(clone.folder, vault_lists.VIEW, prefix)


def build(clone: Any, want: Want, key: str, template: Mapping[str, object]) -> Path:

    folder = view_folder(clone, want)
    vault_clone.private(folder)
    with events.LedgerLock(folder, timeout_s=VIEW_LOCK_WAIT_S):
        if not _built(folder, key):
            _build(folder, clone, want, key, template)
    vault_lists.sweep(folder)
    return folder


def _built(folder: Path, key: str) -> bool:
    marker = folder / KEY_NAME
    if not key or not marker.is_file():
        return False
    vault_lists.use(folder)
    return marker.read_text(encoding="utf-8") == key


def _build(folder: Path, clone: Any, want: Want, key: str, template: Mapping[str, object]) -> None:
    valid = vault_clone.valid_events(clone)
    held = {
        name: (*state.holder, state.name, state.since)
        for name, state in vault_fold.fold(valid).records.items()
        if state.holder is not None
    }
    shown = renumbered(carried(valid, want), held)
    snapshot.snapshot_path(folder).unlink(missing_ok=True)
    lines = "".join(events.to_json(event) + "\n" for event in shown)
    vault_clone.durable(folder / events.INITIAL_LOG_NAME, lines)
    text = json.dumps(template, indent=2, sort_keys=True) + "\n"
    vault_clone.durable(folder / templates.TEMPLATE_FILE, text)
    vault_clone.durable(folder / KEY_NAME, key)
    vault_lists.use(folder)


def _stale(clone: Any, clock: Callable[[], float]) -> bool:

    stamp = clone.folder / TRIED_NAME
    text = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else ""
    try:
        return clock() - float(text) >= FRESH_S
    except ValueError:
        return True


def _fetch(clone: Any, clock: Callable[[], float], runner: Runner) -> None:

    tried = clone.folder / TRIED_NAME
    probe = PROBE_S if tried.is_file() else git_runner.DEFAULT_TIMEOUT
    vault_clone.fetch(clone, clock=clock, runner=runner, timeout=probe)
    vault_clone.durable(tried, f"{clock()}\n")


def held(clone: Any) -> bool:
    return (clone.folder / vault_clone.COVERS_NAME).is_file()


def settled_head(clone: Any) -> str:
    covers = clone.folder / vault_clone.COVERS_NAME
    return covers.read_text(encoding="utf-8").strip() if covers.is_file() else ""


def fetched_age(clone: Any, clock: Callable[[], float]) -> float | None:
    stamp = clone.folder / vault_clone.FETCHED_NAME
    try:
        return max(0.0, clock() - float(stamp.read_text(encoding="utf-8").strip()))
    except OSError, ValueError:
        return None


def age_note(clone: Any, clock: Callable[[], float]) -> str:
    age = fetched_age(clone, clock)
    if age is None or age <= FRESH_S:
        return ""
    return (
        f"the tracker view is {age:.0f} s old; a write refreshes it, "
        f"or run `{SYNC_COMMAND}` to refresh it now"
    )


def sync(clone: Any, *, clock: Callable[[], float], runner: Runner = git_runner.run) -> dict:
    fetched = vault_clone.fetch(clone, clock=clock, runner=runner)
    if not fetched.get("fetched"):
        raise ViewError(
            f"could not reach the vault {clone.url}; the view stays at its last fetch, "
            "so check the network and the vault address, then run this again"
        )
    vault_clone.durable(clone.folder / TRIED_NAME, f"{clock()}\n")
    return fetched


def _key(clone: Any, template: Mapping[str, object]) -> str:
    head = settled_head(clone)
    shape = json.dumps(template, sort_keys=True)
    return f"{VIEW_FORMAT} {ready_store.view_key()} {head} {shape}\n" if head else ""


@contextlib.contextmanager
def named_errors(clone: Any) -> Iterator[None]:
    try:
        yield
    except ids.IdError as exc:
        raise ViewError(f"the tracker prefix cannot name a record here: {exc}") from None
    except (vault_clone.CloneError, git_runner.GitRunnerError, events.LedgerError) as exc:
        raise ViewError(f"the tracker could not read the vault {clone.url}: {exc}") from None


def template_of(
    clone: Any,
    want: Want,
    *,
    clock: Callable[[], float],
    runner: Runner = git_runner.run,
    wait: bool = True,
) -> dict[str, object]:

    with named_errors(clone):
        ids.validate_prefix(want.prefix)
        if _stale(clone, clock) and (wait or not held(clone)):
            _fetch(clone, clock, runner)
        return template_in(want, clone)


def ready_clone(clone: Any, runner: Runner = git_runner.run) -> None:

    timeout = git_runner.DEFAULT_TIMEOUT
    with named_errors(clone):
        refuse_shallow(clone, runner, timeout)
        if not settled_head(clone):
            vault_clone.settle(clone, runner=runner, timeout=timeout)


def present(
    clone: Any,
    want: Want,
    *,
    clock: Callable[[], float],
    runner: Runner = git_runner.run,
    wait: bool = True,
) -> Path:

    template = template_of(clone, want, clock=clock, runner=runner, wait=wait)
    key = _key(clone, template)
    folder = view_folder(clone, want)
    if _built(folder, key):
        return folder
    ready_clone(clone, runner)
    with named_errors(clone):
        return build(clone, want, key or _key(clone, template), template)


def show(directory: Path, clone: Any, records: Sequence[str]) -> list[dict[str, object]]:

    differential = _load("differential.py", "basicly_tracker_kit_differential")
    views = differential.views_from_events(differential.read_ledger(directory))
    folded = vault_fold.fold(vault_clone.valid_events(clone)).records
    shown: list[dict[str, object]] = []
    for record in records:
        view = views.get(record)
        if view is None:
            shown.append({"id": record, "found": False})
            continue
        state = folded.get(record)
        holder = state.holder if state is not None else None
        named = state.name if state is not None else ""
        shown.append({
            "id": record,
            "status": view.status,
            "holder": {"writer": holder[0], "session": holder[1], "name": named}
            if holder
            else None,
            "links": [{"target": edge.target, "type": edge.type} for edge in view.dependencies],
        })
    return shown
