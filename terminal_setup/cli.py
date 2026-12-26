from __future__ import annotations

import argparse
import os
import shlex
import subprocess  # nosec B404
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial, wraps
from pathlib import Path
from typing import Concatenate

from . import (
    __version__,
    agents,
    configs,
    harness,
    platform,
    prerequisites,
    progress,
    release_install,
    terminal_command,
    windows_tools,
)
from . import status as tool_status
from .platform import is_running_in_wsl, rerun_command, setup_command, wsl_exec_command
from .runner import ConsoleReporter, Reporter, Runner

REMOVED_OPTIONS = {
    "--user-install": "a user-local install is the default; run: terminal-setup",
    "--report": "run terminal-setup, then: terminal-setup --only report",
    "--only check": "--only report runs the same check first; run: terminal-setup --only report",
}


class _Removed(argparse.Action):
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        _namespace: argparse.Namespace,
        _values: object,
        option_string: str | None = None,
    ) -> None:
        name = option_string or self.dest
        parser.error(f"{name} was removed: {REMOVED_OPTIONS[name]}")


def _only_mode(value: str) -> str:
    if value == "check":
        raise argparse.ArgumentTypeError(
            f"--only check was removed: {REMOVED_OPTIONS['--only check']}"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terminal-setup",
        description="Install and configure a cross-platform terminal environment.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  terminal-setup                 user-local install and configuration (no admin)\n"
            "  terminal-setup --system-install install system-wide via the package manager\n"
            "  terminal-setup --dry-run       preview the steps without making changes\n"
            "  terminal-setup --only config   re-apply configuration only (no package installs)\n"
            "  terminal-setup --only report   print the verification report, then exit\n"
            "  terminal-setup --unattended    full run that never prompts (scripts, agents)\n"
            "  terminal-setup --agents all    also install Claude Code, Copilot CLI and Codex\n"
            "  terminal-setup --skip-claude   install everything except the Claude status line\n"
            "  terminal-setup --no-nerd-font  use the universal (no Nerd Font) status line\n"
        ),
    )

    run = parser.add_argument_group("run options")
    run.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the steps that would be executed without making changes.",
    )
    run.add_argument(
        "--verbose",
        action="store_true",
        help="Print every step and file on the screen instead of one line per phase.",
    )
    run.add_argument(
        "--only",
        type=_only_mode,
        choices=("config", "report", "status"),
        metavar="{config,report}",
        help=(
            "Limit the run to one phase and exit: 'config' re-applies configuration without "
            "installing packages, 'report' checks the prerequisites and prints the verification "
            "report."
        ),
    )
    run.add_argument(
        "--unattended",
        action="store_true",
        help=(
            "Never prompt: answer 'no' to every question, keep system versions, and install "
            "missing WSL system packages as root through 'wsl -u root' or passwordless sudo, "
            "or print the command when neither works. The WSL distro packages are upgraded "
            "only with --update."
        ),
    )
    run.add_argument("--report", action=_Removed, nargs=0, help=argparse.SUPPRESS, default=None)

    skip = parser.add_argument_group("skip components")
    skip.add_argument(
        "--skip-vscode",
        action="store_true",
        help="Skip VS Code settings and extension configuration.",
    )
    skip.add_argument(
        "--skip-starship",
        action="store_true",
        help="Skip starship prompt installation and configuration.",
    )
    skip.add_argument(
        "--skip-claude",
        action="store_true",
        help="Skip the Claude Code status line (installed by default when ~/.claude exists).",
    )

    status_line = parser.add_argument_group("status line")
    status_line.add_argument(
        "--no-nerd-font",
        action="store_true",
        dest="no_nerd_font",
        help="Install the universal (no Nerd Font) build of the Claude Code status line.",
    )

    install = parser.add_argument_group("install behavior")
    install.add_argument(
        "--system-install",
        action="store_true",
        dest="system_install",
        help=(
            "Install tools system-wide with the OS package manager (apt/brew), using "
            "sudo/admin. Default is a user-local install into ~/.local without admin rights."
        ),
    )
    install.add_argument(
        "--user-install",
        action=_Removed,
        nargs=0,
        help=argparse.SUPPRESS,
        default=None,
    )
    install.add_argument(
        "--no-sudo",
        action="store_true",
        dest="no_sudo",
        help=(
            "Never use sudo: force the user-local install path everywhere (the default on "
            "Windows and WSL), and print the apt command for missing WSL system packages "
            "instead of offering to run it."
        ),
    )
    install.add_argument(
        "--update",
        action="store_true",
        help=(
            "Also upgrade every installed package of the WSL distro (apt upgrade). Without it, "
            "setup still updates every tool it installed in your user profile."
        ),
    )
    install.add_argument(
        "--agents",
        type=agents.parse_agents,
        default=(),
        metavar="NAMES",
        help=(
            "Install these coding agents when they are absent: a comma list of claude, "
            "copilot and codex, or all. Setup also updates the agents that are already "
            "installed."
        ),
    )
    install.add_argument(
        "--herdr",
        action="store_true",
        help=(
            "Install herdr, the runtime that keeps coding agents running, in WSL, on Linux "
            "and on macOS. Setup also updates an herdr that is already installed."
        ),
    )
    install.add_argument(
        "--just",
        action="store_true",
        help=(
            "Install just, a command runner. Setup also updates a just that is already installed."
        ),
    )
    install.add_argument(
        "--direnv",
        action="store_true",
        help=(
            "Install direnv, which loads the environment of a folder, in WSL, on Linux and on "
            "macOS. Setup also updates a direnv that is already installed."
        ),
    )
    install.add_argument(
        "--git-lfs",
        action="store_true",
        help=(
            "Install git-lfs, which stores large files outside Git, in WSL, on Linux and on "
            "macOS. Setup also updates a git-lfs that is already installed."
        ),
    )
    install.add_argument(
        "--winget-versions",
        choices=("keep", "replace"),
        dest="winget_versions",
        help=(
            "Windows only: how to handle a tool that winget installed in your user profile. "
            "'replace' installs the setup copy, uninstalls the winget copy and removes its PATH "
            "entry; 'keep' leaves it. Prompts per tool when unset; --unattended keeps."
        ),
    )
    install.add_argument(
        "--system-versions",
        choices=("keep", "uninstall"),
        dest="system_versions",
        help=(
            "How to handle a system-wide tool version when a user-local copy is installed: "
            "'uninstall' removes it without prompting, 'keep' only warns. Prompts when unset."
        ),
    )

    paths = parser.add_argument_group("paths")
    paths.add_argument(
        "--windows-terminal-cwd",
        help="Optional Windows terminal cwd for VS Code (user-specific). Example: D:\\Workspace",
    )
    paths.add_argument(
        "--wsl-terminal-cwd",
        help=(
            "Optional WSL startup cwd for terminal profiles and WezTerm config "
            "(user-specific). Example: $HOME/workspace"
        ),
    )
    return parser


