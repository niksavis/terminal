from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, cast

import pytest

import terminal_setup.configs as configs_module
from terminal_setup import cli, harness
from terminal_setup.configs import (
    _STARSHIP_BLOCK_MARKER,
    BACKUP_SUFFIX,
    CHEAT_SHEET_PATH,
    CLI_TOOLS_SKILL,
    GENERATED_SKILL_MARKER,
    IMG_ZOOM_SOURCE,
    TEMPLATE_DIR,
    _append_guarded_block,
    _claude_skill_wsl_install_script,
    _cli_tools_wsl_script,
    _configure_git_bash_starship,
    _configure_pwsh_starship,
    _img_zoom_install_script,
    _to_wsl_path,
    cli_tools_bundle,
    configure_vscode_terminal,
    deploy_all,
    deploy_claude_attribution,
    deploy_claude_cli_tools_skills,
    deploy_claude_img_zoom_skill,
    deploy_claude_statusline,
    deploy_micro_config,
    deploy_starship_config,
    deploy_tmux_config,
    deploy_wezterm_config,
    deploy_windows_shell_prompts,
    deploy_wsl_configs,
    deploy_zsh_config,
    install_img_zoom_native,
    install_img_zoom_wsl,
    install_vscode_wsl_extension,
    template_path,
)
from terminal_setup.platform import OperatingSystem, PackageManager, PlatformInfo, wsl_exec_command
from terminal_setup.prerequisites import attempt
from terminal_setup.runner import ConsoleReporter, Runner


class RecordingReporter:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.commands: list[list[str]] = []

    def info(self, message: str) -> None:
        self.messages.append(message)

    def warn(self, message: str) -> None:
        self.messages.append(message)

    def error(self, message: str) -> None:
        self.messages.append(message)

    def success(self, message: str) -> None:
        self.messages.append(message)

    def step(self, message: str) -> None:
        self.messages.append(message)

    def prompt(self, message: str) -> None:
        self.messages.append(message)

    def command(self, command: list[str], label: str | None = None) -> None:
        del label
        self.commands.append(command)

    def confirm(self, message: str) -> bool:
        del message
        return False


def make_platform(
    os: OperatingSystem,
    home: Path,
    package_manager: PackageManager = PackageManager.UNKNOWN,
) -> PlatformInfo:
    return PlatformInfo(
        os=os,
        package_manager=package_manager,
        is_wsl_available=False,
        is_wsl_default_debian_family=False,
        wsl_distribution="Ubuntu" if os == OperatingSystem.WINDOWS else None,
        shell="/bin/zsh",
        home=home,
        wezterm_config_dir=home / ".config" / "wezterm",
        vscode_settings_path=home / "settings.json",
    )


def test_template_path_points_to_existing_files() -> None:
    for name in ["wezterm.lua", "tmux.conf", "zshrc", "starship.toml", "micro-settings.json"]:
        assert template_path(name).exists(), f"template {name} is missing"


def test_zsh_deploy_preserves_zshenv_and_initializes_completions_once(tmp_path: Path) -> None:
    original = '. "$HOME/.cargo/env"\n'
    (tmp_path / ".zshenv").write_text(original, encoding="utf-8")
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False, reporter=RecordingReporter())

    deploy_zsh_config(runner, platform)
    deploy_zsh_config(runner, platform)

    content = (tmp_path / ".zshenv").read_text(encoding="utf-8")
    assert content.startswith(original)
    assert content.count("skip_global_compinit=1") == 1


@pytest.mark.parametrize("in_wsl", [False, True])
def test_starship_deploy_selects_native_git_and_bridges_only_wsl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, in_wsl: bool
) -> None:
    monkeypatch.setattr(configs_module, "is_running_in_wsl", lambda: in_wsl)
    bridge = "/mnt/c/Program Files/starship/bin/starship.exe"
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda name: bridge if name == "starship.exe" else None)
    platform = make_platform(OperatingSystem.LINUX if in_wsl else OperatingSystem.WINDOWS, tmp_path)

    deploy_starship_config(runner, platform)
    deploy_starship_config(runner, platform)

    settings = tomllib.loads((tmp_path / ".config/starship.toml").read_text(encoding="utf-8"))
    assert settings["git_status"]["use_git_executable"] is True
    assert settings["git_status"].get("windows_starship") == (bridge if in_wsl else None)
    assert not list(tmp_path.rglob(f"*{BACKUP_SUFFIX}"))


def test_starship_deploy_without_windows_binary_keeps_linux_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(configs_module, "is_running_in_wsl", lambda: True)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda _name: None)

    deploy_starship_config(runner, make_platform(OperatingSystem.LINUX, tmp_path))

    settings = tomllib.loads((tmp_path / ".config/starship.toml").read_text(encoding="utf-8"))
    assert "windows_starship" not in settings["git_status"]
    assert settings["git_status"]["use_git_executable"] is True


@pytest.mark.parametrize("in_wsl", [False, True])
def test_starship_redeploy_preserves_local_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, in_wsl: bool
) -> None:
    monkeypatch.setattr(configs_module, "is_running_in_wsl", lambda: in_wsl)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda _name: None)
    local = tmp_path / ".config/starship.local.toml"
    local.parent.mkdir()
    personal = (
        "[git_status]\nuse_git_executable = false\n"
        '[palettes.tokyonight_night]\nblue = "#88CCEE"\n'
        '[custom.example]\ncommand = "printf \\"hello\\""\n'
        "when = true\n"
        '[kubernetes]\ndetect_files = ["local-k8s.yaml"]\n'
    )
    local.write_text(personal, encoding="utf-8")
    platform = make_platform(OperatingSystem.LINUX, tmp_path)

    deploy_starship_config(runner, platform)
    deploy_starship_config(runner, platform)

    settings = tomllib.loads((tmp_path / ".config/starship.toml").read_text(encoding="utf-8"))
    assert settings["git_status"]["use_git_executable"] is False
    assert settings["git_status"]["modified"] == "!"
    assert settings["palettes"]["tokyonight_night"]["blue"] == "#88CCEE"
    assert settings["palettes"]["tokyonight_night"]["red"] == "#f7768e"
    assert settings["custom"]["example"]["command"] == 'printf "hello"'
    assert settings["kubernetes"]["detect_files"] == ["local-k8s.yaml"]
    assert "helm" in settings["kubernetes"]["detect_folders"]
    assert local.read_text(encoding="utf-8") == personal
    assert not list(tmp_path.rglob(f"*{BACKUP_SUFFIX}"))


