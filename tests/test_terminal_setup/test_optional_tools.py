from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import cast
from unittest import mock

import pytest

from terminal_setup import cli, prerequisites, release_install, status, windows_tools
from terminal_setup.platform import OperatingSystem, PackageManager, PlatformInfo, setup_command
from terminal_setup.runner import Runner

from .test_runner import CapturingReporter
from .test_unattended import RecordingRunner

LEFT_SETUP = ("xh", "sd", "typos", "tree")
OPTIONAL = ("just", "direnv", "git-lfs")
MANAGERS = {
    "apt": PackageManager.APT,
    "brew": PackageManager.HOMEBREW,
    "pacman": PackageManager.PACMAN,
    "dnf": PackageManager.DNF,
}
ROUTES = [*MANAGERS, "wsl", "wsl-sudo", "host-no-sudo"]
INSTALL_COMMANDS = (
    ["sudo", "apt-get", "install", "-y"],
    ["brew", "install"],
    ["sudo", "pacman", "-S", "--noconfirm"],
    ["sudo", "dnf", "install", "-y"],
)


class Machine:
    def __init__(self, home: Path, *, system: tuple[str, ...] = (), owned: tuple[str, ...] = ()):
        self.local_bin = home / ".local" / "bin"
        self.system = system
        self.owned = owned
        self.installed: list[str] = []
        self.renewed: list[str] = []
        self.commands: list[list[str]] = []
        self.failures: list[str] = []
        self.dry_run = False
        self.unattended = True
        self.reporter = CapturingReporter()

    def add_local(self, name: str) -> None:
        self.local_bin.mkdir(parents=True, exist_ok=True)
        (self.local_bin / name).write_text("", encoding="utf-8")
        (self.local_bin / name).chmod(0o755)

    def which(self, command: str) -> str | None:
        return f"/usr/bin/{command}" if command in self.system else None

    def confirm(self, _prompt: str) -> bool:
        return True

    def run(self, command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(command)
        code, output = self._answer(command)
        return subprocess.CompletedProcess(command, code, output, "")

    def _answer(self, command: list[str]) -> tuple[int, str]:
        if "--batch" in command:
            jobs = json.loads(command[command.index("--batch") + 1])
            return 0, "".join(self._job(job) for job in jobs)
        if command[1:3] == ["-I", "-c"]:
            self._release(command[5], update=command[6] == "1")
            return 0, ""
        for prefix in INSTALL_COMMANDS:
            if command[: len(prefix)] == prefix:
                self.installed += command[len(prefix) :]
                return 0, ""
        if command[:2] == ["sh", "-c"]:
            for packages in re.findall(r"apt-get install -y ([^';&]+)", command[2]):
                self.installed += packages.split()
            return 0, ""
        return self._version(command)

    def _version(self, command: list[str]) -> tuple[int, str]:
        owned = command[-1] in self.owned
        if "policy" in command:
            return 0, f"  Installed: {'1' if owned else '(none)'}\n  Candidate: 2\n"
        if command[:2] == ["brew", "info"]:
            return 0, json.dumps({"formulae": [{"versions": {"stable": "2"}, "revision": 0}]})
        installed = {"brew": f"{command[-1]} 1\n", "pacman": "Version : 1\n", "rpm": "1\n"}
        manager = next((name for name in ("brew", "pacman", "rpm", "dnf") if name in command), "")
        if manager in installed and "-Si" not in command:
            return (0, installed[manager]) if owned else (1, "")
        newest = {"pacman": "Version : 2\n", "dnf": f"{command[-1]}.x86_64 2 updates\n"}
        return 0, newest.get(manager, "")

    def _release(self, binary: str, *, update: bool) -> None:
        self.installed.append(binary)
        if update:
            self.renewed.append(binary)

    def _job(self, job: dict[str, object]) -> str:
        binary = str(job["binary"])
        if job.get("check"):
            return f"current\t{binary}\t{binary} 1 is up to date\n"
        present = self.which(binary) or (self.local_bin / binary).exists()
        if job.get("present_only") and not present:
            return f"absent\t{binary}\t{binary} is not installed\n"
        self._release(binary, update=job["update"] is True)
        return f"ok\t{binary}\t{binary} done\n"


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Machine]:
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: tmp_path))
    monkeypatch.setattr(prerequisites, "_install_lazygit_release", lambda *_a, **_k: None)
    monkeypatch.setattr(prerequisites, "_require_interactive_stdin_for_sudo", lambda _runner: None)
    return lambda **options: Machine(tmp_path, **options)