def _report_status(runner: Runner, label: str, ok: bool, detail: str = "") -> None:
    suffix = f" ({detail})" if detail else ""
    if ok:
        runner.reporter.success(f"{label}{suffix}")
        return
    runner.reporter.warn(f"{label}{suffix}")


WINDOWS_RUNTIMES = ("uv", "python", "node")
VERSION_FLAGS = {"tmux": "-V", "socat": "-V"}
NO_VERSION = frozenset({"img-zoom", "trun"})
CLI_TOOLS_SKILL_FILE = ".claude/skills/cli-tools/SKILL.md"
SHELL_TOOLS = (
    "zsh",
    "tmux",
    "git",
    "lazygit",
    "fzf",
    "fd",
    "bat",
    "rg",
    "jq",
    "yq",
    "shellcheck",
    "ast-grep",
    "delta",
    "actionlint",
    "gitleaks",
    "hyperfine",
    "duckdb",
    "gh",
    "uv",
    "img-zoom",
    "trun",
    "python3",
    "node",
)
AGENT_SANDBOX_TOOLS = ("bwrap", "socat")
WINDOWS_REPORT_COMMANDS = ("trun",)
WINDOWS_STATUS_UNVERSIONED = {"img-zoom": "img-zoom.exe", "trun": "trun.cmd"}
WSL_REPORT_FILES = (
    "~/.local/bin/fd",
    "~/.local/bin/bat",
    "~/.tmux.conf",
    "~/.zshrc",
    "~/.config/starship.toml",
    "~/.config/micro/settings.json",
    "~/.claude/statusline.sh",
    "~/.claude/skills/img-zoom/SKILL.md",
    "~/.claude/skills/trun/SKILL.md",
    f"~/{CLI_TOOLS_SKILL_FILE}",
)
TOOL_MISSING = 127
RUNTIME_TARGETS = {
    "python": (prerequisites.python_meets_target, prerequisites.TARGET_PYTHON_MINOR),
    "python3": (prerequisites.python_meets_target, prerequisites.TARGET_PYTHON_MINOR),
    "node": (prerequisites.node_meets_target, f"v{prerequisites.TARGET_NODE_MAJOR}"),
}


def _target_status(command: str, version: str, detail: str) -> tuple[bool, str]:
    target = RUNTIME_TARGETS.get(command)
    if target is None:
        return True, detail
    meets, minimum = target
    if meets(version):
        return True, detail
    return False, f"{detail}, below the target {minimum}"


def _report_tool(runner: Runner, label: str, command: str, path: str, version: str) -> None:
    if not path:
        _report_status(runner, label, False, "")
        return
    ok, detail = _target_status(command, version, f"{path}, {version}" if version else path)
    _report_status(runner, label, ok, detail)


def _first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0].strip() if lines else ""


_VERSION_LINE_SHELL = "grep -m 1 '[0-9]'"


def _version_line(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines()]
    with_digit = (line for line in lines if any(char.isdigit() for char in line))
    return next(with_digit, lines[0] if lines else "")


def _windows_tool_info(
    runner: Runner, platform_info: platform.PlatformInfo, command: str
) -> tuple[str, str, str] | None:
    path = runner.which(command)
    note = ""
    if path is None:
        local = platform_info.home / ".local" / "bin" / f"{command}.exe"
        if not local.exists():
            return None
        path = str(local)
        note = ", restart terminal for PATH"
    result = runner.run([path, "--version"], check=False, dry_run_safe=True)
    version = _version_line(result.stdout or result.stderr or "") or "version unreadable"
    scope = "user profile" if prerequisites.is_user_scope(path, platform_info) else "machine-wide"
    return path, version, f"{scope}{note}"


def _windows_tool_detail(
    runner: Runner, platform_info: platform.PlatformInfo, command: str
) -> str | None:
    info = _windows_tool_info(runner, platform_info, command)
    return None if info is None else ", ".join(info)


def _report_optional_agent(runner: Runner, label: str, detail: str | None) -> None:
    agent = label.rsplit(":", 1)[-1]
    _report_optional(runner, label, detail, f"--agents {agent}")


def _report_optional(runner: Runner, label: str, detail: str | None, option: str) -> None:
    if detail:
        runner.reporter.success(f"{label} ({detail})")
        return
    runner.reporter.info(
        f"{label}: not installed (optional; to install it, run: {setup_command(option)})"
    )


def _report_herdr_integrations(
    runner: Runner, platform_info: platform.PlatformInfo, side: str
) -> None:
    states = agents.herdr_integration_states(runner, platform_info)
    for agent in agents.AGENTS:
        label = f"{side}:herdr-{agent}"
        state = states.get(agent, "not installed")
        if state.startswith("current"):
            runner.reporter.success(f"{label} ({state})")
        elif state.startswith("not installed"):
            _report_optional(runner, label, None, f"--herdr --agents {agent}")
        else:
            runner.reporter.warn(
                f"{label} ({state}; to update it, run: "
                f"{setup_command(f'--update --herdr --agents {agent}')})"
            )


def _host_tools(platform_info: platform.PlatformInfo) -> tuple[str, ...]:
    if platform_info.os == platform.OperatingSystem.LINUX:
        return ("wezterm", *SHELL_TOOLS, *AGENT_SANDBOX_TOOLS)
    return ("wezterm", *SHELL_TOOLS)


def _shell_agent_path(runner: Runner, agent: str, *, wsl_distro: str | None) -> str | None:
    script = agents.present_query(agent) + '; echo "$found"'
    command = ["sh", "-c", script]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    result = runner.run(command, check=False, dry_run_safe=True)
    found = result.stdout.strip()
    return found if result.returncode == 0 and found else None