@pytest.mark.skipif(shutil.which("wezterm") is None, reason="requires WezTerm")
def test_wezterm_redeploy_loads_local_preferences_after_defaults(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    assert platform.wezterm_config_dir is not None
    platform.wezterm_config_dir.mkdir(parents=True)
    local = platform.wezterm_config_dir / "wezterm-local.lua"
    personal = (
        "return function(config)\n"
        "  config.max_fps = 45\n"
        '  config.colors.background = "#010203"\n'
        "  config.text_background_opacity = 0.55\n"
        "end\n"
    )
    local.write_text(personal, encoding="utf-8")
    runner = Runner(dry_run=False, reporter=RecordingReporter())

    deploy_wezterm_config(runner, platform)
    deploy_wezterm_config(runner, platform)

    assert local.read_text(encoding="utf-8") == personal
    config = platform.wezterm_config_dir / "wezterm.lua"
    content = config.read_text(encoding="utf-8")
    probe = (
        'assert(config.max_fps == 45, "local fps must win")\n'
        'assert(config.colors.background == "#010203", "local color must win")\n'
        'assert(config.text_background_opacity == 0.55, "local opacity must win")\n'
        'wezterm.log_info("TERMINAL_LOCAL_OVERRIDE_PASS")\nreturn config'
    )
    config.write_text(content.replace("return config", probe), encoding="utf-8")
    result = subprocess.run(
        ["wezterm", "--config-file", str(config), "show-keys", "--lua"],
        env=dict(os.environ, WEZTERM_LOG="info"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    assert "TERMINAL_LOCAL_OVERRIDE_PASS" in result.stdout + result.stderr


@pytest.mark.skipif(shutil.which("wezterm") is None, reason="requires WezTerm")
def test_local_tokyo_night_preset_preserves_renderer_and_readable_roles(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    deploy_wezterm_config(runner, platform)
    assert platform.wezterm_config_dir is not None
    local = platform.wezterm_config_dir / "wezterm-local.lua"
    shutil.copy2(template_path("wezterm-local-tokyo-night.lua"), local)
    config = platform.wezterm_config_dir / "wezterm.lua"
    content = config.read_text(encoding="utf-8")
    probe = (
        'assert(config.enable_kitty_graphics == false, "keep image workaround")\n'
        'assert(config.max_fps == 30, "keep conservative refresh default")\n'
        'assert(config.window_background_opacity == 1.0, "keep opaque window")\n'
        'assert(config.text_background_opacity == 0.2, "soften application fills")\n'
        'wezterm.log_info("TOKYO_NIGHT_PALETTE:" .. wezterm.json_encode(config.colors))\n'
        "return config"
    )
    config.write_text(content.replace("return config", probe), encoding="utf-8")
    result = subprocess.run(
        ["wezterm", "--config-file", str(config), "show-keys", "--lua"],
        env=dict(os.environ, WEZTERM_LOG="info"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    match = re.search(r"TOKYO_NIGHT_PALETTE:(\{.*\})", result.stdout + result.stderr)
    assert match is not None
    colors = json.loads(match.group(1))
    foreground = colors["foreground"].removeprefix("#")
    background = colors["background"].removeprefix("#")
    muted = colors["brights"][0].removeprefix("#")
    assert _contrast(foreground, background) >= 11
    assert _contrast(foreground, muted) >= 4.5
    assert _contrast(muted, background) >= 2.5
    for color in colors["ansi"][1:] + colors["brights"][1:]:
        assert _contrast(color.removeprefix("#"), background) >= 4.5


@pytest.mark.parametrize("bridge_enabled", [False, True])
def test_prompt_helper_preserves_user_settings_and_handles_windows_paths(
    tmp_path: Path, bridge_enabled: bool
) -> None:
    home = tmp_path / "user's home"
    home.mkdir()
    original = '. "$HOME/.cargo/env"\n'
    (home / ".zshenv").write_text(original, encoding="utf-8")
    tools = (
        tmp_path / 'tools with "quotes"' if sys.platform != "win32" else tmp_path / "tools space"
    )
    tools.mkdir()
    bridge = tools / "starship.exe"
    bridge.write_text("", encoding="utf-8")
    bridge.chmod(0o755)
    helper = Path(configs_module.__file__).with_name("prompt_config.py")
    command = [
        sys.executable,
        str(helper),
        "--home",
        str(home),
        "--zsh",
        "--starship-template",
        str(template_path("starship.toml")),
    ]
    if bridge_enabled:
        command.append("--wsl")
    for _ in range(2):
        subprocess.run(
            command,
            env=dict(os.environ, PATH=str(tools)),
            capture_output=True,
            text=True,
            check=True,
        )

    settings = tomllib.loads((home / ".config/starship.toml").read_text(encoding="utf-8"))
    assert settings["git_status"].get("windows_starship") == (
        str(bridge) if bridge_enabled else None
    )
    assert (home / ".zshenv").read_text(encoding="utf-8") == original + "skip_global_compinit=1\n"
    assert (home / ".zshenv.terminal-setup.bak").read_text(encoding="utf-8") == original
    assert not (home / ".config/starship.toml.terminal-setup.bak").exists()


def test_starship_git_status_symbols_escape_the_dollar_sign() -> None:
    template = tomllib.loads(template_path("starship.toml").read_text(encoding="utf-8"))
    git_status = template["git_status"]
    symbols = {
        key: value
        for key, value in git_status.items()
        if isinstance(value, str) and key not in {"format", "style"}
    }
    unescaped = {key: value for key, value in symbols.items() if re.search(r"(?<!\\)\$", value)}
    assert "stashed" in symbols
    assert unescaped == {}


def test_template_dir_exists() -> None:
    assert TEMPLATE_DIR.is_dir()
    assert len(list(TEMPLATE_DIR.iterdir())) >= 5


def test_cheat_sheet_exists() -> None:
    assert CHEAT_SHEET_PATH.exists(), "terminal-cheat-sheet.md should exist in repo root"


def test_deploy_wezterm_config(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    deploy_wezterm_config(runner, platform)

    assert platform.wezterm_config_dir is not None
    destination = platform.wezterm_config_dir / "wezterm.lua"
    assert destination.exists()
    content = destination.read_text(encoding="utf-8")
    assert "WezTerm" in content
    assert "__WSL_START_DIR__" not in content


@pytest.mark.parametrize(
    "operating_system",
    [OperatingSystem.WINDOWS, OperatingSystem.LINUX, OperatingSystem.MACOS],
)
def test_deployed_wezterm_bright_black_keeps_box_text_and_hint_text_readable(
    tmp_path: Path, operating_system: OperatingSystem
) -> None:
    palette = _deployed_wezterm_palette(tmp_path, operating_system)
    bright_black = palette["brights"][0]

    assert _contrast(palette["foreground"][0], bright_black) >= 4.5
    assert _contrast(bright_black, palette["background"][0]) >= 2.5


@pytest.mark.parametrize(
    "operating_system",
    [OperatingSystem.WINDOWS, OperatingSystem.LINUX, OperatingSystem.MACOS],
)
def test_deployed_wezterm_color_slots_are_readable_as_text(
    tmp_path: Path, operating_system: OperatingSystem
) -> None:
    palette = _deployed_wezterm_palette(tmp_path, operating_system)
    text_slots = palette["ansi"][1:] + palette["brights"][1:]

    assert len(text_slots) == 14
    assert all(_contrast(slot, palette["background"][0]) >= 4.5 for slot in text_slots)


def _deployed_wezterm_palette(
    tmp_path: Path, operating_system: OperatingSystem
) -> dict[str, list[str]]:
    platform = make_platform(operating_system, tmp_path)
    deploy_wezterm_config(Runner(dry_run=False), platform)
    assert platform.wezterm_config_dir is not None
    content = (platform.wezterm_config_dir / "wezterm.lua").read_text(encoding="utf-8")
    palette: dict[str, list[str]] = {}
    for name, pattern, count in (
        ("foreground", r'\n  foreground = ("#[0-9A-Fa-f]{6}")', 1),
        ("background", r'\n  background = ("#[0-9A-Fa-f]{6}")', 1),
        ("ansi", r"\n  ansi = \{([^}]*)\}", 8),
        ("brights", r"\n  brights = \{([^}]*)\}", 8),
    ):
        match = re.search(pattern, content)
        assert match is not None
        palette[name] = re.findall(r'"#([0-9A-Fa-f]{6})"', match.group(1))
        assert len(palette[name]) == count
    return palette


def _luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return sum(
        channel * weight for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
    )


def _contrast(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize(
    ("os", "label"), [(OperatingSystem.WINDOWS, "herdr (WSL)"), (OperatingSystem.LINUX, "herdr")]
)
def test_the_wezterm_launch_menu_offers_herdr_only_when_it_is_installed(
    tmp_path: Path, os: OperatingSystem, label: str
) -> None:
    platform = make_platform(os, tmp_path)
    assert platform.wezterm_config_dir is not None
    destination = platform.wezterm_config_dir / "wezterm.lua"

    deploy_wezterm_config(Runner(dry_run=False), platform, herdr=True)
    with_herdr = destination.read_text(encoding="utf-8")
    deploy_wezterm_config(Runner(dry_run=False), platform)
    without_herdr = destination.read_text(encoding="utf-8")

    assert "local herdr_installed = true" in with_herdr
    assert f'label = "{label}"' in with_herdr
    assert "local herdr_installed = false" in without_herdr
    assert "__HERDR_INSTALLED__" not in with_herdr + without_herdr


@pytest.mark.parametrize(
    ("distro", "rendered"),
    [
        ("Debian", 'local wsl_default_distro = "Debian"'),
        ("Ubuntu-24.04", 'local wsl_default_distro = "Ubuntu-24.04"'),
        ('Deb"ian', 'local wsl_default_distro = ""'),
        ("Deb\\ian", 'local wsl_default_distro = ""'),
        (None, 'local wsl_default_distro = ""'),
    ],
)
def test_wezterm_prefers_the_default_wsl_distro_that_setup_found(
    tmp_path: Path, distro: str | None, rendered: str
) -> None:
    platform = dataclasses.replace(
        make_platform(OperatingSystem.WINDOWS, tmp_path), wsl_distribution=distro
    )
    assert platform.wezterm_config_dir is not None

    deploy_wezterm_config(Runner(dry_run=False), platform)

    content = (platform.wezterm_config_dir / "wezterm.lua").read_text(encoding="utf-8")
    assert rendered in content
    assert "__WSL_DEFAULT_DISTRO__" not in content


def test_deploy_wezterm_config_supports_optional_wsl_start_dir(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    deploy_wezterm_config(runner, platform, wsl_start_dir="$HOME/workspace")

    assert platform.wezterm_config_dir is not None
    destination = platform.wezterm_config_dir / "wezterm.lua"
    content = destination.read_text(encoding="utf-8")
    assert "$HOME/workspace" in content
    assert "__WSL_START_DIR__" not in content


def test_deploy_tmux_config(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    deploy_tmux_config(runner, platform)

    destination = tmp_path / ".tmux.conf"
    assert destination.exists()
    assert "tmux" in destination.read_text(encoding="utf-8")


def test_deploy_zsh_config(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    deploy_zsh_config(runner, platform)

    destination = tmp_path / ".zshrc"
    assert destination.exists()
    assert "HISTFILE" in destination.read_text(encoding="utf-8")


def _zsh_aliases(tmp_path: Path, script: str, *flags: str) -> set[str]:
    result = subprocess.run(
        ["zsh", "-f", *flags, "-c", f"{script}; alias"],
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    )
    return {line.split("=", 1)[0] for line in result.stdout.splitlines() if "=" in line}


def _zshrc_aliases(tmp_path: Path, *flags: str) -> set[str]:
    sourced = _zsh_aliases(tmp_path, f"source {str(template_path('zshrc'))!r}", *flags)
    return sourced - _zsh_aliases(tmp_path, "true", *flags)


@pytest.mark.skipif(shutil.which("zsh") is None, reason="needs zsh")
def test_zshrc_defines_no_aliases_in_a_non_interactive_shell(tmp_path: Path) -> None:
    assert _zshrc_aliases(tmp_path) == set()


@pytest.mark.skipif(shutil.which("zsh") is None, reason="needs zsh")
def test_zshrc_defines_aliases_in_an_interactive_shell(tmp_path: Path) -> None:
    assert {"ll", "..", "tm", "clear"} <= _zshrc_aliases(tmp_path, "-i")


def test_deploy_micro_config(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    deploy_micro_config(runner, platform)

    destination = tmp_path / ".config" / "micro" / "settings.json"
    assert destination.exists()
    content = destination.read_text(encoding="utf-8")
    expected = template_path("micro-settings.json").read_text(encoding="utf-8")
    assert content == expected


def test_configure_vscode_terminal_linux(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    assert platform.vscode_settings_path is not None
    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert settings.get("terminal.integrated.defaultProfile.linux") == "zsh"


def test_configure_vscode_terminal_windows(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    assert platform.vscode_settings_path is not None
    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert settings.get("terminal.integrated.defaultProfile.windows") == "Ubuntu (WSL)"
    profiles = settings.get("terminal.integrated.profiles.windows", {})
    assert "Ubuntu (WSL)" in profiles
    assert profiles["Ubuntu (WSL)"]["args"] == ["-d", "Ubuntu"]


def test_configure_vscode_terminal_windows_uses_detected_distro(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    platform = PlatformInfo(
        os=platform.os,
        package_manager=platform.package_manager,
        is_wsl_available=platform.is_wsl_available,
        is_wsl_default_debian_family=platform.is_wsl_default_debian_family,
        wsl_distribution="Ubuntu-24.04",
        shell=platform.shell,
        home=platform.home,
        wezterm_config_dir=platform.wezterm_config_dir,
        vscode_settings_path=platform.vscode_settings_path,
    )
    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    assert platform.vscode_settings_path is not None
    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert settings.get("terminal.integrated.defaultProfile.windows") == "Ubuntu-24.04 (WSL)"
    profiles = settings.get("terminal.integrated.profiles.windows", {})
    assert "Ubuntu-24.04 (WSL)" in profiles
    assert profiles["Ubuntu-24.04 (WSL)"]["args"] == ["-d", "Ubuntu-24.04"]
    assert "Ubuntu (WSL)" not in profiles


def test_configure_vscode_terminal_windows_removes_stale_ubuntu_profile(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    platform = PlatformInfo(
        os=platform.os,
        package_manager=platform.package_manager,
        is_wsl_available=platform.is_wsl_available,
        is_wsl_default_debian_family=platform.is_wsl_default_debian_family,
        wsl_distribution="Ubuntu-24.04",
        shell=platform.shell,
        home=platform.home,
        wezterm_config_dir=platform.wezterm_config_dir,
        vscode_settings_path=platform.vscode_settings_path,
    )
    assert platform.vscode_settings_path is not None
    stale = {
        "terminal.integrated.profiles.windows": {
            "WSL (Default)": {
                "path": "C:\\Windows\\System32\\wsl.exe",
                "icon": "terminal-ubuntu",
            },
            "Ubuntu (WSL)": {
                "path": "C:\\Windows\\System32\\wsl.exe",
                "args": ["-d", "Ubuntu"],
                "icon": "terminal-ubuntu",
            },
        }
    }
    platform.vscode_settings_path.write_text(json.dumps(stale, indent=2) + "\n", encoding="utf-8")

    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    profiles = settings.get("terminal.integrated.profiles.windows", {})
    assert "WSL (Default)" not in profiles
    assert "Ubuntu (WSL)" not in profiles
    assert "Ubuntu-24.04 (WSL)" in profiles


def test_configure_vscode_terminal_windows_sets_optional_cwd(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform, windows_terminal_cwd="D:\\Workspace")

    assert platform.vscode_settings_path is not None
    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert settings.get("terminal.integrated.cwd") == "D:\\Workspace"


def test_configure_vscode_terminal_windows_preserves_existing_cwd_when_unset(
    tmp_path: Path,
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    assert platform.vscode_settings_path is not None
    platform.vscode_settings_path.write_text(
        json.dumps({"terminal.integrated.cwd": "E:\\Workspace"}, indent=2) + "\n",
        encoding="utf-8",
    )

    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert settings.get("terminal.integrated.cwd") == "E:\\Workspace"


def test_configure_vscode_terminal_windows_removes_stale_existing_cwd_when_unset(
    tmp_path: Path,
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    assert platform.vscode_settings_path is not None
    platform.vscode_settings_path.write_text(
        json.dumps({"terminal.integrated.cwd": "D:\\Development"}, indent=2) + "\n",
        encoding="utf-8",
    )

    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform)

    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    assert "terminal.integrated.cwd" not in settings


def test_configure_vscode_terminal_windows_uses_optional_wsl_cwd(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    configure_vscode_terminal(runner, platform, wsl_terminal_cwd="$HOME/workspace")

    assert platform.vscode_settings_path is not None
    settings = json.loads(platform.vscode_settings_path.read_text(encoding="utf-8"))
    profiles = settings.get("terminal.integrated.profiles.windows", {})
    assert profiles["Ubuntu (WSL)"]["args"] == ["-d", "Ubuntu", "--cd", "$HOME/workspace"]


def _make_claude_home(tmp_path: Path) -> Path:
    claude = tmp_path / ".claude"
    claude.mkdir(parents=True)
    return claude


def test_deploy_claude_statusline_installs(tmp_path: Path) -> None:
    claude = _make_claude_home(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=False), platform)

    script = claude / "statusline.sh"
    assert script.exists()
    assert script.read_text(encoding="utf-8") == template_path("statusline.sh").read_text(
        encoding="utf-8"
    )
    settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert settings["statusLine"] == {
        "type": "command",
        "command": "bash ~/.claude/statusline.sh",
        "padding": 0,
    }


def test_deploy_claude_statusline_universal_font(tmp_path: Path) -> None:
    claude = _make_claude_home(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=False), platform, nerdfont=False)

    settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert settings["statusLine"]["command"] == "STATUSLINE_NERDFONT=0 bash ~/.claude/statusline.sh"


def test_deploy_claude_statusline_preserves_and_is_idempotent(tmp_path: Path) -> None:
    claude = _make_claude_home(tmp_path)
    (claude / "settings.json").write_text(
        json.dumps({"theme": "dark"}, indent=2) + "\n", encoding="utf-8"
    )
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=False), platform)
    deploy_claude_statusline(Runner(dry_run=False), platform)

    settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert settings["theme"] == "dark"
    assert settings["statusLine"]["command"] == "bash ~/.claude/statusline.sh"


@pytest.fixture(autouse=True)
def _no_statusline_tap(monkeypatch: pytest.MonkeyPatch) -> None:
    real = Runner.which
    monkeypatch.setattr(
        Runner,
        "which",
        lambda self, command: None if command == "orch-statusline-tap" else real(self, command),
    )


STATUSLINE_WRAPPED = (
    "if command -v orch-statusline-tap >/dev/null 2>&1; "
    "then exec orch-statusline-tap -- bash ~/.claude/statusline.sh; "
    "else exec bash ~/.claude/statusline.sh; fi"
)


def _tap_runner(
    monkeypatch: pytest.MonkeyPatch, *, tap: bool, reporter: RecordingReporter | None = None
) -> Runner:
    runner = Runner(dry_run=False, reporter=reporter or RecordingReporter())
    found = "/home/u/.local/bin/orch-statusline-tap" if tap else None
    monkeypatch.setattr(runner, "which", lambda command: found if "tap" in command else None)
    return runner


@pytest.mark.parametrize("tap", [False, True])
@pytest.mark.parametrize(
    "existing",
    [STATUSLINE_WRAPPED, "my-wrapper -- bash ~/.claude/statusline.sh"],
)
def test_deploy_claude_statusline_keeps_a_command_that_wraps_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: str, *, tap: bool
) -> None:
    claude = _make_claude_home(tmp_path)
    original = {
        "theme": "dark",
        "statusLine": {"type": "command", "command": existing, "padding": 0},
    }
    (claude / "settings.json").write_text(json.dumps(original), encoding="utf-8")
    reporter = RecordingReporter()
    runner = _tap_runner(monkeypatch, tap=tap, reporter=reporter)

    deploy_claude_statusline(runner, make_platform(OperatingSystem.LINUX, tmp_path))

    assert json.loads((claude / "settings.json").read_text(encoding="utf-8")) == original
    assert (claude / "statusline.sh").exists()
    assert "Kept the statusLine command that wraps statusline.sh" in reporter.messages


@pytest.mark.parametrize(
    ("nerdfont", "expected"),
    [
        (True, STATUSLINE_WRAPPED),
        (
            False,
            STATUSLINE_WRAPPED.replace("then exec", "then STATUSLINE_NERDFONT=0 exec").replace(
                "else exec", "else STATUSLINE_NERDFONT=0 exec"
            ),
        ),
    ],
)
@pytest.mark.parametrize("existing", [None, "bash ~/.claude/statusline.sh"])
def test_deploy_claude_statusline_wraps_the_script_when_the_tap_is_on_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    existing: str | None,
    expected: str,
    *,
    nerdfont: bool,
) -> None:
    claude = _make_claude_home(tmp_path)
    if existing is not None:
        (claude / "settings.json").write_text(
            json.dumps({"statusLine": {"type": "command", "command": existing}}), encoding="utf-8"
        )
    runner = _tap_runner(monkeypatch, tap=True)

    deploy_claude_statusline(
        runner, make_platform(OperatingSystem.LINUX, tmp_path), nerdfont=nerdfont
    )

    settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert settings["statusLine"] == {"type": "command", "command": expected, "padding": 0}


def test_deploy_claude_statusline_skips_without_claude_dir(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    reporter = RecordingReporter()
    deploy_claude_statusline(Runner(dry_run=False, reporter=reporter), platform)

    assert not (tmp_path / ".claude").exists()
    assert any("not detected" in message for message in reporter.messages)


def test_deploy_claude_statusline_leaves_invalid_settings_unchanged(tmp_path: Path) -> None:
    claude = _make_claude_home(tmp_path)
    (claude / "settings.json").write_text("{not json", encoding="utf-8")
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=False), platform)

    assert (claude / "statusline.sh").exists()
    assert (claude / "settings.json").read_text(encoding="utf-8") == "{not json"


@pytest.mark.parametrize("method", ["read_bytes", "replace"])
def test_deploy_claude_statusline_warns_and_goes_on_when_settings_are_not_accessible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    reporter = RecordingReporter()

    original = getattr(Path, method)

    def refuse(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path.name.startswith("settings.json"):
            raise PermissionError("refused")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, method, refuse)
        deploy_claude_statusline(
            Runner(dry_run=False, reporter=reporter),
            make_platform(OperatingSystem.LINUX, tmp_path),
        )
    assert settings.read_text(encoding="utf-8") == '{"theme": "dark"}'
    assert any("could not" in message and str(settings) in message for message in reporter.messages)
    assert sorted(path.name for path in settings.parent.iterdir()) == [
        "settings.json",
        "statusline.sh",
    ]


@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_a_write_that_stops_halfway_leaves_the_claude_settings_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    reporter = RecordingReporter()
    original = Path.write_text

    def disk_full(path: Path, data: str, *args: Any, **kwargs: Any) -> int:
        original(path, data[:5], *args, **kwargs)
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_text", disk_full)
        deploy(
            Runner(dry_run=False, reporter=reporter),
            make_platform(OperatingSystem.LINUX, tmp_path),
        )
    assert settings.read_text(encoding="utf-8") == '{"theme": "dark"}'
    assert any("No space left" in message for message in reporter.messages)
    assert not [
        path for path in settings.parent.iterdir() if path.name.startswith("settings.json.")
    ]


@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
@pytest.mark.parametrize("changed", [b'{"theme": "light"}', b"\xe9"])
def test_claude_settings_that_another_program_changes_before_the_replace_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None], changed: bytes
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    reporter = RecordingReporter()
    original = shutil.copystat

    def change(source: Path, target: Path) -> None:
        original(source, target)
        settings.write_bytes(changed)

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copystat", change)
        deploy(
            Runner(dry_run=False, reporter=reporter),
            make_platform(OperatingSystem.LINUX, tmp_path),
        )
    assert settings.read_bytes() == changed
    assert any("another program changed it" in message for message in reporter.messages)
    assert not list(settings.parent.glob("settings.json.*"))


def test_claude_settings_that_another_program_creates_after_the_read_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    monkeypatch.setattr(runner, "which", lambda _command: settings.write_bytes(b"{}") and None)
    deploy_claude_statusline(runner, make_platform(OperatingSystem.LINUX, tmp_path))
    assert settings.read_bytes() == b"{}"
    assert any("another program changed it" in message for message in reporter.messages)


@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
@pytest.mark.parametrize("refused", ["loads", "dumps"])
def test_claude_settings_nested_too_deep_give_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None], refused: str
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    reporter = RecordingReporter()

    def too_deep(*_args: object, **_kwargs: object) -> None:
        raise RecursionError

    with monkeypatch.context() as patch:
        patch.setattr(json, refused, too_deep)
        deploy(
            Runner(dry_run=False, reporter=reporter),
            make_platform(OperatingSystem.LINUX, tmp_path),
        )
    assert settings.read_text(encoding="utf-8") == '{"theme": "dark"}'
    assert any("nested too deep" in message for message in reporter.messages)


@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_a_real_claude_settings_file_nested_too_deep_stays(
    tmp_path: Path, deploy: Callable[..., None]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    depth = 200_000
    content = '{"a":' * depth + "1" + "}" * depth
    settings.write_text(content, encoding="utf-8")
    reporter = RecordingReporter()
    deploy(Runner(dry_run=False, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path))
    assert settings.read_text(encoding="utf-8") == content
    assert any("nested too deep" in message for message in reporter.messages)


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX links and modes")
@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_claude_settings_keep_their_link_and_mode(
    tmp_path: Path, deploy: Callable[..., None]
) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    real = tmp_path / "dotfiles.json"
    real.write_text("{}", encoding="utf-8")
    real.chmod(0o640)
    settings.symlink_to(real)
    deploy(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, home))
    assert settings.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8")) != {}
    assert real.stat().st_mode & 0o777 == 0o640


def test_deploy_claude_statusline_warns_and_goes_on_when_the_script_is_not_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_claude_home(tmp_path)
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)

    def refuse(*_args: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(runner, "copy", refuse)
    deploy_claude_statusline(runner, make_platform(OperatingSystem.LINUX, tmp_path))
    assert any("statusline.sh" in m and "Permission denied" in m for m in reporter.messages)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX owner")
@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_claude_settings_keep_their_owner_and_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    owner = settings.stat()
    inode = owner.st_ino
    changed: list[tuple[int, int, bool]] = []
    monkeypatch.setattr(
        os,
        "chown",
        lambda _path, uid, gid: changed.append((uid, gid, settings.stat().st_ino == inode)),
    )
    deploy(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, tmp_path))
    assert changed == [(owner.st_uid, owner.st_gid, True)]
    assert settings.stat().st_ino != inode


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX owner")
@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_claude_settings_stay_when_the_owner_cannot_be_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    reporter = RecordingReporter()

    def refuse(*_args: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "chown", refuse)
    deploy(Runner(dry_run=False, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path))
    assert settings.read_text(encoding="utf-8") == "{}"
    assert any("Operation not permitted" in message for message in reporter.messages)
    assert not list(settings.parent.glob("settings.json.*"))


@pytest.mark.skipif(sys.platform != "linux", reason="needs Linux extended attributes")
def test_claude_settings_keep_their_extended_attributes_and_get_a_new_time(tmp_path: Path) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    try:
        os.setxattr(settings, "user.terminal", b"kept")
    except OSError:
        pytest.skip("the file system has no extended attributes")
    os.utime(settings, (1, 1))
    deploy_claude_attribution(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, tmp_path))
    assert os.getxattr(settings, "user.terminal") == b"kept"
    assert settings.stat().st_mtime > 1


@pytest.mark.parametrize("deploy", [deploy_claude_statusline, deploy_claude_attribution])
def test_ctrl_c_before_the_replace_leaves_no_copy_of_the_claude_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deploy: Callable[..., None]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text("{}", encoding="utf-8")

    def interrupt(*_args: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(KeyboardInterrupt):
            deploy(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, tmp_path))
    assert settings.read_text(encoding="utf-8") == "{}"
    assert not list(settings.parent.glob("settings.json.*"))


def test_wsl_settings_write_never_asks_before_it_replaces_the_file() -> None:
    for script in (
        configs_module._claude_wsl_install_script("statusline.sh", nerdfont=True),
        configs_module._claude_wsl_attribution_script(),
    ):
        assert 'mv -f "$tmp" "$real"' in script


@pytest.mark.parametrize("content", [b"[]", b'{"name": "caf\xe9"}'])
def test_deploy_claude_statusline_leaves_unusable_settings_unchanged(
    tmp_path: Path, content: bytes
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_bytes(content)
    reporter = RecordingReporter()
    deploy_claude_statusline(
        Runner(dry_run=False, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path)
    )
    assert settings.read_bytes() == content
    assert any("Add the statusLine block manually" in message for message in reporter.messages)


def test_statusline_on_windows_shows_a_warning_of_the_distro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._find_git_bash", lambda _platform: None)
    monkeypatch.setattr(
        "terminal_setup.configs._to_wsl_path", lambda _runner, _distro, source: str(source)
    )
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    done = subprocess.CompletedProcess([], 0, "WARN: could not write settings\n", "")
    monkeypatch.setattr(runner, "run", lambda *_a, **_k: done)
    deploy_claude_statusline(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))
    assert "could not write settings" in reporter.messages


def test_deploy_claude_statusline_logs_replacement(tmp_path: Path) -> None:
    _make_claude_home(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=False), platform)

    reporter = RecordingReporter()
    deploy_claude_statusline(Runner(dry_run=False, reporter=reporter), platform)
    assert any(
        "Replacing existing" in message and "statusline.sh" in message
        for message in reporter.messages
    )


def test_deploy_claude_statusline_dry_run_makes_no_changes(tmp_path: Path) -> None:
    claude = _make_claude_home(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    deploy_claude_statusline(Runner(dry_run=True), platform)

    assert not (claude / "statusline.sh").exists()
    assert not (claude / "settings.json").exists()


@pytest.mark.parametrize(
    ("folders", "obsolete", "installs"),
    [
        (["ms-vscode-remote.remote-wsl-1.104.7"], None, False),
        (["MS-VSCode-Remote.Remote-WSL-1.104.7"], None, False),
        ([], None, True),
        (
            ["ms-vscode-remote.remote-wsl-1.104.7"],
            {"ms-vscode-remote.remote-wsl-1.104.7": True},
            True,
        ),
        (["ms-vscode-remote.remote-wsl-recommender-0.0.20"], None, True),
    ],
)
def test_install_vscode_wsl_extension_runs_code_only_when_the_extension_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    folders: list[str],
    obsolete: dict[str, bool] | None,
    *,
    installs: bool,
) -> None:
    extensions = tmp_path / ".vscode" / "extensions"
    for folder in folders:
        (extensions / folder).mkdir(parents=True)
    if obsolete is not None:
        (extensions / ".obsolete").write_text(json.dumps(obsolete), encoding="utf-8")
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda _command: "C:/VS Code/bin/code.CMD")
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)

    install_vscode_wsl_extension(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))

    expected = [
        [
            "cmd",
            "/c",
            "C:/VS Code/bin/code.CMD",
            "--install-extension",
            "ms-vscode-remote.remote-wsl",
        ]
    ]
    assert fake.commands == (expected if installs else [])


def test_wezterm_template_offers_git_bash() -> None:
    content = template_path("wezterm.lua").read_text(encoding="utf-8")
    assert 'label = "Git Bash"' in content
    assert "find_git_bash" in content


@pytest.mark.parametrize("label", ["PowerShell", "Git Bash", "Command Prompt"])
def test_wezterm_windows_launch_entries_pin_local_domain(label: str) -> None:

    content = template_path("wezterm.lua").read_text(encoding="utf-8")
    assert 'local local_domain = { DomainName = "local" }' in content
    entry = re.search(rf'label = "{re.escape(label)}",\s*\n\s*domain = local_domain,', content)
    assert entry is not None, f"{label} launch entry does not pin the local domain"


def test_wezterm_open_config_pins_local_domain() -> None:
    content = template_path("wezterm.lua").read_text(encoding="utf-8")
    action = re.search(r'domain = local_domain,\s*\n\s*args = \{ "notepad\.exe"', content)
    assert action is not None, "notepad.exe action does not pin the local domain"


def test_wezterm_wsl_launch_entry_pins_wsl_domain() -> None:
    content = template_path("wezterm.lua").read_text(encoding="utf-8")
    entry = re.search(
        r'label = \(wsl_default_domain:gsub\("\^WSL:", ""\)\) \.\. " \(WSL\)",\s*\n'
        r"\s*domain = \{ DomainName = wsl_default_domain \},",
        content,
    )
    assert entry is not None, "WSL launch entry does not pin the WSL domain"


def test_append_guarded_block_preserves_and_is_idempotent(tmp_path: Path) -> None:
    rc = tmp_path / "rc"
    rc.write_text("existing line\n", encoding="utf-8")
    runner = Runner(dry_run=False)

    assert _append_guarded_block(runner, rc, "# marker", "# marker\nblock\n") is True
    assert _append_guarded_block(runner, rc, "# marker", "# marker\nblock\n") is False

    content = rc.read_text(encoding="utf-8")
    assert content.startswith("existing line\n")
    assert content.count("# marker") == 1
    assert "block" in content


def test_configure_pwsh_starship_appends_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    reporter = RecordingReporter()
    runner = Runner(dry_run=True, reporter=reporter)
    monkeypatch.setattr(runner, "which", lambda _command: "C:/pwsh.exe")

    _configure_pwsh_starship(runner, platform)

    joined = [" ".join(command) for command in reporter.commands]
    assert any(
        "pwsh" in command
        and "starship init powershell" in command
        and _STARSHIP_BLOCK_MARKER in command
        for command in joined
    )


def test_configure_pwsh_starship_skips_without_pwsh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    reporter = RecordingReporter()
    runner = Runner(dry_run=True, reporter=reporter)
    monkeypatch.setattr(runner, "which", lambda _command: None)

    _configure_pwsh_starship(runner, platform)

    assert reporter.commands == []
    assert any("PowerShell 7" in message for message in reporter.messages)


def test_configure_git_bash_starship_writes_rc_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    monkeypatch.setattr(
        "terminal_setup.configs._find_git_bash",
        lambda _platform: Path("C:/Program Files/Git/bin/bash.exe"),
    )
    runner = Runner(dry_run=False)

    _configure_git_bash_starship(runner, platform)
    _configure_git_bash_starship(runner, platform)

    bashrc = (tmp_path / ".bashrc").read_text(encoding="utf-8")
    assert bashrc.count(_STARSHIP_BLOCK_MARKER) == 1
    assert "starship init bash" in bashrc
    bash_profile = (tmp_path / ".bash_profile").read_text(encoding="utf-8")
    assert ".bashrc" in bash_profile


def test_configure_git_bash_starship_skips_without_git_bash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    monkeypatch.setattr("terminal_setup.configs._find_git_bash", lambda _platform: None)
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)

    _configure_git_bash_starship(runner, platform)

    assert not (tmp_path / ".bashrc").exists()
    assert not (tmp_path / ".bash_profile").exists()
    assert any("Git Bash not found" in message for message in reporter.messages)


def test_deploy_windows_shell_prompts_deploys_host_starship(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    monkeypatch.setattr("terminal_setup.configs._find_git_bash", lambda _platform: None)
    runner = Runner(dry_run=False)
    monkeypatch.setattr(runner, "which", lambda _command: None)

    deploy_windows_shell_prompts(runner, platform)

    assert (tmp_path / ".config" / "starship.toml").exists()


def test_deploy_claude_statusline_windows_pushes_into_wsl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    reporter = RecordingReporter()
    deploy_claude_statusline(Runner(dry_run=True, reporter=reporter), platform)

    joined = [" ".join(command) for command in reporter.commands]
    assert any(
        "statusline.sh" in command and "jq" in command and "$HOME/.claude" in command
        for command in joined
    )


def test_statusline_template_strips_cr_from_jq() -> None:
    content = template_path("statusline.sh").read_text(encoding="utf-8")
    assert "tr -d '\\r'" in content


def test_statusline_template_defaults_to_universal_under_git_bash() -> None:
    content = template_path("statusline.sh").read_text(encoding="utf-8")
    assert "msys*" in content and "cygwin*" in content
    assert "NERDFONT=${STATUSLINE_NERDFONT:-0}" in content


def test_statusline_template_basenames_windows_paths() -> None:
    content = template_path("statusline.sh").read_text(encoding="utf-8")
    assert r"##*\\}" in content


def test_deploy_claude_statusline_windows_installs_native_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr(
        "terminal_setup.configs._find_git_bash",
        lambda _platform: Path("C:/Program Files/Git/bin/bash.exe"),
    )
    claude = tmp_path / ".claude"
    claude.mkdir()
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    monkeypatch.setattr(runner, "run", lambda *a, **_k: subprocess.CompletedProcess(a, 0, "", ""))

    deploy_claude_statusline(runner, platform)

    assert (claude / "statusline.sh").exists()
    settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert settings["statusLine"]["command"] == "bash ~/.claude/statusline.sh"


def test_deploy_claude_statusline_windows_skips_native_without_git_bash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._find_git_bash", lambda _platform: None)
    claude = tmp_path / ".claude"
    claude.mkdir()
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)
    runner = Runner(dry_run=False)
    monkeypatch.setattr(runner, "run", lambda *a, **_k: subprocess.CompletedProcess(a, 0, "", ""))

    deploy_claude_statusline(runner, platform)

    assert not (claude / "statusline.sh").exists()
    assert not (claude / "settings.json").exists()


def test_deploy_wsl_configs_resolves_guest_home_not_windows_username(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "WinUser"
    home.mkdir()
    platform = make_platform(OperatingSystem.WINDOWS, home)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr(
        "terminal_setup.configs._to_wsl_path",
        lambda _runner, _distro, source: f"/mnt/c/templates/{source.name}",
    )
    commands: list[list[str]] = []
    monkeypatch.setattr(
        runner,
        "run",
        lambda command, **_kwargs: (
            commands.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    deploy_wsl_configs(runner, platform)

    assert commands, "expected wsl deploy commands"
    for command in commands:
        script = command[-1]
        assert command[-3:-1] == ["sh", "-c"]
        assert "$HOME/" in script
        assert "WinUser" not in script
    scripts = [command[-1] for command in commands]
    assert any('mkdir -p "$HOME/.config/micro"' in script for script in scripts)
    assert any('"$HOME/.tmux.conf"' in script for script in scripts)


def test_wsl_paths_on_one_drive_cost_one_wslpath_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("terminal_setup.configs._WSL_DRIVE_ROOTS", {})
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    commands: list[list[str]] = []
    monkeypatch.setattr(
        runner,
        "run",
        lambda command, **_kwargs: (
            commands.append(command) or subprocess.CompletedProcess(command, 0, "/mnt/c/\n", "")
        ),
    )
    sources = [
        PureWindowsPath("C:/Users/me/AppData/Local/uv/templates/tmux.conf"),
        PureWindowsPath("C:\\Users\\me\\.config\\wezterm\\wezterm.lua"),
    ]

    paths = [_to_wsl_path(runner, "Ubuntu", cast(Path, source)) for source in sources]

    assert paths == [
        "/mnt/c/Users/me/AppData/Local/uv/templates/tmux.conf",
        "/mnt/c/Users/me/.config/wezterm/wezterm.lua",
    ]
    assert [command[-3:] for command in commands] == [["wslpath", "-u", "C:/"]]


def test_deploy_wsl_configs_inside_wsl_uses_platform_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: True)

    deploy_wsl_configs(Runner(dry_run=False, reporter=RecordingReporter()), platform)

    assert (tmp_path / ".tmux.conf").exists()
    assert (tmp_path / ".zshrc").exists()
    assert (tmp_path / ".config" / "micro" / "settings.json").exists()
    assert (tmp_path / ".config" / "starship.toml").exists()


Deploy = Callable[[Path, pytest.MonkeyPatch], list[str]]
USER_LINE = "export PATH=$HOME/.tool/bin:$PATH  # added by a tool installer"


def _deploy_inside_wsl(
    home: Path, monkeypatch: pytest.MonkeyPatch, *, dry_run: bool = False
) -> list[str]:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: True)
    reporter = RecordingReporter()
    deploy_wsl_configs(
        Runner(dry_run=dry_run, reporter=reporter), make_platform(OperatingSystem.LINUX, home)
    )
    return reporter.messages


def _deploy_from_windows(home: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr(
        "terminal_setup.configs._to_wsl_path", lambda _runner, _distro, source: str(source)
    )
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    tools = home / ".local" / "bin"
    tools.mkdir(parents=True, exist_ok=True)
    uv = tools / "uv"
    uv.write_text(
        "#!/bin/sh\n"
        'test "$1 $2 $3 $4 $5 $6" = '
        '"run --no-project --no-python-downloads --python 3.14 python" || exit 1\n'
        "shift 6\n"
        f'exec {shlex.quote(sys.executable)} "$@"\n',
        encoding="utf-8",
    )
    uv.chmod(0o755)
    monkeypatch.setattr(
        runner,
        "run",
        lambda command, **_kwargs: subprocess.run(
            command[-3:],
            env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=True,
        ),
    )
    deploy_wsl_configs(runner, make_platform(OperatingSystem.WINDOWS, home))
    return reporter.messages


@pytest.mark.parametrize("deploy", [_deploy_inside_wsl, _deploy_from_windows])
def test_a_redeploy_keeps_a_changed_zshrc_as_a_backup(
    deploy: Deploy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if deploy is _deploy_from_windows and sys.platform == "win32":
        pytest.skip("the Windows-to-WSL script runs in a POSIX sh")
    zshrc = tmp_path / ".zshrc"
    zshrc.write_text(USER_LINE + "\n", encoding="utf-8")

    messages = deploy(tmp_path, monkeypatch)

    assert (tmp_path / f".zshrc{BACKUP_SUFFIX}").read_text(encoding="utf-8") == USER_LINE + "\n"
    assert zshrc.read_text(encoding="utf-8") == template_path("zshrc").read_text(encoding="utf-8")
    notice = next(message for message in messages if message.startswith("Kept the old ~/.zshrc "))
    assert f"~/.zshrc{BACKUP_SUFFIX}" in notice
    assert "~/.zshrc.local" in notice


@pytest.mark.parametrize("deploy", [_deploy_inside_wsl, _deploy_from_windows])
def test_a_redeploy_of_unchanged_files_makes_no_backup(
    deploy: Deploy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if deploy is _deploy_from_windows and sys.platform == "win32":
        pytest.skip("the Windows-to-WSL script runs in a POSIX sh")
    deploy(tmp_path, monkeypatch)

    messages = deploy(tmp_path, monkeypatch)

    assert not list(tmp_path.rglob(f"*{BACKUP_SUFFIX}"))
    assert not [message for message in messages if message.startswith("Kept the old")]


def test_a_redeploy_keeps_every_changed_config_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets = [".tmux.conf", ".zshrc", ".config/micro/settings.json", ".config/starship.toml"]
    for target in targets:
        (tmp_path / target).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / target).write_text(USER_LINE, encoding="utf-8")

    _deploy_inside_wsl(tmp_path, monkeypatch)

    for target in targets:
        assert (tmp_path / f"{target}{BACKUP_SUFFIX}").read_text(encoding="utf-8") == USER_LINE


def test_a_native_host_redeploy_keeps_a_changed_zshrc(tmp_path: Path) -> None:
    (tmp_path / ".zshrc").write_text(USER_LINE, encoding="utf-8")

    deploy_zsh_config(
        Runner(dry_run=False, reporter=RecordingReporter()),
        make_platform(OperatingSystem.LINUX, tmp_path),
    )

    assert (tmp_path / f".zshrc{BACKUP_SUFFIX}").read_text(encoding="utf-8") == USER_LINE


def test_a_dry_run_redeploy_changes_no_file_and_claims_no_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".zshrc").write_text(USER_LINE, encoding="utf-8")

    messages = _deploy_inside_wsl(tmp_path, monkeypatch, dry_run=True)

    assert (tmp_path / ".zshrc").read_text(encoding="utf-8") == USER_LINE
    assert not (tmp_path / f".zshrc{BACKUP_SUFFIX}").exists()
    assert not [message for message in messages if message.startswith("Kept the old")]


def test_wsl_start_dir_rejects_shell_metacharacters(tmp_path: Path) -> None:
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    for bad in ['"broken"', "a`whoami`", "$(rm -rf /)", "back\\slash"]:
        with pytest.raises(ValueError, match="wsl-terminal-cwd"):
            deploy_wezterm_config(runner, platform, wsl_start_dir=bad)
    deploy_wezterm_config(runner, platform, wsl_start_dir="$HOME/workspace")
    assert platform.wezterm_config_dir is not None
    rendered = (platform.wezterm_config_dir / "wezterm.lua").read_text(encoding="utf-8")
    assert 'cd "$HOME/workspace"' in rendered


def _posix_only(test: object) -> object:
    return pytest.mark.skipif(
        sys.platform == "win32", reason="the script runs in a POSIX sh inside WSL or on a Unix host"
    )(test)


class _FakeRun:
    def __init__(self, bin_dir: str = "") -> None:
        self.commands: list[list[str]] = []
        self.envs: list[object] = []
        self.bin_dir = bin_dir

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(command)
        self.envs.append(kwargs.get("env"))
        stdout = self.bin_dir if command[1:] == ["tool", "dir", "--bin"] else ""
        return subprocess.CompletedProcess(command, 0, stdout, "")


def test_img_zoom_source_ships_inside_the_package() -> None:
    assert IMG_ZOOM_SOURCE.parent == Path(configs_module.__file__).resolve().parent
    assert (IMG_ZOOM_SOURCE / "pyproject.toml").is_file()


def test_package_data_names_every_img_zoom_source_file() -> None:
    root = Path(__file__).resolve().parents[2]
    patterns = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "setuptools"
    ]["package-data"]["terminal_setup"]
    package = root / "terminal_setup"
    shipped = [
        path
        for path in IMG_ZOOM_SOURCE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]

    assert len(shipped) == 5
    for path in shipped:
        relative = PurePosixPath(path.relative_to(package).as_posix())
        assert any(relative.full_match(pattern) for pattern in patterns), relative


def test_img_zoom_leaves_out_opencv_only_on_windows_arm64() -> None:
    project = tomllib.loads((IMG_ZOOM_SOURCE / "pyproject.toml").read_text(encoding="utf-8"))
    opencv = next(dep for dep in project["project"]["dependencies"] if "opencv" in dep)

    assert opencv.startswith("opencv-python-headless>=5;")
    assert "sys_platform != 'win32' or platform_machine != 'ARM64'" in opencv


def test_install_img_zoom_native_posix_runs_uv_tool_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    reporter = RecordingReporter()
    install_img_zoom_native(
        Runner(dry_run=True, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path)
    )

    script = reporter.commands[-1][-1]
    assert f"src={shlex.quote(IMG_ZOOM_SOURCE.as_posix())}; " in script
    assert 'cp -R "$src"/. ' in script
    assert 'dest="$HOME/.local/share/terminal-setup/img_zoom_tool"' in script
    assert 'UV_HTTP_TIMEOUT=10 UV_HTTP_RETRIES=1 "$uv" tool install "$dest" 2>&1)"' in script
    assert 'echo "img-zoom: uv tool install exited $code' in script


def test_install_img_zoom_native_upgrades_on_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    reporter = RecordingReporter()
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    install_img_zoom_native(Runner(dry_run=True, reporter=reporter), platform, update=True)

    assert "tool install --upgrade " in reporter.commands[-1][-1]


def test_install_img_zoom_wsl_installs_inside_wsl_from_the_mounted_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr(
        "terminal_setup.configs.IMG_ZOOM_SOURCE",
        PureWindowsPath("C:/src/terminal/terminal_setup/img_zoom_tool"),
    )
    monkeypatch.setattr("terminal_setup.configs.img_zoom_digest", lambda: "d1")
    reporter = RecordingReporter()
    install_img_zoom_wsl(
        Runner(dry_run=True, reporter=reporter), make_platform(OperatingSystem.WINDOWS, tmp_path)
    )

    assert len(reporter.commands) == 1
    command = reporter.commands[-1]
    assert command[:-1] == wsl_exec_command("Ubuntu", ["sh", "-c"])
    assert 'src="$(wslpath -u C:/src/terminal/terminal_setup/img_zoom_tool)"; ' in command[-1]
    assert command[-1].index('= "d1" ]') < command[-1].index("wslpath")
    assert 'UV_HTTP_TIMEOUT=10 UV_HTTP_RETRIES=1 "$uv" tool install "$dest" 2>&1)"' in command[-1]


@pytest.mark.parametrize("update", [False, True])
def test_install_img_zoom_native_windows_uses_the_uv_running_setup_and_adds_its_bin_to_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, update: bool
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setenv("UV", "C:/Users/u/.local/bin/uv.exe")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    stage = tmp_path / "LocalAppData" / "terminal-setup" / "img_zoom_tool"
    stage.mkdir(parents=True)
    (stage / "stale.py").write_text("", encoding="utf-8")
    added: list[Path] = []
    monkeypatch.setattr(
        "terminal_setup.configs._add_to_user_path", lambda _runner, path: added.append(path)
    )
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    fake = _FakeRun(bin_dir="C:/Users/u/.local/bin\n")
    monkeypatch.setattr(runner, "run", fake)

    install_img_zoom_native(runner, make_platform(OperatingSystem.WINDOWS, tmp_path), update=update)

    upgrade = ["--upgrade"] if update else []
    assert fake.commands == [
        ["C:/Users/u/.local/bin/uv.exe", "tool", "install", *upgrade, str(stage)],
        ["C:/Users/u/.local/bin/uv.exe", "tool", "dir", "--bin"],
    ]
    install_env = cast("dict[str, str]", fake.envs[0])
    assert (install_env["UV_HTTP_TIMEOUT"], install_env["UV_HTTP_RETRIES"]) == ("10", "1")
    assert added == [Path("C:/Users/u/.local/bin")]
    staged = sorted(
        path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file()
    )
    assert (stage / ".terminal-setup-stamp").read_text(encoding="utf-8").strip() == (
        configs_module.img_zoom_digest()
    )
    assert staged == [
        ".terminal-setup-stamp",
        "pyproject.toml",
        "src/img_zoom/__init__.py",
        "src/img_zoom/cli.py",
        "src/img_zoom/geometry.py",
        "src/img_zoom/request.py",
    ]


@pytest.mark.parametrize(
    ("stamp", "on_path", "age_days", "installs"),
    [
        ("same", True, 0, False),
        ("same", True, 29, False),
        ("old", True, 0, True),
        ("same", False, 0, True),
        ("same", True, 31, True),
    ],
)
def test_install_img_zoom_native_windows_skips_only_a_current_stamped_install(  # noqa: PLR0913
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stamp: str,
    age_days: int,
    *,
    on_path: bool,
    installs: bool,
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs.img_zoom_digest", lambda: "same")
    monkeypatch.setattr("terminal_setup.configs._add_to_user_path", lambda _runner, _path: None)
    monkeypatch.setenv("UV", "C:/Users/u/.local/bin/uv.exe")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    stage = tmp_path / "LocalAppData" / "terminal-setup" / "img_zoom_tool"
    stage.mkdir(parents=True)
    (stage / ".terminal-setup-stamp").write_text(stamp + "\n", encoding="utf-8")
    stamped = time.time() - age_days * 86400
    os.utime(stage / ".terminal-setup-stamp", (stamped, stamped))
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda _c: "C:/u/img-zoom.exe" if on_path else None)
    fake = _FakeRun(bin_dir="C:/Users/u/.local/bin\n")
    monkeypatch.setattr(runner, "run", fake)

    install_img_zoom_native(runner, make_platform(OperatingSystem.WINDOWS, tmp_path), update=True)

    assert bool(fake.commands) is installs
    assert (stage / ".terminal-setup-stamp").read_text(encoding="utf-8").strip() == "same"


def test_install_img_zoom_native_windows_without_uv_fails_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.delenv("UV", raising=False)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "which", lambda _command: None)
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)

    ok = attempt(runner, "install img-zoom", lambda: install_img_zoom_native(runner, platform))

    assert ok is False
    assert runner.failures == ["install img-zoom"]
    assert fake.commands == []


def _run_install_script(
    tmp_path: Path,
    *,
    uv_in_local_bin: bool,
    uv_env: bool = False,
    digest: str = "d1",
    uv_exit: int = 0,
) -> subprocess.CompletedProcess[str]:
    home = tmp_path / "home"
    bin_dir = home / ".local" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "cache" / "img_zoom_tool"
    (source / "src" / "img_zoom" / "__pycache__").mkdir(parents=True, exist_ok=True)
    (source / "pyproject.toml").write_text("fresh", encoding="utf-8")
    (source / "src" / "img_zoom" / "__pycache__" / "cli.pyc").write_text("", encoding="utf-8")
    stage = home / ".local" / "share" / "terminal-setup" / "img_zoom_tool"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "stale.py").write_text("", encoding="utf-8")
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    for name, wanted, directory in (
        ("uv", uv_in_local_bin, bin_dir),
        ("uv-from-env", uv_env, tmp_path),
    ):
        if wanted:
            fake_uv = directory / name
            fake_uv.write_text(
                f'#!/bin/sh\necho "{name} $@" > {tmp_path / "uv-args"}\nexit {uv_exit}\n',
                encoding="utf-8",
            )
            fake_uv.chmod(0o755)
    if uv_env:
        env["UV"] = str(tmp_path / "uv-from-env")
    script = _img_zoom_install_script(shlex.quote(str(source)), update=False, digest=digest)
    return subprocess.run(
        ["/bin/sh", "-c", script], env=env, capture_output=True, text=True, check=False
    )


