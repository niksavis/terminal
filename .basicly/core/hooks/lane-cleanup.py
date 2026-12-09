from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

ENGINE = ["basicly", "worktree", "prune-merged"]
FOLD = ["tracker", "fold"]
TIMEOUT_S = 120


def _engine_pin() -> Any:
    source = Path(__file__).with_name("engine_pin.py")
    spec = importlib.util.spec_from_file_location("basicly_hook_engine_pin_lanes", source)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pinned() -> list[str] | None:
    try:
        fold = json.loads(os.environ.get("BASICLY_FOLD_COMMAND", "null"))
    except ValueError:
        return None
    if isinstance(fold, list) and fold[-2:] == FOLD:
        return [str(part) for part in fold[:-2]] + ENGINE[1:]
    return None


def command(root: Path) -> list[str] | None:
    found = shutil.which("basicly")
    pinned = _pinned()
    if not found:
        return pinned
    pin = _engine_pin()
    if pin is None:
        return pinned
    try:
        want = pin.pinned_version(root)
    except ValueError:
        return pinned
    if want is None or pin.path_version(found) == want:
        return ENGINE
    return pinned


def main() -> int:
    root = Path.cwd()
    argv = command(root)
    if argv is None:
        return 0
    try:
        done = subprocess.run(  # nosec B603
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=TIMEOUT_S,
        )
    except OSError, subprocess.SubprocessError:
        return 0
    if done.returncode == 0 and done.stdout:
        sys.stdout.write(done.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
