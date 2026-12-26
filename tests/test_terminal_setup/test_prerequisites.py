from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast
from unittest import mock

import pytest

from terminal_setup import prerequisites as prerequisites_module
from terminal_setup import progress, release_install
from terminal_setup.platform import (
    OperatingSystem,
    PackageManager,
    PlatformInfo,
    detect_os,
    wsl_exec_command,
)
from terminal_setup.prerequisites import (
    _RECONCILE_BINARIES,
    LAZYGIT_LATEST_QUERY,
    NODE_INSTALLED_QUERY,
    NODE_LATEST_QUERY,
    RELEASE_TOOLS,
    TARGET_NODE_MAJOR,
    UV_INSTALLED_QUERY,
    UV_LATEST_QUERY,
    PrerequisiteStatus,
    SystemVersionPolicy,
    _add_to_user_path,
    _ensure_wezterm_user_install,
    _link_debian_renamed_tools,
    check_all,
    check_command,
    check_package_manager,
    check_wsl,
    ensure_host_cli_extras,
    ensure_node,
    ensure_starship,
    ensure_wezterm,
    ensure_wsl_herdr_and_starship,
    ensure_wsl_system_packages,
    ensure_wsl_tools,
    install_package,
    missing_wsl_system_packages,
    reconcile_probe_script,
    windows_tool_candidate_dirs,
    wsl_system_packages_command,
)
from terminal_setup.prerequisites import (
    _command_available as command_available,
)
from terminal_setup.prerequisites import (
    _find_owning_package as find_owning_package,
)
from terminal_setup.prerequisites import (
    _find_system_command_path as find_system_command_path,
)
from terminal_setup.prerequisites import (
    _install_lazygit_release as install_lazygit_release,
)
from terminal_setup.prerequisites import (
    _install_release_tools as install_release_tools,
)
from terminal_setup.prerequisites import (
    _install_user_local_tool as install_user_local_tool,
)
from terminal_setup.prerequisites import (
    _reconcile_system_versions as reconcile_system_versions,
)
from terminal_setup.prerequisites import (
    _system_version_policy as system_version_policy,
)
from terminal_setup.prerequisites import (
    _warn_or_uninstall_system_version as warn_or_uninstall_system_version,
)
from terminal_setup.prerequisites import (
    _wsl_apt_install_script as wsl_apt_install_script,
)
from terminal_setup.runner import Runner

RELEASE_INSTALL_SOURCE = Path(release_install.__file__).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _windows_native_node_is_tested_in_its_own_module() -> object:
    with mock.patch("terminal_setup.prerequisites._ensure_node_windows") as ensure:
        yield ensure


def make_platform(os: OperatingSystem, package_manager: PackageManager) -> PlatformInfo:
    return PlatformInfo(
        os=os,
        package_manager=package_manager,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution="Ubuntu" if os == OperatingSystem.WINDOWS else None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )


class SpyRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.dry_run = False
        self.unattended = False
        self.reporter = FakeReporter()

    def ensure_dir(self, path: Path) -> None:
        del path

    def run(  # noqa: PLR0913
        self,
        command: list[str],
        *,
        check: bool = True,
        dry_run_safe: bool = False,
        interactive: bool = False,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        label: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del check, dry_run_safe, interactive, cwd, env, label
        self.commands.append(command)
        script = command[-1] if len(command) >= 3 and command[0] in {"sh", "wsl"} else ""
        if "jesseduffield/lazygit/releases/latest" in script:
            return subprocess.CompletedProcess(
                args=command,
                returncode=0,
                stdout="0.49.0\n",
                stderr="",
            )
        if "lazygit --version" in script:
            return subprocess.CompletedProcess(args=command, returncode=0, stdout="", stderr="")
        return subprocess.CompletedProcess(args=command, returncode=0, stdout="", stderr="")


class FakeReporter:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def info(self, message: str) -> None:
        self.messages.append(("info", message))

    def warn(self, message: str) -> None:
        self.messages.append(("warn", message))

    def error(self, message: str) -> None:
        self.messages.append(("error", message))

    def success(self, message: str) -> None:
        self.messages.append(("success", message))

    def step(self, message: str) -> None:
        self.messages.append(("step", message))

    def prompt(self, message: str) -> None:
        self.messages.append(("prompt", message))

    def command(self, command: list[str], label: str | None = None) -> None:
        self.messages.append(("command", label or " ".join(command)))

    def confirm(self, message: str) -> bool:
        self.messages.append(("confirm", message))
        return False


class FakeRunner:
    def __init__(self, outputs: dict[tuple[str, ...], tuple[int, str]] | None = None) -> None:
        self.outputs = outputs or {}
        self.commands: list[list[str]] = []
        self.failures: list[str] = []
        self.dry_run = False
        self.unattended = False
        self.confirm_answer = False
        self.confirm_prompts: list[str] = []
        self.reporter = FakeReporter()

    def run(  # noqa: PLR0913
        self,
        command: list[str],
        *,
        check: bool = True,
        dry_run_safe: bool = False,
        interactive: bool = False,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        label: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del check, dry_run_safe, interactive, cwd, env, label
        self.commands.append(command)
        key = tuple(command)
        returncode, stdout = self.outputs.get(key, (0, ""))
        return subprocess.CompletedProcess(args=command, returncode=returncode, stdout=stdout)

    def which(self, _command: str) -> str | None:
        return None

    def confirm(self, prompt: str) -> bool:
        self.confirm_prompts.append(prompt)
        return self.confirm_answer


def _installed_packages(commands: list[list[str]], manager: PackageManager) -> list[str]:
    packages: list[str] = []
    for command in commands:
        if manager == PackageManager.APT and command[:4] == ["sudo", "apt-get", "install", "-y"]:
            packages.append(command[4])
        if manager == PackageManager.HOMEBREW and command[:2] == ["brew", "install"]:
            packages.append(command[2])
        if manager == PackageManager.PACMAN and command[:4] == [
            "sudo",
            "pacman",
            "-S",
            "--noconfirm",
        ]:
            packages.append(command[4])
        if manager == PackageManager.DNF and command[:4] == ["sudo", "dnf", "install", "-y"]:
            packages.append(command[4])
    return packages


def test_check_command_finds_existing_command() -> None:
    runner = Runner(dry_run=True)
    status = check_command(runner, "python", "python")
    assert status.present is True
    assert "python" in status.message


def test_check_command_missing_command() -> None:
    runner = Runner(dry_run=True)
    status = check_command(runner, "not-a-real-tool", "not-a-real-tool-xyz")
    assert status.present is False


def test_check_package_manager_unknown() -> None:
    platform = make_platform(OperatingSystem.LINUX, PackageManager.UNKNOWN)
    status = check_package_manager(platform)
    assert status.present is False


def test_a_windows_host_without_winget_passes_the_package_manager_check() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.UNKNOWN)

    status = check_package_manager(platform)

    assert status.present is True
    assert "winget not found" in status.message


def test_check_package_manager_known() -> None:
    platform = make_platform(OperatingSystem.LINUX, PackageManager.APT)
    status = check_package_manager(platform)
    assert status.present is True


def test_check_wsl_not_required_on_linux() -> None:
    platform = make_platform(OperatingSystem.LINUX, PackageManager.APT)
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        status = check_wsl(platform, runner)
    assert status.present is True


def test_check_wsl_present_when_running_inside_a_debian_family_wsl() -> None:
    platform = replace(
        make_platform(OperatingSystem.LINUX, PackageManager.APT),
        is_wsl_default_debian_family=True,
        wsl_distribution="Debian",
        wsl_os_id="debian",
    )
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=True):
        status = check_wsl(platform, runner)
    assert status.present is True
    assert "inside WSL" in status.message
    assert "'Debian' (ID=debian) is Debian-family" in status.message


@pytest.mark.parametrize("inside_wsl", [True, False])
def test_check_wsl_names_the_release_the_distro_runs(*, inside_wsl: bool) -> None:
    platform = replace(
        make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
        is_wsl_available=True,
        is_wsl_default_debian_family=True,
        wsl_distribution="Ubuntu-24.04",
        wsl_os_id="ubuntu",
        wsl_os_name="Ubuntu 26.04.1 LTS",
    )
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=inside_wsl):
        status = check_wsl(platform, Runner(dry_run=True))
    assert status.present is True
    assert (
        "WSL distro 'Ubuntu-24.04' runs Ubuntu 26.04.1 LTS (ID=ubuntu), which is Debian-family"
        in status.message
    )


def test_check_wsl_refuses_a_wsl_guest_that_is_not_debian_family() -> None:
    platform = replace(
        make_platform(OperatingSystem.LINUX, PackageManager.DNF),
        wsl_distribution="FedoraLinux-42",
        wsl_os_id="fedora",
    )
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=True):
        status = check_wsl(platform, runner)
    assert status.present is False
    assert "'FedoraLinux-42' (ID=fedora) is not Debian-family" in status.message
    assert "wsl.exe --install -d Ubuntu" in status.message


def test_check_wsl_refuses_a_windows_default_distro_that_is_not_debian_family() -> None:
    platform = replace(
        make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
        is_wsl_available=True,
        wsl_distribution="archlinux",
        wsl_os_id="arch",
    )
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        status = check_wsl(platform, runner)
    assert status.present is False
    assert "The default WSL distro 'archlinux' (ID=arch) is not Debian-family" in status.message


