from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess  # nosec B404
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

HOOKS_DIR = Path(__file__).resolve().parent
KIT_DIR = HOOKS_DIR.parent / "kit" / "tracker"
SESSION_START = HOOKS_DIR / "session-start.py"
ASKED = json.dumps([None, ""], sort_keys=True)
VIEW_KEY = "pending.key"
TOP = 3
TITLE_CAP = 80
LOCK_NAME = "start-refresh.lock"
STATUS_NAME = "start-refresh.json"
LOCK_STALE_S = 300.0
REASON_CAP = 200
BOOTSTRAP = "run `basicly tracker bootstrap`"
POINTER = "handover, blocked records, grants and decisions: run `basicly session start`"
NO_TRACKER = f"tracker: no tracker memory found; {BOOTSTRAP}"
NOT_STORED = f"tracker: no stored ready list yet; a background refresh fills it, or {BOOTSTRAP}"
STALE = " (stored before the last view change)"
BRIEF_SOURCES = frozenset({"startup", "clear"})
FAILURES = (
    OSError,
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    ImportError,
    RuntimeError,
    subprocess.SubprocessError,
)
Spawn = Callable[..., Any]


class Place(NamedTuple):
    root: Path
    clone: Path | None
    view: Path


def kit(name: str) -> Any:
    key = f"basicly_tracker_kit_{name}"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, KIT_DIR / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {name}.py is missing; rerun basicly install")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


def place(start: Path) -> Place | None:
    config = kit("vault_config").load(start)
    if config is None:
        found = next(
            (one for one in (start, *start.parents) if (one / ".basicly/ledger").is_dir()), None
        )
        return None if found is None else Place(found, None, found / ".basicly/ledger")
    clones = kit("vault_clone")
    url = clones.vault_source(config.vault)[0]
    state = Path(clones.state_root(os.environ, Path.home(), windows=os.name == "nt"))
    folder = state / "vaults" / hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    return Place(config.path.parent, folder, kit("vault_lists").answered(folder, config.prefix))


