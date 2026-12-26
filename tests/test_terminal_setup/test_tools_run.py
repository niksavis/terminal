from __future__ import annotations

import shutil
import sys
from pathlib import Path
from unittest import mock

import pytest

from terminal_setup import cli
from terminal_setup.platform import OperatingSystem, PackageManager, PlatformInfo
from terminal_setup.runner import Runner

from .test_runner import CapturingReporter

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the probe runs in a POSIX sh")


def _tool(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def bare_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if shutil.which("sh") is None or shutil.which("head") is None:
        pytest.skip("needs a POSIX shell")
    system = tmp_path / "system"
    system.mkdir()
    for name in ("sh", "head"):
        (system / name).symlink_to(str(shutil.which(name)))
    local = tmp_path / "home" / ".local" / "bin"
    local.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(system))
    return local


def _host(os: OperatingSystem, manager: PackageManager) -> PlatformInfo:
    return PlatformInfo(
        os=os,
        package_manager=manager,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=None,
        vscode_settings_path=None,
    )


def _linux() -> PlatformInfo:
    return _host(OperatingSystem.LINUX, PackageManager.APT)


def _verify(
    *, no_sudo: bool, platform_info: PlatformInfo | None = None, in_wsl: bool = False
) -> Runner:
    runner = Runner(reporter=CapturingReporter())
    with mock.patch.object(cli, "is_running_in_wsl", return_value=in_wsl):
        cli.verify_tools_run(
            runner,
            platform_info or _linux(),
            include_starship=False,
            selected_agents=[],
            herdr=False,
            no_sudo=no_sudo,
        )
    return runner


def test_a_tool_that_cannot_start_is_a_failed_step(bare_home: Path) -> None:
    _tool(
        bare_home,
        "node",
        "echo 'node: error while loading shared libraries: libatomic.so.1' >&2; exit 127",
    )
    _tool(bare_home, "uv", "echo 'uv 0.13.9'")

    runner = _verify(no_sudo=True)

    assert runner.failures == ["run host:node"]
    assert any(
        level == "warn" and "libatomic.so.1" in message
        for level, message in runner.reporter.messages  # type: ignore[attr-defined]
    )


def test_a_missing_tool_is_a_failed_step_when_setup_installs_it(bare_home: Path) -> None:
    _tool(bare_home, "uv", "echo 'uv 0.13.9'")

    runner = _verify(no_sudo=False)

    assert "run host:node" in runner.failures
    assert "run host:uv" not in runner.failures


def test_a_tool_that_runs_is_reported_with_its_version(bare_home: Path) -> None:
    _tool(bare_home, "node", "echo v26.13.1")

    runner = _verify(no_sudo=True)

    assert runner.failures == []
    assert ("success", "host:node runs (v26.13.1)") in runner.reporter.messages  # type: ignore[attr-defined]


def test_a_linux_host_checks_that_the_agent_sandbox_tools_run(bare_home: Path) -> None:
    _tool(bare_home, "bwrap", 'test "$1" = --version && echo "bubblewrap 0.9.0"')
    _tool(bare_home, "socat", 'test "$1" = -V && echo "socat by Gerhard Rieger"')

    runner = _verify(no_sudo=False)

    messages = runner.reporter.messages  # type: ignore[attr-defined]
    assert ("success", "host:bwrap runs (bubblewrap 0.9.0)") in messages
    assert ("success", "host:socat runs (socat by Gerhard Rieger)") in messages


@pytest.mark.usefixtures("bare_home")
def test_a_missing_agent_sandbox_tool_is_a_failed_step_on_a_linux_host() -> None:
    runner = _verify(no_sudo=False)

    assert {"run host:bwrap", "run host:socat"} <= set(runner.failures)


@pytest.mark.usefixtures("bare_home")
@pytest.mark.parametrize(
    ("platform_info", "in_wsl"),
    [
        (_host(OperatingSystem.MACOS, PackageManager.HOMEBREW), False),
        (_host(OperatingSystem.LINUX, PackageManager.APT), True),
    ],
)
def test_macos_and_wsl_do_not_ask_for_the_agent_sandbox_tools(
    platform_info: PlatformInfo, in_wsl: bool
) -> None:
    runner = _verify(no_sudo=False, platform_info=platform_info, in_wsl=in_wsl)

    assert not [name for name in runner.failures if "bwrap" in name or "socat" in name]
    assert [name for name in runner.failures if name.endswith(":node")]