def _probe_script(locate: str, command: str) -> str:
    flag = VERSION_FLAGS.get(command, "--version")
    probe = (
        "exit 0"
        if command in NO_VERSION
        else f'out=$("$p" {flag} </dev/null 2>&1); s=$?; printf "%s\\n" "$out" | head -n 1; exit $s'
    )
    return f'p={locate}; test -n "$p" || exit {TOOL_MISSING}; {probe}'


def _shell_tool_runs(
    runner: Runner, locate: str, command: str, *, wsl_distro: str | None
) -> tuple[bool | None, str]:
    script = ["sh", "-c", _probe_script(locate, command)]
    if wsl_distro and not is_running_in_wsl():
        script = wsl_exec_command(wsl_distro, script)
    result = runner.run(script, check=False, dry_run_safe=True)
    line = _first_line(result.stdout or result.stderr or "")
    if result.returncode == TOOL_MISSING and not line:
        return None, "not found"
    return result.returncode == 0, line or f"exit code {result.returncode}"


def _shell_locate(command: str) -> str:
    return (
        f"$(if test -x ~/.local/bin/{command}; then echo ~/.local/bin/{command}; "
        f"else command -v {command} || true; fi)"
    )


def _windows_tool_runs(
    runner: Runner, platform_info: platform.PlatformInfo, command: str
) -> tuple[bool | None, str]:
    path = runner.which(command)
    if path is None:
        for local in (
            platform_info.terminal_tools_dir / f"{command}.exe",
            platform_info.home / ".local" / "bin" / f"{command}.exe",
        ):
            if local.exists():
                path = str(local)
                break
    if path is None:
        return None, "not found"
    return _windows_path_runs(runner, path)


def _windows_path_runs(runner: Runner, path: str) -> tuple[bool, str]:
    result = runner.run([path, "--version"], check=False, dry_run_safe=True)
    line = _first_line(result.stdout or result.stderr or "")
    return result.returncode == 0, line or f"exit code {result.returncode}"


def _record_tool_run(
    runner: Runner, label: str, outcome: tuple[bool | None, str], *, missing_ok: bool
) -> None:
    ok, line = outcome
    if ok is None and missing_ok:
        runner.reporter.info(f"{label}: not installed")
        return
    if ok:
        runner.reporter.success(f"{label} runs ({line})" if line else f"{label} runs")
        return
    runner.failures.append(f"run {label}")
    runner.reporter.warn(f"{label} does not run: {line}")


def verify_tools_run(  # noqa: PLR0913
    runner: Runner,
    platform_info: platform.PlatformInfo,
    *,
    include_starship: bool,
    selected_agents: Sequence[str],
    herdr: bool,
    no_sudo: bool,
    optional_tools: Sequence[str] = (),
) -> None:
    runner.reporter.info("Checking that each installed tool runs")
    in_wsl = is_running_in_wsl()
    windows_host = platform_info.os == platform.OperatingSystem.WINDOWS and not in_wsl
    shell_side = in_wsl or windows_host
    commands: list[str] = list(SHELL_TOOLS if shell_side else _host_tools(platform_info))
    if include_starship:
        commands.append("starship")
    if herdr:
        commands.append("herdr")
    commands.extend(optional_tools)
    distro = (platform_info.wsl_distribution or "Ubuntu") if windows_host else None
    side = "wsl" if shell_side else "host"
    for command in commands:
        outcome = _shell_tool_runs(runner, _shell_locate(command), command, wsl_distro=distro)
        _record_tool_run(runner, f"{side}:{command}", outcome, missing_ok=no_sudo)
    for agent in selected_agents:
        found = _shell_agent_path(runner, agent, wsl_distro=distro)
        outcome = (
            _shell_tool_runs(runner, shlex.quote(found), agent, wsl_distro=distro)
            if found
            else (None, "not found")
        )
        _record_tool_run(runner, f"{side}:{agent}", outcome, missing_ok=False)
    if not windows_host:
        return
    tools = [
        tool.command
        for tool in windows_tools.WINDOWS_TOOLS
        if tool.command not in prerequisites.OPTIONAL_TOOLS or tool.command in optional_tools
    ]
    if include_starship:
        tools.append(windows_tools.STARSHIP.command)
    for command in (*tools, *WINDOWS_RUNTIMES):
        outcome = _windows_tool_runs(runner, platform_info, command)
        _record_tool_run(runner, f"windows:{command}", outcome, missing_ok=False)
    for agent in selected_agents:
        found = agents.windows_agent_path(runner, platform_info, agent)
        outcome = _windows_path_runs(runner, found) if found else (None, "not found")
        _record_tool_run(runner, f"windows:{agent}", outcome, missing_ok=False)


def _wsl_command_info(
    runner: Runner, platform_info: platform.PlatformInfo, command: str
) -> tuple[str, str]:
    version_step = (
        ""
        if command in NO_VERSION
        else f'; "$p" {VERSION_FLAGS.get(command, "--version")} </dev/null 2>&1 '
        f"| {_VERSION_LINE_SHELL}"
    )
    script = (
        f"p=$(if test -x ~/.local/bin/{command}; then echo ~/.local/bin/{command}; "
        f"else command -v {command} || true; fi); "
        f'test -n "$p" || exit 0; echo "$p"{version_step}'
    )
    if is_running_in_wsl():
        result = runner.run(
            ["sh", "-c", script],
            check=False,
            dry_run_safe=True,
        )
    else:
        distro = platform_info.wsl_distribution or "Ubuntu"
        result = runner.run(
            wsl_exec_command(distro, ["sh", "-c", script]),
            check=False,
            dry_run_safe=True,
        )
    lines = result.stdout.strip().splitlines()
    path = lines[0].strip() if lines else ""
    version = lines[1].strip() if len(lines) > 1 else ""
    return path, version


def _wsl_command_present(
    runner: Runner, platform_info: platform.PlatformInfo, command: str
) -> tuple[bool, str]:
    path, version = _wsl_command_info(runner, platform_info, command)
    return bool(path), f"{path}, {version}" if path and version else path


def _wsl_file_exists(
    runner: Runner, platform_info: platform.PlatformInfo, path: str
) -> tuple[bool, str]:
    if is_running_in_wsl():
        result = runner.run(
            ["sh", "-c", f"test -f {path}"],
            check=False,
            dry_run_safe=True,
        )
    else:
        distro = platform_info.wsl_distribution or "Ubuntu"
        result = runner.run(
            wsl_exec_command(distro, ["sh", "-c", f"test -f {path}"]),
            check=False,
            dry_run_safe=True,
        )
    return result.returncode == 0, path