def test_check_wsl_accepts_a_windows_default_debian_distro_by_its_id() -> None:
    platform = replace(
        make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
        is_wsl_available=True,
        is_wsl_default_debian_family=True,
        wsl_distribution="Debian",
        wsl_os_id="debian",
    )
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        status = check_wsl(platform, runner)
    assert status.present is True


def test_check_wsl_missing_on_windows() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        status = check_wsl(platform, runner)
    assert status.present is False


def test_check_all_returns_list() -> None:
    platform = make_platform(detect_os(), PackageManager.UNKNOWN)
    runner = Runner(dry_run=True)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        statuses = check_all(platform, runner)
    assert all(isinstance(s, PrerequisiteStatus) for s in statuses)


def test_command_available_uses_user_local_bin_when_launched_from_windows() -> None:
    runner = FakeRunner(
        outputs={
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                "if test -x ~/.local/bin/uv; then exit 0; fi; command -v uv >/dev/null 2>&1",
            ): (0, ""),
        }
    )
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        assert command_available(cast(Runner, runner), "uv", wsl_distro="Ubuntu") is True


def test_wsl_apt_install_script_removes_legacy_wezterm_repo() -> None:
    script = wsl_apt_install_script(["zsh", "tmux"])
    assert "rm -f /etc/apt/sources.list.d/wezterm.list" in script
    assert "fury\\\\.wez\\\\.dev" in script
    assert "apt\\\\.fury\\\\.io/wez" in script
    assert "/etc/apt/sources.list.d/*" in script
    assert 'rm -f "$file"' in script
    assert 'sed -i "/fury\\\\.wez\\\\.dev/d;/apt\\\\.fury\\\\.io\\\\/wez/d"' in script
    assert "apt-get update" in script
    assert "apt-get install -y zsh tmux" in script


def test_ensure_wsl_tools_installs_agent_first_baseline() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = SpyRunner()

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=True),
        mock.patch("terminal_setup.prerequisites._require_interactive_stdin_for_sudo"),
    ):
        ensure_wsl_tools(cast(Runner, runner), platform)

    expected_packages = [
        "zsh",
        "tmux",
        "git",
        "git-lfs",
        "direnv",
        "curl",
        "wget",
        "fzf",
        "fd-find",
        "bat",
        "ripgrep",
        "jq",
        "yq",
        "shellcheck",
        "tree",
        "xh",
        "ast-grep",
        "sd",
        "just",
        "git-delta",
        "typos",
        "hyperfine",
        "uv",
    ]

    install_script_commands = [
        command
        for command in runner.commands
        if command[:2] == ["sh", "-c"] and "apt-get install -y" in command[-1]
    ]
    assert len(install_script_commands) == 1
    script = install_script_commands[0][-1]
    for package in expected_packages:
        assert package in script
    assert "gitleaks" not in script
    assert "gitleaks/gitleaks" in _release_repos(runner.commands)
    assert "duckdb" not in script
    assert "duckdb/duckdb" in _release_repos(runner.commands)
    assert "gh" not in script.split()
    assert "cli/cli" in _release_repos(runner.commands)

    lazygit_release_commands = [
        command
        for command in runner.commands
        if command[:2] == ["sh", "-c"] and "jesseduffield/lazygit/releases/latest" in command[-1]
    ]
    assert len(lazygit_release_commands) == 1


def test_ensure_host_cli_extras_uses_agent_first_baseline_per_manager() -> None:
    expected = {
        PackageManager.APT: [
            "git-lfs",
            "direnv",
            "fzf",
            "fd-find",
            "bat",
            "ripgrep",
            "jq",
            "shellcheck",
            "tree",
            "xh",
            "ast-grep",
            "sd",
            "just",
            "git-delta",
            "typos",
            "hyperfine",
            "uv",
        ],
        PackageManager.HOMEBREW: [
            "git-lfs",
            "direnv",
            "fzf",
            "fd",
            "bat",
            "ripgrep",
            "jq",
            "yq",
            "shellcheck",
            "tree",
            "xh",
            "ast-grep",
            "sd",
            "just",
            "git-delta",
            "typos-cli",
            "gitleaks",
            "hyperfine",
            "duckdb",
            "gh",
            "uv",
        ],
        PackageManager.PACMAN: [
            "git-lfs",
            "direnv",
            "fzf",
            "fd",
            "bat",
            "ripgrep",
            "jq",
            "shellcheck",
            "tree",
            "xh",
            "ast-grep",
            "sd",
            "just",
            "git-delta",
            "typos",
            "hyperfine",
            "uv",
        ],
        PackageManager.DNF: [
            "git-lfs",
            "direnv",
            "fzf",
            "fd-find",
            "bat",
            "ripgrep",
            "jq",
            "shellcheck",
            "tree",
            "xh",
            "ast-grep",
            "sd",
            "just",
            "git-delta",
            "typos",
            "hyperfine",
            "uv",
        ],
    }

    for manager, expected_packages in expected.items():
        platform = make_platform(OperatingSystem.LINUX, manager)
        runner = SpyRunner()

        ensure_host_cli_extras(cast(Runner, runner), platform)

        assert _installed_packages(runner.commands, manager) == expected_packages
        assert any(
            command[:2] == ["sh", "-c"] and "jesseduffield/lazygit/releases/latest" in command[-1]
            for command in runner.commands
        )


def _release_repos(commands: list[list[str]]) -> list[str]:
    return [command[4] for command in commands if command[1:3] == ["-I", "-c"]]


@pytest.mark.parametrize("manager", [PackageManager.APT, PackageManager.PACMAN, PackageManager.DNF])
def test_a_native_linux_host_installs_yq_from_the_mikefarah_release(
    manager: PackageManager,
) -> None:
    runner = SpyRunner()

    ensure_host_cli_extras(cast(Runner, runner), make_platform(OperatingSystem.LINUX, manager))

    assert "yq" not in _installed_packages(runner.commands, manager)
    assert "gitleaks" not in _installed_packages(runner.commands, manager)
    assert "duckdb" not in _installed_packages(runner.commands, manager)
    assert "gh" not in _installed_packages(runner.commands, manager)
    assert _release_repos(runner.commands) == [
        "mikefarah/yq",
        "gitleaks/gitleaks",
        "duckdb/duckdb",
        "cli/cli",
    ]


def test_a_no_sudo_linux_host_still_installs_the_yq_release() -> None:
    runner = SpyRunner()

    ensure_host_cli_extras(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT), no_sudo=True
    )

    assert _release_repos(runner.commands) == [
        "mikefarah/yq",
        "gitleaks/gitleaks",
        "duckdb/duckdb",
        "cli/cli",
    ]


def test_a_homebrew_host_keeps_the_yq_formula() -> None:
    runner = SpyRunner()

    ensure_host_cli_extras(
        cast(Runner, runner), make_platform(OperatingSystem.MACOS, PackageManager.HOMEBREW)
    )

    assert "yq" in _installed_packages(runner.commands, PackageManager.HOMEBREW)
    assert "gitleaks" in _installed_packages(runner.commands, PackageManager.HOMEBREW)
    assert "duckdb" in _installed_packages(runner.commands, PackageManager.HOMEBREW)
    assert "gh" in _installed_packages(runner.commands, PackageManager.HOMEBREW)
    assert _release_repos(runner.commands) == []


@pytest.mark.parametrize(
    ("manager", "linked"), [(PackageManager.APT, True), (PackageManager.DNF, False)]
)
def test_only_a_native_apt_host_links_fd_and_bat(manager: PackageManager, linked: bool) -> None:
    runner = SpyRunner()

    ensure_host_cli_extras(cast(Runner, runner), make_platform(OperatingSystem.LINUX, manager))

    scripts = [command[-1] for command in runner.commands if command[:2] == ["sh", "-c"]]
    assert any("fdfind" in script for script in scripts) is linked
    assert any("batcat" in script for script in scripts) is linked