def _stage(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".local" / "share" / "terminal-setup" / "img_zoom_tool"


@_posix_only
def test_install_script_finds_uv_in_local_bin_when_path_lacks_it(tmp_path: Path) -> None:
    result = _run_install_script(tmp_path, uv_in_local_bin=True)

    assert result.returncode == 0, result.stderr
    recorded = (tmp_path / "uv-args").read_text(encoding="utf-8").strip()
    assert recorded == f"uv tool install {_stage(tmp_path)}"


@_posix_only
def test_install_script_installs_from_a_fresh_stable_copy(tmp_path: Path) -> None:
    result = _run_install_script(tmp_path, uv_in_local_bin=True)

    assert result.returncode == 0, result.stderr
    stage = _stage(tmp_path)
    assert (stage / "pyproject.toml").read_text(encoding="utf-8") == "fresh"
    assert not (stage / "stale.py").exists()
    assert not list(stage.rglob("__pycache__"))


@_posix_only
def test_install_script_prefers_the_uv_named_by_uv_env(tmp_path: Path) -> None:
    result = _run_install_script(tmp_path, uv_in_local_bin=True, uv_env=True)

    assert result.returncode == 0, result.stderr
    recorded = (tmp_path / "uv-args").read_text(encoding="utf-8").strip()
    assert recorded == f"uv-from-env tool install {_stage(tmp_path)}"


@_posix_only
def test_install_script_skips_a_stamped_current_install_and_redoes_a_changed_one(
    tmp_path: Path,
) -> None:
    assert _run_install_script(tmp_path, uv_in_local_bin=True).returncode == 0
    assert (_stage(tmp_path) / ".terminal-setup-stamp").read_text(encoding="utf-8") == "d1\n"
    img_zoom = tmp_path / "home" / ".local" / "bin" / "img-zoom"
    img_zoom.write_text("", encoding="utf-8")
    img_zoom.chmod(0o755)
    (tmp_path / "uv-args").unlink()

    current = _run_install_script(tmp_path, uv_in_local_bin=True)

    assert current.stdout.strip() == "img-zoom is current"
    assert not (tmp_path / "uv-args").exists()
    stamp = _stage(tmp_path) / ".terminal-setup-stamp"
    month_old = time.time() - 31 * 86400
    os.utime(stamp, (month_old, month_old))
    aged = _run_install_script(tmp_path, uv_in_local_bin=True)
    assert aged.returncode == 0, aged.stderr
    assert (tmp_path / "uv-args").exists()
    assert time.time() - stamp.stat().st_mtime < 60
    (tmp_path / "uv-args").unlink()
    changed = _run_install_script(tmp_path, uv_in_local_bin=True, digest="d2")
    assert changed.returncode == 0, changed.stderr
    assert (tmp_path / "uv-args").exists()
    assert (_stage(tmp_path) / ".terminal-setup-stamp").read_text(encoding="utf-8") == "d2\n"


@_posix_only
def test_install_script_writes_no_stamp_when_uv_fails(tmp_path: Path) -> None:
    result = _run_install_script(tmp_path, uv_in_local_bin=True, uv_exit=1)

    assert result.returncode == 1
    assert not (_stage(tmp_path) / ".terminal-setup-stamp").exists()


@_posix_only
def test_install_script_refuses_by_name_when_uv_is_missing(tmp_path: Path) -> None:
    result = _run_install_script(tmp_path, uv_in_local_bin=False)

    assert result.returncode == 1
    assert "uv not found in PATH or ~/.local/bin" in result.stderr


def _home_with_img_zoom(tmp_path: Path, executable: str = "img-zoom") -> Path:
    claude = _make_claude_home(tmp_path)
    local_bin = tmp_path / ".local" / "bin"
    local_bin.mkdir(parents=True)
    (local_bin / executable).write_text("", encoding="utf-8")
    return claude


def test_deploy_claude_img_zoom_skill_writes_the_user_skill_when_img_zoom_is_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = _home_with_img_zoom(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False)
    monkeypatch.setattr(runner, "which", lambda _command: None)
    deploy_claude_img_zoom_skill(runner, platform)
    deploy_claude_img_zoom_skill(runner, platform)

    skill = claude / "skills" / "img-zoom" / "SKILL.md"
    assert skill.read_text(encoding="utf-8") == template_path("img-zoom-skill.md").read_text(
        encoding="utf-8"
    )
    assert [path.name for path in (claude / "skills").iterdir()] == ["img-zoom"]


def test_deploy_claude_img_zoom_skill_skips_when_img_zoom_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = _make_claude_home(tmp_path)
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    monkeypatch.setattr(runner, "which", lambda _command: None)
    deploy_claude_img_zoom_skill(runner, make_platform(OperatingSystem.LINUX, tmp_path))

    assert not (claude / "skills").exists()
    assert any("img-zoom is not installed here" in message for message in reporter.messages)


def test_deploy_claude_img_zoom_skill_skips_without_claude_dir(tmp_path: Path) -> None:
    reporter = RecordingReporter()
    deploy_claude_img_zoom_skill(
        Runner(dry_run=False, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path)
    )

    assert not (tmp_path / ".claude").exists()
    assert any("skipping the img-zoom skill" in message for message in reporter.messages)


def test_deploy_claude_img_zoom_skill_windows_writes_both_sides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    claude = _home_with_img_zoom(tmp_path, "img-zoom.exe")
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)
    monkeypatch.setattr(runner, "which", lambda _command: None)
    monkeypatch.setattr("terminal_setup.configs._to_wsl_path", lambda *_a: "/mnt/c/skill.md")

    deploy_claude_img_zoom_skill(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))

    assert fake.commands[0][:-1] == wsl_exec_command("Ubuntu", ["sh", "-c"])
    assert "/mnt/c/skill.md" in fake.commands[0][-1]
    assert (claude / "skills" / "img-zoom" / "SKILL.md").is_file()