def _print_windows_report(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    *,
    include_starship: bool,
) -> None:
    for command in ["wezterm"]:
        path = runner.which(command)
        if path is None:
            for directory in prerequisites.windows_tool_candidate_dirs(platform_info, command):
                executable = directory / f"{command}.exe"
                if executable.exists():
                    path = f"{executable} (restart terminal for PATH)"
                    break
        _report_status(runner, f"windows:{command}", path is not None, path or "")

    tools = windows_tools.WINDOWS_TOOLS
    if include_starship:
        tools = (*tools, windows_tools.STARSHIP)
    for tool in tools:
        _report_windows_tool(runner, platform_info, tool)

    for command in WINDOWS_RUNTIMES:
        info = _windows_tool_info(runner, platform_info, command)
        if info is None:
            _report_status(runner, f"windows:{command}", False, "not found")
            continue
        ok, detail = _target_status(command, info[1], ", ".join(info))
        _report_status(runner, f"windows:{command}", ok, detail)
    for agent in agents.AGENTS:
        _report_optional_agent(
            runner, f"windows:{agent}", _windows_tool_detail(runner, platform_info, agent)
        )

    img_zoom = runner.which("img-zoom")
    local_img_zoom = platform_info.home / ".local" / "bin" / "img-zoom.exe"
    if img_zoom is None and local_img_zoom.exists():
        img_zoom = f"{local_img_zoom} (restart terminal for PATH)"
    _report_status(runner, "windows:img-zoom", img_zoom is not None, img_zoom or "")
    skill = platform_info.home / ".claude" / "skills" / "img-zoom" / "SKILL.md"
    _report_status(runner, "windows:~/.claude/skills/img-zoom/SKILL.md", skill.exists(), str(skill))
    cli_tools = platform_info.home / CLI_TOOLS_SKILL_FILE
    _report_status(runner, f"windows:~/{CLI_TOOLS_SKILL_FILE}", cli_tools.exists(), str(cli_tools))
    _report_windows_commands(runner, platform_info)

    if platform_info.wezterm_config_dir is not None:
        wezterm_path = platform_info.wezterm_config_dir / "wezterm.lua"
        _report_status(
            runner,
            "windows:wezterm.lua",
            wezterm_path.exists(),
            str(wezterm_path),
        )


def _report_windows_commands(runner: Runner, platform_info: platform.PlatformInfo) -> None:
    for command in WINDOWS_REPORT_COMMANDS:
        found = runner.which(command)
        local = platform_info.home / ".local" / "bin" / f"{command}.cmd"
        if found is None and local.exists():
            found = f"{local} (restart terminal for PATH)"
        _report_status(runner, f"windows:{command}", found is not None, found or "")
        skill = platform_info.home / ".claude" / "skills" / command / "SKILL.md"
        _report_status(
            runner, f"windows:~/.claude/skills/{command}/SKILL.md", skill.exists(), str(skill)
        )


def _report_windows_tool(
    runner: Runner, platform_info: platform.PlatformInfo, tool: windows_tools.WindowsTool
) -> None:
    label = f"windows:{tool.command}"
    path = runner.which(tool.command)
    note = ""
    local = platform_info.terminal_tools_dir / f"{tool.command}.exe"
    if path is None and local.exists():
        path, note = str(local), ", restart terminal for PATH"
    if path is None:
        if tool.command in prerequisites.OPTIONAL_TOOLS:
            _report_optional(runner, label, None, f"--{tool.command}")
        else:
            _report_status(runner, label, False, "not found")
        return
    result = runner.run([path, "--version"], check=False, dry_run_safe=True)
    version = _version_line(result.stdout or result.stderr or "") or "version unreadable"
    origin = windows_tools.ORIGIN_LABELS[windows_tools.classify(path, platform_info, tool)]
    _report_status(runner, label, True, f"{path}, {version}, {origin}{note}")
    for hidden in windows_tools.all_copies(tool.command, platform_info)[1:]:
        if windows_tools.winget_package_dir(hidden) is not None:
            _report_status(
                runner,
                f"{label}: unused winget copy at {hidden}",
                False,
                f"remove it with: {setup_command('--winget-versions replace')}",
            )


def _print_wsl_report(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    *,
    include_starship: bool,
) -> None:
    for command in SHELL_TOOLS:
        path, version = _wsl_command_info(runner, platform_info, command)
        _report_tool(runner, f"wsl:{command}", command, path, version)
    if include_starship:
        path, version = _wsl_command_info(runner, platform_info, "starship")
        _report_tool(runner, "wsl:starship", "starship", path, version)
    for path in WSL_REPORT_FILES:
        ok, detail = _wsl_file_exists(runner, platform_info, path)
        _report_status(runner, f"wsl:{path}", ok, detail)
    distro = None if is_running_in_wsl() else (platform_info.wsl_distribution or "Ubuntu")
    for agent in agents.AGENTS:
        _report_optional_agent(
            runner, f"wsl:{agent}", _shell_agent_path(runner, agent, wsl_distro=distro)
        )
    for tool in prerequisites.OPTIONAL_TOOLS:
        ok, detail = _wsl_command_present(runner, platform_info, tool)
        _report_optional(runner, f"wsl:{tool}", detail if ok else None, f"--{tool}")
    ok, detail = _wsl_command_present(runner, platform_info, "herdr")
    _report_optional(runner, "wsl:herdr", detail if ok else None, "--herdr")
    if ok:
        _report_herdr_integrations(runner, platform_info, "wsl")


def _host_command_path(runner: Runner, command: str) -> str | None:

    local = Path.home() / ".local" / "bin" / command
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    return runner.which(command)


def _host_version(runner: Runner, command: str, path: str) -> str:
    if command in NO_VERSION:
        return ""
    flag = VERSION_FLAGS.get(command, "--version")
    result = runner.run([path, flag], check=False, dry_run_safe=True)
    return _version_line(result.stdout or result.stderr or "")


