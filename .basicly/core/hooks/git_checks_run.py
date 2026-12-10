from __future__ import annotations

import io
import locale
import os
import re
import runpy
import subprocess  # nosec B404
import sys
import traceback
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from git_checks_specs import arguments_for, kept, staged_paths

CRASHES = (
    ArithmeticError,
    AssertionError,
    AttributeError,
    ImportError,
    LookupError,
    NameError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    re.error,
    subprocess.SubprocessError,
    SyntaxError,
)
OWN_FOLDER = Path(__file__).resolve().parent
SUBPROCESS_ONLY: frozenset[str] = frozenset()


def utf8_process() -> bool:
    return bool(sys.flags.utf8_mode) or locale.getencoding().lower().replace("-", "") == "utf8"


def exit_code(code: object) -> int:
    if code is None:
        return 0
    if isinstance(code, int):
        return code % 256 if os.name != "nt" else code
    print(code, file=sys.stderr)
    return 1


def _flush() -> None:
    sys.stdout.flush()
    sys.stderr.flush()


@contextmanager
def job(env: Mapping[str, str], cwd: Path) -> Iterator[None]:
    saved_env, saved_cwd = dict(os.environ), Path.cwd()
    os.environ.clear()
    os.environ.update(env)
    os.chdir(cwd)
    try:
        yield
    finally:
        _flush()
        os.chdir(saved_cwd)
        os.environ.clear()
        os.environ.update(saved_env)


@contextmanager
def _isolated(script: Path, argv: list[str]) -> Iterator[None]:
    saved_path, saved_argv, saved_modules = list(sys.path), list(sys.argv), set(sys.modules)
    saved_env, saved_cwd = dict(os.environ), Path.cwd()
    streams = (sys.stdin, sys.stdout, sys.stderr)
    layouts = [(getattr(s, "encoding", None), getattr(s, "errors", None)) for s in streams]
    pythonpath = [part for part in os.environ.get("PYTHONPATH", "").split(os.pathsep) if part]
    inherited = [part for part in saved_path if not part or Path(part).resolve() != OWN_FOLDER]
    sys.path[:] = [str(script.parent), *pythonpath, *inherited]
    sys.argv[:] = [str(script), *argv]
    sys.stdin = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    _flush()
    try:
        yield
    finally:
        _flush()
        sys.stdin, sys.stdout, sys.stderr = streams
        for stream, (encoding, errors) in zip(streams, layouts, strict=True):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None and (stream.encoding, stream.errors) != (encoding, errors):
                reconfigure(encoding=encoding, errors=errors)
        sys.path[:] = saved_path
        sys.argv[:] = saved_argv
        os.chdir(saved_cwd)
        if dict(os.environ) != saved_env:
            os.environ.clear()
            os.environ.update(saved_env)
        for name in set(sys.modules) - saved_modules:
            if name.partition(".")[0] not in sys.stdlib_module_names:
                del sys.modules[name]


def in_process(script: Path, argv: list[str]) -> int:
    with _isolated(script, argv):
        try:
            runpy.run_path(str(script), run_name="__main__")
        except SystemExit as stop:
            return exit_code(stop.code)
        except CRASHES:
            traceback.print_exc()
            return 1
    return 0


def as_subprocess(script: Path, argv: list[str], cwd: Path) -> int:
    _flush()
    return subprocess.run(  # nosec B603
        [sys.executable, str(script), *argv],
        cwd=cwd,
        env=dict(os.environ),
        stdin=subprocess.DEVNULL,
        check=False,
    ).returncode


REFUSED = (
    "commit refused by {count} checks: {names}. Each check above names its fault and repair; "
    "repair all of them, stage the repairs with git add PATH, then run the same git commit again"
)


def run_specs(
    specs: list[dict],
    root: Path,
    env: Mapping[str, str],
    hook_args: list[str],
    *,
    keep_going: bool = False,
) -> tuple[int, str]:
    inline = utf8_process()
    failures: list[tuple[int, str]] = []
    with job(env, root):
        paths = kept(staged_paths(root, env), env.get("BASICLY_SECRET_EXCLUDE", ""))
        for spec in specs:
            argv = arguments_for(spec, paths, hook_args)
            if argv is None:
                continue
            script = root / spec["script"]
            if inline and script.name not in SUBPROCESS_ONLY:
                code = in_process(script, argv)
            else:
                code = as_subprocess(script, argv, root)
            if code:
                failures.append((code, spec.get("id", "")))
                if not keep_going:
                    break
    if not failures:
        return 0, ""
    names = ", ".join(name for _, name in failures)
    if len(failures) > 1:
        print(REFUSED.format(count=len(failures), names=names), file=sys.stderr)
    return failures[0][0], names
