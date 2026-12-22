from __future__ import annotations

import importlib.util
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside claims.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


events = _load("events.py", "basicly_tracker_kit_events")

HOLDER_FIELD = events.HOLDER_FIELD
HELD_STATUSES = frozenset({"in_progress", "closed"})
_ID = re.compile(r"\b[a-z][a-z0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[0-9]+)*\b")


class UnclaimedError(events.LedgerError):
    pass


class CommitContext(NamedTuple):
    committer: str
    ledger: str
    cli: str
    installed: tuple[str, ...] = ()
    working: str = ""


def cited_id(token: str, states: Mapping[str, Any]) -> str:
    parts = token.split("-")
    for end in range(len(parts), 1, -1):
        if "-".join(parts[:end]) in states:
            return "-".join(parts[:end])
    return "-".join(parts[:2])


def named_ids(message: str, states: Mapping[str, Any]) -> list[str]:
    cited = {cited_id(token, states) for token in _ID.findall(message)}
    return sorted(record for record in cited if record in states)


def unknown_ids(message: str, states: Mapping[str, Any]) -> list[str]:
    prefixes = {record.split("-", 1)[0] for record in states}
    cited = {cited_id(token, states) for token in _ID.findall(message)}
    return sorted({
        record for record in cited if record not in states and record.split("-", 1)[0] in prefixes
    })


def _describe(states: Mapping[str, Any], record: str) -> str:
    state = states[record]
    holder = str(state.fields.get(HOLDER_FIELD) or "") or "nobody"
    status = state.status or "open"
    status += " (cancelled)" if state.fields.get("close_resolution") == "cancelled" else ""
    return f"{record} is {status} and held by {holder}"


def start_command(cli: str, ledger: str) -> str:
    return (
        f'{cli} start {ledger} --type task --title "..." --why "..." '
        '--check "When ..., ... shall ..."'
    )


def _working(directory: str) -> Mapping[str, Any] | None:
    if not directory or not Path(directory).is_dir():
        return {}
    try:
        found, unreadable = events.read_events(directory)
    except OSError:
        return None
    return None if unreadable else events.fold(found).records


def _holds(states: Mapping[str, Any], record: str, holder: str) -> bool:
    state = states.get(record)
    return (
        state is not None
        and state.status in HELD_STATUSES
        and state.fields.get("close_resolution") != "cancelled"
        and str(state.fields.get(HOLDER_FIELD) or "") == holder
    )


def _claimable(states: Mapping[str, Any], record: str) -> bool:
    state = states[record]
    return state.status != "closed" and not state.fields.get(HOLDER_FIELD)


def _remedy(states: Mapping[str, Any], message: str, context: CommitContext) -> str:
    committer, ledger, cli, _installed, working = context
    held = _working(working)
    if held is None:
        return (
            f"The ledger {ledger} cannot be read. Run `{cli} fsck {ledger}`, repair what it names "
            "and commit again"
        )
    known = {**states, **held}
    ids = named_ids(message, known)
    stage = f"git add {ledger}"
    if any(_holds(known, one, committer) for one in ids):
        return (
            f"The claim is in {ledger} but it is not staged. Run `{stage}` and commit again "
            "without a path argument"
        )
    if working and (Path(working) / "redirect").is_file():
        then = (
            f", then commit the ledger in the checkout that {ledger}/redirect names, "
            "then commit here again"
        )
    else:
        then = f" && {stage}, then commit again"
    for record in (one for one in ids if _claimable(known, one)):
        return f"Claim the record first: {cli} claim {ledger} {record}{then}"
    return (
        "Claim the record first. When none exists, make it (type task, bug or chore): "
        f"{start_command(cli, ledger)}{then} and name the record id"
    )


def _unstaged(message: str, context: CommitContext) -> str:
    held = _working(context.working)
    if held is None or named_ids(message, held):
        return _remedy({}, message, context)
    return (
        "If you created it in this checkout, stage the ledger with "
        f"`git add {context.ledger}` and commit again"
    )


def refuse_commit(
    states: Mapping[str, Any], message: str, changed: Iterable[str], context: CommitContext
) -> None:

    committer, ledger, _cli, installed, _working = context
    folders = (ledger.rstrip("/") + "/", *(one for one in installed if one.endswith("/")))
    files = {one for one in installed if not one.endswith("/")}
    code = [
        path
        for path in changed
        if path.strip() and not path.startswith(folders) and path not in files
    ]
    if not code:
        return
    ids = named_ids(message, states)
    if not committer:
        raise UnclaimedError(
            "no committer name: set git config user.name, which the claim records as the holder"
        )
    if any(_holds(states, record, committer) for record in ids):
        return
    if not states:
        raise UnclaimedError(
            f"this code commit has no record in the staged ledger {ledger}. "
            f"{_remedy(states, message, context)}"
        )
    unknown = unknown_ids(message, states)
    if not ids and unknown:
        raise UnclaimedError(
            f"this commit names {', '.join(unknown)}, which the staged ledger {ledger} does not "
            f"hold. {_unstaged(message, context)}"
        )
    named = "; ".join(_describe(states, one) for one in ids) or "it names no record id"
    raise UnclaimedError(
        f"{committer} holds in progress none of the records this commit names ({named}). "
        f"{_remedy(states, message, context)}"
    )