def _platform(system: OperatingSystem, manager: PackageManager) -> PlatformInfo:
    return PlatformInfo(
        os=system,
        package_manager=manager,
        is_wsl_available=False,
        is_wsl_default_debian_family=True,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=None,
        vscode_settings_path=None,
    )


def _set_up(machine: Machine, route: str, requested: tuple[str, ...] = ()) -> None:
    runner = cast(Runner, machine)
    manager = MANAGERS.get(route, PackageManager.APT)
    system = OperatingSystem.MACOS if route == "brew" else OperatingSystem.LINUX
    platform_info = _platform(system, manager)
    in_wsl = route.startswith("wsl")
    with mock.patch.object(prerequisites, "is_running_in_wsl", return_value=in_wsl):
        if in_wsl:
            prerequisites.ensure_wsl_tools(
                runner,
                platform_info,
                no_sudo=route == "wsl",
                update=True,
                optional_tools=requested,
            )
        else:
            prerequisites.ensure_host_cli_extras(
                runner,
                platform_info,
                no_sudo=route == "host-no-sudo",
                optional_tools=requested,
            )


@pytest.mark.parametrize("route", ROUTES)
def test_setup_installs_no_tool_that_left_and_no_optional_tool_unasked(
    machine: Callable[..., Machine], route: str
) -> None:
    fresh = machine()

    _set_up(fresh, route)

    assert "gh" in fresh.installed
    assert set(fresh.installed).isdisjoint({*LEFT_SETUP, "typos-cli", *OPTIONAL})
    assert fresh.failures == []


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("tool", OPTIONAL)
def test_setup_installs_only_the_optional_tool_that_the_person_asks_for(
    machine: Callable[..., Machine], route: str, tool: str
) -> None:
    fresh = machine()

    _set_up(fresh, route, (tool,))

    assert [name for name in fresh.installed if name in OPTIONAL] == [tool]
    assert fresh.failures == []


@pytest.mark.parametrize("route", [*MANAGERS, "wsl-sudo"])
@pytest.mark.parametrize("tool", OPTIONAL)
def test_an_update_renews_an_optional_package_without_the_option(
    machine: Callable[..., Machine], route: str, tool: str
) -> None:
    used = machine(system=(tool,), owned=(tool,))

    _set_up(used, route)

    assert [name for name in used.installed if name in OPTIONAL] == [tool]


@pytest.mark.parametrize("route", ["apt", "pacman", "dnf", "wsl", "wsl-sudo", "host-no-sudo"])
@pytest.mark.parametrize("tool", OPTIONAL)
def test_an_update_renews_an_optional_release_copy_without_the_option(
    machine: Callable[..., Machine], route: str, tool: str
) -> None:
    used = machine()
    used.add_local(tool)

    _set_up(used, route)

    assert [name for name in used.renewed if name in OPTIONAL] == [tool]


@pytest.mark.parametrize("route", [*MANAGERS, "host-no-sudo"])
def test_a_host_gets_no_second_copy_of_an_optional_tool_from_another_source(
    machine: Callable[..., Machine], route: str
) -> None:
    used = machine(system=("just",))

    _set_up(used, route)

    assert "just" not in used.installed


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("tool", LEFT_SETUP)
def test_an_update_leaves_a_copy_of_a_tool_that_left(
    machine: Callable[..., Machine], route: str, tool: str
) -> None:
    used = machine(system=(tool,), owned=(tool, "typos-cli"))
    used.add_local(tool)

    _set_up(used, route)

    assert not {tool, "typos-cli"} & set(used.installed)
    messages = [text for _, text in used.reporter.messages]
    assert not [text for text in messages if tool in re.findall(r"[\w-]+", text)]
    assert tool not in prerequisites.reconcile_probe_script().split()


