from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_runs import ALLOWED, changed_files, planned_files, refusal

BLOCK_EXIT_CODE = 2
SHELL_TOOLS = frozenset({"bash", "powershell"})
LEADING_CD = re.compile(r"^\s*cd\s+(?P<dir>'[^']*'|\"[^\"]*\"|[^\s;&|]+)\s*&&")


def _directory(command: str, cwd: Path) -> Path:
    found = LEADING_CD.match(command)
    if found is None:
        return cwd
    try:
        named = shlex.split(found["dir"])
    except ValueError:
        return cwd
    return cwd / Path(named[0]).expanduser() if named else cwd


def _arguments(payload: dict[str, object]) -> object:
    held = payload.get("tool_input", payload.get("toolArgs"))
    if isinstance(held, str):
        try:
            return json.loads(held)
        except ValueError:
            return None
    return held


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
    except json.JSONDecodeError, ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = str(payload.get("tool_name") or payload.get("toolName") or "").lower()
    if tool not in SHELL_TOOLS:
        return 0
    args = _arguments(payload)
    command = args.get("command") if isinstance(args, dict) else None
    if not isinstance(command, str):
        return 0
    cwd = _directory(command, Path(str(payload.get("cwd") or ".")))
    found = refusal(command, changed_files(cwd), lambda: planned_files(cwd))
    if not found:
        return 0
    reason = f"local-test-guard: refusing {found}. Local runs stay small: {ALLOWED}"
    if "toolName" in payload:
        print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": reason}))
    print(reason, file=sys.stderr)
    return BLOCK_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
