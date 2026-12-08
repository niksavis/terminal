from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

import runner
from orch_lessons.log import RefusedError

from orch_state import overseer, store

INPUT_MAX = 1_000_000
BLOCK = 2
Probe = Callable[[], dict[str, object]]
GATED = frozenset({"SessionStart", "PreToolUse"})
MARK = re.compile(r'"agent_type"\s*:\s*"overseer"')
UNREAD = (
    "Overseer refused: the hook input of an overseer call is too large or not JSON, so the "
    "seat check cannot run. Run: orch overseer check"
)
SUBAGENT = (
    "Overseer refused: the overseer agent runs only as the main session, "
    f"started with: {overseer.START_LINE}. Run: orch overseer check"
)


def process(start: int) -> dict[str, object]:
    found = store.vendor_process(start)
    if found is None:
        return {}
    pid, began, _vendor = found
    return {"pid": pid, "pid_start": began}


def decide(
    event: dict[str, object],
    environ: dict[str, str],
    clock: store.Clock = store.utc_now,
    place: overseer.Place | None = None,
    probe: Probe | None = None,
) -> str | None:
    if event.get("agent_type") != overseer.ROLE or event.get("hook_event_name") not in GATED:
        return None
    if event.get("agent_id"):
        return SUBAGENT
    session, where = event.get("session_id"), event.get("cwd")
    if not isinstance(session, str) or not session:
        return "Overseer refused: the hook event names no session id. Run: orch overseer check"
    cwd = Path(where) if isinstance(where, str) and where else Path.cwd()
    root = store.find(cwd, environ)
    if root is None:
        return (
            f"Overseer refused: no orchestrator store above {cwd}; start it in the workspace. "
            "Run: orch overseer check"
        )
    now = clock()
    held = overseer.seat(root)
    if held.get("session") == session and held.get("lease_until"):
        return overseer.renew(root, session, now)
    found = probe() if probe is not None else process(os.getppid())
    return overseer.admit(
        root, session, now, place or overseer.Place(store.alive, store.host()), found
    )


def unread(raw: str) -> tuple[int, str]:
    if MARK.search(raw[:INPUT_MAX]) is None:
        return 0, ""
    return BLOCK, UNREAD


def run(raw: str, environ: dict[str, str]) -> tuple[int, str]:
    if len(raw) > INPUT_MAX:
        return unread(raw)
    try:
        event = json.loads(raw)
    except ValueError:
        return unread(raw)
    if not isinstance(event, dict):
        return unread(raw)
    try:
        refused = decide(event, environ)
    except (RefusedError, OSError, ValueError, TypeError, KeyError, AttributeError) as failed:
        gated = event.get("agent_type") == overseer.ROLE
        refused = (
            f"Overseer refused: the seat check failed ({type(failed).__name__}). "
            "Run: orch overseer check"
            if gated
            else None
        )
    if refused is None:
        return 0, ""
    if event.get("hook_event_name") == "SessionStart":
        return 0, refused
    return BLOCK, refused


CRASHED = "Overseer refused: the seat check failed ({name}). Run: orch overseer check"


def fail_closed(_kind: type[BaseException], error: BaseException, _trace: object) -> None:
    print(CRASHED.format(name=type(error).__name__), file=sys.stderr, flush=True)
    os._exit(BLOCK)


def gated(raw: str) -> bool:
    return MARK.search(raw[:INPUT_MAX]) is not None


def main() -> int:
    raw = sys.stdin.read(INPUT_MAX + 1)
    if gated(raw):
        sys.excepthook = fail_closed
    code, text = run(raw, runner.environ())
    if text:
        print(text, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
