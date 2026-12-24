from __future__ import annotations

import contextlib
import importlib.util
import json
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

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
STOPPED = "push-stopped"
LATE_AFTER = 300.0
EACH_LIMIT = "that is the limit of each git command"
SAID_MAX = 300
LOCK_FOLDERS = ("refs", "logs", "reftable")
TIME_MAX = 1e12
FETCHED_NAME = "fetched"
COMPOSED = frozenset({"start", "finish"})
UNCONFIRMED = "the last push to the vault is not confirmed yet"
SAID = ("warning", "note")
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
    "hook",
    "mark-ready",
    "ready",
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


class Sent(NamedTuple):
    limit: str = ""
    ids: tuple[str, ...] = ()


NOTHING_SENT = Sent()


def sent(plan: Any, batch: list) -> Sent:
    limit = EACH_LIMIT
    if plan is not None and plan.urgent:
        limit = f"that limit comes from the {plan.deadline_s:g} s deadline of the share"
    return Sent(limit, tuple(str(line.get("id")) for line in batch))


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
        return held if _is_entry(held) else {}
    return {}


def _is_entry(held: object) -> bool:
    return (
        isinstance(held, dict)
        and isinstance(held.get("said"), str)
        and _is_time(held.get("first"))
        and _is_time(held.get("at"))
    )


def _keep(clone: Any, step: str, entry: Mapping[str, Any]) -> None:
    with contextlib.suppress(OSError):
        text = json.dumps(entry, sort_keys=True) + "\n"
        _path(clone, step).write_text(text, encoding="utf-8")


def _same_entries(held: Mapping[str, Any], ids: tuple[str, ...]) -> bool:
    before = held.get("ids")
    if not isinstance(before, list) or not before or not ids:
        return True
    return not {str(name) for name in before}.isdisjoint(ids)


def failed(clone: Any, step: str, exc: Exception, at: float, push: Sent = NOTHING_SENT) -> None:
    late = isinstance(exc, git_runner.GitTimeoutError)
    kept = STOPPED if step == "push" and late else step
    held = _read(clone, kept)
    text = held["said"] if held and late and step == "fetch" else said(clone, exc)
    limit = push.limit if late else ""
    entry = {
        "first": held.get("first", at) if _same_entries(held, push.ids) else at,
        "at": at,
        "said": "; ".join(part for part in (text, limit) if part),
        "ids": list(push.ids),
    }
    _keep(clone, kept, entry)


def _still_queued(held: Mapping[str, Any], queued: list[dict]) -> list[dict]:
    if not held:
        return []
    ids = held.get("ids")
    if isinstance(ids, list) and ids:
        names = {str(name) for name in ids}
        return [line for line in queued if str(line.get("id")) in names]
    return [line for line in queued if _is_time(at := line.get("at")) and at <= held["at"]]


def passed(clone: Any, step: str) -> None:
    with contextlib.suppress(OSError):
        _path(clone, step).unlink(missing_ok=True)


def push_ended(clone: Any, left: int = 0) -> None:
    passed(clone, "push")
    if not left:
        passed(clone, STOPPED)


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


def _moment(at: float, now: float) -> str:
    then, today = time.gmtime(at), time.gmtime(now)
    return time.strftime("%H:%M UTC" if then[:3] == today[:3] else "%Y-%m-%d %H:%M UTC", then)


def _warning(block: Mapping[str, Any]) -> str:
    parts = []
    if block.get("missing"):
        count = block["missing"]
        parts.append(
            f"not shared since {block['since']}: {count} {'entry' if count == 1 else 'entries'}, "
            f"run sync; the last push: {block['push_said']}"
        )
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
    if block.get("queued") and not block.get("missing"):
        parts.append(
            f"writes not confirmed as shared: {block['queued']}, "
            f"the oldest is {_span(block['oldest_age_s'])} old; run sync"
        )
    return "; ".join(parts)


def _fetched(clone: Any) -> float:
    with contextlib.suppress(OSError, ValueError):
        return float((clone.folder / FETCHED_NAME).read_text(encoding="utf-8").strip())
    return 0.0


def _times(queued: list[dict]) -> list[float]:
    return [line["at"] for line in queued if _is_time(line.get("at"))]


def _age(lines: list[dict], now: float) -> float | None:
    times = _times(lines)
    return round(max(0.0, now - min(times)), 1) if times else None


