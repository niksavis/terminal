from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest import mock

import pytest

from terminal_setup import progress
from terminal_setup.cli import build_parser, main, run_setup
from terminal_setup.configs import template_path
from terminal_setup.platform import (
    OperatingSystem,
    PackageManager,
    PlatformInfo,
    path_without_own_environment,
    windows_powershell_module_path,
)
from terminal_setup.runner import Runner


@pytest.fixture(autouse=True)
def _main_path_change_stays_in_the_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))


def test_own_environment_is_dropped_from_path() -> None:
    sep = os.pathsep
    path = sep.join(["/env/bin", "/home/dev/.local/bin", "/env/bin/", "/usr/bin"])

    kept = path_without_own_environment(path, "/env/bin/python", in_virtualenv=True)

    assert kept == sep.join(["/home/dev/.local/bin", "/usr/bin"])


def test_path_is_kept_outside_a_virtualenv() -> None:
    assert path_without_own_environment("/usr/bin", "/usr/bin/python3", in_virtualenv=False) == (
        "/usr/bin"
    )


def test_main_drops_its_own_environment_from_path(monkeypatch: pytest.MonkeyPatch) -> None:
    own = str(Path(sys.executable).parent)
    monkeypatch.setenv("PATH", os.pathsep.join([own, "/usr/bin"]))
    monkeypatch.setattr(sys, "prefix", "/env")
    monkeypatch.setattr(sys, "base_prefix", "/base")

    with mock.patch("terminal_setup.cli._dispatch", return_value=0):
        main([])

    assert own not in os.environ["PATH"].split(os.pathsep)


PS7_AND_51 = ";".join([
    r"C:\Users\dev\Documents\PowerShell\Modules",
    r"C:\Program Files\PowerShell\Modules",
    r"c:\program files\powershell\7\Modules",
    r"C:\Program Files\WindowsPowerShell\Modules",
    r"C:\WINDOWS\system32\WindowsPowerShell\v1.0\Modules",
    r"D:\team\modules",
])
WINDOWS_POWERSHELL_ONLY = ";".join([
    r"C:\Program Files\WindowsPowerShell\Modules",
    r"C:\WINDOWS\system32\WindowsPowerShell\v1.0\Modules",
    r"D:\team\modules",
])


def test_powershell_7_module_directories_are_dropped_and_the_rest_kept() -> None:
    assert windows_powershell_module_path(PS7_AND_51) == WINDOWS_POWERSHELL_ONLY


@pytest.mark.parametrize(
    ("host", "expected"), [("win32", WINDOWS_POWERSHELL_ONLY), ("linux", PS7_AND_51)]
)
def test_main_filters_the_module_path_only_on_windows(
    monkeypatch: pytest.MonkeyPatch, host: str, expected: str
) -> None:
    monkeypatch.setenv("PSMODULEPATH", PS7_AND_51)
    monkeypatch.setattr(sys, "platform", host)

    with mock.patch("terminal_setup.cli._dispatch", return_value=0):
        main([])

    assert os.environ["PSMODULEPATH"] == expected


def test_parser_dry_run_flag() -> None:
    parser = build_parser()
    args = parser.parse_args(["--dry-run"])
    assert args.dry_run is True


def test_parser_only_choices() -> None:
    parser = build_parser()
    for phase in ("config", "report", "status"):
        args = parser.parse_args(["--only", phase])
        assert args.only == phase
    assert parser.parse_args([]).only is None


def test_parser_only_rejects_invalid_phase() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--only", "bogus"])


def test_parser_skip_flags() -> None:
    parser = build_parser()
    args = parser.parse_args(["--skip-vscode", "--skip-starship", "--skip-claude"])
    assert args.skip_vscode is True
    assert args.skip_starship is True
    assert args.skip_claude is True


def test_parser_no_nerd_font_flag() -> None:
    parser = build_parser()
    args = parser.parse_args(["--no-nerd-font"])
    assert args.no_nerd_font is True


