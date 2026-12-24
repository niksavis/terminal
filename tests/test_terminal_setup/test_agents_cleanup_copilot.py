from __future__ import annotations

import os
import platform
import shutil
import signal
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from .test_agents import _agents_home, _run_agents
from .test_agents_cleanup import _claude, _codex, _text, needs_linux

_ARCH = {"x86_64": "linux-x64", "aarch64": "linux-arm64"}.get(platform.machine(), "linux-x64")
_HOLD_A_MAPPING = (
    "import mmap, sys\n"
    "with open(sys.argv[1], 'rb') as data:\n"
    "    held = mmap.mmap(data.fileno(), 0, access=mmap.ACCESS_READ)\n"
    "print('ready', flush=True)\n"
    "sys.stdin.read()\n"
)
_COPILOT_C = """
#include <fcntl.h>
#include <stdio.h>
#include <sys/mman.h>
#include <unistd.h>
int main(int count, char **names) {
  if (count > 1 &&
      mmap(0, 1, PROT_READ, MAP_PRIVATE, open(names[1], O_RDONLY), 0) == MAP_FAILED)
    return 1;
  puts("ready");
  fflush(stdout);
  sleep(90);
  return 0;
}
"""


def _versions(home: Path) -> Path:
    return home / ".cache" / "copilot" / "pkg" / _ARCH


def _package(home: Path, version: str) -> Path:
    package = _versions(home) / version
    (package / "prebuilds").mkdir(parents=True)
    (package / "index.js").write_text(version, encoding="utf-8")
    (package / "prebuilds" / "runtime.node").write_bytes(b"x" * 300_000)
    return package