@pytest.mark.skipif(sys.platform == "win32", reason="the link script runs in a POSIX sh")
def test_the_link_rule_links_debian_names_and_leaves_an_existing_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = tmp_path / "usr-bin"
    tools.mkdir()
    for name in ("fdfind", "batcat"):
        (tools / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (tools / name).chmod(0o755)
    home = tmp_path / "home"
    (home / ".local" / "bin").mkdir(parents=True)
    (home / ".local" / "bin" / "bat").write_text("mine", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")

    _link_debian_renamed_tools(Runner(dry_run=False), None)

    assert (home / ".local" / "bin" / "fd").resolve() == tools / "fdfind"
    assert (home / ".local" / "bin" / "bat").read_text(encoding="utf-8") == "mine"


def test_an_apt_host_refreshes_the_package_lists_before_the_first_install() -> None:
    runner = SpyRunner()

    prerequisites_module.ensure_shell_tools(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT)
    )

    apt_commands = [
        command[:3] for command in runner.commands if command[:2] == ["sudo", "apt-get"]
    ]
    assert apt_commands[0] == ["sudo", "apt-get", "update"]
    assert apt_commands.count(["sudo", "apt-get", "update"]) == 1
    assert ["sudo", "apt-get", "install"] in apt_commands


@pytest.mark.parametrize(
    ("os", "manager"),
    [
        (OperatingSystem.LINUX, PackageManager.PACMAN),
        (OperatingSystem.LINUX, PackageManager.DNF),
        (OperatingSystem.MACOS, PackageManager.HOMEBREW),
    ],
)
def test_a_non_apt_host_installs_without_a_package_list_refresh(
    os: OperatingSystem, manager: PackageManager
) -> None:
    runner = SpyRunner()

    prerequisites_module.ensure_shell_tools(cast(Runner, runner), make_platform(os, manager))

    assert ["sudo", "apt-get", "update"] not in runner.commands
    assert ["brew", "update"] not in runner.commands
    assert ["sudo", "pacman", "-Sy"] not in runner.commands


class FailingPackageRunner(SpyRunner):
    def __init__(self, failing: list[str]) -> None:
        super().__init__()
        self.failing = failing
        self.failures: list[str] = []

    def run(  # noqa: PLR0913
        self,
        command: list[str],
        *,
        check: bool = True,
        dry_run_safe: bool = False,
        interactive: bool = False,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        label: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if command == ["sudo", "apt-get", "install", "-y", *self.failing]:
            self.commands.append(command)
            raise subprocess.CalledProcessError(100, command, stderr="E: Unable to fetch\n")
        return super().run(
            command,
            check=check,
            dry_run_safe=dry_run_safe,
            interactive=interactive,
            cwd=cwd,
            env=env,
            label=label,
        )


def test_a_failed_apt_package_costs_that_package_and_the_rest_still_install() -> None:
    runner = FailingPackageRunner(["bat"])

    ensure_host_cli_extras(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT)
    )

    installed = _installed_packages(runner.commands, PackageManager.APT)
    assert installed.index("bat") < installed.index("ripgrep")
    assert "uv" in installed
    assert runner.failures == ["install bat"]
    assert any(
        "jesseduffield/lazygit/releases/latest" in command[-1] for command in runner.commands
    )


def test_a_failed_shell_tool_costs_that_tool_and_the_rest_still_install() -> None:
    runner = FailingPackageRunner(["tmux"])

    prerequisites_module.ensure_shell_tools(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT)
    )

    assert _installed_packages(runner.commands, PackageManager.APT) == [
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
        "gnupg",
        "xz-utils",
        "libatomic1",
        "bubblewrap",
        "socat",
    ]
    assert runner.failures == ["install tmux"]


@pytest.mark.parametrize(
    ("manager", "expected"),
    [
        (PackageManager.APT, ["gnupg", "xz-utils", "libatomic1", "bubblewrap", "socat"]),
        (PackageManager.DNF, ["gnupg2", "xz", "libatomic", "bubblewrap", "socat"]),
        (PackageManager.PACMAN, ["gnupg", "xz", "bubblewrap", "socat"]),
    ],
)
def test_a_bare_linux_gets_what_wezterm_node_and_the_agent_sandbox_need(
    manager: PackageManager, expected: list[str]
) -> None:
    runner = FailingPackageRunner([])

    prerequisites_module.ensure_shell_tools(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, manager)
    )

    assert _installed_packages(runner.commands, manager)[-len(expected) :] == expected


def test_delta_without_an_apt_package_installs_from_its_release() -> None:
    runner = SpyRunner()

    assert prerequisites_module._install_apt_fallback(cast(Runner, runner), "git-delta")

    assert _release_repos(runner.commands) == ["dandavison/delta"]


def test_xh_without_an_apt_package_installs_from_its_release_without_a_terminal() -> None:
    runner = SpyRunner()

    assert prerequisites_module._install_apt_fallback(cast(Runner, runner), "xh")

    assert _release_repos(runner.commands) == ["ducaale/xh"]
    assert not any("/dev/tty" in part or "xh/master" in part for c in runner.commands for part in c)


class SudoRunner(FakeRunner):
    def which(self, command: str) -> str | None:
        return "/usr/bin/sudo" if command == "sudo" else None


@pytest.mark.parametrize("returncode", [0, 1])
def test_a_sudo_step_without_a_terminal_runs_only_when_sudo_needs_no_password(
    returncode: int,
) -> None:
    runner = SudoRunner({("sudo", "-n", "true"): (returncode, "")})
    runner.unattended = True

    if returncode == 0:
        prerequisites_module._require_interactive_stdin_for_sudo(cast(Runner, runner))
    else:
        with pytest.raises(RuntimeError, match="--no-sudo"):
            prerequisites_module._require_interactive_stdin_for_sudo(cast(Runner, runner))
    assert ["sudo", "-n", "true"] in runner.commands


def test_ensure_host_cli_extras_noop_on_windows() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = SpyRunner()

    ensure_host_cli_extras(cast(Runner, runner), platform)

    assert runner.commands == []


def test_ensure_wsl_tools_runs_directly_when_inside_wsl() -> None:
    platform = make_platform(OperatingSystem.LINUX, PackageManager.APT)
    runner = SpyRunner()

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=True),
        mock.patch("terminal_setup.prerequisites._apt_package_available", return_value=True),
        mock.patch("terminal_setup.prerequisites._require_interactive_stdin_for_sudo"),
    ):
        ensure_wsl_tools(cast(Runner, runner), platform)

    install_script_commands = [
        command
        for command in runner.commands
        if command[:2] == ["sh", "-c"] and "apt-get install -y" in command[-1]
    ]
    assert len(install_script_commands) == 1
    assert "wsl" not in install_script_commands[0]


def test_install_lazygit_release_skips_when_up_to_date() -> None:
    latest_query = LAZYGIT_LATEST_QUERY
    installed_query = (
        'PATH="$HOME/.local/bin:$PATH"; '
        "if ! command -v lazygit >/dev/null 2>&1; then exit 0; fi; "
        "lazygit --version 2>/dev/null "
        "| grep -Eo 'version=[0-9][0-9.]*' | head -n 1 | cut -d= -f2"
    )
    runner = FakeRunner(
        outputs={
            ("sh", "-c", latest_query): (0, "0.49.0\n"),
            ("sh", "-c", installed_query): (0, "0.49.0\n"),
        }
    )

    install_lazygit_release(cast(Runner, runner), no_sudo=False)

    assert any("releases/latest" in command[-1] for command in runner.commands)
    assert any("lazygit --version" in command[-1] for command in runner.commands)
    assert not any(
        "releases/download" in command[-1] and "tar.gz" in command[-1]
        for command in runner.commands
    )


def test_install_lazygit_release_uses_first_version_token() -> None:
    latest_query = LAZYGIT_LATEST_QUERY
    installed_query = (
        'PATH="$HOME/.local/bin:$PATH"; '
        "if ! command -v lazygit >/dev/null 2>&1; then exit 0; fi; "
        "lazygit --version 2>/dev/null "
        "| grep -Eo 'version=[0-9][0-9.]*' | head -n 1 | cut -d= -f2"
    )
    runner = FakeRunner(
        outputs={
            ("sh", "-c", latest_query): (0, "0.63.0\n"),
            (
                "sh",
                "-c",
                installed_query,
            ): (
                0,
                "0.43.0\n",
            ),
        }
    )
    runner.confirm_answer = False

    install_lazygit_release(cast(Runner, runner), no_sudo=False)

    assert runner.confirm_prompts == ["Update lazygit from 0.43.0 to 0.63.0?"]


def test_install_package_apt_skips_when_up_to_date() -> None:
    runner = FakeRunner(
        outputs={
            ("apt-cache", "show", "ripgrep"): (0, ""),
            (
                "env",
                "LC_ALL=C",
                "apt-cache",
                "policy",
                "ripgrep",
            ): (
                0,
                "Installed: 14.0.3-1\nCandidate: 14.0.3-1\n",
            ),
        }
    )

    install_package(cast(Runner, runner), PackageManager.APT, "ripgrep")

    assert ["sudo", "apt-get", "install", "-y", "ripgrep"] not in runner.commands