@pytest.mark.parametrize(
    ("arguments", "kept"),
    [
        (["--report"], "terminal-setup --only report"),
        (["--user-install"], "run: terminal-setup"),
        (["--only", "check"], "terminal-setup --only report"),
    ],
)
def test_a_removed_option_is_refused_by_name_with_the_kept_command(
    arguments: list[str], kept: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args(arguments)

    assert stopped.value.code == 2
    error = capsys.readouterr().err
    assert f"{' '.join(arguments)} was removed" in error
    assert kept in error


def test_parser_system_versions_choice() -> None:
    parser = build_parser()
    assert parser.parse_args(["--system-versions", "keep"]).system_versions == "keep"
    assert parser.parse_args(["--system-versions", "uninstall"]).system_versions == "uninstall"
    assert parser.parse_args([]).system_versions is None
    with pytest.raises(SystemExit):
        parser.parse_args(["--system-versions", "both"])


def test_parser_optional_terminal_cwd_flags() -> None:
    parser = build_parser()
    args = parser.parse_args([
        "--windows-terminal-cwd",
        "D:\\Workspace",
        "--wsl-terminal-cwd",
        "$HOME/workspace",
    ])
    assert args.windows_terminal_cwd == "D:\\Workspace"
    assert args.wsl_terminal_cwd == "$HOME/workspace"


def test_main_report_mode_runs_the_prerequisite_check() -> None:
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.run_check", return_value=0) as check,
        mock.patch("terminal_setup.cli.print_setup_report"),
    ):
        result = main(["--only", "report", "--dry-run"])
    assert result == 0
    check.assert_called_once()


def test_main_runs_wsl_setup_when_inside_wsl() -> None:
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=True),
        mock.patch("terminal_setup.cli.prerequisites.herdr_installed", return_value=False),
        mock.patch("terminal_setup.cli.platform.detect_platform") as mock_detect,
        mock.patch("terminal_setup.cli.run_check", return_value=0),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools") as mock_tools,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm"),
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_starship"),
        mock.patch("terminal_setup.cli.configs.deploy_all"),
    ):
        mock_detect.return_value = PlatformInfo(
            os=OperatingSystem.LINUX,
            package_manager=PackageManager.APT,
            is_wsl_available=True,
            is_wsl_default_debian_family=True,
            wsl_distribution="Ubuntu",
            shell="/bin/zsh",
            home=Path.home(),
            wezterm_config_dir=Path.home() / ".config" / "wezterm",
            vscode_settings_path=None,
        )
        result = main(["--dry-run"])
    assert result == 0
    mock_tools.assert_called_once()


def test_main_config_only_skips_prereq_check() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.APT,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )
    with (
        mock.patch("terminal_setup.cli.platform.detect_platform", return_value=fake_platform),
        mock.patch("terminal_setup.cli.run_check") as mock_check,
        mock.patch("terminal_setup.cli.run_setup", return_value=0) as mock_setup,
    ):
        result = main(["--only", "config"])

    assert result == 0
    mock_check.assert_not_called()
    assert mock_setup.call_args.kwargs["config_only"] is True


def test_run_setup_config_only_skips_package_installs() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.APT,
        is_wsl_available=True,
        is_wsl_default_debian_family=True,
        wsl_distribution="Ubuntu",
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=True),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools") as mock_tools,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras") as mock_extras,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm") as mock_wezterm,
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_node") as mock_node,
        mock.patch("terminal_setup.cli.prerequisites.ensure_starship") as mock_starship,
        mock.patch("terminal_setup.cli.configs.deploy_all") as mock_deploy,
    ):
        result = run_setup(
            fake_platform,
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=False,
            skip_claude=False,
            no_nerd_font=False,
            config_only=True,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )

    assert result == 0
    mock_tools.assert_not_called()
    mock_extras.assert_not_called()
    mock_wezterm.assert_not_called()
    mock_node.assert_not_called()
    mock_starship.assert_not_called()
    mock_deploy.assert_called_once()