def _windows_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    ours: tuple[str, ...] = (),
    on_path: tuple[str, ...] = (),
    requested: tuple[str, ...] = (),
) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr(PlatformInfo, "terminal_tools_dir", property(lambda _self: tmp_path))
    for name in ours:
        (tmp_path / f"{name}.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(
        windows_tools, "all_copies", lambda name, _p: ["C:/x.exe"] if name in on_path else []
    )
    monkeypatch.setattr(
        windows_tools, "ensure_tool", lambda _r, _p, tool, **_k: seen.append(tool.command)
    )
    monkeypatch.setattr(
        windows_tools, "_download", lambda _p, tool, **_k: seen.append(tool.command) or ""
    )
    monkeypatch.setattr(release_install, "latest_tag", lambda _repo: "v1.0.0")
    monkeypatch.setattr(release_install, "unreachable_reason", lambda *_probe: "")
    monkeypatch.setattr(windows_tools, "replace_winget_wezterm", lambda *_a, **_k: None)
    monkeypatch.setattr(windows_tools, "_add_to_user_path", lambda *_a: None)
    windows_tools.ensure_windows_tools(
        RecordingRunner(reporter=CapturingReporter()),
        _platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
        update=True,
        policy=None,
        include_starship=False,
        optional_tools=requested,
    )
    return seen


def test_a_new_windows_setup_installs_no_tool_that_left_and_no_just(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _windows_run(monkeypatch, tmp_path)

    assert "rg" in seen
    assert set(seen).isdisjoint({*LEFT_SETUP, *OPTIONAL})


@pytest.mark.parametrize(
    "state", [{"requested": ("just",)}, {"ours": ("just",)}, {"on_path": ("just",)}]
)
def test_windows_gets_just_with_the_option_and_renews_a_present_copy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, state: dict[str, tuple[str, ...]]
) -> None:
    assert _windows_run(monkeypatch, tmp_path, **state).count("just") == 1


def test_the_command_line_has_one_option_for_each_optional_tool() -> None:
    with mock.patch.object(cli, "run_setup", return_value=0) as run_setup:
        for argv, expected in (
            ([], ()),
            (["--just"], ("just",)),
            (["--git-lfs", "--direnv"], ("direnv", "git-lfs")),
        ):
            with (
                mock.patch.object(cli.platform, "detect_platform"),
                mock.patch.object(cli, "run_check", return_value=0),
            ):
                cli._dispatch(
                    cli.build_parser().parse_args(argv), Runner(reporter=CapturingReporter())
                )
            assert run_setup.call_args.kwargs["optional_tools"] == expected


@pytest.mark.parametrize("requested", [(), ("just",), OPTIONAL])
@pytest.mark.parametrize(
    ("system", "in_wsl", "installers"),
    [
        (OperatingSystem.LINUX, False, {"ensure_host_cli_extras"}),
        (OperatingSystem.MACOS, False, {"ensure_host_cli_extras"}),
        (OperatingSystem.LINUX, True, {"ensure_wsl_tools"}),
        (OperatingSystem.WINDOWS, False, {"ensure_wsl_tools", "ensure_windows_tools"}),
    ],
)
def test_setup_gives_the_requested_tools_to_each_installer_and_to_the_run_check(
    monkeypatch: pytest.MonkeyPatch,
    system: OperatingSystem,
    in_wsl: bool,
    installers: set[str],
    requested: tuple[str, ...],
) -> None:
    fakes = mock.MagicMock()
    fakes.prerequisites.wezterm_location.return_value = None
    for name in ("prerequisites", "windows_tools", "configs", "agents", "terminal_command"):
        monkeypatch.setattr(cli, name, getattr(fakes, name))
    monkeypatch.setattr(cli, "verify_tools_run", fakes.verify_tools_run)
    monkeypatch.setattr(cli, "is_running_in_wsl", lambda: in_wsl)

    result = cli.run_setup(
        _platform(system, PackageManager.APT),
        RecordingRunner(reporter=CapturingReporter()),
        skip_vscode=True,
        skip_starship=True,
        skip_claude=True,
        no_nerd_font=False,
        config_only=False,
        system_install=False,
        optional_tools=requested,
        uninstall_system_versions=False,
        keep_system_versions=True,
        windows_terminal_cwd=None,
        wsl_terminal_cwd=None,
    )

    received = {
        name.rpartition(".")[2]: kwargs["optional_tools"]
        for name, _, kwargs in fakes.mock_calls
        if "optional_tools" in kwargs
    }
    assert result == 0
    assert received == dict.fromkeys({*installers, "verify_tools_run"}, requested)