class PackageHost(FakeRunner):
    def __init__(self, *, own_name: bool = True) -> None:
        super().__init__()
        self.installed = False
        self.own_name = own_name

    def _answer(self, command: list[str]) -> tuple[int, str]:
        if command[0] == "sudo":
            self.installed = True
            return 0, ""
        shown = self.installed and self.own_name
        if command[-3:-1] == ["apt-cache", "policy"]:
            english = command[:2] == ["env", "LC_ALL=C"]
            installed, candidate = (
                ("Installed", "Candidate") if english else ("Installiert", "Kandidat")
            )
            version = "1.0-1" if shown else "(none)"
            return 0, f"socat:\n  {installed}: {version}\n  {candidate}: 1.0-1\n"
        if command[-3:-1] == ["pacman", "-Si"] or (command[-3:-1] == ["pacman", "-Qi"] and shown):
            english = command[:2] == ["env", "LC_ALL=C"]
            return (
                0,
                f"Name            : socat\n{'Version' if english else 'Fassung'}         : 1.0-1\n",
            )
        if command[0] == "dnf":
            return 0, "Available Packages\nsocat.x86_64    1.0-1    fedora\n"
        if command[0] == "rpm" and shown:
            return 0, "1.0-1\n"
        return (0, "") if command[:2] == ["apt-cache", "show"] else (1, "")

    def run(self, command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        del options
        self.commands.append(command)
        writes = command[0] == "sudo"
        code, text = (0, "") if writes and self.dry_run else self._answer(command)
        return subprocess.CompletedProcess(args=command, returncode=code, stdout=text)


def _run_changed(runner: FakeRunner, log: Path, step: Callable[[Runner], None]) -> bool:
    reporter = progress.PhasedReporter(progress.PlainDisplay(io.StringIO()), log, 1)
    reporter.phase("Tools", "Linux")
    with mock.patch.object(runner, "reporter", reporter):
        step(cast(Runner, runner))
    return reporter.changed()


def _package_run_changed(runner: FakeRunner, manager: PackageManager, log: Path) -> bool:
    return _run_changed(runner, log, lambda started: install_package(started, manager, "socat"))


LINUX_MANAGERS = (PackageManager.APT, PackageManager.PACMAN, PackageManager.DNF)


@pytest.mark.parametrize("manager", LINUX_MANAGERS)
def test_an_installed_package_counts_as_a_change_of_the_first_run_only(
    tmp_path: Path, manager: PackageManager
) -> None:
    runner = PackageHost()

    changes = [_package_run_changed(runner, manager, tmp_path / "log") for _ in range(2)]

    assert changes == [True, False]
    assert _installed_packages(runner.commands, manager) == ["socat"]


@pytest.mark.parametrize("manager", LINUX_MANAGERS)
def test_a_dry_run_of_a_package_install_is_no_change(
    tmp_path: Path, manager: PackageManager
) -> None:
    runner = PackageHost()
    runner.dry_run = True

    assert _package_run_changed(runner, manager, tmp_path / "log") is False


def test_a_package_that_another_package_provides_is_no_change(tmp_path: Path) -> None:
    runner = PackageHost(own_name=False)

    assert _package_run_changed(runner, PackageManager.DNF, tmp_path / "log") is False


@pytest.mark.parametrize(
    ("os", "manager", "no_sudo"),
    [
        (OperatingSystem.MACOS, PackageManager.HOMEBREW, False),
        (OperatingSystem.LINUX, PackageManager.APT, True),
    ],
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_a_wezterm_install_alone_counts_as_a_change(
    tmp_path: Path, os: OperatingSystem, manager: PackageManager, *, no_sudo: bool, dry_run: bool
) -> None:
    runner = FakeRunner()
    runner.dry_run = dry_run

    changed = _run_changed(
        runner,
        tmp_path / "log",
        lambda started: ensure_wezterm(started, make_platform(os, manager), no_sudo=no_sudo),
    )

    assert changed is not dry_run


@pytest.mark.parametrize(
    ("installed", "revision", "asks"),
    [("1.25.0_2", 2, False), ("1.25.0", 0, False), ("1.25.0_1", 2, True), ("1.25.0", 2, True)],
)
def test_homebrew_asks_for_an_update_only_when_the_version_or_revision_differs(
    installed: str, revision: int, *, asks: bool
) -> None:
    formula = {"versions": {"stable": "1.25.0"}, "revision": revision}
    runner = FakeRunner(
        outputs={
            ("brew", "list", "--versions", "wget"): (0, f"wget {installed}\n"),
            ("brew", "info", "--json=v2", "wget"): (0, json.dumps({"formulae": [formula]})),
        }
    )

    install_package(cast(Runner, runner), PackageManager.HOMEBREW, "wget")

    assert bool(runner.confirm_prompts) is asks


def test_install_package_apt_prompts_on_update_and_installs_when_yes() -> None:
    runner = FakeRunner(
        outputs={
            ("apt-cache", "show", "ripgrep"): (0, ""),
            (
                "env",
                "LC_ALL=C",
                "apt-cache",
                "policy",
                "ripgrep",
            ): (
                0,
                "Installed: 13.0.0-1\nCandidate: 14.0.3-1\n",
            ),
        }
    )
    runner.confirm_answer = True

    install_package(cast(Runner, runner), PackageManager.APT, "ripgrep")

    assert ["sudo", "apt-get", "install", "-y", "ripgrep"] in runner.commands
    assert runner.confirm_prompts == ["Update ripgrep from 13.0.0-1 to 14.0.3-1?"]


def test_install_package_apt_prompts_on_update_and_skips_when_no() -> None:
    runner = FakeRunner(
        outputs={
            ("apt-cache", "show", "ripgrep"): (0, ""),
            (
                "env",
                "LC_ALL=C",
                "apt-cache",
                "policy",
                "ripgrep",
            ): (
                0,
                "Installed: 13.0.0-1\nCandidate: 14.0.3-1\n",
            ),
        }
    )
    runner.confirm_answer = False

    install_package(cast(Runner, runner), PackageManager.APT, "ripgrep")

    assert ["sudo", "apt-get", "install", "-y", "ripgrep"] not in runner.commands
    assert runner.confirm_prompts == ["Update ripgrep from 13.0.0-1 to 14.0.3-1?"]


def test_install_lazygit_release_prompts_on_update_and_skips_when_no() -> None:
    latest_query = LAZYGIT_LATEST_QUERY
    installed_query = (
        'PATH="$HOME/.local/bin:$PATH"; '
        "if ! command -v lazygit >/dev/null 2>&1; then exit 0; fi; "
        "lazygit --version 2>/dev/null "
        "| grep -Eo 'version=[0-9][0-9.]*' | head -n 1 | cut -d= -f2"
    )
    runner = FakeRunner(
        outputs={
            ("sh", "-c", latest_query): (0, "0.49.0\n"),
            ("sh", "-c", installed_query): (0, "0.48.0\n"),
        }
    )
    runner.confirm_answer = False

    install_lazygit_release(cast(Runner, runner), no_sudo=False)

    assert runner.confirm_prompts == ["Update lazygit from 0.48.0 to 0.49.0?"]
    assert not any(
        "releases/download" in command[-1] and "tar.gz" in command[-1]
        for command in runner.commands
    )


def test_install_lazygit_release_wraps_wsl_commands_with_exec() -> None:

    latest_query = LAZYGIT_LATEST_QUERY
    runner = FakeRunner(
        outputs={
            ("wsl", "-d", "Ubuntu", "--exec", "sh", "-c", latest_query): (0, "0.63.0\n"),
        }
    )

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        install_lazygit_release(cast(Runner, runner), wsl_distro="Ubuntu", no_sudo=True)

    wsl_commands = [command for command in runner.commands if command[0] == "wsl"]
    assert wsl_commands
    assert all(command[:4] == ["wsl", "-d", "Ubuntu", "--exec"] for command in wsl_commands)
    install_scripts = [
        command[-1]
        for command in runner.commands
        if "releases/download" in command[-1] and "tar.gz" in command[-1]
    ]
    assert install_scripts
    assert "~/.local/bin/lazygit" in install_scripts[0]
    assert "sudo" not in install_scripts[0]


def test_ensure_node_installs_target_major_in_wsl_when_missing() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = SpyRunner()

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch(
            "terminal_setup.prerequisites._is_user_local_command_available",
            return_value=False,
        ),
    ):
        ensure_node(cast(Runner, runner), platform)

    install_scripts = [c[-1] for c in runner.commands if "nodejs.org/dist" in c[-1]]
    assert install_scripts
    assert f'"version":"v{TARGET_NODE_MAJOR}' in install_scripts[0]
    assert all(c[:4] == ["wsl", "-d", "Ubuntu", "--exec"] for c in runner.commands if c[0] == "wsl")


def test_ensure_node_skips_when_already_present() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = SpyRunner()

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch(
            "terminal_setup.prerequisites._is_user_local_command_available",
            return_value=True,
        ),
    ):
        ensure_node(cast(Runner, runner), platform)

    assert not any("nodejs.org/dist" in c[-1] for c in runner.commands)


def _wsl_read(query: str) -> tuple[str, ...]:
    return ("wsl", "-d", "Ubuntu", "--exec", "sh", "-c", query)


def _node_install_scripts(runner: FakeRunner) -> list[str]:
    return [c[-1] for c in runner.commands if "tar -xJf" in c[-1]]


def _run_ensure_node_update(runner: FakeRunner) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch(
            "terminal_setup.prerequisites._is_user_local_command_available",
            return_value=True,
        ),
    ):
        ensure_node(cast(Runner, runner), platform, update=True)


def test_ensure_node_update_skips_a_current_node() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(NODE_INSTALLED_QUERY): (0, "v26.10.0\n"),
            _wsl_read(NODE_LATEST_QUERY): (0, "v26.10.0\n"),
        }
    )

    _run_ensure_node_update(runner)

    assert _node_install_scripts(runner) == []
    assert ("success", "Node.js v26.10.0 is up to date") in runner.reporter.messages


def test_ensure_node_names_a_present_node_without_update() -> None:
    runner = FakeRunner(outputs={_wsl_read(NODE_INSTALLED_QUERY): (0, "v26.10.0\n")})
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch(
            "terminal_setup.prerequisites._is_user_local_command_available",
            return_value=True,
        ),
    ):
        ensure_node(cast(Runner, runner), platform)

    assert _node_install_scripts(runner) == []
    assert ("success", "Node.js v26.10.0 is present in WSL") in runner.reporter.messages


def test_ensure_node_update_replaces_an_older_node_even_while_it_runs() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(NODE_INSTALLED_QUERY): (0, "v26.9.0\n"),
            _wsl_read(NODE_LATEST_QUERY): (0, "v26.10.0\n"),
        }
    )

    _run_ensure_node_update(runner)

    scripts = _node_install_scripts(runner)
    assert len(scripts) == 1
    assert "cp -Rf " in scripts[0]
    assert "cp -R " not in scripts[0]