def test_run_setup_on_a_windows_host_uses_no_sudo_for_wsl_tools() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.WINDOWS,
        package_manager=PackageManager.WINGET,
        is_wsl_available=True,
        is_wsl_default_debian_family=True,
        wsl_distribution="Ubuntu",
        shell="powershell",
        home=Path.home(),
        wezterm_config_dir=None,
        vscode_settings_path=None,
    )
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools") as mock_tools,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm") as mock_wezterm,
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_node"),
        mock.patch("terminal_setup.cli.configs.deploy_all"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl"),
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=False
        ),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native"),
    ):
        result = run_setup(
            fake_platform,
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )

    assert result == 0
    assert mock_tools.call_args.kwargs["no_sudo"] is True
    assert mock_wezterm.call_args.kwargs["no_sudo"] is True


@pytest.mark.parametrize("update", [False, True])
def test_a_plain_run_updates_owned_tools_and_only_update_upgrades_the_distro(
    update: bool,
) -> None:
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages") as mock_system,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm") as mock_wezterm,
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_node"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_starship") as mock_starship,
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=False
        ) as mock_batch,
        mock.patch("terminal_setup.cli.configs.deploy_all"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native"),
    ):
        result = run_setup(
            _windows_platform(),
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=False,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
            update=update,
        )

    assert result == 0
    assert mock_wezterm.call_args.kwargs["update"] is True
    assert not mock_starship.called
    assert mock_batch.call_args.kwargs == {"install_herdr": False, "starship": True}
    assert mock_system.call_args.kwargs["upgrade"] is update


def test_run_setup_ends_with_the_command_that_starts_wezterm_on_windows() -> None:
    runner = mock.Mock(failures=[])
    location = "C:\\Users\\test\\AppData\\Local\\Programs\\WezTerm\\wezterm-gui.exe"
    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.wezterm_location", return_value=location),
        mock.patch("terminal_setup.cli.configs.deploy_all"),
    ):
        result = run_setup(
            _windows_platform(),
            runner,
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=True,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )

    assert result == 0
    steps = [call.args[0] for call in runner.reporter.step.call_args_list]
    assert any(step.endswith(f"& '{location}'") for step in steps)


def _linux_platform(home: Path) -> PlatformInfo:
    return PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.UNKNOWN,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=home,
        wezterm_config_dir=None,
        vscode_settings_path=None,
    )


def _last_steps(
    platform_info: PlatformInfo,
    deploy: Callable[..., object],
    *,
    in_wsl: bool,
    config_only: bool = False,
    ending: int | type[BaseException] = 0,
) -> str:
    runner = mock.Mock(failures=["yq"] if ending == 1 else [], dry_run=False)
    with (
        mock.patch("terminal_setup.prerequisites.is_running_in_wsl", return_value=in_wsl),
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=in_wsl),
        mock.patch("terminal_setup.cli.prerequisites.wezterm_location", return_value=None),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools"),
        mock.patch("terminal_setup.cli.prerequisites.attempt"),
        mock.patch("terminal_setup.cli.prerequisites.herdr_installed", return_value=False),
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=False
        ),
        mock.patch("terminal_setup.cli._start_windows_tools"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.agents.installed_agents", return_value=()),
        mock.patch("terminal_setup.cli.verify_tools_run"),
        mock.patch("terminal_setup.cli.configs.deploy_all", side_effect=deploy),
        nullcontext() if isinstance(ending, int) else pytest.raises(ending),
    ):
        result = run_setup(
            platform_info,
            runner,
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=config_only,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )
        assert result == ending
    return "\n".join(call.args[0] for call in runner.reporter.step.call_args_list)


