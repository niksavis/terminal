from __future__ import annotations

import importlib.util
import sys
from collections.abc import Mapping, Sequence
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
        raise ImportError(f"the tracker kit's {file_name} is missing from beside closing.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


events = _load("events.py", "basicly_tracker_kit_events")
git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
evidence_checks = _load("evidence_checks.py", "basicly_tracker_kit_evidence_checks")

FOLLOWUP_FIELD = "followup_of"
SUPERSEDED_FIELD = "superseded_by"


@dataclass(frozen=True)
class Ending:
    reason: str = ""
    resolution: str = "completed"
    superseded_by: str = ""


class SupersededError(ValueError):
    pass


def _git(args: list[str], cwd: Path) -> str:
    try:
        return git_runner.run(args, cwd)
    except git_runner.GitRunnerError as exc:
        raise SupersededError(f"git {args[0]} refused: {exc}") from None


def _root() -> Path:
    return Path(_git(["rev-parse", "--show-toplevel"], Path.cwd()).strip())


def superseded(states: Mapping[str, Any], target: str) -> str:
    held = states.get(target)
    if held is not None and not held.tombstoned:
        return target
    try:
        _git(["rev-parse", "-q", "--verify", f"refs/tags/{target}"], _root())
    except SupersededError:
        raise SupersededError(
            f"--superseded-by {target!r} names no record and no tag; name the record or the "
            "release tag that replaced it"
        ) from None
    return target


def children(found: Sequence[Any]) -> dict[str, list[str]]:
    held: dict[str, set[str]] = {}
    for event in found:
        payload = event.payload
        if payload.get("type") != "parent-child":
            continue
        kids = held.setdefault(str(payload.get("to", "")), set())
        if event.kind == events.KIND_EDGE:
            kids.add(event.record)
        elif event.kind == events.KIND_EDGE_RETRACTED:
            kids.discard(event.record)
    return {parent: sorted(kids) for parent, kids in held.items()}


def open_followups(
    states: Mapping[str, Any], children: Mapping[str, Sequence[str]], record: str
) -> list[str]:
    family = set(children.get(record, ()))
    return sorted(
        key
        for key, state in states.items()
        if not state.tombstoned
        and state.status != "closed"
        and state.fields.get(FOLLOWUP_FIELD) in family
    )


def run(args: Any, context: Any, commands: Any) -> list:
    ending = Ending(
        reason=args.reason,
        resolution=args.resolution,
        superseded_by=getattr(args, "superseded_by", "") or "",
    )
    return commands.close_with(args.directory, args.record, ending=ending, context=context)