def _print_host_report(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    *,
    include_starship: bool,
) -> None:
    for command in _host_tools(platform_info):
        path = _host_command_path(runner, command)
        version = _host_version(runner, command, path) if path else ""
        _report_tool(runner, f"host:{command}", command, path or "", version)
    if include_starship:
        path = _host_command_path(runner, "starship")
        version = _host_version(runner, "starship", path) if path else ""
        _report_tool(runner, "host:starship", "starship", path or "", version)
    for agent in agents.AGENTS:
        _report_optional_agent(
            runner, f"host:{agent}", _shell_agent_path(runner, agent, wsl_distro=None)
        )
    cli_tools = platform_info.home / CLI_TOOLS_SKILL_FILE
    _report_status(runner, f"host:~/{CLI_TOOLS_SKILL_FILE}", cli_tools.exists(), str(cli_tools))
    for tool in prerequisites.OPTIONAL_TOOLS:
        path = _host_command_path(runner, tool)
        version = _host_version(runner, tool, path) if path else ""
        detail = f"{path}, {version}" if path and version else path
        _report_optional(runner, f"host:{tool}", detail, f"--{tool}")
    herdr = _host_command_path(runner, "herdr")
    _report_optional(runner, "host:herdr", herdr, "--herdr")
    if herdr:
        _report_herdr_integrations(runner, platform_info, "host")


def print_setup_report(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    *,
    include_starship: bool,
    include_vscode: bool,
) -> None:
    runner.reporter.step("Verification report")

    in_wsl = is_running_in_wsl()
    if platform_info.os == platform.OperatingSystem.WINDOWS:
        _print_windows_report(runner, platform_info, include_starship=include_starship)

    if in_wsl or platform_info.os == platform.OperatingSystem.WINDOWS:
        _print_wsl_report(runner, platform_info, include_starship=include_starship)
    else:
        _print_host_report(runner, platform_info, include_starship=include_starship)

    if include_vscode and platform_info.os == platform.OperatingSystem.WINDOWS:
        vscode_path = platform_info.vscode_settings_path
        if vscode_path is not None:
            _report_status(
                runner,
                "vscode:settings.json",
                vscode_path.exists(),
                str(vscode_path),
            )


STATUS_SIDE_ENV = "TERMINAL_STATUS_SIDE"
STATUS_PLAN_ENV = "TERMINAL_STATUS_PLAN"
STATUS_QUIET_ENV = "TERMINAL_STATUS_QUIET"
STATUS_CHANGES_ONLY_ENV = "TERMINAL_STATUS_CHANGES_ONLY"


def _status_say(line: str) -> None:
    if not os.environ.get(STATUS_QUIET_ENV):
        print(line, flush=True)


def _release_state_version(
    command: str, version: str, state_dir: Path, name: str | None = None
) -> str:
    recorded = state_dir / (name or command)
    if not version or not recorded.is_file():
        return version
    tag, _, printed = recorded.read_text(encoding="utf-8").strip().partition(" ")
    return tag if printed and printed in version else version


def _status_host(
    runner: Runner, platform_info: platform.PlatformInfo
) -> list[tool_status.Installed | None]:
    tools = ("wezterm", *SHELL_TOOLS) if is_running_in_wsl() else _host_tools(platform_info)
    items: list[tool_status.Installed | None] = []
    for command in (*tools, "starship", "herdr", *prerequisites.OPTIONAL_TOOLS):
        path = _host_command_path(runner, command)
        version = _host_version(runner, command, path) if path else ""
        version = _release_state_version(command, version, release_install.STATE_DIR)
        items.append(tool_status.Installed(command, path or "", version))
    return items


def _status_wsl(
    runner: Runner, platform_info: platform.PlatformInfo
) -> list[tool_status.Installed | None]:
    items: list[tool_status.Installed | None] = []
    for command in (*SHELL_TOOLS, "starship", "herdr", *prerequisites.OPTIONAL_TOOLS):
        path, version = _wsl_command_info(runner, platform_info, command)
        items.append(tool_status.Installed(command, path, version))
    return items


def _status_windows(
    runner: Runner, platform_info: platform.PlatformInfo
) -> list[tool_status.Installed | None]:
    items: list[tool_status.Installed | None] = []
    commands = (
        "wezterm",
        *(tool.command for tool in windows_tools.WINDOWS_TOOLS),
        windows_tools.STARSHIP.command,
        *WINDOWS_RUNTIMES,
    )
    for command in commands:
        info = _windows_tool_info(runner, platform_info, command)
        if info is None:
            items.append(tool_status.Installed(command, "", ""))
            continue
        version = _release_state_version(
            command, info[1], platform_info.setup_data_dir / "releases", f"{command}.exe"
        )
        managed = info[2].startswith("machine-wide")
        items.append(tool_status.Installed(command, info[0], version, managed))
    for command, file_name in WINDOWS_STATUS_UNVERSIONED.items():
        path = runner.which(command)
        local = platform_info.home / ".local" / "bin" / file_name
        if path is None and local.exists():
            path = str(local)
        items.append(tool_status.Installed(command, path or "", ""))
    return items


def _apt_latest(runner: Runner, platform_info: platform.PlatformInfo, side: str) -> dict[str, str]:
    if side not in {"WSL", "Linux"}:
        return {}
    script = [
        "sh",
        "-c",
        f"LC_ALL=C apt-cache policy {' '.join(tool_status.APT_TOOLS.values())} 2>/dev/null",
    ]
    if side == "WSL" and not is_running_in_wsl():
        script = wsl_exec_command(platform_info.wsl_distribution or "Ubuntu", script)
    result = runner.run(script, check=False, dry_run_safe=True)
    candidates = tool_status.apt_candidates(result.stdout or "")
    return {
        command: candidates[package]
        for command, package in tool_status.APT_TOOLS.items()
        if package in candidates
    }


def _print_status_side(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    side: str,
    items: list[tool_status.Installed | None],
    lookups: tool_status.Lookups,
) -> None:
    commands = [item.command for item in items if item is not None]
    _status_say(f"{side}: looking up the latest releases of {len(commands)} tools...")
    latest = {
        **_apt_latest(runner, platform_info, side),
        **tool_status.latest_versions(commands, lookups),
    }
    table_rows = tool_status.rows(items, commands, latest, NO_VERSION)
    shown = table_rows
    if os.environ.get(STATUS_CHANGES_ONLY_ENV):
        shown = [row for row in table_rows if row.state not in {"ok", tool_status.MANAGED}]
    if shown:
        for line in tool_status.table(side, shown):
            _status_say(line)
    plan = os.environ.get(STATUS_PLAN_ENV)
    if plan:
        with Path(plan).open("a", encoding="utf-8") as handle:
            handle.writelines(f"{line}\n" for line in tool_status.plan_lines(side, table_rows))