@pytest.mark.parametrize(
    ("before", "named"),
    [
        (None, True),
        ("alias mine=true\n", True),
        ("{template}alias mine=true\n", True),
        ('{template}[ -d "$HOME" ] && export PATH="$HOME/go/bin:$PATH"\n', True),
        ('{template}. "$HOME/.cargo/env"\n', True),
        ("{template}", False),
    ],
)
@pytest.mark.parametrize("ending", [0, 1])
@pytest.mark.parametrize("config_only", [False, True])
def test_the_end_in_wsl_names_a_new_shell_only_when_setup_wrote_a_new_zshrc(
    before: str | None, named: bool, config_only: bool, ending: int, tmp_path: Path
) -> None:
    template = template_path("zshrc").read_text(encoding="utf-8")
    zshrc = tmp_path / ".zshrc"
    if before is not None:
        zshrc.write_text(before.replace("{template}", template), encoding="utf-8")

    steps = _last_steps(
        _linux_platform(tmp_path),
        lambda *_args, **_kwargs: zshrc.write_text(template, encoding="utf-8"),
        in_wsl=True,
        config_only=config_only,
        ending=ending,
    )

    assert steps.count("Open a new shell to load the new ~/.zshrc") == int(named)
    assert ("WSL needs no restart" in steps) is named
    assert ("PATH" in steps) is named
    assert "Restart your" not in steps
    assert "Reload your shell" not in steps
    assert ("The Windows host was not changed." in steps) is (not config_only and ending == 0)


@pytest.mark.parametrize(
    ("before", "after", "named"),
    [
        (["C:\\a"], ["C:\\a"], False),
        (["C:\\a"], ["C:\\a", "C:\\b"], True),
        (None, ["C:\\a"], True),
        (None, None, True),
    ],
)
@pytest.mark.parametrize("scope", ["_user_path_entries", "_machine_path_entries"])
@pytest.mark.parametrize("ending", [0, 1])
def test_the_end_on_windows_names_the_path_only_when_setup_changed_it(
    ending: int,
    scope: str,
    before: list[str] | None,
    after: list[str] | None,
    named: bool,
) -> None:
    entries = {"_user_path_entries": ["C:\\u"], "_machine_path_entries": ["C:\\m"], scope: before}

    def deploy(*_args: object, **_kwargs: object) -> None:
        entries[scope] = after

    with (
        mock.patch(
            "terminal_setup.prerequisites._user_path_entries",
            side_effect=lambda: entries["_user_path_entries"],
        ),
        mock.patch(
            "terminal_setup.prerequisites._machine_path_entries",
            create=True,
            side_effect=lambda: entries["_machine_path_entries"],
        ),
    ):
        steps = _last_steps(_windows_platform(), deploy, in_wsl=False, ending=ending)

    assert ("Restart your terminal for the updated PATH to take effect." in steps) is named


@pytest.mark.parametrize("stops_with", [subprocess.CalledProcessError, KeyboardInterrupt])
def test_a_run_in_wsl_that_stops_after_a_new_zshrc_still_names_a_new_shell(
    stops_with: type[BaseException], tmp_path: Path
) -> None:
    def deploy(*_args: object, **_kwargs: object) -> None:
        (tmp_path / ".zshrc").write_text("new\n", encoding="utf-8")
        if stops_with is subprocess.CalledProcessError:
            raise subprocess.CalledProcessError(1, ["chsh"])
        raise stops_with

    steps = _last_steps(_linux_platform(tmp_path), deploy, in_wsl=True, ending=stops_with)

    assert steps.count("Open a new shell to load the new ~/.zshrc") == 1
    assert "WSL needs no restart" in steps


@pytest.mark.skipif(sys.platform == "win32", reason="chmod does not stop a read on Windows")
def test_an_unreadable_zshrc_does_not_stop_a_run_in_wsl(tmp_path: Path) -> None:
    zshrc = tmp_path / ".zshrc"
    zshrc.write_text("alias mine=true\n", encoding="utf-8")
    zshrc.chmod(0)

    steps = _last_steps(_linux_platform(tmp_path), lambda *_args, **_kwargs: None, in_wsl=True)

    assert "Open a new shell" not in steps