def _command(path: Path, runs: str, built_in: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f'  --version) echo "{runs}" ;;\n'
        f'  "--no-auto-update --version") echo "{built_in}" ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _answer(version: str) -> str:
    return f"GitHub Copilot CLI {version}.\nRun 'copilot update' to check for updates."


def _copilot(tmp_path: Path, *versions: str, runs: str, built_in: str = "") -> Path:
    home = _agents_home(tmp_path, {})
    _command(home / ".local" / "bin" / "copilot", _answer(runs), _answer(built_in or runs))
    for version in versions:
        _package(home, version)
    return home


def _names(home: Path) -> list[str]:
    return sorted(path.name for path in _versions(home).iterdir())


def _files(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in folder.rglob("*")
        if path.is_file()
    }


@needs_linux
@pytest.mark.parametrize("command", ["update", "install"])
def test_only_the_old_versions_go(tmp_path: Path, command: str) -> None:
    home = _copilot(
        tmp_path, "1.0.7", "1.0.8", "1.0.9", "1.0.10", "1.0.11", runs="1.0.10", built_in="1.0.8"
    )
    _claude(home)
    _codex(home, "codex")
    _codex(home, "daemon")
    (home / ".local" / "bin" / "codex").symlink_to(
        home / ".codex" / "packages" / "standalone" / "current" / "bin" / "codex"
    )
    for name in (
        ".cache/copilot/pkg/universal/1.0.1/index.js",
        ".cache/copilot/pkg/tmp/data",
        f".cache/copilot/pkg/{_ARCH}/.session-operation-locks/1.0.7.lock",
        ".cache/copilot/other/1.0.1/data",
        ".copilot/pkg/linux-x64/1.0.1/index.js",
        ".copilot/settings.json",
        ".copilot/session-state/1.0.1/events.jsonl",
    ):
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
    before = _files(home)

    result = _run_agents(tmp_path, command)

    assert result.returncode == 0, _text(result)
    assert _names(home) == [".session-operation-locks", "1.0.10", "1.0.11", "1.0.8"]
    gone = tuple(f".cache/copilot/pkg/{_ARCH}/{version}/" for version in ("1.0.7", "1.0.9"))
    assert _files(home) == {
        name: value for name, value in before.items() if not name.startswith(gone)
    }
    named = result.stdout.index(f"deleting {_versions(home) / '1.0.7'} (")
    assert named < result.stdout.index("deleted the old versions 1.0.7, 1.0.9")


@needs_linux
def test_a_second_cleanup_finds_nothing(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")
    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0
    assert "Copilot" not in _text(result)
    assert _names(home) == ["1.0.8"]


@needs_linux
def test_status_names_the_leftovers_and_deletes_nothing(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", "1.0.9", runs="1.0.9", built_in="1.0.8")

    result = _run_agents(tmp_path, "status")

    line = next(line for line in result.stdout.splitlines() if line.startswith("leftovers"))
    assert line.startswith("leftovers: 1, ")
    assert "(copilot 1.0.7)" in line
    assert line.endswith("To delete them, run: agents update")
    assert _names(home) == ["1.0.7", "1.0.8", "1.0.9"]


def _assert_nothing_goes_and_status_tells(
    tmp_path: Path, home: Path, extra: dict[str, str]
) -> None:
    before = _files(home)

    cleaned = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1", **extra)
    status = _run_agents(tmp_path, "status", **extra)

    assert cleaned.returncode == 0
    assert "the version in use cannot be read" in cleaned.stdout
    assert "deleting" not in cleaned.stdout
    assert "(copilot 1.0.7)" in status.stdout
    assert "the version in use cannot be read" in status.stdout
    assert "To delete them" not in status.stdout
    assert _files(home) == before


@needs_linux
@pytest.mark.parametrize(
    ("runs", "built_in"),
    [
        ("", _answer("1.0.8")),
        (_answer("1.0.8"), ""),
        ("no version", _answer("1.0.8")),
        (_answer("1.0.9"), _answer("1.0.8")),
    ],
    ids=["no-answer", "no-built-in-answer", "no-version", "runs-from-another-folder"],
)
def test_nothing_goes_when_the_copy_that_runs_is_not_clear(
    tmp_path: Path, runs: str, built_in: str
) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    _command(home / ".local" / "bin" / "copilot", runs, built_in)

    _assert_nothing_goes_and_status_tells(tmp_path, home, {})


@needs_linux
@pytest.mark.parametrize(
    "variable", ["COPILOT_CLI_DIST_DIR", "COPILOT_PKG_CACHE_HOME", "COPILOT_CACHE_HOME"]
)
def test_nothing_goes_when_a_variable_moves_the_package(tmp_path: Path, variable: str) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")

    _assert_nothing_goes_and_status_tells(tmp_path, home, {variable: str(tmp_path / "moved")})


@needs_linux
def test_nothing_goes_for_a_copy_from_npm(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    command = home / ".local" / "bin" / "copilot"
    package = tmp_path / "lib" / "node_modules" / "copilot.js"
    package.parent.mkdir(parents=True)
    command.rename(package)
    command.symlink_to(package)

    _assert_nothing_goes_and_status_tells(tmp_path, home, {})


@needs_linux
def test_status_names_the_delete_command_for_the_other_agents(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="")
    _claude(home, "2.0.9")

    result = _run_agents(tmp_path, "status")

    line = next(line for line in result.stdout.splitlines() if line.startswith("leftovers"))
    assert "(claude 2.0.9, copilot 1.0.7)" in line
    assert line.endswith("To delete them, run: agents update")
    assert "Copilot CLI" in result.stdout.split(line)[1]


@needs_linux
def test_nothing_goes_without_the_command(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    (home / ".local" / "bin" / "copilot").unlink()

    _assert_nothing_goes_and_status_tells(tmp_path, home, {})


@needs_linux
def test_the_cache_folder_of_the_user_counts(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    moved = tmp_path / "xdg cache"
    (home / ".cache").rename(moved)
    _package(home, "1.0.6")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1", XDG_CACHE_HOME=str(moved))

    assert "deleted the old versions 1.0.7" in result.stdout
    assert [path.name for path in (moved / "copilot" / "pkg" / _ARCH).iterdir()] == ["1.0.8"]
    assert _names(home) == ["1.0.6"]


def _copilot_program(folder: Path) -> str:
    compiler = shutil.which("cc")
    if compiler is None:
        pytest.skip("needs a C compiler for its test program")
    program = folder / "elsewhere" / "copilot"
    program.parent.mkdir()
    subprocess.run(
        [compiler, "-x", "c", "-o", str(program), "-"], input=_COPILOT_C, text=True, check=True
    )
    return str(program)


@contextmanager
def _running(*command: str, cwd: Path | None = None) -> Iterator[None]:
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=cwd
    ) as process:
        try:
            assert process.stdout is not None
            assert process.stdout.readline() == "ready\n"
            yield
        finally:
            process.kill()


@needs_linux
def test_a_version_that_a_process_has_loaded_stays_and_is_named(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.6", "1.0.7", "1.0.8", runs="1.0.8")
    loaded = _versions(home) / "1.0.7" / "prebuilds" / "runtime.node"

    with _running(sys.executable, "-c", _HOLD_A_MAPPING, str(loaded)):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "kept 1.0.7, because a running process uses it" in result.stdout
    assert _names(home) == ["1.0.7", "1.0.8"]


@needs_linux
def test_nothing_goes_while_a_copilot_runs_that_shows_no_version(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")

    with _running(_copilot_program(tmp_path)):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "the running processes cannot be read" in result.stdout
    assert _names(home) == ["1.0.7", "1.0.8"]


@needs_linux
def test_a_copilot_with_another_cache_keeps_only_its_own_version(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.6", "1.0.7", "1.0.8", runs="1.0.8")
    loaded = _package(tmp_path / "other", "1.0.6") / "prebuilds" / "runtime.node"

    with _running(_copilot_program(tmp_path), str(loaded)):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "kept 1.0.6, because a running process uses it" in result.stdout
    assert _names(home) == ["1.0.6", "1.0.8"]


@needs_linux
@pytest.mark.parametrize("shown", ["argument", "folder", "nested folder"])
def test_a_version_that_a_process_names_stays(tmp_path: Path, shown: str) -> None:
    home = _copilot(tmp_path, "1.0.6", "1.0.7", "1.0.8", runs="1.0.8")
    named = _versions(home) / "1.0.7"
    waiting = "import sys; print('ready', flush=True); sys.stdin.read()"
    nested = named / "data" / "pkg" / _ARCH / "other"
    nested.mkdir(parents=True)
    arguments = [str(named / "index.js")] if shown == "argument" else []
    folder = {"argument": None, "folder": named, "nested folder": nested}[shown]

    with _running(sys.executable, "-c", waiting, *arguments, cwd=folder):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "kept 1.0.7, because a running process uses it" in result.stdout
    assert _names(home) == ["1.0.7", "1.0.8"]


@needs_linux
def test_a_version_that_starts_during_the_cleanup_stays(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.6", "1.0.7", "1.0.8", runs="1.0.8")
    loaded = _versions(home) / "1.0.7" / "prebuilds" / "runtime.node"
    hold = tmp_path / "hold.py"
    hold.write_text(_HOLD_A_MAPPING.replace("sys.stdin.read()", "import time; time.sleep(90)"))
    started = tmp_path / "started"
    size = tmp_path / "stubs" / "du"
    size.write_text(
        "#!/bin/sh\n"
        f'if [ ! -e "{started}" ]; then\n'
        f'  "{sys.executable}" "{hold}" "{loaded}" >"{tmp_path / "output"}" 2>&1 &\n'
        f'  echo $! >"{started}"\n'
        f'  until grep -q ready "{tmp_path / "output"}"; do sleep 0.05; done\n'
        "fi\n"
        'echo "300 $3"\n',
        encoding="utf-8",
    )
    size.chmod(0o755)

    try:
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")
    finally:
        if started.exists():
            os.kill(int(started.read_text(encoding="utf-8")), signal.SIGKILL)

    assert "kept 1.0.7, because a running process uses it" in result.stdout
    assert _names(home) == ["1.0.7", "1.0.8"]


@needs_linux
@pytest.mark.parametrize(
    ("runs", "stay"),
    [
        ("1.0.8", ["1.0.8", "1.0.8-beta"]),
        ("1.0.8-2", ["1.0.8", "1.0.8-10", "1.0.8-2", "1.0.8-beta"]),
    ],
)
def test_an_older_pre_release_of_the_same_version_goes(
    tmp_path: Path, runs: str, stay: list[str]
) -> None:
    home = _copilot(
        tmp_path, "1.0.7", "1.0.8", "1.0.8-1", "1.0.8-2", "1.0.8-10", "1.0.8-beta", runs=runs
    )

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert _names(home) == stay


@needs_linux
@pytest.mark.parametrize("linked", ["copilot", "pkg", _ARCH, "1.0.7"])
def test_no_link_leads_the_delete_out_of_the_cache(tmp_path: Path, linked: str) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    folder = {
        "copilot": home / ".cache" / "copilot",
        "pkg": home / ".cache" / "copilot" / "pkg",
        _ARCH: _versions(home),
        "1.0.7": _versions(home) / "1.0.7",
    }[linked]
    outside = tmp_path / "outside"
    folder.rename(outside)
    folder.symlink_to(outside)
    before = _files(outside)

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0
    assert "deleting" not in result.stdout
    assert _files(outside) == before


@needs_linux
def test_a_link_inside_an_old_version_keeps_its_target(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.7", "1.0.8", runs="1.0.8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("", encoding="utf-8")
    (_versions(home) / "1.0.7" / "link").symlink_to(outside)

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert _names(home) == ["1.0.8"]
    assert (outside / "keep").exists()


@needs_linux
def test_a_name_that_is_not_an_old_version_folder_stays(tmp_path: Path) -> None:
    names = [
        ".extracting-1.0.7",
        ".replaced-1.0.7",
        "1.0.7-mine",
        "1.0.7-1.backup",
        "1.0.8-1",
        "1.0.9-0",
        "latest",
    ]
    home = _copilot(tmp_path, "1.0.7", "1.0.8-0", *names, runs="1.0.8-0")
    (_versions(home) / "1.0.6").write_text("a file", encoding="utf-8")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "deleted the old versions 1.0.7 (" in result.stdout
    assert _names(home) == sorted([*names, "1.0.6", "1.0.8-0"])


@needs_linux
def test_a_copy_with_a_date_stays_and_an_old_pre_release_goes(tmp_path: Path) -> None:
    copies = ["1.0.7-12345", "1.0.7-20261224", "1.0.8-20261224"]
    home = _copilot(tmp_path, "1.0.7-37", "1.0.7-1234", "1.0.8", *copies, runs="1.0.8")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0, _text(result)
    assert _names(home) == sorted([*copies, "1.0.8"])


@needs_linux
def test_the_cleanup_stops_when_another_copy_runs_now(tmp_path: Path) -> None:
    home = _copilot(tmp_path, "1.0.6", "1.0.7", "1.0.8", runs="1.0.8")
    command = home / ".local" / "bin" / "copilot"
    later = tmp_path / "later"
    _command(later, _answer("1.0.7"), _answer("1.0.7"))
    find = tmp_path / "stubs" / "find"
    system_find = next(
        path for path in (Path("/usr/bin/find"), Path("/bin/find")) if os.access(path, os.X_OK)
    )
    find.write_text(
        f'#!/bin/sh\ncp "{later}" "{command}"\nexec {system_find} "$@"\n', encoding="utf-8"
    )
    find.chmod(0o755)

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "the version in use changed" in result.stdout
    assert _names(home) == ["1.0.7", "1.0.8"]