def print_status(
    runner: Runner,
    platform_info: platform.PlatformInfo,
    lookups: tool_status.Lookups | None = None,
) -> int:
    lookups = lookups or tool_status.Lookups()
    in_wsl = is_running_in_wsl()
    windows_host = platform_info.os == platform.OperatingSystem.WINDOWS and not in_wsl
    if windows_host:
        _status_say("Windows: reading the installed tool versions...")
        _print_status_side(
            runner, platform_info, "Windows", _status_windows(runner, platform_info), lookups
        )
        if os.environ.get(STATUS_SIDE_ENV) != "windows":
            _status_say("WSL: reading the installed tool versions...")
            _print_status_side(
                runner, platform_info, "WSL", _status_wsl(runner, platform_info), lookups
            )
        return 0
    side = "WSL" if in_wsl else "Linux"
    if platform_info.os == platform.OperatingSystem.MACOS:
        side = "macOS"
    _status_say(f"{side}: reading the installed tool versions...")
    _print_status_side(runner, platform_info, side, _status_host(runner, platform_info), lookups)
    return 0


def run_check(platform_info: platform.PlatformInfo, runner: Runner) -> int:
    statuses = prerequisites.check_all(platform_info, runner)
    all_present = True
    for status in statuses:
        if status.present:
            runner.reporter.success(f"{status.name}: {status.message}")
        else:
            all_present = False
            runner.reporter.warn(f"{status.name}: {status.message}")
    if not all_present:
        runner.reporter.error("Some prerequisites are missing.")
        runner.reporter.step(f"Install the missing items named above, then run: {rerun_command()}")
        return 1
    runner.reporter.success("All prerequisites are satisfied.")
    return 0


def _shell_state(platform_info: platform.PlatformInfo) -> list[str] | bytes | None:
    if is_running_in_wsl():
        try:
            return (platform_info.home / ".zshrc").read_bytes()
        except OSError:
            return None
    if platform_info.os == platform.OperatingSystem.WINDOWS:
        return prerequisites.windows_path_entries()
    return None


def _new_shell_steps(
    platform_info: platform.PlatformInfo, before: list[str] | bytes | None
) -> list[str]:
    after = _shell_state(platform_info)
    if is_running_in_wsl():
        return (
            [
                "Open a new shell to load the new ~/.zshrc, which also sets the PATH. "
                "WSL needs no restart."
            ]
            if after != before
            else []
        )
    if platform_info.os == platform.OperatingSystem.WINDOWS and (before is None or after != before):
        return ["Restart your terminal for the updated PATH to take effect."]
    return []


def _ends_with_new_shell_steps[**Options](
    setup: Callable[Concatenate[platform.PlatformInfo, Runner, Options], int],
) -> Callable[Concatenate[platform.PlatformInfo, Runner, Options], int]:
    @wraps(setup)
    def run(
        platform_info: platform.PlatformInfo,
        runner: Runner,
        /,
        *args: Options.args,
        **kwargs: Options.kwargs,
    ) -> int:
        before = _shell_state(platform_info)
        try:
            return setup(platform_info, runner, *args, **kwargs)
        finally:
            for step in _new_shell_steps(platform_info, before):
                runner.reporter.step(step)

    return run