@pytest.mark.parametrize("herdr", [False, True])
def test_run_setup_installs_herdr_only_when_asked(herdr: bool) -> None:
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm"),
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_node"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_starship"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_herdr") as mock_herdr,
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=herdr
        ) as mock_batch,
        mock.patch("terminal_setup.cli.agents.ensure_herdr_integrations") as mock_integrations,
        mock.patch("terminal_setup.cli.prerequisites.herdr_installed", return_value=False),
        mock.patch("terminal_setup.cli.configs.deploy_all") as mock_deploy,
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native"),
    ):
        result = run_setup(
            _windows_platform(),
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            herdr=herdr,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
            selected_agents=("claude",),
        )

    assert result == 0
    assert not mock_herdr.called
    assert mock_batch.call_args.kwargs == {"install_herdr": herdr, "starship": False}
    assert mock_integrations.called is herdr
    if herdr:
        assert mock_integrations.call_args.args[2] == ("claude",)
    assert mock_deploy.call_args.kwargs["herdr"] is herdr


def _plain_windows_run(**patches: object) -> dict[str, mock.Mock]:
    names = {
        "ensure_herdr": "terminal_setup.cli.prerequisites.ensure_herdr",
        "batch": "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship",
        "integrations": "terminal_setup.cli.agents.ensure_herdr_integrations",
        "deploy_agents": "terminal_setup.cli.agents.deploy_agents_command",
    }
    fixed = [
        "terminal_setup.cli.prerequisites.ensure_wsl_tools",
        "terminal_setup.cli.prerequisites.ensure_wsl_system_packages",
        "terminal_setup.cli.prerequisites.ensure_wsl_cli_extras",
        "terminal_setup.cli.prerequisites.ensure_wezterm",
        "terminal_setup.cli.windows_tools.ensure_windows_tools",
        "terminal_setup.cli.prerequisites.ensure_python",
        "terminal_setup.cli.prerequisites.ensure_uv_windows",
        "terminal_setup.cli.agents.ensure_agents",
        "terminal_setup.cli.prerequisites.ensure_node",
        "terminal_setup.cli.prerequisites.ensure_starship",
        "terminal_setup.cli.configs.deploy_all",
        "terminal_setup.cli.configs.install_img_zoom_wsl",
        "terminal_setup.cli.configs.install_img_zoom_native",
        "terminal_setup.cli.terminal_command.deploy_terminal_command",
    ]
    with ExitStack() as stack:
        stack.enter_context(mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False))
        for target in fixed:
            stack.enter_context(mock.patch(target))
        for target, value in patches.items():
            stack.enter_context(mock.patch(target, return_value=value))
        mocks = {key: stack.enter_context(mock.patch(path)) for key, path in names.items()}
        mocks["batch"].return_value = patches.get(
            "terminal_setup.cli.prerequisites.herdr_installed", False
        )
        run_setup(
            _windows_platform(),
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )
    return mocks


def test_a_plain_run_updates_an_installed_herdr_without_the_option() -> None:
    mocks = _plain_windows_run(**{
        "terminal_setup.cli.prerequisites.herdr_installed": True,
        "terminal_setup.cli.agents.installed_agents": (),
    })

    assert not mocks["ensure_herdr"].called
    assert mocks["batch"].call_args.kwargs == {"install_herdr": False, "starship": False}
    assert not mocks["integrations"].called


def test_a_plain_run_deploys_the_agents_command_when_an_agent_is_installed() -> None:
    mocks = _plain_windows_run(**{
        "terminal_setup.cli.prerequisites.herdr_installed": False,
        "terminal_setup.cli.agents.installed_agents": ("codex",),
    })

    assert mocks["deploy_agents"].called
    assert not mocks["ensure_herdr"].called
    assert mocks["batch"].called


def test_a_plain_run_without_agents_or_herdr_installs_neither() -> None:
    mocks = _plain_windows_run(**{
        "terminal_setup.cli.prerequisites.herdr_installed": False,
        "terminal_setup.cli.agents.installed_agents": (),
    })

    assert not mocks["deploy_agents"].called
    assert not mocks["ensure_herdr"].called


