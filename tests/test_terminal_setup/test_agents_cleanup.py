from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pytest

from terminal_setup import agents

from .test_agents import (
    _agents_home,
    _fake_agent,
    _linux_platform,
    _run_agents,
)
from .test_runner import CapturingReporter
from .test_unattended import RecordingRunner, _windows_platform

needs_linux = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="the cleanup runs only on Linux and WSL"
)
_TARGET = "x86_64-unknown-linux-musl"
_FOLDERS = {"codex": "standalone", "daemon": "app-server-daemon"}


def _package(home: Path, agent: str) -> Path:
    return home / ".codex" / "packages" / _FOLDERS[agent]


def _release(home: Path, agent: str, version: str, *, answer: str = "") -> Path:
    release = _package(home, agent) / "releases" / f"{version}-{_TARGET}"
    (release / "codex-resources").mkdir(parents=True)
    (release / "codex-resources" / "data").write_bytes(b"x" * 300_000)
    _fake_agent(release / "bin" / "codex", answer or version)
    return release


def _codex(home: Path, agent: str, *old: str, current: str = "0.171.0") -> list[Path]:
    selected = _release(home, agent, current)
    (_package(home, agent) / "current").symlink_to(selected)
    return [_release(home, agent, version) for version in old]


def _claude(home: Path, *old: str, current: str = "2.1.0") -> list[Path]:
    versions = home / ".local" / "share" / "claude" / "versions"
    for version in (*old, current):
        _fake_agent(versions / version, version)
    command = home / ".local" / "bin" / "claude"
    command.parent.mkdir(parents=True, exist_ok=True)
    command.unlink(missing_ok=True)
    command.symlink_to(versions / current)
    return [versions / version for version in old]


def _releases(home: Path, agent: str) -> list[str]:
    folder = _package(home, agent) / "releases"
    return sorted(path.name.removesuffix(f"-{_TARGET}") for path in folder.iterdir())


