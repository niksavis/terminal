from __future__ import annotations

import contextlib
import importlib.util
import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside vault_trouble.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
redact = _load("redact.py", "basicly_tracker_kit_redact")

STEPS = ("fetch", "push")
LATE_AFTER = 300.0
SAID_MAX = 300
LOCK_FOLDERS = ("refs", "logs", "reftable")
TIME_MAX = 1e12
COMPOSED = frozenset({"start", "finish"})
SHOWN = ("queued", "oldest_age_s", "failing_for_s")
REPORTS = frozenset({
    "apply-sheet",
    "assign",
    "child",
    "claim",
    "close",
    "comment",
    "confirm",
    "create",
    "delete",
    "dep",
    "finish",
    "mark-ready",
    "reparent",
    "resolve",
    "review",
    "start",
    "status",
    "sync",
    "unassign",
    "undep",
    "update",
})

Clock = Callable[[], float]
Runner = Callable[..., str]


def said(clone: Any, exc: Exception) -> str:
    text = str(getattr(exc, "stderr", "") or exc)
    for folder in {str(clone.bare), clone.bare.as_posix()}:
        text = text.replace(f"{folder}/", "").replace(f"{folder}\\", "")
    return redact.text(" ".join(text.split()))[:SAID_MAX]


def _path(clone: Any, step: str) -> Path:
    return clone.folder / f"{step}.error"


def _is_time(value: object) -> bool:
    return isinstance(value, (int, float)) and 0 <= value < TIME_MAX


def _read(clone: Any, step: str) -> dict[str, Any]:
    with contextlib.suppress(OSError, ValueError):
        held = json.loads(_path(clone, step).read_text(encoding="utf-8"))
        if (
            isinstance(held, dict)
            and isinstance(held.get("said"), str)
            and _is_time(held.get("first"))
            and _is_time(held.get("at"))
        ):
            return held
    return {}


def failed(clone: Any, step: str, exc: Exception, at: float) -> None:
    held = _read(clone, step)
    stopped = isinstance(exc, git_runner.GitTimeoutError)
    entry = {
        "first": held.get("first", at),
        "at": at,
        "said": held["said"] if held and stopped else said(clone, exc),
    }
    target = _path(clone, step)
    with contextlib.suppress(OSError):
        target.write_text(json.dumps(entry, sort_keys=True) + "\n", encoding="utf-8")


def passed(clone: Any, step: str) -> None:
    with contextlib.suppress(OSError):
        _path(clone, step).unlink(missing_ok=True)


def fetch_twice(
    clone: Any, refspec: str, runner: Runner, timeout: float, clock: Clock
) -> Exception | None:
    argv = ["fetch", "--quiet", "--no-tags", "origin", refspec]
    error = None
    for _attempt in range(2):
        try:
            runner(argv, clone.bare, timeout=timeout, allow_file=clone.allow_file)
        except git_runner.GitRunnerError as exc:
            error = exc
            continue
        passed(clone, "fetch")
        return None
    if error is not None:
        failed(clone, "fetch", error, clock())
    return error


def locks(clone: Any, clock: Clock) -> list[dict[str, object]]:
    found = [*clone.bare.glob("*.lock")]
    for folder in LOCK_FOLDERS:
        found += (clone.bare / folder).rglob("*.lock")
    shown: list[dict[str, object]] = []
    for path in sorted(found):
        with contextlib.suppress(OSError):
            age = round(max(0.0, clock() - path.stat().st_mtime), 1)
            shown.append({"path": path.relative_to(clone.bare).as_posix(), "age_s": age})
    return shown


def _span(seconds: object) -> str:
    whole = int(seconds) if isinstance(seconds, (int, float)) else 0
    return f"{whole} s" if whole < 120 else f"{whole // 60} min"


def _warning(block: Mapping[str, Any]) -> str:
    parts = []
    if block.get("git_said"):
        parts.append(
            f"the last git {block['step']} of the vault failed "
            f"{_span(block['failed_age_s'])} ago, git said: {block['git_said']}"
        )
    parts += [
        f"the lock file {lock['path']} in the vault clone is {_span(lock['age_s'])} old; "
        "remove it only when no git process uses that clone, status names its folder"
        for lock in block.get("locks", [])
    ]
    if block.get("queued"):
        parts.append(
            f"writes not confirmed as shared: {block['queued']}, "
            f"the oldest is {_span(block['oldest_age_s'])} old; run sync"
        )
    return "; ".join(parts)


def trouble(clone: Any, queued: list[dict], clock: Clock) -> dict[str, object] | None:
    errors = {step: held for step in STEPS if (held := _read(clone, step))}
    times = [
        at for line in queued if isinstance(at := line.get("at"), (int, float)) and _is_time(at)
    ]
    if "push" in errors and not any(at <= errors["push"]["at"] for at in times):
        del errors["push"]
    oldest = round(max(0.0, clock() - min(times)), 1) if times else None
    if not errors and (oldest is None or oldest < LATE_AFTER):
        return None
    block: dict[str, object] = {"queued": len(queued), "oldest_age_s": oldest}
    if errors:
        step = next(iter(errors))
        held = errors[step]
        block |= {
            "step": step,
            "git_said": held["said"],
            "failed_age_s": round(max(0.0, clock() - held["at"]), 1),
            "failing_for_s": round(max(0.0, clock() - held["first"]), 1),
            "locks": locks(clone, clock),
        }
    return {"warning": _warning(block), **block}


def _clone_of(args: Any, vault_cli: Any) -> Any:
    if vault := getattr(args, "vault", None):
        return vault_cli.vault_clone.locate(vault_cli._state(args), vault)
    directory = getattr(args, "directory", None)
    return None if directory is None else vault_cli.view_clone(directory)


def attach(args: Any, report: dict[str, Any], vault_cli: Any) -> dict[str, Any]:
    clock = getattr(args, "clock", None)
    if clock is None or args.command.removesuffix("-vault") not in REPORTS:
        return report
    block = None
    with contextlib.suppress(OSError, ValueError, vault_cli.vault_write.events.LedgerError):
        clone = _clone_of(args, vault_cli)
        if clone is not None and clone.folder.is_dir():
            queue = vault_cli.vault_queue
            valid = vault_cli.vault_clone.valid_ids(clone)
            lines = queue.pending(clone.folder / queue.QUEUE_NAME)
            waiting = [line for line in lines if str(line.get("id")) not in valid]
            block = trouble(clone, waiting, clock)
    if block is None:
        return report
    kept = {key: block[key] for key in SHOWN if key in block}
    if isinstance(report.get("refused"), str) and args.command in COMPOSED:
        return {**report, "sync": kept}
    if isinstance(report.get("refused"), str):
        return {**report, "refused": f"{report['refused']}; {block['warning']}", "sync": kept}
    return {**report, "sync": {"warning": block["warning"], **kept}}