def _windows_platform() -> PlatformInfo:
    return PlatformInfo(
        os=OperatingSystem.WINDOWS,
        package_manager=PackageManager.WINGET,
        is_wsl_available=True,
        is_wsl_default_debian_family=True,
        wsl_distribution="Ubuntu",
        shell="powershell",
        home=Path.home(),
        wezterm_config_dir=None,
        vscode_settings_path=None,
    )


def _run_setup_install_mode(
    fake_platform: PlatformInfo, *, system_install: bool, no_sudo: bool
) -> tuple[mock.Mock, mock.Mock, mock.Mock, mock.Mock]:
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools") as mock_tools,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_shell_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_host_cli_extras") as mock_extras,
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm"),
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl") as mock_zoom_wsl,
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native") as mock_zoom_native,
        mock.patch("terminal_setup.cli.prerequisites.ensure_node"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_starship"),
        mock.patch("terminal_setup.cli.configs.deploy_all"),
        mock.patch("terminal_setup.cli.configs.install_vscode_wsl_extension"),
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=False
        ),
        mock.patch("terminal_setup.cli.configs.configure_vscode_terminal"),
    ):
        result = run_setup(
            fake_platform,
            mock.Mock(failures=[]),
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=system_install,
            no_sudo=no_sudo,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )
    assert result == 0
    return mock_tools, mock_extras, mock_zoom_wsl, mock_zoom_native


def test_parser_system_install_flag() -> None:
    parser = build_parser()
    assert parser.parse_args(["--system-install"]).system_install is True
    assert parser.parse_args([]).system_install is False


def test_run_setup_default_is_user_local_on_windows() -> None:
    mock_tools, *_ = _run_setup_install_mode(
        _windows_platform(), system_install=False, no_sudo=False
    )
    assert mock_tools.call_args.kwargs["no_sudo"] is True


def test_run_setup_system_install_uses_sudo_on_windows() -> None:
    mock_tools, *_ = _run_setup_install_mode(
        _windows_platform(), system_install=True, no_sudo=False
    )
    assert mock_tools.call_args.kwargs["no_sudo"] is False


def test_run_setup_native_linux_default_uses_package_manager() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.APT,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )
    _, mock_extras, *_ = _run_setup_install_mode(fake_platform, system_install=False, no_sudo=False)
    assert mock_extras.call_args.kwargs["no_sudo"] is False


def test_main_report_mode_skips_setup_actions() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.APT,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )
    with (
        mock.patch("terminal_setup.cli.platform.detect_platform", return_value=fake_platform),
        mock.patch("terminal_setup.cli.run_check", return_value=0) as mock_check,
        mock.patch("terminal_setup.cli.print_setup_report") as mock_report,
        mock.patch("terminal_setup.cli.run_setup") as mock_setup,
    ):
        result = main(["--only", "report"])

    assert result == 0
    mock_check.assert_called_once()
    mock_report.assert_called_once()
    mock_setup.assert_not_called()


def test_main_surfaces_child_stderr_on_failure() -> None:
    error = subprocess.CalledProcessError(
        returncode=2, cmd=["wsl", "cp"], output="", stderr="cp: permission denied"
    )
    with (
        mock.patch("terminal_setup.cli._dispatch", side_effect=error),
        mock.patch("sys.stderr"),
        mock.patch("sys.stdout"),
    ):
        status = main([])
    assert status == 1


def test_main_reports_clean_error_for_value_errors() -> None:
    with (
        mock.patch("terminal_setup.cli._dispatch", side_effect=ValueError("bad value")),
        mock.patch("sys.stderr"),
        mock.patch("sys.stdout"),
    ):
        status = main([])
    assert status == 1


def test_run_setup_on_windows_installs_img_zoom_in_wsl_and_natively() -> None:
    _, _, zoom_wsl, zoom_native = _run_setup_install_mode(
        _windows_platform(), system_install=False, no_sudo=False
    )
    zoom_wsl.assert_called_once()
    zoom_native.assert_called_once()


