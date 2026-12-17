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
    _fake_windows_agent,
    _linux_platform,
    _ps_home,
    _run_agents,
    _run_ps,
    needs_bash,
    needs_pwsh,
)
from .test_runner import CapturingReporter
from .test_unattended import RecordingRunner, _windows_platform

_TARGET = "x86_64-unknown-linux-musl"
_FOLDERS = {"codex": "standalone", "daemon": "app-server-daemon"}


def _package(home: Path, agent: str) -> Path:
    return home / ".codex" / "packages" / _FOLDERS[agent]


def _release(home: Path, agent: str, version: str, *, answer: str = "") -> Path:
    release = _package(home, agent) / "releases" / f"{version}-{_TARGET}"
    (release / "codex-resources").mkdir(parents=True)
    (release / "codex-resources" / "data").write_bytes(b"x" * 300_000)
    if sys.platform == "win32":
        _fake_windows_agent(release / "bin", "codex", answer or version)
    else:
        _fake_agent(release / "bin" / "codex", answer or version)
    return release


def _link_folder(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True)
    else:
        link.symlink_to(target)


def _codex(home: Path, agent: str, *old: str, current: str = "0.171.0") -> list[Path]:
    selected = _release(home, agent, current)
    _link_folder(_package(home, agent) / "current", selected)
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


@needs_bash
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
    assert "deleted the old versions 2.0.8, 2.0.9" in result.stdout


@needs_bash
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


@needs_bash
def test_status_says_nothing_without_leftovers(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {"codex": "0.171.0"})
    _claude(home)
    _codex(home, "codex")

    assert "leftover" not in _text(_run_agents(tmp_path, "status"))


@needs_bash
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