def test_status_and_the_run_check_name_each_release_tool_that_setup_installs() -> None:
    installed = {
        prerequisites.RELEASE_TOOLS[package][1]
        for package in prerequisites.WSL_TOOL_PACKAGES
        if package in prerequisites.RELEASE_TOOLS
    }

    assert "actionlint" in installed
    assert installed <= set(cli.SHELL_TOOLS)


@pytest.mark.parametrize("system", [OperatingSystem.LINUX, OperatingSystem.WINDOWS])
def test_the_report_shows_a_missing_optional_tool_with_its_option(
    monkeypatch: pytest.MonkeyPatch, system: OperatingSystem
) -> None:
    monkeypatch.setattr(cli, "is_running_in_wsl", lambda: False)
    monkeypatch.setattr(cli, "_host_command_path", lambda *_a: None)
    monkeypatch.setattr(cli.prerequisites, "windows_tool_candidate_dirs", lambda *_a: [])
    runner = RecordingRunner(reporter=CapturingReporter())
    monkeypatch.setattr(RecordingRunner, "which", lambda *_a: None)

    cli.print_setup_report(
        runner,
        _platform(system, PackageManager.APT),
        include_starship=False,
        include_vscode=False,
    )

    messages = runner.reporter.messages  # type: ignore[attr-defined]
    side = "wsl" if system == OperatingSystem.WINDOWS else "host"
    labels = [f"{side}:{tool}" for tool in OPTIONAL]
    if system == OperatingSystem.WINDOWS:
        labels.append("windows:just")
    for label in labels:
        option = setup_command(f"--{label.split(':')[1]}")
        text = f"{label}: not installed (optional; to install it, run: {option})"
        assert ("info", text) in messages
    named = {text.split(":")[1].split(" ")[0] for _, text in messages if ":" in text}
    assert named.isdisjoint(LEFT_SETUP)


def test_the_update_plan_leaves_out_a_missing_optional_tool() -> None:
    rows = [status.Row(tool, "-", "1", "missing") for tool in OPTIONAL]
    stale = [status.Row(tool, "1", "2", "update") for tool in OPTIONAL]

    assert status.plan_lines("WSL", rows) == ["checked WSL 3"]
    assert status.plan_lines("WSL", stale)[1:] == [f"outdated WSL {tool}" for tool in OPTIONAL]


def test_the_status_reads_the_optional_tools_and_no_tool_that_left(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "is_running_in_wsl", lambda: False)
    monkeypatch.setattr(cli, "_host_command_path", lambda *_a: None)
    monkeypatch.setattr(cli, "_wsl_command_info", lambda *_a: ("", ""))
    monkeypatch.setattr(cli, "_windows_tool_info", lambda *_a: None)
    monkeypatch.setattr(release_install, "STATE_DIR", tmp_path)
    runner = RecordingRunner(reporter=CapturingReporter())
    linux = _platform(OperatingSystem.LINUX, PackageManager.APT)
    windows = _platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    sides = {
        "host": cli._status_host(runner, linux),
        "wsl": cli._status_wsl(runner, windows),
        "windows": cli._status_windows(runner, windows),
    }

    for side, items in sides.items():
        names = {item.command for item in items if item is not None}
        assert names.isdisjoint(LEFT_SETUP)
        assert set(OPTIONAL if side != "windows" else ("just",)) <= names


@pytest.mark.parametrize("requested", [(), ("just",)])
def test_the_run_check_starts_an_optional_tool_only_when_it_was_asked_for(
    monkeypatch: pytest.MonkeyPatch, requested: tuple[str, ...]
) -> None:
    monkeypatch.setattr(cli, "is_running_in_wsl", lambda: False)
    monkeypatch.setattr(cli, "_shell_tool_runs", lambda *_a, **_k: (None, "not found"))
    monkeypatch.setattr(cli, "_windows_tool_runs", lambda *_a: (None, "not found"))
    runner = RecordingRunner(reporter=CapturingReporter())

    cli.verify_tools_run(
        runner,
        _platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
        include_starship=False,
        selected_agents=[],
        herdr=False,
        optional_tools=requested,
        no_sudo=False,
    )

    named = {failure.split(":")[1] for failure in runner.failures}
    assert named & {*OPTIONAL, *LEFT_SETUP} == set(requested)
    assert [f for f in runner.failures if f.endswith(":just")] == [
        f"run {side}:{tool}" for side in ("wsl", "windows") for tool in requested
    ]
