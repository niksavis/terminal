from __future__ import annotations

import json
import os
import subprocess  # nosec B404
import sys
from dataclasses import dataclass
from pathlib import Path

from git_checks_specs import DispatcherMissingError

RESULT_KEY = "BASICLY_HOOK_RESULT"
JOB = "basicly-dispatch"
MISSING = (
    "repository-local Lefthook runtime is missing. "
    "Run the repository's pinned basicly command with `hooks-build --runtime-only`, "
    "then `hooks-check`, and retry. In a basicly source checkout, use "
    "`uv run basicly hooks-build --runtime-only` and `uv run basicly hooks-check`."
)


class MissingRuntimeError(ValueError):
    pass


@dataclass(frozen=True)
class Hook:
    stage: str
    root: Path
    run_root: Path
    env: dict[str, str]
    arguments: list[str]
    raw: bytes | None
    directory: Path


def binary(root: Path) -> Path:
    found = root / ".basicly/bin" / ("lefthook.exe" if os.name == "nt" else "lefthook")
    if not found.is_file():
        raise MissingRuntimeError(MISSING)
    return found


def record(code: int, failed: str) -> None:
    target = os.environ.get(RESULT_KEY)
    if target:
        Path(target).write_text(json.dumps({"code": code, "failed": failed}), encoding="utf-8")


def recorded(path: Path) -> tuple[int, str] | None:
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        return int(result["code"]), str(result.get("failed", ""))
    except OSError, ValueError, KeyError, TypeError:
        return None


def _run(command: list[str], hook: Hook, env: dict[str, str]) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    return subprocess.run(  # nosec B603
        command, cwd=hook.run_root, env=env, input=hook.raw, check=False
    ).returncode


def through_lefthook(hook: Hook) -> tuple[int, str]:
    result_path = hook.directory / "result.json"
    env = {**hook.env, RESULT_KEY: str(result_path)}
    command = [str(binary(hook.root)), "run", hook.stage, "--no-auto-install", "--no-tty"]
    if hook.arguments:
        command.extend(["--", *hook.arguments])
    code = _run(command, hook, env)
    if code == 0 and not result_path.is_file():
        code = _run([*command[:3], "--force", "--job", JOB, *command[3:]], hook, env)
    result = recorded(result_path)
    if result is None and code == 0:
        raise DispatcherMissingError(hook.stage)
    if result is not None and result[0]:
        return result
    return code, ""
