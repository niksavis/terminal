from __future__ import annotations

import argparse
import gc
import importlib.util
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    module_name = f"basicly_tracker_kit_{name}"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {name}.py is missing from beside search.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily").later
events = _load("events")
search_log = later("search_log")
search_match = later("search_match")
writers = _load("writers")

SHOWN = 10
VERB = "search"
SCHEMA = "basicly.tracker.search.v1"
LEGACY_KIND = "comment"
RENEWED = (
    "tracker: this machine has no whole copy of the vault log; "
    "it is built once, which can take a minute"
)

HINT = "Try one word, a part of it, or it with and without a hyphen"
HELP = "find records by their words: title, fields, comments and artifacts, open and closed"


def add_arguments(parser: Any) -> None:
    parser.add_argument("directory", help="the ledger directory")
    add_words(parser)


def add_words(parser: Any) -> None:
    parser.add_argument(
        "words", nargs="+", metavar="WORD", help='words in any order; a "quoted phrase" stays whole'
    )
    add_scope(parser)


def add_scope(parser: Any) -> None:
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--project", metavar="NAME", help="one project of the vault, not all")
    scope.add_argument(
        "--own-project", action="store_true", help="only the project of this repository"
    )
    scope.add_argument(
        "--all-projects",
        action="store_true",
        help="every project of the vault (the default; a Codex or Copilot session is refused)",
    )


@dataclass(frozen=True)
class Scope:
    project: str
    own: str

    def holds(self, record: str) -> bool:
        return not self.project or record.partition("-")[0] == self.project

    def said(self, projects: Sequence[str]) -> str:
        if self.project:
            return f"project {self.project}, no other project"
        return f"every project of the vault: {', '.join(projects)}"


def scope_of(args: argparse.Namespace, own: str, environ: Mapping[str, str]) -> Scope:
    asked = own if args.own_project else args.project or ""
    walled = next((name for mark, name in writers.CLIENTS.items() if environ.get(mark)), "")
    if walled and own:
        if args.all_projects or asked not in ("", own):
            raise ValueError(
                f"a {walled} session searches its own project only; "
                f"run this without --all-projects and without a --project other than {own}"
            )
        asked = own
    return Scope(asked, own)