def test_ensure_node_update_keeps_node_when_the_latest_release_is_unreadable() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(NODE_INSTALLED_QUERY): (0, "v26.9.0\n"),
            _wsl_read(NODE_LATEST_QUERY): (6, ""),
        }
    )

    _run_ensure_node_update(runner)

    assert _node_install_scripts(runner) == []
    assert any(
        kind == "warn" and "keeping the installed v26.9.0" in text
        for kind, text in runner.reporter.messages
    )


def _run_uv_update(runner: FakeRunner) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        assert install_user_local_tool(cast(Runner, runner), "uv", platform, update=True)


def test_every_uv_installer_call_leaves_the_shell_files_alone() -> None:
    source = Path(prerequisites_module.__file__).read_text(encoding="utf-8")

    assert "astral.sh/uv/install.sh" not in source
    assert source.count("UV_INSTALL_SCRIPT") >= 3
    assert "UV_NO_MODIFY_PATH=1 sh <" in prerequisites_module.UV_INSTALL_SCRIPT


def test_uv_update_skips_a_current_uv() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(UV_INSTALLED_QUERY): (0, "0.12.21\n"),
            _wsl_read(UV_LATEST_QUERY): (0, "0.12.21\n"),
        }
    )

    _run_uv_update(runner)

    assert not any("uv-installer.sh" in c[-1] for c in runner.commands)
    assert ("success", "uv 0.12.21 is up to date") in runner.reporter.messages


def test_uv_update_runs_the_installer_for_an_older_uv() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(UV_INSTALLED_QUERY): (0, "0.12.20\n"),
            _wsl_read(UV_LATEST_QUERY): (0, "0.12.21\n"),
        }
    )

    _run_uv_update(runner)

    installs = [c[-1] for c in runner.commands if "uv-installer.sh" in c[-1]]
    assert installs
    assert all("UV_NO_MODIFY_PATH=1 sh" in script for script in installs)


@pytest.mark.parametrize(
    ("result", "update", "installs"),
    [
        (("current", "uv 0.13.10 is up to date"), True, False),
        (("stale", "uv 0.13.9 is installed; 0.13.10 is available"), False, False),
        (("stale", "uv 0.13.9 is installed; 0.13.10 is available"), True, True),
        (("missing", "uv is not installed; 0.13.10 is available"), False, True),
    ],
)
def test_uv_from_the_release_batch_runs_the_installer_only_when_needed(
    result: tuple[str, str], *, update: bool, installs: bool
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = FakeRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        prerequisites_module._finish_uv(cast(Runner, runner), platform, result, update=update)

    ran = [c for c in runner.commands if "uv-installer.sh" in c[-1]]
    assert bool(ran) is installs
    assert all(c[:4] == ["wsl", "-d", "Ubuntu", "--exec"] for c in ran)
    assert len(runner.commands) == len(ran)


def test_uv_falls_back_to_its_own_check_when_the_batch_gives_no_answer() -> None:
    runner = FakeRunner(
        outputs={
            _wsl_read(UV_INSTALLED_QUERY): (0, "0.12.21\n"),
            _wsl_read(UV_LATEST_QUERY): (0, "0.12.21\n"),
        }
    )
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        prerequisites_module._finish_uv(cast(Runner, runner), platform, None, update=True)

    assert not any("uv-installer.sh" in c[-1] for c in runner.commands)
    assert ("success", "uv 0.12.21 is up to date") in runner.reporter.messages


def test_reconcile_removes_unowned_userlocal_duplicate() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.APT)
    runner = FakeRunner(
        outputs={
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                reconcile_probe_script(),
            ): (0, "lazygit /usr/local/bin/lazygit\n"),
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin "
                "command -v lazygit",
            ): (0, "/usr/local/bin/lazygit"),
        }
    )
    policy = system_version_policy(uninstall_system_versions=True)

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites._require_interactive_stdin_for_sudo"),
        mock.patch(
            "terminal_setup.prerequisites._find_owning_package",
            return_value=None,
        ),
    ):
        reconcile_system_versions(cast(Runner, runner), platform, policy, wsl_distro="Ubuntu")

    assert [
        "wsl",
        "-d",
        "Ubuntu",
        "--exec",
        "sudo",
        "rm",
        "-f",
        "/usr/local/bin/lazygit",
    ] in runner.commands


def test_reconcile_skips_tools_without_userlocal_copy() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.APT)
    runner = FakeRunner(
        outputs={
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                reconcile_probe_script(),
            ): (0, "")
        }
    )
    policy = system_version_policy(uninstall_system_versions=True)

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites._require_interactive_stdin_for_sudo"),
    ):
        reconcile_system_versions(cast(Runner, runner), platform, policy, wsl_distro="Ubuntu")

    assert not any("rm" in command for command in runner.commands)


def test_reconcile_uses_apt_for_wsl_from_windows() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = FakeRunner(
        outputs={
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                reconcile_probe_script(),
            ): (0, "git-lfs /usr/bin/git-lfs\nrg /home/u/x\n"),
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin "
                "command -v git-lfs",
            ): (0, "/usr/bin/git-lfs"),
        }
    )
    policy = system_version_policy(uninstall_system_versions=True)

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites._require_interactive_stdin_for_sudo"),
        mock.patch(
            "terminal_setup.prerequisites._find_owning_package",
            return_value="git-lfs",
        ) as owning,
    ):
        reconcile_system_versions(cast(Runner, runner), platform, policy, wsl_distro="Ubuntu")

    assert owning.call_args.args[2] == PackageManager.APT
    assert [
        "wsl",
        "-d",
        "Ubuntu",
        "--exec",
        "sudo",
        "apt-get",
        "remove",
        "-y",
        "git-lfs",
    ] in runner.commands


def test_find_system_command_path_detects_system_binary() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
        }
    )
    assert find_system_command_path(cast(Runner, runner), "rg") == "/usr/bin/rg"


def test_find_system_command_path_ignores_user_local() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, str(Path.home() / ".local/bin/rg")),
        }
    )
    assert find_system_command_path(cast(Runner, runner), "rg") is None


def test_find_system_command_path_uses_wsl_when_distro_is_provided() -> None:
    runner = FakeRunner(
        outputs={
            (
                "wsl",
                "-d",
                "Ubuntu",
                "--exec",
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
        }
    )
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        path = find_system_command_path(cast(Runner, runner), "rg", wsl_distro="Ubuntu")
    assert path == "/usr/bin/rg"


def test_windows_tool_candidate_dirs_cover_user_programs() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    wezterm_dirs = windows_tool_candidate_dirs(platform, "wezterm")
    starship_dirs = windows_tool_candidate_dirs(platform, "starship")
    assert platform.user_programs_dir / "WezTerm" in wezterm_dirs
    assert platform.terminal_tools_dir in starship_dirs
    assert windows_tool_candidate_dirs(platform, "unknown-tool") == []


def test_system_version_policy_defaults() -> None:
    policy = system_version_policy()
    assert policy.uninstall is False
    assert policy.keep is False


def test_find_owning_package_apt() -> None:
    runner = FakeRunner(
        outputs={
            ("dpkg", "-S", "/usr/bin/rg"): (0, "ripgrep: /usr/bin/rg"),
        }
    )
    package = find_owning_package(cast(Runner, runner), "/usr/bin/rg", PackageManager.APT)
    assert package == "ripgrep"


def test_find_owning_package_pacman() -> None:
    runner = FakeRunner(
        outputs={
            ("pacman", "-Qo", "/usr/bin/rg"): (0, "/usr/bin/rg is owned by ripgrep 14.1.0-1"),
        }
    )
    package = find_owning_package(cast(Runner, runner), "/usr/bin/rg", PackageManager.PACMAN)
    assert package == "ripgrep"


def test_find_owning_package_dnf() -> None:
    runner = FakeRunner(
        outputs={
            ("rpm", "-qf", "/usr/bin/rg"): (0, "ripgrep-14.1.0-1.fc40.x86_64"),
        }
    )
    package = find_owning_package(cast(Runner, runner), "/usr/bin/rg", PackageManager.DNF)
    assert package == "ripgrep"


def test_warn_or_uninstall_keeps_system_version_when_requested() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
            ("dpkg", "-S", "/usr/bin/rg"): (0, "ripgrep: /usr/bin/rg"),
        }
    )
    warn_or_uninstall_system_version(
        cast(Runner, runner),
        "rg",
        PackageManager.APT,
        policy=SystemVersionPolicy(keep=True),
    )
    assert not any("apt-get" in " ".join(cmd) for cmd in runner.commands)


def test_warn_or_uninstall_removes_system_version_when_requested() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
            ("dpkg", "-S", "/usr/bin/rg"): (0, "ripgrep: /usr/bin/rg"),
        }
    )
    warn_or_uninstall_system_version(
        cast(Runner, runner),
        "rg",
        PackageManager.APT,
        policy=SystemVersionPolicy(uninstall=True),
    )
    assert ["sudo", "apt-get", "remove", "-y", "ripgrep"] in runner.commands


def test_warn_or_uninstall_prompts_and_removes_on_yes() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
            ("dpkg", "-S", "/usr/bin/rg"): (0, "ripgrep: /usr/bin/rg"),
        }
    )
    runner.confirm_answer = True
    warn_or_uninstall_system_version(cast(Runner, runner), "rg", PackageManager.APT)
    assert len(runner.confirm_prompts) == 1
    assert "Remove the system version" in runner.confirm_prompts[0]
    assert ["sudo", "apt-get", "remove", "-y", "ripgrep"] in runner.commands