@needs_bash
def test_nothing_goes_when_the_new_version_does_not_answer(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    selected = _release(home, "codex", "0.171.0", answer="0.1.0")
    _link_folder(_package(home, "codex") / "current", selected)
    _release(home, "codex", "0.170.0")

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "does not answer --version" in result.stdout
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


_WAIT_C = "#include <unistd.h>\nint main(void) { sleep(90); return 0; }\n"
_WAIT_CS = "class Wait { static void Main() { System.Threading.Thread.Sleep(90000); } }"


def _build_waiting_program(folder: Path) -> Path:
    program = folder / "waiting-test-program"
    if sys.platform == "win32":
        if not os.environ.get("CI"):
            pytest.skip("builds its test program on Windows only in CI")
        program = program.with_suffix(".exe")
        script = (
            f"Add-Type -TypeDefinition '{_WAIT_CS}' "
            f"-OutputAssembly '{program}' -OutputType ConsoleApplication"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
        return program
    compiler = shutil.which("cc")
    if compiler is None:
        pytest.skip("needs a C compiler for its test program")
    subprocess.run(
        [compiler, "-x", "c", "-o", str(program), "-"], input=_WAIT_C, text=True, check=True
    )
    return program


@contextmanager
def _in_use(release: Path) -> Iterator[None]:
    if sys.platform == "darwin":
        with (release / "codex-resources" / "data").open("rb"):
            yield
        return
    with subprocess.Popen([str(_build_waiting_program(release / "bin"))]) as process:
        try:
            yield
        finally:
            process.kill()


@needs_bash
def test_a_version_that_a_process_uses_stays_and_is_named(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    used, _ = _codex(home, "daemon", "0.169.0", "0.170.0")

    with _in_use(used):
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert f"kept {used.name}, because a running process uses it" in result.stdout
    assert _releases(home, "daemon") == ["0.169.0", "0.171.0"]


@needs_bash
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


@needs_bash
def test_nothing_goes_while_an_installer_holds_the_lock(tmp_path: Path) -> None:
    fcntl = pytest.importorskip("fcntl")
    home = _agents_home(tmp_path, {})
    _codex(home, "codex", "0.170.0")

    with (_package(home, "codex") / "install.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "an installer holds the lock" in result.stdout
    assert _releases(home, "codex") == ["0.170.0", "0.171.0"]


@needs_bash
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


@needs_bash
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


@needs_bash
def test_an_unknown_name_in_the_install_folder_stays(tmp_path: Path) -> None:
    home = _agents_home(tmp_path, {})
    _codex(home, "codex", "0.170.0")
    for name in ("notes", ".staging.0.172.0", "local-abc"):
        (_package(home, "codex") / "releases" / name).mkdir()

    _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert _releases(home, "codex") == [".staging.0.172.0", "0.171.0", "local-abc", "notes"]


@needs_bash
def test_a_second_copy_from_npm_is_named_with_its_uninstall_command(tmp_path: Path) -> None:
    _agents_home(tmp_path, {"codex": "0.171.0"})
    package = tmp_path / "lib" / "node_modules" / "codex.js"
    _fake_agent(package, "0.160.0")
    (tmp_path / "stubs" / "codex").symlink_to(package)

    result = _run_agents(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "npm uninstall -g @openai/codex" in result.stdout
    assert package.exists()


def _ps_claude(profile: Path, *versions: str, current: str = "2.1.0") -> Path:
    _fake_windows_agent(profile / ".local" / "bin", "claude", current)
    folder = profile / ".local" / "share" / "claude" / "versions"
    folder.mkdir(parents=True)
    for version in (*versions, current):
        (folder / version).write_bytes(b"x" * 300_000)
    return folder


def _ps_path(profile: Path) -> Path:
    return profile / ".local" / "bin"


@needs_pwsh
@pytest.mark.parametrize("extra", [{"AGENTS_CLEAN_ONLY": "1"}, {}])
def test_ps1_deletes_the_old_versions(tmp_path: Path, extra: dict[str, str]) -> None:
    profile = _ps_home(tmp_path)
    folder = _ps_claude(profile, "2.0.9", "2.2.0")
    _codex(profile, "codex", "0.170.0")
    _codex(profile, "daemon", "0.169.0", "0.170.0")
    for name in ("codex", "copilot"):
        version = {"codex": "0.171.0", "copilot": "1.0.5"}[name]
        _fake_windows_agent(_ps_path(profile), name, version)

    result = _run_ps(tmp_path, "update", extra_path=_ps_path(profile), **extra)

    assert result.returncode == 0, _text(result)
    assert sorted(path.name for path in folder.iterdir()) == ["2.1.0", "2.2.0"], _text(result)
    assert _releases(profile, "codex") == ["0.171.0"], _text(result)
    assert _releases(profile, "daemon") == ["0.171.0"], _text(result)


@needs_pwsh
def test_ps1_status_names_the_leftovers_and_deletes_nothing(tmp_path: Path) -> None:
    profile = _ps_home(tmp_path)
    folder = _ps_claude(profile, "2.0.9")

    result = _run_ps(tmp_path, "status", extra_path=_ps_path(profile))

    assert "leftovers: 1, 293 KB (claude 2.0.9)" in result.stdout, _text(result)
    assert (folder / "2.0.9").exists()
    (folder / "2.0.9").unlink()
    assert "leftover" not in _text(_run_ps(tmp_path, "status", extra_path=_ps_path(profile)))


@needs_pwsh
def test_ps1_keeps_a_version_that_a_process_uses(tmp_path: Path) -> None:
    profile = _ps_home(tmp_path)
    used, _ = _codex(profile, "codex", "0.169.0", "0.170.0")

    if sys.platform == "darwin":
        pytest.skip("reads the paths of processes, not of open files")
    with _in_use(used):
        result = _run_ps(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0, _text(result)
    assert f"kept {used.name}, because a running process uses it" in result.stdout
    assert _releases(profile, "codex") == ["0.169.0", "0.171.0"]


@pytest.mark.skipif(sys.platform != "win32", reason="an open file blocks a delete only on Windows")
@needs_pwsh
def test_ps1_keeps_every_file_of_a_version_with_one_locked_file(tmp_path: Path) -> None:
    profile = _ps_home(tmp_path)
    (old,) = _codex(profile, "codex", "0.170.0")

    files = sorted(path for path in old.rglob("*") if path.is_file())
    last = old / "zz-last"
    last.write_text("", encoding="utf-8")

    with last.open("rb"):
        result = _run_ps(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0, _text(result)
    assert "because a file in it is locked" in result.stdout
    assert all(path.exists() for path in (*files, last))


@needs_pwsh
def test_ps1_deletes_nothing_without_a_readable_selection(tmp_path: Path) -> None:
    profile = _ps_home(tmp_path)
    _release(profile, "codex", "0.170.0")
    wrong = _release(profile, "daemon", "0.171.0", answer="0.1.0")
    _link_folder(_package(profile, "daemon") / "current", wrong)
    _release(profile, "daemon", "0.170.0")

    result = _run_ps(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "the version in use cannot be read" in result.stdout, _text(result)
    assert "does not answer --version" in result.stdout
    assert _releases(profile, "codex") == ["0.170.0"]
    assert _releases(profile, "daemon") == ["0.170.0", "0.171.0"]


@needs_pwsh
@pytest.mark.parametrize("linked", ["packages", "releases", "inside"])
def test_ps1_never_follows_a_link(tmp_path: Path, linked: str) -> None:
    profile = _ps_home(tmp_path)
    (old,) = _codex(profile, "codex", "0.170.0")
    outside = tmp_path / "outside"
    if linked == "inside":
        outside.mkdir()
        (outside / "data").write_text("", encoding="utf-8")
        _link_folder(old / "link", outside)
    else:
        packages = profile / ".codex" / "packages"
        folder = packages if linked == "packages" else _package(profile, "codex") / "releases"
        folder.rename(outside)
        _link_folder(folder, outside)

    result = _run_ps(tmp_path, "update", AGENTS_CLEAN_ONLY="1")

    assert "deleted the old" not in result.stdout, _text(result)
    assert list(outside.rglob("data"))
    assert old.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 runs only on Windows")
def test_windows_powershell_deletes_old_versions_and_never_follows_a_junction(
    tmp_path: Path,
) -> None:
    profile = _ps_home(tmp_path)
    linked, _ = _codex(profile, "codex", "0.169.0", "0.170.0")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "data").write_text("", encoding="utf-8")
    _link_folder(linked / "link", outside)

    result = _run_ps(tmp_path, "update", shell="powershell", AGENTS_CLEAN_ONLY="1")

    assert result.returncode == 0, _text(result)
    assert _releases(profile, "codex") == ["0.169.0", "0.171.0"], _text(result)
    assert (outside / "data").exists()


def test_setup_runs_the_cleanup_on_both_sides(tmp_path: Path) -> None:
    runner = RecordingRunner(reporter=CapturingReporter())
    platform = replace(_windows_platform(), home=tmp_path)
    with (
        mock.patch.object(agents, "is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
    ):
        agents.clean_old_agent_versions(runner, platform)

    wsl, windows = runner.commands
    assert "wsl" in wsl[0]
    assert "AGENTS_CLEAN_ONLY=1" in wsl[-1]
    assert wsl[-1].endswith("update --wsl")
    assert "AGENTS_CLEAN_ONLY = '1'" in windows[-1]
    assert "update --win" in windows[-1]


@needs_bash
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