def _run_skill_script(tmp_path: Path, *, installed: bool) -> Path:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    if installed:
        local_bin = home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        tool = local_bin / "img-zoom"
        tool.write_text("#!/bin/sh\n", encoding="utf-8")
        tool.chmod(0o755)
    source = tmp_path / "SKILL.md"
    source.write_text("skill", encoding="utf-8")
    subprocess.run(
        ["/bin/sh", "-c", _claude_skill_wsl_install_script(str(source), "img-zoom")],
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return home / ".claude" / "skills" / "img-zoom" / "SKILL.md"


@_posix_only
def test_wsl_skill_script_writes_the_skill_when_img_zoom_is_installed(tmp_path: Path) -> None:
    assert _run_skill_script(tmp_path, installed=True).read_text(encoding="utf-8") == "skill"


@_posix_only
def test_wsl_skill_script_skips_when_img_zoom_is_missing(tmp_path: Path) -> None:
    assert not _run_skill_script(tmp_path, installed=False).exists()


def test_img_zoom_skill_is_model_invocable_and_names_the_portable_python() -> None:
    content = template_path("img-zoom-skill.md").read_text(encoding="utf-8")
    front_matter = content.split("---")[1]

    assert "name: img-zoom" in front_matter
    assert "description: " in front_matter
    assert "disable-model-invocation" not in front_matter
    assert '"$(img-zoom --python)"' in content
    assert "bin/python" not in content


@pytest.mark.parametrize("include_claude", [True, False])
def test_deploy_all_writes_the_skill_only_with_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, include_claude: bool
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    claude = _home_with_img_zoom(tmp_path)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    monkeypatch.setattr(runner, "run", lambda *a, **_k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(runner, "which", lambda _command: None)
    deploy_all(
        runner, platform, include_starship=False, include_claude=include_claude, no_sudo=True
    )

    assert (claude / "skills" / "img-zoom" / "SKILL.md").exists() is include_claude


_REPO = Path(__file__).resolve().parents[2]


def test_the_basicly_pin_is_the_installed_harness_version() -> None:
    install = json.loads(
        (_REPO / ".basicly" / "state" / "install.json").read_text(encoding="utf-8")
    )
    version = install["basicly_version"]

    assert harness.basicly_ref() == f"v{version}"
    assert harness.basicly_spec() == (
        "https://github.com/niksavis/basicly/releases/download/"
        f"v{version}/basicly-{version}-py3-none-any.whl"
    )


def test_configs_holds_no_hand_written_basicly_pin() -> None:
    source = (_REPO / "terminal_setup" / "configs.py").read_text(encoding="utf-8")

    assert re.search(r"basicly/releases/download/v?\d", source) is None
    assert re.search(r"BASICLY_REF\s*=", source) is None


def test_a_built_package_reads_the_packaged_harness_version(tmp_path: Path) -> None:
    package = tmp_path / "site" / "terminal_setup"
    package.mkdir(parents=True)
    (package / harness.PACKAGED_NAME).write_text('{"basicly_version": "1.2.3"}', encoding="utf-8")

    assert harness.basicly_ref(package) == "v1.2.3"


@pytest.mark.parametrize(
    "content", ["{}", '{"basicly_version": "0.47"}', '{"basicly_version": "v0.47.1"}', "[]", "{"]
)
def test_a_malformed_harness_version_stops_by_name(tmp_path: Path, content: str) -> None:
    package = tmp_path / "terminal_setup"
    package.mkdir()
    (package / harness.PACKAGED_NAME).write_text(content, encoding="utf-8")

    with pytest.raises(
        harness.HarnessVersionError, match=r"basicly harness version in .*_harness\.json"
    ):
        harness.basicly_ref(package)


def test_a_missing_harness_version_stops_by_name(tmp_path: Path) -> None:
    package = tmp_path / "terminal_setup"
    package.mkdir()

    with pytest.raises(harness.HarnessVersionError, match="basicly harness version is missing"):
        harness.basicly_ref(package)


def test_setup_stops_before_any_step_on_a_bad_harness_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_args: object) -> str:
        raise harness.HarnessVersionError("the basicly harness version in X is None; expected Y.")

    def no_step(*_args: object) -> int:
        raise AssertionError("setup ran a step")

    monkeypatch.setattr(harness, "harness_version", refuse)
    monkeypatch.setattr(cli, "_dispatch", no_step)

    assert cli.main(["--dry-run"]) == 1
    captured = capsys.readouterr()
    assert "the basicly harness version in X" in captured.out + captured.err


def test_the_pinned_harness_carries_no_tool_skills() -> None:
    catalog = [
        path.name
        for path in (_REPO / ".basicly" / "core" / "skills").iterdir()
        if path.name.startswith("tool-")
    ]

    assert catalog == []
    assert (_REPO / ".basicly" / "core" / "skills" / CLI_TOOLS_SKILL).is_dir()


_BUNDLE_SCRIPT = _REPO / ".scripts" / "bundle_cli_tools_skill.py"


def _bundle_tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _generated(text: str = "") -> str:
    return f"---\nname: x\n---\n{GENERATED_SKILL_MARKER}\n{text}"


def test_the_bundled_cli_tools_skill_ships_inside_the_package() -> None:
    bundle = cli_tools_bundle()
    pyproject = tomllib.loads((_REPO / "pyproject.toml").read_text(encoding="utf-8"))
    globs = pyproject["tool"]["setuptools"]["package-data"]["terminal_setup"]
    package = Path(configs_module.__file__).resolve().parent

    files = [path.relative_to(package) for path in sorted(bundle.rglob("*")) if path.is_file()]

    assert bundle.parent == package / "templates"
    assert Path("templates/cli-tools/SKILL.md") in files
    assert all(any(file.full_match(glob) for glob in globs) for file in files), files


def test_the_bundled_cli_tools_skill_carries_the_basicly_marker_and_references() -> None:
    bundled = _bundle_tree(cli_tools_bundle())

    assert GENERATED_SKILL_MARKER in bundled["SKILL.md"]
    assert [name for name in bundled if name.startswith("references/")] != []


def _load_bundle_script() -> object:
    spec = importlib.util.spec_from_file_location("bundle_cli_tools_skill", _BUNDLE_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundle_check_names_each_differing_file() -> None:
    script = cast("Any", _load_bundle_script())

    found = script.differences(
        {"SKILL.md": "a", "references/old.md": "x", "references/rg.md": "1"},
        {"SKILL.md": "a", "references/new.md": "y", "references/rg.md": "2"},
    )

    assert found == [
        "missing from the bundle: references/new.md",
        "not in the pinned skill: references/old.md",
        "differs from the pinned skill: references/rg.md",
    ]


@pytest.mark.parametrize(
    ("ci", "code", "expected"), [(False, 0, "skipped here"), (True, 1, "did not run")]
)
def test_the_bundle_check_skips_locally_and_fails_in_ci_without_the_wheel(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ci: bool,
    code: int,
    expected: str,
) -> None:
    script = cast("Any", _load_bundle_script())
    modes: list[bool] = []

    def no_wheel(_spec: str, _home: Path, *, offline: bool) -> subprocess.CompletedProcess[str]:
        modes.append(offline)
        return subprocess.CompletedProcess([], 2, "", "error: not in the cache")

    monkeypatch.setattr(script, "render", no_wheel)

    assert script.check("spec", ci=ci) == code
    assert modes == [not ci]
    captured = capsys.readouterr()
    assert expected in captured.out + captured.err


def test_the_bundle_follows_a_staged_basicly_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    script = cast("Any", _load_bundle_script())
    refreshed: list[str] = []
    added: list[list[str]] = []

    def fake_refresh(spec: str, _bundle: Path, **_options: object) -> int:
        refreshed.append(spec)
        return 0

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        added.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(script, "refresh", fake_refresh)
    monkeypatch.setattr(script.subprocess, "run", fake_run)
    bundle = script.BUNDLE

    assert script.refresh_staged(["README.md"], "spec", bundle) == 0
    assert (refreshed, added) == ([], [])
    assert script.refresh_staged([".basicly/state/install.json"], "spec", bundle) == 0
    assert refreshed == ["spec"]
    assert added == [["git", "add", "-A", "--", "terminal_setup/templates/cli-tools"]]


def test_the_hook_refresh_refuses_a_pin_that_removes_a_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = cast("Any", _load_bundle_script())
    bundle = script.ROOT / "terminal_setup" / "templates" / "cli-tools-probe"
    monkeypatch.setattr(script, "write_bundle", lambda *_a: pytest.fail("the hook wrote files"))

    def new_pin(_spec: str, home: Path, **_options: object) -> subprocess.CompletedProcess[str]:
        skill = home / ".claude" / "skills" / "cli-tools"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(script, "render", new_pin)
    monkeypatch.setattr(
        script,
        "tree",
        lambda root: (
            {"SKILL.md": "old", "references/gone.md": "x"}
            if root == bundle
            else {"SKILL.md": "new"}
        ),
    )

    assert script.refresh_staged([".basicly/state/install.json"], "spec", bundle) == 1
    err = capsys.readouterr().err
    assert "the new pin removes terminal_setup/templates/cli-tools-probe/references/gone.md" in err
    assert "git add -A terminal_setup/templates/cli-tools-probe, then commit again" in err
    assert not bundle.exists()


def _run_cli_tools_wsl_script(home: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/sh", "-c", _cli_tools_wsl_script(str(cli_tools_bundle()))],
        env={"HOME": str(home), "PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        check=True,
    )


@_posix_only
def test_cli_tools_wsl_script_copies_the_bundle_and_skips_while_current(tmp_path: Path) -> None:
    (tmp_path / ".claude").mkdir()

    _run_cli_tools_wsl_script(tmp_path)
    second = _run_cli_tools_wsl_script(tmp_path)

    skill = tmp_path / ".claude" / "skills" / CLI_TOOLS_SKILL
    assert _bundle_tree(skill) == _bundle_tree(cli_tools_bundle())
    recorded = tmp_path / ".local" / "share" / "terminal-setup" / "cli-tools-skill"
    assert recorded.read_text(encoding="utf-8") == harness.basicly_spec() + "\n"
    assert "skill is current" in second.stdout


@_posix_only
def test_cli_tools_wsl_script_replaces_old_files_prunes_tool_skills_and_keeps_yours(
    tmp_path: Path,
) -> None:
    skills = tmp_path / ".claude" / "skills"
    for name, text in [
        ("cli-tools/SKILL.md", _generated()),
        ("cli-tools/references/gone.md", "old"),
        ("tool-rg/SKILL.md", _generated()),
        ("tool-mine/SKILL.md", "mine"),
    ]:
        (skills / name).parent.mkdir(parents=True, exist_ok=True)
        (skills / name).write_text(text, encoding="utf-8")

    _run_cli_tools_wsl_script(tmp_path)

    assert _bundle_tree(skills / CLI_TOOLS_SKILL) == _bundle_tree(cli_tools_bundle())
    assert sorted(path.name for path in skills.iterdir()) == ["cli-tools", "tool-mine"]


@_posix_only
def test_cli_tools_wsl_script_keeps_an_unmarked_cli_tools_skill(tmp_path: Path) -> None:
    skill = tmp_path / ".claude" / "skills" / CLI_TOOLS_SKILL / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine", encoding="utf-8")

    result = _run_cli_tools_wsl_script(tmp_path)

    assert skill.read_text(encoding="utf-8") == "mine"
    assert "is yours" in result.stdout


@_posix_only
def test_cli_tools_wsl_script_skips_without_claude_dir(tmp_path: Path) -> None:
    result = _run_cli_tools_wsl_script(tmp_path)

    assert "skipping the cli-tools skills" in result.stdout
    assert not (tmp_path / ".claude").exists()


def test_deploy_cli_tools_skills_native_copies_the_bundle_without_a_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    skills = _make_claude_home(tmp_path) / "skills"
    (skills / "tool-rg").mkdir(parents=True)
    (skills / "tool-rg" / "SKILL.md").write_text(_generated(), encoding="utf-8")
    (skills / "tool-mine").mkdir()
    (skills / "tool-mine" / "SKILL.md").write_text("mine", encoding="utf-8")
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)
    platform = make_platform(OperatingSystem.LINUX, tmp_path)

    deploy_claude_cli_tools_skills(runner, platform)
    deploy_claude_cli_tools_skills(runner, platform)

    assert fake.commands == []
    assert _bundle_tree(skills / CLI_TOOLS_SKILL) == _bundle_tree(cli_tools_bundle())
    assert sorted(path.name for path in skills.iterdir()) == ["cli-tools", "tool-mine"]
    recorded = tmp_path / ".local" / "share" / "terminal-setup" / "cli-tools-skill"
    assert recorded.read_text(encoding="utf-8") == harness.basicly_spec() + "\n"
    assert any("skill is current" in message for message in reporter.messages)


def test_deploy_cli_tools_skills_native_keeps_an_unmarked_cli_tools_skill(tmp_path: Path) -> None:
    skill = _make_claude_home(tmp_path) / "skills" / CLI_TOOLS_SKILL / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine", encoding="utf-8")
    reporter = RecordingReporter()

    deploy_claude_cli_tools_skills(
        Runner(dry_run=False, reporter=reporter), make_platform(OperatingSystem.LINUX, tmp_path)
    )

    assert skill.read_text(encoding="utf-8") == "mine"
    assert any("is yours" in message for message in reporter.messages)


@pytest.mark.parametrize("unreachable", [{}, {"Ubuntu": "cannot reach"}])
def test_deploy_cli_tools_skills_windows_copies_both_sides_without_uv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unreachable: dict[str, str]
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._to_wsl_path", lambda *_a: "/mnt/c/bundle")
    monkeypatch.setattr("terminal_setup.prerequisites._UNREACHABLE", unreachable)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    _make_claude_home(tmp_path)
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)

    deploy_claude_cli_tools_skills(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))

    wsl = wsl_exec_command("Ubuntu", ["sh", "-c", _cli_tools_wsl_script("/mnt/c/bundle")])
    assert fake.commands == [wsl]
    assert "uv" not in shlex.split(wsl[-1])
    skill = tmp_path / ".claude" / "skills" / CLI_TOOLS_SKILL
    assert _bundle_tree(skill) == _bundle_tree(cli_tools_bundle())
    recorded = tmp_path / "AppData" / "Local" / "terminal-setup" / "cli-tools-skill"
    assert recorded.read_text(encoding="utf-8") == harness.basicly_spec() + "\n"
    assert runner.failures == []