def test_warn_or_uninstall_prompts_and_keeps_on_no() -> None:
    runner = FakeRunner(
        outputs={
            (
                "sh",
                "-c",
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin command -v rg",
            ): (0, "/usr/bin/rg"),
            ("dpkg", "-S", "/usr/bin/rg"): (0, "ripgrep: /usr/bin/rg"),
        }
    )
    runner.confirm_answer = False
    warn_or_uninstall_system_version(cast(Runner, runner), "rg", PackageManager.APT)
    assert len(runner.confirm_prompts) == 1
    assert ["sudo", "apt-get", "remove", "-y", "ripgrep"] not in runner.commands


def test_ensure_wsl_tools_no_sudo_checks_target_wsl_when_called_from_windows() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    runner = FakeRunner()

    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch(
            "terminal_setup.prerequisites._commands_available",
            side_effect=lambda _runner, commands, **_kwargs: set(commands),
        ) as available,
        mock.patch(
            "terminal_setup.prerequisites._install_lazygit_release",
            return_value=None,
        ),
    ):
        ensure_wsl_tools(cast(Runner, runner), platform, no_sudo=True)

    assert available.call_count == 1
    assert available.call_args.kwargs.get("wsl_distro") == "Ubuntu"
    assert set(available.call_args.args[1]) == {
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
        "tree",
        "gpg",
        "xz",
    }


def test_install_user_local_tool_downloads_every_release_tool_through_the_installer() -> None:
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)

    for package, (repo, binary, patterns) in RELEASE_TOOLS.items():
        runner = SpyRunner()
        with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=True):
            handled = install_user_local_tool(cast(Runner, runner), package, platform, update=True)

        assert handled is True
        assert runner.commands == [
            [sys.executable, "-I", "-c", RELEASE_INSTALL_SOURCE, repo, binary, "1", *patterns]
        ]


def test_release_tools_check_in_one_call_and_report_each_tool() -> None:
    packages = ["ripgrep", "jq", "fzf", "lazygit"]
    jobs: list[dict[str, object]] = [
        {
            "repo": RELEASE_TOOLS[p][0],
            "binary": RELEASE_TOOLS[p][1],
            "update": False,
            "patterns": list(RELEASE_TOOLS[p][2]),
        }
        for p in packages
    ]
    jobs.append({"repo": "astral-sh/uv", "binary": "uv", "check": True, "patterns": []})
    command = (
        "wsl",
        "-d",
        "Ubuntu",
        "--exec",
        "python3",
        "-I",
        "-c",
        RELEASE_INSTALL_SOURCE,
        "--batch",
        json.dumps(jobs),
    )
    stdout = (
        "ok\trg\tinstalled rg 16.0.0 into /home/u/.local/bin/rg\n"
        "fail\tjq\tdownload failed: timed out\n"
        "ok\tfzf\tfzf 0.75.0 is up to date\n"
        "pending\tlazygit\tlazygit 0.66.3\n"
        "\n"
        "a warning line\n"
        "stale\tuv\tuv 0.13.9 is installed; 0.13.10 is available\n"
    )
    runner = FakeRunner(outputs={command: (0, stdout)})

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        checked = install_release_tools(
            cast(Runner, runner), packages, update=False, wsl_distro="Ubuntu", checks=("uv",)
        )

    assert runner.commands == [list(command)]
    assert runner.failures == ["install jq", "install lazygit"]
    assert runner.reporter.messages == [
        ("info", "installed rg 16.0.0 into /home/u/.local/bin/rg"),
        ("warn", "install jq failed: download failed: timed out (continuing)"),
        ("info", "fzf 0.75.0 is up to date"),
        ("warn", "install lazygit failed: lazygit 0.66.3 (continuing)"),
    ]
    assert checked == {"uv": ("stale", "uv 0.13.9 is installed; 0.13.10 is available")}


@pytest.mark.parametrize(
    ("windows_reason", "note"),
    [
        ("", "Windows reaches GitHub but WSL cannot open a connection"),
        ("cannot reach github.com", "Windows cannot reach GitHub"),
    ],
)
def test_an_unreachable_github_in_wsl_warns_once_and_runs_the_later_wsl_steps_offline(
    monkeypatch: pytest.MonkeyPatch, windows_reason: str, note: str
) -> None:
    monkeypatch.setattr("terminal_setup.prerequisites._UNREACHABLE", {})
    monkeypatch.setattr(
        "terminal_setup.prerequisites.release_install.unreachable_reason", lambda: windows_reason
    )
    reason = "cannot reach release-assets.githubusercontent.com (timed out) within 8 s"
    online = (
        f"offline\t\t{reason}, so setup skips the GitHub release tools.\n"
        "unreached\trg\tskipped, because GitHub is unreachable\n"
        "unreached\tjq\tskipped, because GitHub is unreachable\n"
        "unreached\tuv\tskipped, because GitHub is unreachable\n"
    )
    offline = (
        "absent\therdr\therdr is not installed\n"
        "unreached\tstarship\tskipped, because GitHub is unreachable\n"
    )

    class OfflineRunner(FakeRunner):
        def run(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            super().run(command, **kwargs)  # type: ignore[arg-type]
            stdout = (
                "" if "--batch" not in command else offline if "--offline" in command else online
            )
            return subprocess.CompletedProcess(command, 0, stdout)

    runner = OfflineRunner()
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        checked = install_release_tools(
            cast(Runner, runner),
            ["ripgrep", "jq"],
            update=False,
            wsl_distro="Ubuntu",
            checks=("uv",),
        )
        present = ensure_wsl_herdr_and_starship(
            cast(Runner, runner), platform, install_herdr=False, starship=True
        )

    warnings = [text for kind, text in runner.reporter.messages if kind == "warn"]
    assert warnings[0].startswith(reason)
    assert note in warnings[0]
    assert [w for w in warnings if "cannot reach" in w] == [warnings[0]]
    assert checked == {"uv": ("unreached", "skipped, because GitHub is unreachable")}
    assert runner.failures == ["install ripgrep", "install jq", "install starship"]
    assert present is False
    batches = [c for c in runner.commands if "--batch" in c]
    assert ["--offline" in c for c in batches] == [False, True]


def test_reconcile_binaries_include_gitlfs_and_direnv() -> None:
    assert "git-lfs" in _RECONCILE_BINARIES
    assert "direnv" in _RECONCILE_BINARIES


def _starship_jobs(commands: list[list[str]]) -> list[dict[str, object]]:
    return [job for command in commands if "--batch" in command for job in json.loads(command[-1])]


def _starship_runner(*, user_local: bool, system: bool, which: str | None) -> SpyRunner:
    runner = SpyRunner()
    original_run = runner.run

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        result = original_run(command, **kwargs)  # type: ignore[arg-type]
        if "--batch" in command:
            line = (
                "skip\tstarship\tstarship has a system copy; setup leaves it as it is"
                if system and not user_local
                else "ok\tstarship\tstarship 1.27.0 is up to date"
            )
            return subprocess.CompletedProcess(command, 0, line + "\n", "")
        return result

    runner.run = run  # type: ignore[method-assign]
    runner.which = lambda _command: which  # type: ignore[attr-defined]
    return runner


@pytest.mark.parametrize("update", [False, True])
def test_a_wsl_starship_is_checked_in_one_release_call_that_keeps_a_system_copy(
    *, update: bool
) -> None:
    runner = _starship_runner(user_local=True, system=True, which=None)

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        ensure_starship(
            cast(Runner, runner),
            make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
            update=update,
        )

    assert len(runner.commands) == 1
    assert runner.commands[0][:5] == ["wsl", "-d", "Ubuntu", "--exec", "python3"]
    assert _starship_jobs(runner.commands) == [
        {
            "repo": "starship/starship",
            "binary": "starship",
            "update": update,
            "patterns": list(prerequisites_module.STARSHIP_RELEASE[2]),
            "keep_system": True,
        }
    ]
    assert ("info", "starship 1.27.0 is up to date") in runner.reporter.messages


def _batch_runner(output: str) -> SpyRunner:
    runner = SpyRunner()
    runner.failures = []  # type: ignore[attr-defined]
    original_run = runner.run

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        result = original_run(command, **kwargs)  # type: ignore[arg-type]
        if "--batch" in command:
            return subprocess.CompletedProcess(command, 0, output, "")
        return result

    runner.run = run  # type: ignore[method-assign]
    return runner


@pytest.mark.parametrize(
    ("install_herdr", "output", "present", "failures"),
    [
        (False, "absent\therdr\therdr is not installed\nok\tstarship\tstarship ok\n", False, []),
        (False, "ok\therdr\therdr 0.9.5 is up to date\nok\tstarship\tstarship ok\n", True, []),
        (
            True,
            "ok\therdr\tinstalled herdr\nfail\tstarship\tdownload failed\n",
            True,
            ["install starship"],
        ),
        (
            False,
            "fail\therdr\tdownload failed\nskip\tstarship\tsystem copy\n",
            True,
            ["update herdr"],
        ),
    ],
)
def test_herdr_and_starship_are_checked_in_one_wsl_call(
    *, install_herdr: bool, output: str, present: bool, failures: list[str]
) -> None:
    runner = _batch_runner(output)

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        found = prerequisites_module.ensure_wsl_herdr_and_starship(
            cast(Runner, runner),
            make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
            install_herdr=install_herdr,
            starship=True,
        )

    assert found is present
    assert runner.failures == failures  # type: ignore[attr-defined]
    assert len(runner.commands) == 1
    assert runner.commands[0][:5] == ["wsl", "-d", "Ubuntu", "--exec", "python3"]
    herdr_job, starship_job = _starship_jobs(runner.commands)
    assert herdr_job["binary"] == "herdr"
    assert herdr_job["present_only"] is not install_herdr
    assert starship_job["keep_system"] is True


def test_a_system_wsl_starship_is_left_alone() -> None:
    runner = _starship_runner(user_local=False, system=True, which="C:/Program Files/s.exe")

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        ensure_starship(
            cast(Runner, runner),
            make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET),
            update=True,
        )

    assert len(runner.commands) == 1
    assert runner.reporter.messages == []