class _Vault:
    def __init__(self, clone: Any, scope: Scope, wanted: Sequence[str]) -> None:
        self.clone, self.scope, self.wanted = clone, scope, wanted
        self.view = _load("vault_view")
        self.log: Any = None
        self.queued: dict[str, list[dict[str, Any]]] = {}

    def _read(self, stream: Any) -> set[str]:
        folder = self.clone.folder
        clone = self.view.vault_clone
        known = (folder / clone.VALID_NAME).read_bytes().count(b"\n")
        for line in _load("vault_queue").pending(folder / _load("vault_queue").QUEUE_NAME):
            if isinstance(record := line.get("record"), str):
                self.queued.setdefault(record, []).append(line)
        self.log = search_log.Log(stream, clone.EVENTS_NAME)
        scan = self.log.read([search_log.needle(term) for term in self.wanted])
        if len(scan.owners) < known:
            raise search_log.DamagedLogError(f"{clone.EVENTS_NAME} lacks lines that it held")
        every = self.view.Want("", all_projects=True)
        unsure = [owner.decode() for owner in set(scan.owners) - scan.gone - scan.made if owner]
        held = {owner.decode() for owner in scan.made - scan.gone if owner}
        if unsure:
            found = self.log.lines_of(dict.fromkeys(unsure))
            held |= {record for record, lines in found.items() if self.view.carried(lines, every)}
        for record, lines in self.queued.items():
            if any(map(search_log.removes, lines)) or record.encode() in scan.gone:
                held.discard(record)
            elif self.view.carried(lines, every):
                held.add(record)
        return held

    def _once(self, record: str, lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        every: dict[str, dict[str, Any]] = {}
        for line in (*lines, *self._waiting(record)):
            every.setdefault(str(line.get("id") or len(every)), line)
            if line.get("kind") == LEGACY_KIND:
                pending = _load("vault_pending")
                raise self.view.ViewError(
                    f"{record} holds a legacy vault comment, which is not shown; "
                    f"see {pending.LEGACY_RECORD} for legacy projection"
                )
        return list(every.values())

    def _raw(self, record: str, lines: Sequence[dict[str, Any]]) -> list[Any]:
        found = []
        for line in self._once(record, lines):
            body = line.get(self.view.LEDGER_FIELD)
            if line.get("kind") != self.view.LEDGER_KIND or not isinstance(body, dict):
                continue
            kind, payload, at = body.get("kind"), body.get("payload"), body.get("ts")
            if isinstance(kind, str) and isinstance(payload, dict) and isinstance(at, str):
                found.append(search_match.Said(kind, payload, at))
        return found

    def _waiting(self, record: str) -> list[dict[str, Any]]:
        return self.queued.get(record, [])

    def _guessed(self, held: set[str]) -> list[Any]:
        scan = self.log.scan
        sure = {*scan.odd, *(record.encode() for record in self.queued)}
        found = []
        for record in held:
            owner = record.encode()
            if not self.scope.holds(record) or not all(
                owner in holding or owner in sure or search_match.names(record, term)
                for term, holding in zip(self.wanted, scan.holding, strict=True)
            ):
                continue
            near = scan.odd.get(owner, set()).union(*(one.get(owner, ()) for one in scan.holding))
            lines = [self.log.line(line) for line in sorted(near)]
            one = search_match.match(record, self._raw(record, lines), self.wanted, exact=False)
            if one is not None:
                found.append(one)
        return search_match.best_first(found)

    def _exact(self, records: Sequence[str]) -> list[tuple[Any, dict[str, Any]]]:
        found = []
        for record, lines in self.log.lines_of(dict.fromkeys(records)).items():
            whole = self._once(record, lines)
            carried = self.view.carried(whole, self.view.Want("", all_projects=True))
            if not carried:
                continue
            if any(event.record != record for event in carried):
                raise events.LedgerError(f"a line of {record} holds an event of another record")
            one = search_match.match(record, _said(carried), self.wanted, exact=True)
            if one is None:
                continue
            holders = {
                name: (*state.holder, state.name, state.since)
                for name, state in self.view.vault_fold.fold(whole).records.items()
                if state.holder is not None
            }
            state = events.fold(self.view.renumbered(carried, holders)).records[record]
            hit = _hit(one, state)
            shared = {str(line.get("id")) for line in lines}
            if any(str(line.get("id")) not in shared for line in self._waiting(record)):
                hit["sharing"] = "pending"
            found.append((one, hit))
        return found

    def search(self) -> dict[str, Any]:
        with (self.clone.folder / self.view.vault_clone.EVENTS_NAME).open("rb", buffering=0) as log:
            held = self._read(log)
            projects = sorted({record.partition("-")[0] for record in held})
            scope = self.scope
            if scope.project and scope.project not in (*projects, scope.own):
                raise ValueError(
                    f"the vault holds no project {scope.project}; it holds {', '.join(projects)}"
                )
            waiting = self._guessed(held)
            records = sum(1 for record in held if scope.holds(record))
            exact: dict[str, tuple[Any, dict[str, Any]]] = {}
            count = len(waiting)
            top: list[Any] = []
            while waiting and (
                len(top) < SHOWN or search_match.best_first([top[-1], waiting[0]])[0] is waiting[0]
            ):
                batch, waiting = waiting[:SHOWN], waiting[SHOWN:]
                right = self._exact([one.record for one in batch])
                count -= len(batch) - len(right)
                exact.update((one.record, (one, hit)) for one, hit in right)
                top = search_match.best_first([one for one, _hit in exact.values()])[:SHOWN]
        return _report(scope.said(projects), records, count, [exact[one.record][1] for one in top])


def _said(found: Sequence[Any]) -> list[Any]:
    return [search_match.Said(event.kind, event.payload, event.ts) for event in found]


def _hit(one: Any, state: Any) -> dict[str, Any]:
    title = str(state.fields.get(search_match.TITLE_FIELD, ""))
    return {
        "id": one.record,
        "title": title,
        "state": state.status,
        "date": state.dates[events.DATE_UPDATED],
        "line": search_match.around(one.text or title, one.term),
        "in": one.name or "id",
        "time": one.at or state.dates[events.DATE_CREATED],
    }


def _report(where: str, records: int, found: int, hits: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "searched": f"{records} open and closed records of {where}",
        "found": found,
        "hits": hits,
        "more": found - len(hits),
    }


def _plain(ledger: Path, wanted: Sequence[str]) -> dict[str, Any]:
    found, damaged = events.read_events(ledger)
    if damaged:
        raise events.LedgerError(
            f"{len(damaged)} lines of the ledger cannot be read, so the search would miss "
            f"what they hold; run fsck on {ledger.as_posix()} and repair them"
        )
    states = events.fold(found).records
    grouped = events.record_index(found)[1]
    near = [
        search_match.match(record, _said(grouped[record]), wanted, exact=True)
        for record, state in states.items()
        if not state.tombstoned
    ]
    right = search_match.best_first([one for one in near if one is not None])
    count = sum(1 for state in states.values() if not state.tombstoned)
    hits = [_hit(one, states[one.record]) for one in right[:SHOWN]]
    return _report("the local ledger", count, len(right), hits)


def _in_vault(
    clone: Any, scope: Scope, wanted: Sequence[str], clock: Callable[[], float]
) -> dict[str, Any]:
    view = _load("vault_view")
    if not view.held(clone):
        print(RENEWED, file=sys.stderr, flush=True)
        want = view.Want(scope.own, all_projects=not scope.project)
        _load("vault_pending").present(clone, want, clock=clock, wait=False)
    with view.named_errors(clone):
        try:
            report = _Vault(clone, scope, wanted).search()
        except search_log.DamagedLogError, FileNotFoundError:
            print(RENEWED, file=sys.stderr, flush=True)
            (clone.folder / view.vault_clone.COVERS_NAME).unlink(missing_ok=True)
            view.ready_clone(clone)
            report = _Vault(clone, scope, wanted).search()
    if age := view.age_note(clone, clock):
        report["age"] = age
    return report


def _asked(find: Callable[[Sequence[str]], dict[str, Any]], words: Sequence[str]) -> dict[str, Any]:
    wanted = search_match.terms(words)
    if not wanted:
        raise ValueError("search needs one word or more")
    asked = " ".join(words)
    report = {"query": asked, **find(wanted)}
    loose = search_match.looser(wanted)
    shorter = " ".join(loose)
    if report["found"] >= SHOWN or not loose or loose == wanted:
        near = report
    elif report["found"]:
        report["try"] = f"a shorter form may find more: {shorter}"
        near = report
    else:
        near = {"query": asked, **find(loose)}
        if near["found"]:
            near["instead"] = f"no record holds {asked}; these hold {shorter}"
    if not near["found"]:
        near["nothing"] = f"no record holds {asked}; searched {near['searched']}. {HINT}"
    return near


def _state_root(environ: Mapping[str, str]) -> Path:
    home = _load("vault_clone").state_root
    return home(environ, Path.home(), windows=os.name == "nt")


def run(
    args: argparse.Namespace, clock: Callable[[], float], given: Mapping[str, str] | None = None
) -> tuple[int, dict[str, Any]]:
    try:
        return _run(args, clock, given)
    except OSError as error:
        named = Path(str(error.filename)).name if error.filename else "a file of the tracker"
        raise events.LedgerError(
            f"the search could not read {named} ({error.strerror}), so it gives no answer; "
            "check that this user may read the tracker files, then search again"
        ) from error


def _run(
    args: argparse.Namespace, clock: Callable[[], float], given: Mapping[str, str] | None
) -> tuple[int, dict[str, Any]]:
    environ = _load("commands").environment() if given is None else given
    ledger = _load("git_layout").shared_ledger(args.directory)
    freeze = _load("ledger_freeze")
    freeze.check_source(ledger)
    _load("pin").require(ledger)
    config = _load("vault_config").load(ledger.resolve())
    scope = scope_of(args, "" if config is None else config.prefix, environ)
    if config is not None:
        freeze.check(config.path.parent / freeze.LEDGER)
        clone = _load("vault_clone").locate(_state_root(environ), config.vault)
        report = _asked(lambda wanted: _in_vault(clone, scope, wanted, clock), args.words)
    elif scope.project or args.all_projects:
        raise ValueError(
            "no vault is configured here, so the search reads the local ledger only; "
            "run it without --project and --all-projects"
        )
    else:
        source = _load("commands").resolve_ledger(ledger)
        report = _asked(lambda wanted: _plain(source, wanted), args.words)
    return 0, report


def early(name: str, argv: Sequence[str], environ: Mapping[str, str]) -> None:
    if name == "__main__" and argv[1:2] == [VERB]:
        gc.disable()
        sys.exit(main(argv[2:], environ))


def main(argv: Sequence[str], environ: Mapping[str, str]) -> int:
    parser = argparse.ArgumentParser(prog=f"cli.py {VERB}", description=HELP)
    add_arguments(parser)
    args = parser.parse_args(list(argv))
    try:
        code, report = run(args, events.wall_clock(), environ)
    except (events.FrozenLedgerError, _load("ledger_freeze").FreezeError) as exc:
        code, report = 2, {"refused": str(exc)}
    except (events.LedgerError, ValueError) as exc:
        code, report = 1, {"refused": str(exc)}
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    print(json.dumps({"schema": SCHEMA, **report}, sort_keys=True, indent=2, ensure_ascii=False))
    return code