def _open_question(stopped: Mapping[str, Any], unsure: list[dict], now: float) -> str:
    if now - stopped["first"] < LATE_AFTER:
        return UNCONFIRMED
    count = len(unsure)
    return (
        f"a push to the vault is not confirmed since {_moment(stopped['first'], now)}: "
        f"{count} {'entry' if count == 1 else 'entries'}, run sync to check"
    )


def _keeps_failing(stopped: Mapping[str, Any], unsure: list[dict]) -> bool:
    return bool(unsure) and stopped["at"] - stopped["first"] >= LATE_AFTER


def _others(queued: list[dict], some: list[dict]) -> list[dict]:
    known = {id(line) for line in some}
    return [line for line in queued if id(line) not in known]


def _open_steps(clone: Any, queued: list[dict]) -> tuple[dict, dict, list[dict], str]:
    errors = {step: held for step in STEPS if (held := _read(clone, step))}
    stopped = _read(clone, STOPPED)
    unsure = _still_queued(stopped, queued)
    failing = _still_queued(errors.get("push", {}), queued)
    if not failing:
        errors.pop("push", None)
        return errors, stopped, unsure, ""
    replaced = unsure and errors["push"]["at"] <= stopped["at"]
    if replaced and not _others(failing, unsure):
        return errors, stopped, unsure, errors.pop("push")["said"]
    return errors, stopped, unsure, ""


def trouble(
    clone: Any, queued: list[dict], clock: Clock, fetched: float | None = None
) -> dict[str, object] | None:
    fetched = _fetched(clone) if fetched is None else fetched
    errors, stopped, unsure, earlier = _open_steps(clone, queued)
    waiting = _age(_others(queued, unsure), clock())
    block: dict[str, object] = {"queued": len(queued), "oldest_age_s": _age(queued, clock())}
    if unsure and fetched > stopped["at"]:
        said_by_git = [stopped["said"], earlier] if earlier else [stopped["said"]]
        block |= {
            "missing": len(unsure),
            "since": _moment(min(_times(unsure) or [stopped["at"]]), clock()),
            "push_said": "; git said before it: ".join(said_by_git),
        }
    elif (
        not errors
        and not _keeps_failing(stopped, unsure)
        and not (unsure and stopped["at"] > clock())
        and (waiting is None or waiting < LATE_AFTER)
    ):
        return {"note": _open_question(stopped, unsure, clock()), **block} if unsure else None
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
    directory = getattr(args, "asked", None) or getattr(args, "directory", None)
    return None if directory is None else vault_cli.view_clone(directory)


def of_clone(
    clone: Any, vault_clone: Any, vault_queue: Any, clock: Clock
) -> dict[str, object] | None:
    if clone is None or not clone.folder.is_dir():
        return None
    fetched = _fetched(clone)
    valid = vault_clone.valid_ids(clone)
    lines = vault_queue.pending(clone.folder / vault_queue.QUEUE_NAME)
    queued = [line for line in lines if str(line.get("id")) not in valid]
    return trouble(clone, queued, clock, fetched)


def line(clone: Any, vault_clone: Any, vault_queue: Any, clock: Clock) -> str:
    block = None
    with contextlib.suppress(OSError, ValueError):
        block = of_clone(clone, vault_clone, vault_queue, clock)
    return next((str(block[key]) for key in SAID if key in block), "") if block else ""


def attach(args: Any, report: dict[str, Any], vault_cli: Any) -> dict[str, Any]:
    clock = getattr(args, "clock", None)
    if clock is None or args.command.removesuffix("-vault") not in REPORTS:
        return report
    block = None
    with contextlib.suppress(OSError, ValueError, vault_cli.vault_write.events.LedgerError):
        clone = _clone_of(args, vault_cli)
        block = of_clone(clone, vault_cli.vault_clone, vault_cli.vault_queue, clock)
    if block is None:
        return report
    kept = {key: block[key] for key in SHOWN if key in block}
    if isinstance(report.get("refused"), str) and args.command in COMPOSED:
        return {**report, "sync": kept}
    if isinstance(report.get("refused"), str) and "warning" in block:
        return {**report, "refused": f"{report['refused']}; {block['warning']}", "sync": kept}
    return {**report, "sync": {**{key: block[key] for key in SAID if key in block}, **kept}}