def test_release_tools_name_a_tool_that_got_no_result_line() -> None:
    runner = FakeRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        install_release_tools(cast(Runner, runner), ["jq"], update=True, wsl_distro="Ubuntu")

    assert runner.failures == ["install jq"]
    assert runner.reporter.messages == [
        ("warn", "install jq failed: the release check printed no result")
    ]


def test_a_dry_run_on_a_windows_host_reports_no_release_failure() -> None:
    runner = Runner(dry_run=True, reporter=FakeReporter())  # type: ignore[arg-type]
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        install_release_tools(runner, ["jq"], update=True, wsl_distro="Ubuntu")
        ensure_starship(runner, platform, update=True)

    assert runner.failures == []


def test_a_linux_host_installs_starship_from_the_checked_release() -> None:
    runner = FakeRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        ensure_starship(
            cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT)
        )

    assert [command[4:7] for command in runner.commands] == [["starship/starship", "starship", "0"]]


def test_a_failed_wsl_starship_check_raises_its_reason() -> None:
    runner = SpyRunner()
    original_run = runner.run

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        original_run(command, **kwargs)  # type: ignore[arg-type]
        return subprocess.CompletedProcess(command, 0, "fail\tstarship\tdownload failed: x\n", "")

    runner.run = run  # type: ignore[method-assign]
    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        pytest.raises(RuntimeError, match="download failed: x"),
    ):
        ensure_starship(
            cast(Runner, runner), make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
        )


def _windows_update(tool: str, path: str) -> tuple[SpyRunner, list[str]]:
    runner = _starship_runner(user_local=False, system=True, which=path)
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        if tool == "starship":
            ensure_starship(cast(Runner, runner), platform, update=True)
        else:
            ensure_wezterm(cast(Runner, runner), platform, update=True)
    scripts = [command[-1] for command in runner.commands if command[:1] == ["powershell"]]
    return runner, [script for script in scripts if "releases/latest" in script]


@pytest.mark.parametrize(("tool", "program"), [("wezterm", "WezTerm")])
def test_update_replaces_a_user_profile_copy_after_a_version_check(tool: str, program: str) -> None:
    path = str(Path.home() / "AppData" / "Local" / "Programs" / program / f"{tool}.exe")

    _, scripts = _windows_update(tool, path)

    assert len(scripts) == 1
    assert f"& '{path}' --version" in scripts[0]
    assert "is up to date'); exit 0" in scripts[0]
    assert ".terminal-setup-old" in scripts[0]
    assert scripts[0].index("--version") < scripts[0].index("Invoke-WebRequest")
    assert scripts[0].index("$req.Timeout = 5000") < scripts[0].index("GetResponse()")
    assert "github.com did not answer the wezterm/wezterm release lookup within 5 s" in scripts[0]


@pytest.mark.parametrize("tool", ["wezterm"])
def test_update_leaves_a_machine_wide_copy_and_says_so(tool: str) -> None:
    path = f"C:/Program Files/{tool}/{tool}.exe"

    runner, scripts = _windows_update(tool, path)

    assert scripts == []
    assert any(
        kind == "info" and path in message and "machine-wide" in message
        for kind, message in runner.reporter.messages
    )


def test_update_leaves_a_wezterm_that_setup_did_not_install() -> None:
    path = str(
        Path.home()
        / "AppData"
        / "Local"
        / "Microsoft"
        / "WinGet"
        / "Packages"
        / "wez.wezterm_Microsoft.Winget.Source_8wekyb3d8bbwe"
        / "wezterm.exe"
    )

    runner, scripts = _windows_update("wezterm", path)

    assert scripts == []
    assert any(
        kind == "info" and path in message and "not installed by setup" in message
        for kind, message in runner.reporter.messages
    )


@pytest.mark.parametrize("installer", [_ensure_wezterm_user_install])
def test_a_first_install_skips_the_version_check(installer: object, tmp_path: Path) -> None:
    runner = SpyRunner()
    platform = replace(make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET), home=tmp_path)

    with mock.patch("terminal_setup.prerequisites._add_to_user_path"):
        installer(cast(Runner, runner), platform)  # type: ignore[operator]

    command = next(command for command in runner.commands if command[:1] == ["powershell"])
    script = command[-1]
    assert command[:2] == ["powershell", "-NoProfile"]
    assert "--version" not in script
    assert ".terminal-setup-old" in script


def _add_to_user_path_command() -> list[str]:
    runner = SpyRunner()
    with mock.patch("terminal_setup.prerequisites._add_to_process_path"):
        _add_to_user_path(cast(Runner, runner), Path("C:/Users/test/tool"))
    return runner.commands[-1]


def _broadcast_script(script: str) -> str:
    encoded = script.split("'-EncodedCommand', '", 1)[1].split("'", 1)[0]
    return base64.b64decode(encoded).decode("utf-16-le")


@pytest.mark.parametrize(
    ("entries", "runs"),
    [
        (["%USERPROFILE%\\bin", "c:\\users\\test\\TOOL\\"], False),
        (["C:\\Users\\test\\other"], True),
        (None, True),
    ],
)
def test_add_to_user_path_skips_powershell_when_the_user_path_has_the_folder(
    entries: list[str] | None, *, runs: bool
) -> None:
    runner = SpyRunner()
    with (
        mock.patch("terminal_setup.prerequisites._user_path_entries", return_value=entries),
        mock.patch("terminal_setup.prerequisites._add_to_process_path") as process_path,
    ):
        _add_to_user_path(cast(Runner, runner), Path("C:/Users/test/tool"))

    assert bool(runner.commands) is runs
    process_path.assert_called_once_with(Path("C:/Users/test/tool"))


def test_add_to_user_path_preserves_unexpanded_entries_and_is_idempotent() -> None:
    script = _add_to_user_path_command()[-1]

    assert "DoNotExpandEnvironmentNames" in script
    assert "ExpandString" in script
    assert "-ieq" in script
    assert "$dir = 'C:\\Users\\test\\tool'" in script
    assert "SendMessageTimeout" in _broadcast_script(script)


def test_add_to_user_path_does_not_wait_for_the_environment_broadcast() -> None:
    script = _add_to_user_path_command()[-1]

    assert "SendMessageTimeout" not in script
    assert "Start-Process powershell -NoNewWindow" in script
    assert "-Wait" not in script
    assert "'-NoProfile', '-NonInteractive'" in script


def test_add_to_user_path_skips_the_user_profile() -> None:
    assert _add_to_user_path_command()[:2] == ["powershell", "-NoProfile"]


def test_the_path_broadcast_type_is_not_named_after_its_method() -> None:
    script = _broadcast_script(_add_to_user_path_command()[-1])
    type_name = script.split("-MemberDefinition $sig -Name '", 1)[1].split("'", 1)[0]
    method = script.split("public static extern IntPtr ", 1)[1].split("(", 1)[0]
    assert method == "SendMessageTimeout"
    assert type_name != method


def test_ensure_wsl_tools_update_reinstalls_existing_user_local_tools() -> None:
    platform = make_platform(OperatingSystem.LINUX, PackageManager.APT)
    runner = SpyRunner()
    installed: list[str] = []
    with (
        mock.patch(
            "terminal_setup.prerequisites._is_user_local_command_available",
            return_value=True,
        ),
        mock.patch(
            "terminal_setup.prerequisites._command_available",
            return_value=True,
        ),
        mock.patch(
            "terminal_setup.prerequisites._install_user_local_tool",
            side_effect=lambda _runner, package, _platform, **_kwargs: (
                installed.append(package) or True
            ),
        ),
        mock.patch(
            "terminal_setup.prerequisites._install_release_tools",
            side_effect=lambda _runner, packages, **_kwargs: installed.extend(packages) or {},
        ),
        mock.patch("terminal_setup.prerequisites._reconcile_system_versions"),
    ):
        ensure_wsl_tools(cast(Runner, runner), platform, no_sudo=True, update=False)
        assert set(installed) == {"lazygit", *RELEASE_TOOLS}
        installed.clear()
        ensure_wsl_tools(cast(Runner, runner), platform, no_sudo=True, update=True)
    assert "fzf" in installed
    assert "jq" in installed
    assert len(installed) > 10


def _dpkg_state(installed: set[str], *, docker_command: bool = False):
    def dpkg(_runner: object, packages: list[str], *, wsl_distro: str | None) -> set[str]:
        del wsl_distro
        return installed & set(packages)

    def available(_runner: object, command: str, *, wsl_distro: str | None = None) -> bool:
        del wsl_distro
        return docker_command and command == "docker"

    return (
        mock.patch("terminal_setup.prerequisites._dpkg_installed", side_effect=dpkg),
        mock.patch("terminal_setup.prerequisites._command_available", side_effect=available),
    )