def test_deploy_cli_tools_skills_windows_skips_native_without_claude_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._to_wsl_path", lambda *_a: "/mnt/c/bundle")
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)

    deploy_claude_cli_tools_skills(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))

    assert len(fake.commands) == 1
    assert any("skipping the cli-tools skills" in message for message in reporter.messages)


def test_scripted_claude_steps_print_labels_not_scripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._to_wsl_path", lambda *_a: "/mnt/c/source")
    monkeypatch.setenv("UV", "uv.exe")
    _make_claude_home(tmp_path)
    runner = Runner(dry_run=True, reporter=ConsoleReporter())
    monkeypatch.setattr(runner, "which", lambda _command: None)
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path)

    deploy_claude_statusline(runner, platform)
    deploy_claude_img_zoom_skill(runner, platform)
    deploy_claude_cli_tools_skills(runner, platform)

    out = capsys.readouterr().out
    assert "not detected" not in out
    assert "wsl -d Ubuntu --exec sh: install the Claude Code status line" in out
    assert "wsl -d Ubuntu --exec sh: install the img-zoom skill" in out
    assert "wsl -d Ubuntu --exec sh: install the basicly cli-tools skills" in out


ATTRIBUTION_OFF = {"commit": "", "pr": "", "sessionUrl": False}
OWN_ATTRIBUTION = {"attribution": {"commit": "By me"}, "theme": "dark"}
ATTRIBUTION_CASES = [
    pytest.param(None, {"attribution": ATTRIBUTION_OFF}, id="no-file"),
    pytest.param({}, {"attribution": ATTRIBUTION_OFF}, id="no-key"),
    pytest.param(
        {"theme": "dark", "hooks": {"Stop": []}},
        {"theme": "dark", "hooks": {"Stop": []}, "attribution": ATTRIBUTION_OFF},
        id="other-keys",
    ),
    pytest.param(OWN_ATTRIBUTION, OWN_ATTRIBUTION, id="own-attribution"),
    pytest.param({"attribution": False}, {"attribution": False}, id="attribution-false"),
    pytest.param({"attribution": None}, {"attribution": None}, id="attribution-null"),
    pytest.param({"includeCoAuthoredBy": True}, {"includeCoAuthoredBy": True}, id="old-key-true"),
    pytest.param({"includeCoAuthoredBy": None}, {"includeCoAuthoredBy": None}, id="old-key-null"),
    pytest.param(
        {"includeCoAuthoredBy": False},
        {"includeCoAuthoredBy": False, "attribution": ATTRIBUTION_OFF},
        id="old-key-false",
    ),
]
UNREADABLE_SETTINGS = ["{broken", "", "[]", '"text"']