def test_run_setup_on_linux_installs_img_zoom_natively_only() -> None:
    fake_platform = PlatformInfo(
        os=OperatingSystem.LINUX,
        package_manager=PackageManager.APT,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution=None,
        shell="/bin/zsh",
        home=Path.home(),
        wezterm_config_dir=Path.home() / ".config" / "wezterm",
        vscode_settings_path=None,
    )
    _, _, zoom_wsl, zoom_native = _run_setup_install_mode(
        fake_platform, system_install=False, no_sudo=False
    )
    zoom_wsl.assert_not_called()
    zoom_native.assert_called_once()


@pytest.mark.parametrize(("changed", "runs"), [(False, False), (True, True)])
def test_setup_skips_the_run_checks_when_nothing_changed(
    tmp_path: Path, changed: bool, runs: bool
) -> None:
    reporter = progress.PhasedReporter(progress.PlainDisplay(io.StringIO()), tmp_path / "log", 6)
    reporter.phase("Tools", "Windows")
    if changed:
        reporter.info("installed sd 1.1.0 into C:/x/sd.exe")
    runner = Runner(reporter=reporter)
    with (
        mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_system_packages"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_cli_extras"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_wezterm"),
        mock.patch("terminal_setup.cli.windows_tools.ensure_windows_tools"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_python"),
        mock.patch("terminal_setup.cli.prerequisites.ensure_uv_windows"),
        mock.patch("terminal_setup.cli.agents.ensure_agents"),
        mock.patch("terminal_setup.cli.agents.report_daemon_lag"),
        mock.patch("terminal_setup.cli.agents.installed_agents", return_value=()),
        mock.patch("terminal_setup.cli.terminal_command.deploy_terminal_command"),
        mock.patch("terminal_setup.cli.terminal_command.deploy_trun_command"),
        mock.patch("terminal_setup.cli.prerequisites.herdr_installed", return_value=False),
        mock.patch("terminal_setup.cli.prerequisites.ensure_node"),
        mock.patch("terminal_setup.cli.prerequisites.wezterm_location", return_value=None),
        mock.patch(
            "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship", return_value=False
        ),
        mock.patch("terminal_setup.cli.configs.deploy_all"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_wsl"),
        mock.patch("terminal_setup.cli.configs.install_img_zoom_native"),
        mock.patch("terminal_setup.cli.verify_tools_run") as checks,
    ):
        run_setup(
            _windows_platform(),
            runner,
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )

    assert checks.called is runs


_WINDOWS_HOST_PATCHES = (
    "terminal_setup.cli.prerequisites.ensure_wsl_system_packages",
    "terminal_setup.cli.prerequisites.ensure_wsl_cli_extras",
    "terminal_setup.cli.prerequisites.ensure_wezterm",
    "terminal_setup.cli.prerequisites.ensure_python",
    "terminal_setup.cli.prerequisites.ensure_uv_windows",
    "terminal_setup.cli.agents.ensure_agents",
    "terminal_setup.cli.agents.report_daemon_lag",
    "terminal_setup.cli.terminal_command.deploy_terminal_command",
    "terminal_setup.cli.terminal_command.deploy_trun_command",
    "terminal_setup.cli.prerequisites.ensure_node",
    "terminal_setup.cli.configs.deploy_all",
    "terminal_setup.cli.configs.install_img_zoom_wsl",
    "terminal_setup.cli.configs.install_img_zoom_native",
    "terminal_setup.cli.verify_tools_run",
)


def _run_windows_host_setup(
    tmp_path: Path,
    *,
    unattended: bool,
    wsl_tools: object,
    windows_tools: object,
) -> str:
    stream = io.StringIO()
    reporter = progress.PhasedReporter(progress.PlainDisplay(stream), tmp_path / "log", 6)
    runner = Runner(reporter=reporter, unattended=unattended)
    with ExitStack() as stack:
        for target in _WINDOWS_HOST_PATCHES:
            stack.enter_context(mock.patch(target))
        stack.enter_context(mock.patch("terminal_setup.cli.is_running_in_wsl", return_value=False))
        stack.enter_context(
            mock.patch("terminal_setup.cli.agents.installed_agents", return_value=())
        )
        stack.enter_context(
            mock.patch("terminal_setup.cli.prerequisites.herdr_installed", return_value=False)
        )
        stack.enter_context(
            mock.patch("terminal_setup.cli.prerequisites.wezterm_location", return_value=None)
        )
        stack.enter_context(
            mock.patch(
                "terminal_setup.cli.prerequisites.ensure_wsl_herdr_and_starship",
                return_value=False,
            )
        )
        stack.enter_context(
            mock.patch("terminal_setup.cli.prerequisites.ensure_wsl_tools", side_effect=wsl_tools)
        )
        stack.enter_context(
            mock.patch(
                "terminal_setup.cli.windows_tools.ensure_windows_tools", side_effect=windows_tools
            )
        )
        run_setup(
            _windows_platform(),
            runner,
            skip_vscode=True,
            skip_starship=True,
            skip_claude=True,
            no_nerd_font=False,
            config_only=False,
            system_install=False,
            no_sudo=False,
            uninstall_system_versions=False,
            keep_system_versions=False,
            windows_terminal_cwd=None,
            wsl_terminal_cwd=None,
        )
    reporter.finish()
    return stream.getvalue()


def test_an_unattended_windows_host_runs_both_tool_phases_at_the_same_time(
    tmp_path: Path,
) -> None:
    meet = threading.Barrier(2, timeout=5)

    def wsl_tools(runner: Runner, *_args: object, **_kwargs: object) -> None:
        meet.wait()
        runner.reporter.info("installed sd 1.1.0 into /home/u/.local/bin/sd")

    def windows_tools(runner: Runner, *_args: object, **_kwargs: object) -> None:
        meet.wait()
        runner.reporter.info("installed rg 16.0.0 into C:/x/rg.exe")

    text = _run_windows_host_setup(
        tmp_path, unattended=True, wsl_tools=wsl_tools, windows_tools=windows_tools
    )

    lines = text.splitlines()
    assert any(line.startswith("[1/6] WSL tools: 1 updated (sd 1.1.0)") for line in lines)
    assert any(line.startswith("[2/6] Windows tools: 1 updated (rg 16.0.0)") for line in lines)


def test_an_attended_windows_host_runs_the_tool_phases_one_after_another(
    tmp_path: Path,
) -> None:
    order: list[str] = []

    def wsl_tools(*_args: object, **_kwargs: object) -> None:
        order.append("wsl")

    def windows_tools(*_args: object, **_kwargs: object) -> None:
        order.append("windows")

    _run_windows_host_setup(
        tmp_path, unattended=False, wsl_tools=wsl_tools, windows_tools=windows_tools
    )

    assert order == ["wsl", "windows"]


def test_a_failure_on_the_windows_side_reaches_the_caller(tmp_path: Path) -> None:
    def windows_tools(*_args: object, **_kwargs: object) -> None:
        raise ValueError("unexpected")

    with pytest.raises(ValueError, match="unexpected"):
        _run_windows_host_setup(
            tmp_path, unattended=True, wsl_tools=None, windows_tools=windows_tools
        )


def test_a_wsl_failure_waits_for_the_windows_side_and_keeps_its_messages(tmp_path: Path) -> None:
    def wsl_tools(*_args: object, **_kwargs: object) -> None:
        raise ValueError("wsl broke")

    def windows_tools(runner: Runner, *_args: object, **_kwargs: object) -> None:
        runner.reporter.info("installed rg 16.0.0 into C:/x/rg.exe")

    with pytest.raises(ValueError, match="wsl broke"):
        _run_windows_host_setup(
            tmp_path, unattended=True, wsl_tools=wsl_tools, windows_tools=windows_tools
        )

    assert "installed rg 16.0.0" in (tmp_path / "log").read_text(encoding="utf-8")