def test_missing_system_packages_on_a_fresh_image_include_podman_docker() -> None:
    dpkg, available = _dpkg_state(set())
    with dpkg, available:
        missing = missing_wsl_system_packages(cast(Runner, SpyRunner()), wsl_distro="Ubuntu")

    assert missing == [
        "zsh",
        "tmux",
        "tree",
        "podman",
        "bubblewrap",
        "socat",
        "libatomic1",
        "xz-utils",
        "podman-docker",
    ]


@pytest.mark.parametrize(
    ("installed", "docker_command"),
    [({"docker.io"}, False), ({"docker-ce-cli"}, False), (set(), True)],
)
def test_podman_docker_is_left_out_when_docker_is_present(
    installed: set[str], *, docker_command: bool
) -> None:
    dpkg, available = _dpkg_state(installed, docker_command=docker_command)
    with dpkg, available:
        missing = missing_wsl_system_packages(cast(Runner, SpyRunner()), wsl_distro="Ubuntu")

    assert "podman-docker" not in missing
    assert "podman" in missing


def test_one_probe_reads_every_system_package_and_the_docker_choice() -> None:
    class ListingRunner(SpyRunner):
        def run(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            del kwargs
            self.commands.append(command)
            names = ["zsh", "tmux", "tree", "podman", "bubblewrap", "socat", "libatomic1"]
            listed = "\n".join([*names, "xz-utils", "podman-docker", ""])
            return subprocess.CompletedProcess(args=command, returncode=0, stdout=listed)

    runner = ListingRunner()
    missing = missing_wsl_system_packages(cast(Runner, runner), wsl_distro="Ubuntu")

    assert missing == []
    assert len(runner.commands) == 1


def test_system_packages_command_installs_only_the_missing_packages_by_default() -> None:
    assert wsl_system_packages_command(["zsh", "podman"]) == (
        "sudo apt-get update && sudo apt-get install -y zsh podman"
    )


def test_system_packages_command_upgrades_the_distro_only_when_asked() -> None:
    assert wsl_system_packages_command(["zsh", "podman"], upgrade=True) == (
        "sudo apt-get update && sudo apt-get upgrade -y && sudo apt-get install -y zsh podman"
    )


def _run_system_packages(
    *, allow_sudo: bool, assume_yes: bool, answer: bool, tty: bool
) -> SpyRunner:
    runner = SpyRunner()
    runner.confirm = lambda _message: answer  # type: ignore[attr-defined]
    platform = make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
    dpkg, available = _dpkg_state({
        "zsh",
        "tmux",
        "tree",
        "podman",
        "bubblewrap",
        "libatomic1",
        "xz-utils",
        "docker.io",
    })
    with (
        dpkg,
        available,
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.prerequisites.sys.stdin.isatty", return_value=tty),
    ):
        ensure_wsl_system_packages(
            cast(Runner, runner), platform, allow_sudo=allow_sudo, assume_yes=assume_yes
        )
    return runner


def test_system_packages_run_after_the_user_agrees() -> None:
    runner = _run_system_packages(allow_sudo=True, assume_yes=False, answer=True, tty=True)

    assert runner.commands == [
        wsl_exec_command("Ubuntu", ["sh", "-c", wsl_system_packages_command(["socat"])])
    ]


@pytest.mark.parametrize(
    ("allow_sudo", "answer", "tty"),
    [(True, False, True), (True, True, False), (False, True, True)],
)
def test_system_packages_print_the_command_when_declined_or_not_allowed(
    *, allow_sudo: bool, answer: bool, tty: bool
) -> None:
    runner = _run_system_packages(allow_sudo=allow_sudo, assume_yes=False, answer=answer, tty=tty)

    assert runner.commands == []
    assert ("step", f"To add them, run this in WSL: {wsl_system_packages_command(['socat'])}") in (
        runner.reporter.messages
    )


def test_system_install_runs_the_packages_without_asking() -> None:
    runner = _run_system_packages(allow_sudo=True, assume_yes=True, answer=False, tty=False)

    assert len(runner.commands) == 1


def _wezterm_user_install(home: Path) -> Path:
    gui = home / "AppData" / "Local" / "Programs" / "WezTerm" / "wezterm-gui.exe"
    gui.parent.mkdir(parents=True)
    gui.write_text("")
    return gui


def test_ensure_wezterm_adds_the_user_install_to_the_start_menu(tmp_path: Path) -> None:
    gui = _wezterm_user_install(tmp_path)
    runner = SpyRunner()
    platform = replace(make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET), home=tmp_path)

    with mock.patch.object(runner, "which", create=True, return_value=str(gui)):
        prerequisites_module.ensure_wezterm(cast(Runner, runner), platform)

    command = runner.commands[-1]
    assert command[:2] == ["powershell", "-NoProfile"]
    assert "GetFolderPath('Programs')" in command[-1]
    assert "'WezTerm.lnk'" in command[-1]
    assert f"$shortcut.TargetPath = '{gui}'" in command[-1]


def test_ensure_wezterm_writes_no_shortcut_without_the_user_install(tmp_path: Path) -> None:
    runner = SpyRunner()
    platform = replace(make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET), home=tmp_path)

    with mock.patch.object(runner, "which", create=True, return_value="wezterm"):
        prerequisites_module.ensure_wezterm(cast(Runner, runner), platform)

    assert runner.commands == []


def test_wezterm_location_names_the_user_install(tmp_path: Path) -> None:
    gui = _wezterm_user_install(tmp_path)
    platform = replace(make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET), home=tmp_path)

    assert prerequisites_module.wezterm_location(cast(Runner, SpyRunner()), platform) == str(gui)


@pytest.mark.parametrize(
    ("manager", "command"),
    [
        (
            PackageManager.APT,
            "sudo apt-get install -y zsh tmux git curl wget gnupg xz-utils libatomic1 "
            "bubblewrap socat",
        ),
        (
            PackageManager.PACMAN,
            "sudo pacman -S --noconfirm zsh tmux git curl wget gnupg xz bubblewrap socat",
        ),
        (
            PackageManager.DNF,
            "sudo dnf install -y zsh tmux git curl wget gnupg2 xz libatomic bubblewrap socat",
        ),
    ],
)
def test_no_sudo_skips_the_shell_tools_and_prints_their_install_command(
    manager: PackageManager, command: str
) -> None:
    runner = SpyRunner()

    prerequisites_module.ensure_shell_tools(
        cast(Runner, runner), make_platform(OperatingSystem.LINUX, manager), no_sudo=True
    )

    assert runner.commands == []
    assert any(command in message for _, message in runner.reporter.messages)


def test_no_sudo_still_installs_the_shell_tools_with_homebrew() -> None:
    runner = SpyRunner()

    prerequisites_module.ensure_shell_tools(
        cast(Runner, runner),
        make_platform(OperatingSystem.MACOS, PackageManager.HOMEBREW),
        no_sudo=True,
    )

    assert _installed_packages(runner.commands, PackageManager.HOMEBREW) == [
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
    ]


@pytest.mark.parametrize("manager", [PackageManager.PACMAN, PackageManager.DNF])
def test_no_sudo_installs_wezterm_as_the_appimage_on_pacman_and_dnf(
    manager: PackageManager,
) -> None:
    runner = SpyRunner()

    with (
        mock.patch.object(runner, "which", create=True, return_value=None),
        mock.patch("terminal_setup.prerequisites._ensure_wezterm_appimage") as appimage,
    ):
        prerequisites_module.ensure_wezterm(
            cast(Runner, runner), make_platform(OperatingSystem.LINUX, manager), no_sudo=True
        )

    appimage.assert_called_once()
    assert runner.commands == []


def _herdr_commands(runner: SpyRunner) -> list[list[str]]:
    return [command for command in runner.commands if "herdrdev/herdr" in command]


def test_ensure_herdr_installs_the_linux_release_in_wsl_from_windows() -> None:
    runner = SpyRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        prerequisites_module.ensure_herdr(
            cast(Runner, runner), make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
        )

    [command] = _herdr_commands(runner)
    assert command[:5] == ["wsl", "-d", "Ubuntu", "--exec", "python3"]
    assert command[-1] == "herdr-linux-{arch}"


def test_ensure_herdr_installs_the_release_on_a_linux_host() -> None:
    runner = SpyRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        prerequisites_module.ensure_herdr(
            cast(Runner, runner), make_platform(OperatingSystem.LINUX, PackageManager.APT)
        )

    [command] = _herdr_commands(runner)
    assert command[0] == sys.executable
    assert "herdr" in command


def test_ensure_herdr_uses_homebrew_on_macos() -> None:
    runner = SpyRunner()

    prerequisites_module.ensure_herdr(
        cast(Runner, runner), make_platform(OperatingSystem.MACOS, PackageManager.HOMEBREW)
    )

    assert _installed_packages(runner.commands, PackageManager.HOMEBREW) == ["herdr"]
    assert _herdr_commands(runner) == []


def test_herdr_installed_asks_wsl_on_a_windows_run() -> None:
    runner = SpyRunner()

    with mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False):
        found = prerequisites_module.herdr_installed(
            cast(Runner, runner), make_platform(OperatingSystem.WINDOWS, PackageManager.WINGET)
        )

    assert found is True
    assert runner.commands[-1][:4] == ["wsl", "-d", "Ubuntu", "--exec"]
    assert ".local/bin/herdr" in runner.commands[-1][-1]