@_ends_with_new_shell_steps
def run_setup(  # noqa: PLR0912, PLR0913, PLR0915
    platform_info: platform.PlatformInfo,
    runner: Runner,
    *,
    skip_vscode: bool,
    skip_starship: bool,
    skip_claude: bool,
    no_nerd_font: bool,
    config_only: bool,
    system_install: bool,
    update: bool = False,
    no_sudo: bool = False,
    selected_agents: tuple[str, ...] = (),
    herdr: bool = False,
    optional_tools: tuple[str, ...] = (),
    winget_versions: str | None = None,
    uninstall_system_versions: bool,
    keep_system_versions: bool,
    windows_terminal_cwd: str | None,
    wsl_terminal_cwd: str | None,
) -> int:
    runner.reporter.info(f"Detected platform: {platform_info.os.name}")
    runner.reporter.info(f"Package manager: {platform_info.package_manager.name.lower()}")

    in_wsl = is_running_in_wsl()
    targets_wsl = platform_info.os == platform.OperatingSystem.WINDOWS or in_wsl
    effective_no_sudo = False if system_install else (no_sudo or targets_wsl)

    if config_only:
        runner.reporter.info(
            "Config-only mode: applying configuration without installing packages."
        )
    elif system_install:
        runner.reporter.info("System-install mode: installing tools system-wide (needs admin/sudo)")
    elif effective_no_sudo:
        runner.reporter.info("Installing tools into user-writable locations (no admin rights)")

    host_side = _host_side(platform_info)
    windows_host = platform_info.os == platform.OperatingSystem.WINDOWS and not in_wsl
    herdr_present: bool | None = True if herdr else None
    if not config_only:
        _phase(
            runner,
            "WSL tools" if windows_host else "Tools",
            "WSL" if windows_host else host_side,
            "Installing tools",
        )
        native_tools = partial(
            _native_tools,
            platform_info=platform_info,
            no_sudo=effective_no_sudo,
            winget_versions=winget_versions,
            skip_starship=skip_starship,
            optional_tools=optional_tools,
        )
        windows_side = _start_windows_tools(runner, native_tools) if windows_host else None
        try:
            if in_wsl or platform_info.os == platform.OperatingSystem.WINDOWS:
                if in_wsl:
                    runner.reporter.info(
                        "Running inside WSL; installing tools into the current distro."
                    )
                prerequisites.attempt(
                    runner,
                    "install WSL system packages",
                    partial(
                        prerequisites.ensure_wsl_system_packages,
                        runner,
                        platform_info,
                        allow_sudo=not no_sudo,
                        assume_yes=system_install,
                        upgrade=update,
                    ),
                )
                prerequisites.ensure_wsl_tools(
                    runner,
                    platform_info,
                    no_sudo=effective_no_sudo,
                    update=True,
                    uninstall_system_versions=uninstall_system_versions,
                    keep_system_versions=keep_system_versions,
                    optional_tools=optional_tools,
                )
                prerequisites.attempt(
                    runner,
                    "install WSL CLI extras",
                    partial(prerequisites.ensure_wsl_cli_extras, runner, platform_info),
                )
            else:
                prerequisites.ensure_shell_tools(runner, platform_info, no_sudo=effective_no_sudo)
                prerequisites.ensure_host_cli_extras(
                    runner,
                    platform_info,
                    no_sudo=effective_no_sudo,
                    optional_tools=optional_tools,
                )

            if windows_host:
                prerequisites.attempt(
                    runner,
                    "install img-zoom in WSL",
                    partial(configs.install_img_zoom_wsl, runner, platform_info, update=True),
                )
        except BaseException:
            if windows_side is not None:
                _drain_windows_tools(windows_side)
            raise

        if windows_side is not None:
            _finish_windows_tools(runner, windows_side)
        else:
            if windows_host:
                _phase(runner, "Windows tools", "Windows")
            native_tools(runner)

        prerequisites.attempt(
            runner,
            "install Python",
            partial(prerequisites.ensure_python, runner, platform_info, update=True),
        )

        prerequisites.attempt(
            runner,
            "install Node.js",
            partial(prerequisites.ensure_node, runner, platform_info, update=True),
        )

        _phase(runner, "Agents and commands", host_side)
        agents.ensure_agents(runner, platform_info, selected_agents, update=True)
        prerequisites.attempt(
            runner,
            "check the Codex app-server daemon",
            partial(agents.report_daemon_lag, runner, platform_info),
        )
        if selected_agents or agents.installed_agents(runner, platform_info):
            prerequisites.attempt(
                runner,
                "install the agents command",
                partial(agents.deploy_agents_command, runner, platform_info),
            )
            prerequisites.attempt(
                runner,
                "delete old agent versions",
                partial(agents.clean_old_agent_versions, runner, platform_info),
            )
        prerequisites.attempt(
            runner,
            "install the terminal command",
            partial(terminal_command.deploy_terminal_command, runner, platform_info),
        )
        prerequisites.attempt(
            runner,
            "install the trun command",
            partial(terminal_command.deploy_trun_command, runner, platform_info),
        )

        if windows_host:
            herdr_present = prerequisites.ensure_wsl_herdr_and_starship(
                runner, platform_info, install_herdr=herdr, starship=not skip_starship
            )
        else:
            herdr_present = herdr or prerequisites.herdr_installed(runner, platform_info)
            if herdr_present:
                prerequisites.attempt(
                    runner,
                    "install herdr" if herdr else "update herdr",
                    partial(prerequisites.ensure_herdr, runner, platform_info, update=True),
                )
        if herdr:
            agents.ensure_herdr_integrations(runner, platform_info, selected_agents)

        if not skip_starship and not windows_host:
            prerequisites.attempt(
                runner,
                "install starship",
                partial(prerequisites.ensure_starship, runner, platform_info, update=True),
            )

    _phase(runner, "Configuration", host_side, "Deploying configuration")
    configs.deploy_all(
        runner,
        platform_info,
        include_starship=not skip_starship,
        include_claude=not skip_claude,
        claude_nerdfont=not no_nerd_font,
        no_sudo=no_sudo,
        wsl_start_dir=wsl_terminal_cwd,
        herdr=herdr_present
        if herdr_present is not None
        else prerequisites.herdr_installed(runner, platform_info),
    )

    if not skip_vscode and platform_info.os == platform.OperatingSystem.WINDOWS:
        if not config_only:
            configs.install_vscode_wsl_extension(runner, platform_info)
        configs.configure_vscode_terminal(
            runner,
            platform_info,
            windows_terminal_cwd=windows_terminal_cwd,
            wsl_terminal_cwd=wsl_terminal_cwd,
        )

    reporter = runner.reporter
    if (
        not config_only
        and not runner.dry_run
        and isinstance(reporter, progress.PhasedReporter)
        and not reporter.changed()
    ):
        reporter.phase("Run checks", host_side)
        reporter.note("skipped, nothing changed")
    elif not config_only and not runner.dry_run:
        _phase(runner, "Run checks", host_side)
        verify_tools_run(
            runner,
            platform_info,
            include_starship=not skip_starship,
            selected_agents=selected_agents,
            herdr=herdr,
            optional_tools=optional_tools,
            no_sudo=no_sudo,
        )

    if runner.failures:
        runner.reporter.error(
            f"Setup finished with {len(runner.failures)} failed "
            f"{'step' if len(runner.failures) == 1 else 'steps'}:"
        )
        for failure in runner.failures:
            runner.reporter.error(f"  - {failure}")
        runner.reporter.step(f"Everything else was applied. To retry them, run: {rerun_command()}")
        return 1

    runner.reporter.success("Setup complete.")
    wezterm = prerequisites.wezterm_location(runner, platform_info)
    if wezterm:
        runner.reporter.step(prerequisites.wezterm_start_hint(platform_info, wezterm))
    if config_only and not in_wsl:
        runner.reporter.step("Reload your shell or WezTerm to pick up the new configuration.")
    if in_wsl and not config_only:
        runner.reporter.step(
            "The Windows host was not changed. To install the Windows tools, run in "
            f"PowerShell: {platform.WINDOWS_BOOTSTRAP}"
        )
    runner.reporter.step("See which tools need an update anytime with: terminal status")
    return 0


def _setup_reporter(args: argparse.Namespace) -> Reporter:
    if args.verbose or args.only in {"check", "status", "report"}:
        return ConsoleReporter()
    try:
        directory = progress.log_dir(windows_host=os.name == "nt", home=Path.home())
        log = progress.new_log(directory, datetime.now())
        display = progress.RichDisplay() if progress.use_rich() else progress.PlainDisplay()
        return progress.PhasedReporter(display, log, total=0)
    except OSError:
        return ConsoleReporter()