def stored(view: Path) -> tuple[dict | None, bool]:
    store = kit("ready_store")
    own = store.base(view / VIEW_KEY)
    mine = store.answers(view / store.STORE_NAME, own).get(own, {}).get(ASKED) if own else None
    if isinstance(mine, dict):
        return mine, True
    try:
        held = json.loads((view / store.STORE_NAME).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None, False
    entries = held.get("entries") if isinstance(held, dict) else None
    answer = entries.get(ASKED) if isinstance(entries, dict) else None
    if not isinstance(answer, dict):
        return None, False
    return answer, False


def ready_lines(answer: dict, fresh: bool) -> list[str]:
    count = answer.get("count", 0)
    head = f"ready: {count} record{'' if count == 1 else 's'}; `basicly tracker ready` lists them"
    rows = [
        f"  {row.get('record', '')} {str(row.get('title', ''))[:TITLE_CAP]}"
        for row in answer.get("records", [])[:TOP]
        if isinstance(row, dict)
    ]
    return [head + ("" if fresh else STALE), *rows]


def take_lines(answer: dict, root: Path) -> list[str]:
    free = (
        str(row.get("record", ""))
        for row in answer.get("records", [])
        if isinstance(row, dict) and not row.get("holder")
    )
    record = next(free, "")
    if not record:
        return []
    typed = kit("locate").typed_in(KIT_DIR / "cli.py", root)
    return [
        f"next free task {record}, claim: {typed} claim .basicly/ledger {record}",
        f"commit subject: type(scope): subject ({record})",
    ]


def holds_no_record(found: Place) -> bool:
    logs = kit("ledger_files").ledger_paths(found.view)
    return found.clone is None and not any(path.stat().st_size for path in logs)


def refresh_failure(clone: Path | None) -> str | None:
    if clone is None:
        return None
    try:
        held = json.loads((clone / STATUS_NAME).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    if not isinstance(held, dict) or held.get("ok") is not False:
        return None
    return f"tracker refresh failed at {held.get('at', '')}: {held.get('reason', '')}; {BOOTSTRAP}"


def share_lines(clone: Path | None, clock: Callable[[], float]) -> list[str]:
    if clone is None:
        return []
    clones = kit("vault_clone")
    held = clones.Clone("", clone, False)
    said = clones.vault_trouble.line(held, clones, kit("vault_queue"), clock)
    return [f"tracker: {said.partition('; ')[0]}"[:REASON_CAP]] if said else []


def has_status(clone: Path | None) -> bool:
    return clone is not None and (clone / STATUS_NAME).is_file()


def claim_refresh(clone: Path, clock: Callable[[], float]) -> bool:
    lock = clone / LOCK_NAME
    try:
        if clock() - lock.stat().st_mtime > LOCK_STALE_S:
            lock.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    try:
        handle = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(str(os.getpid()))
    return True


def start_refresh(found: Place, spawn: Spawn, clock: Callable[[], float]) -> bool:
    clone = found.clone
    if clone is None or not clone.is_dir() or not claim_refresh(clone, clock):
        return False
    detached: dict[str, Any] = (
        {
            "creationflags": getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        }
        if os.name == "nt"
        else {"start_new_session": True}
    )
    try:
        spawn(
            [sys.executable, str(Path(__file__).resolve()), "refresh", str(found.root), str(clone)],
            cwd=found.root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            **detached,
        )
    except OSError:
        (clone / LOCK_NAME).unlink(missing_ok=True)
        return False
    return True


def write_status(clone: Path, ok: bool, reason: str) -> None:
    first = reason.strip().splitlines()[0] if reason.strip() else ""
    held = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "ok": ok,
        "reason": first[:REASON_CAP],
    }
    kit("vault_clone").durable(clone / STATUS_NAME, json.dumps(held))


def refresh(root: Path, clone: Path) -> int:
    try:
        kit("bootstrap").run(root, time.time)
        ledger, _clone = kit("vault_cli").presented(
            root / ".basicly/ledger", time.time, all_projects=False, asked=""
        )
        kit("queries").ready(ledger)
        write_status(clone, True, "")
    except (*FAILURES, SystemExit, kit("events").LedgerError) as error:
        write_status(clone, False, str(error) or type(error).__name__)
    finally:
        (clone / LOCK_NAME).unlink(missing_ok=True)
    return 0


def session_start_hook() -> Any:
    spec = importlib.util.spec_from_file_location("basicly_hook_session_start", SESSION_START)
    if spec is None or spec.loader is None:
        raise ImportError("session-start.py is missing; rerun basicly install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def brief(payload: dict, root: Path) -> str:
    session = payload.get("session_id")
    if payload.get("source") not in BRIEF_SOURCES or not isinstance(session, str):
        return ""
    try:
        hook = session_start_hook()
        briefs = kit("briefs")
        shown = briefs.show(
            root, session, briefs.Host(os.environ, time.time, hook.record_status, hook.FORGET)
        )
    except FAILURES:
        return ""
    return shown if isinstance(shown, str) else ""


def orientation(found: Place | None, spawn: Spawn, clock: Callable[[], float]) -> list[str]:
    if found is None:
        return [NO_TRACKER]
    if holds_no_record(found):
        return []
    if found.clone is None:
        answer, fresh = kit("queries").ready(found.view), True
    else:
        answer, fresh = stored(found.view)
        start_refresh(found, spawn, clock)
    failure = refresh_failure(found.clone)
    if answer is None:
        first = failure or (NOT_STORED if has_status(found.clone) else f"tracker: {BOOTSTRAP}")
        return [first, *share_lines(found.clone, clock)]
    return [
        *ready_lines(answer, fresh),
        *take_lines(answer, found.root),
        *share_lines(found.clone, clock),
        failure or POINTER,
    ]


def read_failure(error: BaseException) -> str:
    if type(error).__name__ == "ConfigError":
        text = str(error)
        kept = text if len(text) <= REASON_CAP else "..." + text[-REASON_CAP:]
        return f"tracker: start-up read failed: {kept}"
    return f"tracker: start-up read failed ({type(error).__name__}); {BOOTSTRAP}"


def start(
    payload: dict, spawn: Spawn = subprocess.Popen, clock: Callable[[], float] = time.time
) -> int:
    cwd = payload.get("cwd")
    begin = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    try:
        found = place(begin.absolute())
        shown = orientation(found, spawn, clock)
    except FAILURES as error:
        found, shown = None, [read_failure(error)]
    text = "\n".join(shown)
    extra = brief(payload, found.root if found is not None else begin)
    sys.stdout.write("\n\n".join(part for part in (text, extra) if part))
    if text or extra:
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["refresh"] and len(sys.argv) == 4:
        sys.exit(refresh(Path(sys.argv[2]), Path(sys.argv[3])))
    sys.exit(2)
