from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from guard_shell import Outcome

HOOKS_DIR = Path(__file__).resolve().parent
LOADED: dict[Path, ModuleType] = {}


def project_root() -> Path:
    for folder in HOOKS_DIR.parents:
        if (folder / ".git").exists():
            return folder
    return HOOKS_DIR.parents[2]


def script_module(script: str) -> ModuleType:
    path = (HOOKS_DIR / script).resolve()
    if path not in LOADED:
        name = "basicly_guard_" + path.stem.replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path.name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        LOADED[path] = module
    return LOADED[path]


def script_check(script: str, *args: list[str]) -> Callable[[dict], Outcome | None]:
    def run(payload: dict) -> Outcome | None:
        module = script_module(script)
        out, err = io.StringIO(), io.StringIO()
        held_stdin, held_cwd = sys.stdin, Path.cwd()
        sys.stdin = io.StringIO(json.dumps(payload))
        try:
            os.chdir(project_root())
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = int(module.main(*args) or 0)
        finally:
            sys.stdin = held_stdin
            os.chdir(held_cwd)
        if not (code or out.getvalue() or err.getvalue()):
            return None
        return Outcome(code, out.getvalue(), err.getvalue())

    return run
