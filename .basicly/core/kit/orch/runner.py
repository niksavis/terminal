from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Done:
    code: int
    out: str
    err: str


def environ() -> dict[str, str]:
    return dict(os.environ)


def which(name: str, path: str | None) -> str | None:
    return shutil.which(name, path=path)


def capture(
    argv: list[str], timeout: float, cwd: str | None = None, env: dict[str, str] | None = None
) -> Done:
    done = subprocess.run(  # nosec B603 - list argv from the caller, no shell
        argv, capture_output=True, text=True, check=False, timeout=timeout, cwd=cwd, env=env
    )
    return Done(done.returncode, done.stdout, done.stderr)


def attempt(
    argv: list[str], timeout: float, cwd: str | None = None, env: dict[str, str] | None = None
) -> Done:
    try:
        return capture(argv, timeout, cwd, env)
    except OSError as missing:
        return Done(127, "", f"{argv[0]} cannot start: {missing.strerror or missing}")
    except subprocess.TimeoutExpired:
        return Done(124, "", f"{argv[0]} ran past {timeout:.0f} s and was stopped")


def attempt_env(argv: list[str], timeout: float, env: dict[str, str]) -> Done:
    try:
        done = subprocess.run(  # nosec B603 - list argv from the caller, no shell
            argv, capture_output=True, text=True, check=False, timeout=timeout, env=env
        )
    except OSError as missing:
        return Done(127, "", f"{argv[0]} cannot start: {missing.strerror or missing}")
    except subprocess.TimeoutExpired:
        return Done(124, "", f"{argv[0]} ran past {timeout:.0f} s and was stopped")
    return Done(done.returncode, done.stdout, done.stderr)


def feed(argv: list[str], data: bytes, timeout: float) -> Done:
    try:
        done = subprocess.run(  # nosec B603 - list argv from the caller, no shell
            argv, input=data, capture_output=True, check=False, timeout=timeout
        )
    except OSError as missing:
        return Done(127, "", f"{argv[0]} cannot start: {missing.strerror or missing}")
    except subprocess.TimeoutExpired:
        return Done(124, "", f"{argv[0]} ran past {timeout:.0f} s and was stopped")
    out = done.stdout.decode("utf-8", "replace")
    return Done(done.returncode, out, done.stderr.decode("utf-8", "replace"))


def relay(argv: list[str], data: bytes, during: Callable[[], None]) -> tuple[int, bytes]:
    child = subprocess.Popen(  # nosec B603 - list argv from the caller, no shell
        argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    during()
    out, _ = child.communicate(data)
    return child.returncode, out


def quiet(argv: list[str], env: dict[str, str], timeout: float) -> None:
    subprocess.run(  # nosec B603 - list argv from the caller, no shell
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
        env=env,
    )


TIMED_OUT = 124


def bounded(
    argv: list[str], timeout: float, cwd: str | None = None, env: dict[str, str] | None = None
) -> Done:
    try:
        return attempt(argv, timeout, cwd, env)
    except subprocess.TimeoutExpired:
        return Done(TIMED_OUT, "", f"{argv[0]} did not finish within {timeout:g} s")


GIT_READS = ("status", "rev-list")
GIT_REFUSAL = (
    "runner refuses git {name}: the owner approved only git status --porcelain and "
    "git rev-list for the git-state check (2026-11-28)"
)


def git_read(args: list[str], cwd: str, timeout: float = 30.0) -> Done:
    name = args[0] if args else "with no subcommand"
    allowed = name in GIT_READS and (name != "status" or args == ["status", "--porcelain"])
    if not allowed or any(part.startswith(("-c", "--exec", "--output")) for part in args):
        raise PermissionError(GIT_REFUSAL.format(name=name))
    clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return attempt(["git", "-C", cwd, *args], timeout, env=clean)