def _run_wsl_attribution(
    tmp_path: Path, home: Path, *, jq: bool = True
) -> subprocess.CompletedProcess[str]:
    system_bin = tmp_path / "bin"
    system_bin.mkdir(exist_ok=True)
    for tool in ("cp", "mv", "rm", "mktemp", "readlink", "cat", *(("jq",) if jq else ())):
        found = shutil.which(tool)
        assert found is not None, tool
        if not (system_bin / tool).exists():
            (system_bin / tool).symlink_to(found)
    result = subprocess.run(
        [shutil.which("sh") or "sh", "-c", configs_module._claude_wsl_attribution_script()],
        env={"HOME": str(home), "PATH": str(system_bin)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result


@pytest.mark.parametrize(("before", "after"), ATTRIBUTION_CASES)
def test_attribution_default_is_written_once_and_keeps_the_choice_of_the_user(
    tmp_path: Path, before: dict[str, object] | None, after: dict[str, object]
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    text = None if before is None else json.dumps(before)
    if text is not None:
        settings.write_text(text, encoding="utf-8")
    platform = make_platform(OperatingSystem.LINUX, tmp_path)

    deploy_claude_attribution(Runner(dry_run=False), platform)

    first = settings.read_text(encoding="utf-8")
    assert json.loads(first) == after
    assert before != after or first == text
    deploy_claude_attribution(Runner(dry_run=False), platform)
    assert settings.read_text(encoding="utf-8") == first


@_posix_only
@pytest.mark.parametrize(("before", "after"), ATTRIBUTION_CASES)
def test_wsl_attribution_default_is_written_once_and_keeps_the_choice_of_the_user(
    tmp_path: Path, before: dict[str, object] | None, after: dict[str, object]
) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    text = None if before is None else json.dumps(before)
    if text is not None:
        settings.write_text(text, encoding="utf-8")

    _run_wsl_attribution(tmp_path, home)

    first = settings.read_text(encoding="utf-8")
    assert json.loads(first) == after
    assert before != after or first == text
    _run_wsl_attribution(tmp_path, home)
    assert settings.read_text(encoding="utf-8") == first
    assert [path.name for path in settings.parent.iterdir()] == ["settings.json"]


@pytest.mark.parametrize("text", UNREADABLE_SETTINGS)
def test_attribution_leaves_settings_that_are_no_json_object(tmp_path: Path, text: str) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text(text, encoding="utf-8")
    deploy_claude_attribution(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, tmp_path))
    assert settings.read_text(encoding="utf-8") == text


@_posix_only
@pytest.mark.parametrize("text", UNREADABLE_SETTINGS)
def test_wsl_attribution_leaves_settings_that_are_no_json_object(tmp_path: Path, text: str) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_text(text, encoding="utf-8")
    assert "WARN" in _run_wsl_attribution(tmp_path, home).stdout
    assert settings.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("method", ["read_bytes", "write_text"])
def test_attribution_warns_and_goes_on_when_the_settings_file_is_not_accessible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    settings = _make_claude_home(tmp_path) / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    reporter = RecordingReporter()

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("refused")

    with monkeypatch.context() as patch:
        patch.setattr(Path, method, refuse)
        deploy_claude_attribution(
            Runner(dry_run=False, reporter=reporter),
            make_platform(OperatingSystem.LINUX, tmp_path),
        )
    assert settings.read_text(encoding="utf-8") == "{}"
    assert any(
        "settings.json" in message and "could not" in message for message in reporter.messages
    )


@_posix_only
@pytest.mark.parametrize(
    "content",
    [b'{"name": "caf\xe9"}', b'{"caf\xe9": 1}', b'{"attribution": {"commit": "mine"}}\n{"b": 2}'],
)
def test_wsl_attribution_leaves_settings_that_jq_would_damage(
    tmp_path: Path, content: bytes
) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_bytes(content)
    assert "WARN" in _run_wsl_attribution(tmp_path, home).stdout
    assert settings.read_bytes() == content


@_posix_only
def test_wsl_attribution_keeps_a_linked_settings_file_and_its_mode(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    real = tmp_path / "dotfiles.json"
    real.write_text("{}", encoding="utf-8")
    real.chmod(0o640)
    settings.symlink_to(real)
    _run_wsl_attribution(tmp_path, home)
    assert settings.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8")) == {"attribution": ATTRIBUTION_OFF}
    assert real.stat().st_mode & 0o777 == 0o640


@_posix_only
def test_wsl_attribution_warns_and_writes_nothing_without_jq(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    assert "jq not found" in _run_wsl_attribution(tmp_path, home, jq=False).stdout
    assert not settings.exists()


def test_attribution_writes_nothing_without_claude_code(tmp_path: Path) -> None:
    deploy_claude_attribution(Runner(dry_run=False), make_platform(OperatingSystem.LINUX, tmp_path))
    assert not (tmp_path / ".claude").exists()


def test_attribution_on_windows_covers_the_distro_and_the_host_without_git_bash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr("terminal_setup.configs._find_git_bash", lambda _platform: None)
    settings = _make_claude_home(tmp_path) / "settings.json"
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    fake = _FakeRun()
    monkeypatch.setattr(runner, "run", fake)

    deploy_claude_attribution(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))

    assert fake.commands == [
        wsl_exec_command("Ubuntu", ["sh", "-c", configs_module._claude_wsl_attribution_script()])
    ]
    assert json.loads(settings.read_text(encoding="utf-8")) == {"attribution": ATTRIBUTION_OFF}


def test_attribution_on_windows_shows_a_warning_of_the_distro_and_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    reporter = RecordingReporter()
    runner = Runner(dry_run=False, reporter=reporter)
    done = subprocess.CompletedProcess([], 0, "WARN: jq not found\n", "")
    monkeypatch.setattr(runner, "run", lambda *_a, **_k: done)
    deploy_claude_attribution(runner, make_platform(OperatingSystem.WINDOWS, tmp_path))
    assert "jq not found" in reporter.messages


@pytest.mark.parametrize("include_claude", [True, False])
def test_skip_claude_skips_the_attribution_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, include_claude: bool
) -> None:
    calls: list[str] = []
    for name in dir(configs_module):
        if name.startswith(("deploy_", "set_")) and name != "deploy_all":
            monkeypatch.setattr(
                configs_module, name, lambda *_a, _name=name, **_k: calls.append(_name)
            )
    configs_module.deploy_all(
        Runner(dry_run=True, reporter=RecordingReporter()),
        make_platform(OperatingSystem.LINUX, tmp_path),
        include_claude=include_claude,
    )
    assert ("deploy_claude_attribution" in calls) is include_claude


def _run_wsl_statusline(
    tmp_path: Path, home: Path, *, writable: bool = True, source: Path | None = None
) -> subprocess.CompletedProcess[str]:
    system_bin = tmp_path / "bin"
    system_bin.mkdir(exist_ok=True)
    for tool in ("cp", "mv", "rm", "mktemp", "readlink", "cat", "jq"):
        found = shutil.which(tool if writable or tool != "mktemp" else "false")
        assert found is not None, tool
        if not (system_bin / tool).exists():
            (system_bin / tool).symlink_to(found)
    script = configs_module._claude_wsl_install_script(
        str(source or template_path("statusline.sh")), nerdfont=True
    )
    return _run_wsl_script(script, home, system_bin)


def _run_wsl_script(script: str, home: Path, system_bin: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [shutil.which("sh") or "sh", "-c", script],
        env={"HOME": str(home), "PATH": str(system_bin)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result


@_posix_only
@pytest.mark.parametrize("content", [None, '{"theme": "dark"}'])
def test_wsl_status_line_warns_and_leaves_the_settings_when_the_script_copy_fails(
    tmp_path: Path, content: str | None
) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    if content is not None:
        settings.write_text(content, encoding="utf-8")
    result = _run_wsl_statusline(tmp_path, home, source=tmp_path / "missing.sh")
    assert f"WARN: could not write {settings.parent / 'statusline.sh'}" in result.stdout
    assert (settings.read_text(encoding="utf-8") if settings.exists() else None) == content


@_posix_only
@pytest.mark.parametrize("script_name", ["statusline", "attribution"])
def test_wsl_settings_that_another_program_changes_before_the_replace_stay(
    tmp_path: Path, script_name: str
) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    system_bin = tmp_path / "bin"
    system_bin.mkdir()
    for tool in ("cp", "mv", "rm", "mktemp", "readlink", "cat"):
        found = shutil.which(tool)
        assert found is not None, tool
        (system_bin / tool).symlink_to(found)
    real_jq = shutil.which("jq")
    assert real_jq is not None
    changed = '{"theme": "light"}'
    fake_jq = system_bin / "jq"
    fake_jq.write_text(
        f'#!/bin/sh\n{shlex.quote(real_jq)} "$@"\ncode=$?\n'
        f'case "$1" in --arg*) printf %s {shlex.quote(changed)} > '
        f"{shlex.quote(str(settings))};; esac\nexit $code\n",
        encoding="utf-8",
    )
    fake_jq.chmod(0o755)
    script = {
        "statusline": configs_module._claude_wsl_install_script(
            str(template_path("statusline.sh")), nerdfont=True
        ),
        "attribution": configs_module._claude_wsl_attribution_script(),
    }[script_name]
    result = _run_wsl_script(script, home, system_bin)
    assert "WARN: " in result.stdout
    assert "another program changed it" in result.stdout
    assert settings.read_text(encoding="utf-8") == changed
    assert not list(settings.parent.glob("settings.json.*"))


@_posix_only
@pytest.mark.skipif(
    sys.platform != "win32" and os.geteuid() == 0, reason="root can write a read-only file"
)
def test_wsl_status_line_warns_and_leaves_a_read_only_settings_file(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    settings.chmod(0o444)
    assert "WARN: could not write" in _run_wsl_statusline(tmp_path, home).stdout
    assert settings.read_text(encoding="utf-8") == '{"theme": "dark"}'
    assert sorted(path.name for path in settings.parent.iterdir()) == [
        "settings.json",
        "statusline.sh",
    ]


@_posix_only
def test_wsl_status_line_keeps_a_linked_settings_file_and_its_mode(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    real = tmp_path / "dotfiles.json"
    real.write_text('{"theme": "dark"}', encoding="utf-8")
    real.chmod(0o640)
    settings.symlink_to(real)
    for _ in range(2):
        _run_wsl_statusline(tmp_path, home)
    assert settings.is_symlink()
    written = json.loads(real.read_text(encoding="utf-8"))
    assert written["theme"] == "dark"
    assert written["statusLine"]["command"] == "bash ~/.claude/statusline.sh"
    assert real.stat().st_mode & 0o777 == 0o640
    assert sorted(path.name for path in tmp_path.iterdir()) == ["bin", "dotfiles.json", "home"]


@_posix_only
def test_wsl_status_line_warns_when_the_settings_folder_is_not_writable(tmp_path: Path) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_text('{"theme": "dark"}', encoding="utf-8")
    result = _run_wsl_statusline(tmp_path, home, writable=False)
    assert "WARN: could not write" in result.stdout
    assert settings.read_text(encoding="utf-8") == '{"theme": "dark"}'


@_posix_only
@pytest.mark.parametrize("content", [b"", b"[]", b'{"name": "caf\xe9"}', b'{"a": 1}\n{"b": 2}'])
def test_wsl_status_line_leaves_unusable_settings_unchanged(tmp_path: Path, content: bytes) -> None:
    home = tmp_path / "home"
    settings = _make_claude_home(home) / "settings.json"
    settings.write_bytes(content)
    assert "WARN" in _run_wsl_statusline(tmp_path, home).stdout
    assert settings.read_bytes() == content


@_posix_only
def test_wsl_status_line_uses_the_jq_that_setup_installs_in_local_bin(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    local_bin = home / ".local" / "bin"
    local_bin.mkdir(parents=True)
    fake_jq = local_bin / "jq"
    fake_jq.write_text('#!/bin/sh\nprintf \'{"statusLine": "set"}\'\n')
    fake_jq.chmod(0o755)
    system_bin = tmp_path / "bin"
    system_bin.mkdir()
    for tool in ("cp", "mv", "rm", "mktemp", "readlink", "cat"):
        found = shutil.which(tool)
        assert found is not None
        (system_bin / tool).symlink_to(found)
    script = configs_module._claude_wsl_install_script(
        str(template_path("statusline.sh")), nerdfont=True
    )

    result = subprocess.run(
        [shutil.which("sh") or "sh", "-c", script],
        env={"HOME": str(home), "PATH": str(system_bin)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "jq not found" not in result.stdout
    assert json.loads((home / ".claude" / "settings.json").read_text()) == {"statusLine": "set"}


@_posix_only
@pytest.mark.parametrize(
    ("existing", "tap", "expected"),
    [
        (STATUSLINE_WRAPPED, False, STATUSLINE_WRAPPED),
        (
            "my-wrapper -- bash ~/.claude/statusline.sh",
            True,
            "my-wrapper -- bash ~/.claude/statusline.sh",
        ),
        ("bash ~/.claude/statusline.sh", True, STATUSLINE_WRAPPED),
        (None, True, STATUSLINE_WRAPPED),
        ("bash ~/.claude/statusline.sh", False, "bash ~/.claude/statusline.sh"),
        (None, False, "bash ~/.claude/statusline.sh"),
    ],
)
def test_wsl_status_line_keeps_a_wrapper_and_wraps_when_the_tap_is_on_path(
    tmp_path: Path, existing: str | None, expected: str, *, tap: bool
) -> None:
    home = tmp_path / "home"
    claude = home / ".claude"
    claude.mkdir(parents=True)
    settings: dict[str, object] = {"theme": "dark"}
    if existing is not None:
        settings["statusLine"] = {"type": "command", "command": existing, "padding": 0}
    (claude / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    local_bin = home / ".local" / "bin"
    local_bin.mkdir(parents=True)
    if tap:
        (local_bin / "orch-statusline-tap").write_text("#!/bin/sh\n", encoding="utf-8")
        (local_bin / "orch-statusline-tap").chmod(0o755)
    system_bin = tmp_path / "bin"
    system_bin.mkdir()
    for tool in ("cp", "mv", "rm", "mktemp", "readlink", "cat", "jq"):
        found = shutil.which(tool)
        assert found is not None, tool
        (system_bin / tool).symlink_to(found)
    script = configs_module._claude_wsl_install_script(
        str(template_path("statusline.sh")), nerdfont=True
    )

    result = subprocess.run(
        [shutil.which("sh") or "sh", "-c", script],
        env={"HOME": str(home), "PATH": str(system_bin)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    written = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert written["theme"] == "dark"
    assert written["statusLine"]["command"] == expected
    assert (claude / "statusline.sh").exists()


def _windows_host_wezterm_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr("terminal_setup.configs.is_running_in_wsl", lambda: False)
    monkeypatch.setattr(
        "terminal_setup.configs._to_wsl_path", lambda _runner, _distro, source: str(source)
    )
    platform = make_platform(OperatingSystem.WINDOWS, tmp_path / "windows")
    runner = Runner(dry_run=False, reporter=RecordingReporter())
    commands: list[list[str]] = []
    monkeypatch.setattr(
        runner,
        "run",
        lambda command, **_kwargs: (
            commands.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )
    deploy_all(runner, platform, include_starship=False, include_claude=False, no_sudo=True)
    scripts = [command[-1] for command in commands if ".config/wezterm" in command[-1]]
    assert len(scripts) == 1
    return scripts[0]


def _run_in_wsl_home(script: str, home: Path) -> Path:
    subprocess.run(
        ["/bin/sh", "-c", script],
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return home / ".config" / "wezterm" / "wezterm.lua"


@_posix_only
@pytest.mark.parametrize("wezterm_in_wsl", ["command", "config"])
def test_windows_host_setup_refreshes_the_wezterm_config_in_wsl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wezterm_in_wsl: str
) -> None:
    script = _windows_host_wezterm_script(tmp_path, monkeypatch)
    home = tmp_path / "wsl-home"
    if wezterm_in_wsl == "command":
        local_bin = home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "wezterm").write_text("#!/bin/sh\n", encoding="utf-8")
        (local_bin / "wezterm").chmod(0o755)
    else:
        (home / ".config" / "wezterm").mkdir(parents=True)
        (home / ".config" / "wezterm" / "wezterm.lua").write_text("old", encoding="utf-8")

    written = _run_in_wsl_home(script, home)

    windows_config = tmp_path / "windows"
    deployed = next(windows_config.rglob("wezterm.lua")).read_text(encoding="utf-8")
    assert written.read_text(encoding="utf-8") == deployed


@_posix_only
def test_windows_host_setup_adds_no_wezterm_config_to_wsl_without_wezterm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _windows_host_wezterm_script(tmp_path, monkeypatch)
    home = tmp_path / "wsl-home"
    home.mkdir()

    assert not _run_in_wsl_home(script, home).exists()