def main(argv: list[str] | None = None) -> int:

    os.environ["PATH"] = platform.path_without_own_environment(
        os.environ.get("PATH", ""), sys.executable, in_virtualenv=sys.prefix != sys.base_prefix
    )
    if sys.platform == "win32" and "PSMODULEPATH" in os.environ:
        os.environ["PSMODULEPATH"] = platform.windows_powershell_module_path(
            os.environ["PSMODULEPATH"]
        )
    parser = build_parser()
    args = parser.parse_args(argv)
    reporter = _setup_reporter(args)
    runner = Runner(dry_run=args.dry_run, reporter=reporter, unattended=args.unattended)
    try:
        harness.harness_version()
        return _dispatch(args, runner)
    except KeyboardInterrupt:
        reporter.error("Interrupted.")
        return 130
    except subprocess.CalledProcessError as error:
        reporter.error(f"Command failed with exit code {error.returncode}: {error.cmd}")
        stderr = (error.stderr or "").strip()
        stdout = (error.stdout or "").strip()
        if stderr:
            reporter.error(stderr)
        elif stdout:
            reporter.error(stdout)
        reporter.step(f"Preview the failing step with: {setup_command('--dry-run')}")
        return 1
    except (RuntimeError, ValueError, OSError) as error:
        reporter.error(str(error))
        return 1
    finally:
        if isinstance(reporter, progress.PhasedReporter):
            reporter.finish()


def _host_side(platform_info: platform.PlatformInfo) -> str:
    if is_running_in_wsl():
        return "WSL"
    if platform_info.os == platform.OperatingSystem.WINDOWS:
        return "Windows"
    return "macOS" if platform_info.os == platform.OperatingSystem.MACOS else "Linux"


def setup_phases(
    platform_info: platform.PlatformInfo, *, config_only: bool, dry_run: bool
) -> list[str]:
    windows_host = platform_info.os == platform.OperatingSystem.WINDOWS and not is_running_in_wsl()
    if config_only:
        return ["Configuration"]
    tools = ["WSL tools", "Windows tools"] if windows_host else ["Tools"]
    checks = [] if dry_run else ["Run checks"]
    return ["Prerequisites", *tools, "Agents and commands", "Configuration", *checks]


def _phase(
    runner: Runner,
    name: str,
    side: str,
    console_text: str | None = None,
    *,
    earlier: float = 0.0,
) -> None:
    if isinstance(runner.reporter, progress.PhasedReporter):
        runner.reporter.phase(name, side, earlier=earlier)
    elif console_text:
        runner.reporter.step(console_text)


def _native_tools(  # noqa: PLR0913
    runner: Runner,
    *,
    platform_info: platform.PlatformInfo,
    no_sudo: bool,
    winget_versions: str | None,
    skip_starship: bool,
    optional_tools: tuple[str, ...],
) -> None:
    prerequisites.attempt(
        runner,
        "install img-zoom",
        partial(configs.install_img_zoom_native, runner, platform_info, update=True),
    )
    prerequisites.attempt(
        runner,
        "install WezTerm",
        partial(
            prerequisites.ensure_wezterm,
            runner,
            platform_info,
            no_sudo=no_sudo,
            update=True,
        ),
    )
    if platform_info.os == platform.OperatingSystem.WINDOWS and not is_running_in_wsl():
        windows_tools.ensure_windows_tools(
            runner,
            platform_info,
            update=True,
            policy=winget_versions,
            include_starship=not skip_starship,
            optional_tools=optional_tools,
        )
        prerequisites.attempt(
            runner,
            "check uv on Windows",
            partial(prerequisites.ensure_uv_windows, runner, platform_info),
        )


@dataclass
class _WindowsSide:
    future: Future[None]
    buffer: progress.BufferedReporter
    started: float
    ended: list[float]


def _start_windows_tools(
    runner: Runner, native_tools: Callable[[Runner], None]
) -> _WindowsSide | None:
    reporter = runner.reporter
    if not runner.unattended or not isinstance(reporter, progress.PhasedReporter):
        return None
    buffer = progress.BufferedReporter(reporter)
    side_runner = replace(runner, reporter=buffer, capture_children=True)
    ended: list[float] = []

    def work() -> None:
        try:
            native_tools(side_runner)
        finally:
            ended.append(time.monotonic())

    pool = ThreadPoolExecutor(max_workers=1)
    started = time.monotonic()
    future = pool.submit(work)
    pool.shutdown(wait=False)
    return _WindowsSide(future, buffer, started, ended)


def _drain_windows_tools(side: _WindowsSide) -> None:
    wait([side.future])
    side.buffer.replay()


def _finish_windows_tools(runner: Runner, side: _WindowsSide) -> None:
    head_start = (side.ended[0] if side.ended else time.monotonic()) - side.started
    _phase(runner, "Windows tools", "Windows", earlier=head_start)
    try:
        side.future.result()
    finally:
        side.buffer.replay()


def _start_phases(args: argparse.Namespace, runner: Runner, info: platform.PlatformInfo) -> None:
    reporter = runner.reporter
    if not isinstance(reporter, progress.PhasedReporter):
        return
    phases = setup_phases(info, config_only=args.only == "config", dry_run=args.dry_run)
    reporter.plan(len(phases))
    side = _host_side(info)
    where = "Windows host + WSL" if side == "Windows" else side
    reporter.header(f"terminal setup v{__version__} ({where})")


def _dispatch(args: argparse.Namespace, runner: Runner) -> int:
    platform_info = platform.detect_platform()

    if args.only == "status":
        return print_status(runner, platform_info)

    if args.only == "report":
        status = run_check(platform_info, runner)
        print_setup_report(
            runner,
            platform_info,
            include_starship=not args.skip_starship,
            include_vscode=not args.skip_vscode,
        )
        return status

    config_only = args.only == "config"
    _start_phases(args, runner, platform_info)
    if not config_only:
        _phase(runner, "Prerequisites", _host_side(platform_info))
        status = run_check(platform_info, runner)
        if status != 0:
            if args.dry_run:
                runner.reporter.info("Dry-run continues; missing prerequisites would be installed.")
            else:
                return status

    return run_setup(
        platform_info,
        runner,
        skip_vscode=args.skip_vscode,
        skip_starship=args.skip_starship,
        skip_claude=args.skip_claude,
        no_nerd_font=args.no_nerd_font,
        config_only=config_only,
        system_install=args.system_install,
        update=args.update,
        no_sudo=args.no_sudo,
        selected_agents=args.agents,
        herdr=args.herdr,
        optional_tools=tuple(
            tool for tool in prerequisites.OPTIONAL_TOOLS if getattr(args, tool.replace("-", "_"))
        ),
        winget_versions=args.winget_versions,
        uninstall_system_versions=args.system_versions == "uninstall",
        keep_system_versions=args.system_versions == "keep",
        windows_terminal_cwd=args.windows_terminal_cwd,
        wsl_terminal_cwd=args.wsl_terminal_cwd,
    )


if __name__ == "__main__":
    sys.exit(main())