def _text(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


@needs_linux
@pytest.mark.parametrize("command", ["update", "install"])
def test_the_old_versions_go_when_every_agent_is_up_to_date(tmp_path: Path, command: str) -> None:
    home = _agents_home(tmp_path, {"codex": "0.171.0", "copilot": "1.0.5"})
    _claude(home, "2.0.8", "2.0.9")
    _codex(home, "codex", "0.170.0")
    _codex(home, "daemon", "0.168.0", "0.169.0", "0.170.0")
    settings = home / ".codex" / "config.toml"
    settings.write_text("", encoding="utf-8")

    result = _run_agents(tmp_path, command)

    assert result.returncode == 0, _text(result)
    versions = home / ".local" / "share" / "claude" / "versions"
    assert [path.name for path in versions.iterdir()] == ["2.1.0"]
    assert _releases(home, "codex") == ["0.171.0"]
    assert _releases(home, "daemon") == ["0.171.0"]
    assert settings.exists()
    named = result.stdout.index(f"deleting {versions / '2.0.8'} (")
    assert named < result.stdout.index("deleted the old versions 2.0.8, 2.0.9")
    release = _package(home, "daemon") / "releases" / f"0.168.0-{_TARGET}"
    assert f"deleting {release} (" in result.stdout


@needs_linux
def test_status_names_the_leftovers_and_deletes_nothing(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {"codex": "0.171.0"})
    _claude(home, "2.0.9")
    _codex(home, "codex", "0.170.0")

    result = _run_agents(tmp_path, "status")

    line = next(line for line in result.stdout.splitlines() if line.startswith("leftovers"))
    assert line.startswith("leftovers: 2, ")
    assert f"(claude 2.0.9, codex 0.170.0-{_TARGET})" in line
    assert "agents update" in line
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


@needs_linux
def test_status_says_nothing_without_leftovers(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {"codex": "0.171.0"})
    _claude(home)
    _codex(home, "codex")

    assert "leftover" not in _text(_run_agents(tmp_path, "status"))


@needs_linux
def test_nothing_goes_when_the_version_in_use_cannot_be_read(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {"claude": "2.1.0", "codex": "0.171.0"})
    versions = home / ".local" / "share" / "claude" / "versions"
    _fake_agent(versions / "2.0.9", "2.0.9")
    _codex(home, "codex", "0.170.0")
    (_package(home, "codex") / "current").unlink()

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0
    assert result.stdout.count("the version in use cannot be read") == 2
    assert (versions / "2.0.9").exists()
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


@needs_linux
def test_nothing_goes_when_the_new_version_does_not_answer(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    selected = _release(home, "codex", "0.171.0", answer="0.1.0")
    (_package(home, "codex") / "current").symlink_to(selected)
    _release(home, "codex", "0.170.0")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "does not answer --version" in result.stdout
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


_WAIT_C = "#include <unistd.h>\nint main(void) { sleep(90); return 0; }\n"


def _build_waiting_program(folder: Path) -> Path:
    program = folder / "waiting-test-program"
    compiler = shutil.which("cc")
    if compiler is None:
        pytest.skip("needs a C compiler for its test program")
    subprocess.run(
        [compiler, "-x", "c", "-o", str(program), "-"], input=_WAIT_C, text=True, check=True
    )
    return program


@contextmanager
def _in_use(release: Path) -> Iterator[None]:
    with subprocess.Popen([str(_build_waiting_program(release / "bin"))]) as process:
        try:
            yield
        finally:
            process.kill()


@needs_linux
def test_a_version_that_a_process_uses_stays_and_is_named(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    used, _ = _codex(home, "daemon", "0.169.0", "0.170.0")

    with _in_use(used):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert f"kept {used.name}, because a running process uses it" in result.stdout
    assert _releases(home, "daemon") == ["0.169.0", "0.171.0"]


@needs_linux
def test_a_claude_version_with_a_live_lock_and_a_newer_one_stay(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    _claude(home, "2.0.8", "2.0.9", "2.2.0")
    locks = home / ".local" / "state" / "claude" / "locks"
    locks.mkdir(parents=True)
    (locks / "2.0.9.lock").write_text(f'{{\n  "pid": {os.getpid()}\n}}', encoding="utf-8")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    versions = home / ".local" / "share" / "claude" / "versions"
    assert "kept 2.0.9" in result.stdout
    assert sorted(path.name for path in versions.iterdir()) == ["2.0.9", "2.1.0", "2.2.0"]


@needs_linux
def test_a_release_version_stays_when_its_beta_is_selected(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    (release,) = _claude(home, "2.1.0", current="2.1.0-beta.1")

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert release.exists()


@needs_linux
def test_the_version_stays_that_is_selected_during_the_cleanup(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    (old,) = _claude(home, "2.0.9")
    command = home / ".local" / "bin" / "claude"
    selected = old.parent / "2.1.0"
    selected.write_text(
        f'#!/bin/sh\nln -sfn "{old}" "{command}"\necho "2.1.0 (Claude Code)"\n', encoding="utf-8"
    )

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert old.exists()
    assert "the version in use changed" in result.stdout


@needs_linux
def test_a_mount_in_a_home_with_a_space_counts_as_in_use(tmp_path: Path) -> None:
    text = agents.render_agents_command("agents")
    start = text.index("mounted_paths() {")
    function = text[start : text.index("\n}\n", start) + 3]
    table = tmp_path / "mountinfo"
    table.write_text("1 2 8:1 / /home/a\\040b/x\\134y rw - ext4 d rw\n", encoding="utf-8")

    result = subprocess.run(
        ["bash", "-c", f'{function}\nmounted_paths "$1"', "bash", str(table)],
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout == "/home/a b/x\\y\n"


@needs_linux
def test_nothing_goes_while_an_installer_holds_the_lock(tmp_path: Path) -> None:
    fcntl = pytest.importorskip("fcntl")
    home = _agents_home(tmp_path, {})
    _codex(home, "codex", "0.170.0")

    with (_package(home, "codex") / "install.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "an installer holds the lock" in result.stdout
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


@needs_linux
@pytest.mark.parametrize("linked", ["packages", "standalone", "releases", "release"])
def test_no_link_leads_the_delete_out_of_the_install_folder(tmp_path: Path, linked: str) -> None:
    home = _agents_home(tmp_path, {})
    (old,) = _codex(home, "codex", "0.170.0")
    folder = {
        "packages": home / ".codex" / "packages",
        "standalone": _package(home, "codex"),
        "releases": _package(home, "codex") / "releases",
        "release": old,
    }[linked]
    outside = tmp_path / "outside"
    folder.rename(outside)
    folder.symlink_to(outside)

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0
    assert "deleted" not in result.stdout
    assert len(list(outside.rglob("data"))) == (1 if linked == "release" else 2)


@needs_linux
def test_a_release_for_another_platform_stays(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    (old,) = _codex(home, "codex", "0.170.0")
    foreign = old.with_name("0.170.0-x86_64-pc-windows-msvc")
    foreign.mkdir()

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert foreign.exists()
    assert not old.exists()
    assert "windows" not in result.stdout


@needs_linux
def test_a_link_inside_an_old_version_keeps_its_target(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    (old,) = _codex(home, "codex", "0.170.0")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("", encoding="utf-8")
    (old / "link").symlink_to(outside)

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert not old.exists()
    assert (outside / "keep").exists()


@needs_linux
def test_an_unknown_name_in_the_install_folder_stays(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    _codex(home, "codex", "0.170.0")
    for name in ("notes", ".staging.0.172.0", "local-abc"):
        (_package(home, "codex") / "releases" / name).mkdir()

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert _releases(home, "codex") == [".staging.0.172.0", "0.171.0", "local-abc", "notes"]


@needs_linux
def test_a_second_copy_from_npm_is_named_with_its_uninstall_command(tmp_path: Path) -> None:
    _agents_home(tmp_path, {"codex": "0.171.0"})
    package = tmp_path / "lib" / "node_modules" / "codex.js"
    _fake_agent(package, "0.160.0")
    (tmp_path / "stubs" / "codex").symlink_to(package)

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "npm uninstall -g @openai/codex" in result.stdout
    assert package.exists()


def test_setup_on_windows_runs_the_cleanup_only_in_wsl(tmp_path: Path) -> None:
    runner = RecordingRunner(reporter=CapturingReporter())
    platform = replace(_windows_platform(), home=tmp_path)
    with (
        mock.patch.object(agents, "is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
    ):
        agents.clean_old_agent_versions(runner, platform)

    (wsl,) = runner.commands
    assert "wsl" in wsl[0]
    assert "AGENTS_CLEAN_ONLY=1" in wsl[-1]
    assert wsl[-1].endswith("update --wsl")


@needs_linux
def test_setup_cleans_the_home_of_this_host(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {"codex": "0.171.0"})
    _codex(home, "codex", "0.170.0")
    shutil.copy(tmp_path / "agents", home / ".local" / "bin" / "agents")
    runner = RecordingRunner(reporter=CapturingReporter())
    agents.clean_old_agent_versions(runner, _linux_platform())

    subprocess.run(
        runner.commands[0], check=True, env={"HOME": str(home), "PATH": os.environ["PATH"]}
    )

    assert _releases(home, "codex") == ["0.171.0"]
