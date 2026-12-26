from __future__ import annotations

import base64
import json
import os
import platform as host_platform
import shlex
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PureWindowsPath

from . import installers, release_install, windows_node
from .platform import (
    OperatingSystem,
    PackageManager,
    PlatformInfo,
    is_running_in_wsl,
    rerun_command,
    setup_command,
    wsl_exec_command,
    wsl_root_exec_command,
)
from .runner import Runner

if sys.platform == "win32":
    import winreg


@dataclass(frozen=True)
class PrerequisiteStatus:
    name: str
    present: bool
    install_command: list[str] | None = None
    message: str = ""


TARGET_NODE_MAJOR = "26"
TARGET_PYTHON_MINOR = "3.14"
BOOTSTRAP_MARKER = "TERMINAL_SETUP_BOOTSTRAP"


def windows_tool_candidate_dirs(platform: PlatformInfo, command: str) -> list[Path]:

    if command == "wezterm":
        return [
            Path("C:/Program Files/WezTerm"),
            Path("C:/Program Files (x86)/WezTerm"),
            platform.user_programs_dir / "WezTerm",
        ]
    if command == "starship":
        return [Path("C:/Program Files/starship/bin"), platform.terminal_tools_dir]
    return []


@dataclass(frozen=True)
class SystemVersionPolicy:
    uninstall: bool = False
    keep: bool = False


def check_command(runner: Runner, name: str, command: str) -> PrerequisiteStatus:
    path = runner.which(command)
    if path:
        return PrerequisiteStatus(name=name, present=True, message=f"found at {path}")
    return PrerequisiteStatus(
        name=name,
        present=False,
        message=f"{command} not found on PATH; install it with your package manager",
    )


def _wsl_distro(platform: PlatformInfo) -> str:
    return platform.wsl_distribution or "Ubuntu"


def check_wsl_command(
    runner: Runner, platform: PlatformInfo, name: str, command: str
) -> PrerequisiteStatus:
    distro = _wsl_distro(platform)
    if is_running_in_wsl():
        result = runner.run(
            ["sh", "-c", f"command -v {command}"],
            check=False,
            dry_run_safe=True,
        )
    else:
        result = runner.run(
            wsl_exec_command(distro, ["sh", "-c", f"command -v {command}"]),
            check=False,
            dry_run_safe=True,
        )
    if result.returncode == 0 and result.stdout.strip():
        return PrerequisiteStatus(name=name, present=True, message=result.stdout.strip())
    return PrerequisiteStatus(
        name=name,
        present=False,
        message=(
            f"{command} not found in WSL {distro}; install it in WSL with: "
            f"sudo apt-get install -y {command}"
        ),
    )


def _wsl_distro_status(platform: PlatformInfo, where: str) -> PrerequisiteStatus:
    distro = platform.wsl_distribution or "unknown"
    os_id = platform.wsl_os_id or "unknown"
    if not platform.is_wsl_default_debian_family:
        return PrerequisiteStatus(
            name="wsl-distro",
            present=False,
            message=(
                f"{where} WSL distro '{distro}' (ID={os_id}) is not Debian-family, and setup "
                "needs apt; in Windows PowerShell, install Ubuntu with "
                "'wsl.exe --install -d Ubuntu' (needs administrator rights once), then make it "
                "the default with 'wsl.exe --set-default Ubuntu'"
            ),
        )
    return PrerequisiteStatus(
        name="wsl-distro",
        present=True,
        message=(
            f"{where} WSL distro '{distro}' runs {platform.wsl_os_name} (ID={os_id}), "
            "which is Debian-family"
            if platform.wsl_os_name
            else f"{where} WSL distro '{distro}' (ID={os_id}) is Debian-family"
        ),
    )


def check_wsl(platform: PlatformInfo, _runner: Runner) -> PrerequisiteStatus:
    if is_running_in_wsl():
        return _wsl_distro_status(platform, "Running inside WSL; the")
    if platform.os != OperatingSystem.WINDOWS:
        return PrerequisiteStatus(
            name="wsl",
            present=True,
            message="WSL is not required on non-Windows platforms",
        )
    if not platform.is_wsl_available:
        return PrerequisiteStatus(
            name="wsl",
            present=False,
            message="WSL is not installed or not responsive; enable it via 'wsl --install'",
        )
    return _wsl_distro_status(platform, "The default")


def _is_wsl_target(platform: PlatformInfo) -> bool:
    return is_running_in_wsl() or platform.os == OperatingSystem.WINDOWS


def check_package_manager(platform: PlatformInfo) -> PrerequisiteStatus:
    if (
        platform.package_manager == PackageManager.UNKNOWN
        and platform.os == OperatingSystem.WINDOWS
    ):
        return PrerequisiteStatus(
            name="package-manager",
            present=True,
            message="winget not found; setup needs it only to replace copies that winget installed",
        )
    if platform.package_manager == PackageManager.UNKNOWN:
        return PrerequisiteStatus(
            name="package-manager",
            present=False,
            message="No supported package manager found (winget, apt, brew, pacman, dnf)",
        )
    return PrerequisiteStatus(
        name="package-manager",
        present=True,
        message=f"found {platform.package_manager.name.lower()}",
    )


def check_all(platform: PlatformInfo, runner: Runner) -> list[PrerequisiteStatus]:
    statuses = [
        check_package_manager(platform),
        check_wsl(platform, runner),
    ]
    for name, command in [("git", "git"), ("curl", "curl"), ("wget", "wget")]:
        if _is_wsl_target(platform):
            statuses.append(check_wsl_command(runner, platform, name, command))
        else:
            statuses.append(check_command(runner, name, command))
    return statuses


ENGLISH_OUTPUT = ("env", "LC_ALL=C")
SUDO_PACKAGE_MANAGERS = frozenset({PackageManager.APT, PackageManager.PACMAN, PackageManager.DNF})


def install_package(
    runner: Runner,
    package_manager: PackageManager,
    package: str,
    *,
    wsl_distro: str | None = None,
) -> None:
    installed: str | None = None
    if package_manager == PackageManager.WINGET:
        if _is_winget_package_installed(runner, package):
            runner.reporter.success(f"{package} is already installed; skipping")
            return
    elif package_manager == PackageManager.APT and not _apt_package_available(
        runner, package, wsl_distro=wsl_distro
    ):
        if _install_apt_fallback(runner, package, wsl_distro=wsl_distro):
            return
        raise RuntimeError(f"Package '{package}' is not available via apt")

    if package_manager in {
        PackageManager.APT,
        PackageManager.HOMEBREW,
        PackageManager.PACMAN,
        PackageManager.DNF,
    }:
        installed, latest = _package_versions(
            runner, package_manager, package, wsl_distro=wsl_distro
        )
        if not _should_install_package_update(runner, package, installed, latest):
            return

    command = _package_install_command(package_manager, package)

    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)

    runner.run(command, interactive=package_manager in SUDO_PACKAGE_MANAGERS)
    if runner.dry_run:
        return
    if package_manager in SUDO_PACKAGE_MANAGERS:
        now, _ = _package_versions(runner, package_manager, package, wsl_distro=wsl_distro)
        if now == installed:
            return
    runner.reporter.info(f"installed {package}")


def _package_install_command(package_manager: PackageManager, package: str) -> list[str]:
    if package_manager == PackageManager.WINGET:
        return [
            "winget",
            "install",
            "--id",
            package,
            "--accept-source-agreements",
            "--accept-package-agreements",
        ]
    if package_manager == PackageManager.APT:
        return ["sudo", "apt-get", "install", "-y", package]
    if package_manager == PackageManager.HOMEBREW:
        return ["brew", "install", package]
    if package_manager == PackageManager.PACMAN:
        return ["sudo", "pacman", "-S", "--noconfirm", package]
    if package_manager == PackageManager.DNF:
        return ["sudo", "dnf", "install", "-y", package]
    raise RuntimeError(f"Unsupported package manager for installing {package}")


def _apt_package_available(runner: Runner, package: str, *, wsl_distro: str | None = None) -> bool:
    command = ["apt-cache", "show", package]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    result = runner.run(command, check=False, dry_run_safe=True)
    return result.returncode == 0


def _parse_field(output: str, field: str) -> str | None:
    for line in output.splitlines():
        name, colon, value = line.partition(":")
        if colon and name.strip() == field:
            return value.strip() or None
    return None


def _package_versions(
    runner: Runner,
    package_manager: PackageManager,
    package: str,
    *,
    wsl_distro: str | None = None,
) -> tuple[str | None, str | None]:
    if package_manager == PackageManager.APT:
        return _apt_package_versions(runner, package, wsl_distro=wsl_distro)

    if package_manager == PackageManager.HOMEBREW:
        return _brew_package_versions(runner, package)

    if package_manager == PackageManager.PACMAN:
        return _pacman_package_versions(runner, package)

    if package_manager == PackageManager.DNF:
        return _dnf_package_versions(runner, package)

    return None, None


def _apt_package_versions(
    runner: Runner,
    package: str,
    *,
    wsl_distro: str | None = None,
) -> tuple[str | None, str | None]:
    command = [*ENGLISH_OUTPUT, "apt-cache", "policy", package]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    result = runner.run(command, check=False, dry_run_safe=True)
    if result.returncode != 0:
        return None, None
    installed = _parse_field(result.stdout, "Installed")
    latest = _parse_field(result.stdout, "Candidate")
    if installed == "(none)":
        installed = None
    if latest == "(none)":
        latest = None
    return installed, latest


def _brew_package_versions(runner: Runner, package: str) -> tuple[str | None, str | None]:
    installed_command = ["brew", "list", "--versions", package]
    installed_result = runner.run(installed_command, check=False, dry_run_safe=True)
    installed = None
    if installed_result.returncode == 0 and installed_result.stdout.strip():
        parts = installed_result.stdout.strip().split()
        installed = parts[1] if len(parts) > 1 else None

    info_command = ["brew", "info", "--json=v2", package]
    info_result = runner.run(info_command, check=False, dry_run_safe=True)
    latest = None
    if info_result.returncode == 0 and info_result.stdout.strip():
        try:
            payload = json.loads(info_result.stdout)
            formulae = payload.get("formulae", [])
            if formulae:
                latest = formulae[0].get("versions", {}).get("stable")
                revision = formulae[0].get("revision")
                if latest and revision:
                    latest = f"{latest}_{revision}"
            casks = payload.get("casks", [])
            if latest is None and casks:
                cask_version = casks[0].get("version")
                latest = cask_version if cask_version != "latest" else None
        except json.JSONDecodeError:
            latest = None
    return installed, latest


def _pacman_package_versions(runner: Runner, package: str) -> tuple[str | None, str | None]:
    installed_command = [*ENGLISH_OUTPUT, "pacman", "-Qi", package]
    latest_command = [*ENGLISH_OUTPUT, "pacman", "-Si", package]
    installed_result = runner.run(installed_command, check=False, dry_run_safe=True)
    latest_result = runner.run(latest_command, check=False, dry_run_safe=True)
    installed = _parse_field(installed_result.stdout, "Version")
    latest = _parse_field(latest_result.stdout, "Version")
    return installed, latest


def _dnf_package_versions(runner: Runner, package: str) -> tuple[str | None, str | None]:
    installed_command = ["rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}\\n", package]
    installed_result = runner.run(installed_command, check=False, dry_run_safe=True)
    installed = installed_result.stdout.strip() if installed_result.returncode == 0 else None
    if installed == "":
        installed = None

    latest_command = ["dnf", "--showduplicates", "list", package]
    latest_result = runner.run(latest_command, check=False, dry_run_safe=True)
    latest = None
    if latest_result.returncode in {0, 100}:
        versions: list[str] = []
        for line in latest_result.stdout.splitlines():
            columns = line.split()
            if len(columns) < 2:
                continue
            name = columns[0]
            if name == package or name.startswith(f"{package}."):
                versions.append(columns[1])
        if versions:
            latest = versions[-1]
    return installed, latest


def _should_install_package_update(
    runner: Runner, package: str, installed: str | None, latest: str | None
) -> bool:
    if installed is None:
        return True

    if latest is None or latest == installed:
        runner.reporter.success(f"{package} is up to date ({installed}); skipping")
        return False

    prompt = f"Update {package} from {installed} to {latest}?"
    if runner.dry_run:
        runner.reporter.prompt(f"{prompt} (answer 'no' by default in dry-run mode)")
        return False
    if runner.confirm(prompt):
        return True
    runner.reporter.info(f"Skipping {package} update")
    return False


def _command_available(runner: Runner, command: str, *, wsl_distro: str | None = None) -> bool:
    if wsl_distro is None or is_running_in_wsl():
        if runner.which(command) is not None:
            return True
        return _is_user_local_command_available(runner, command)

    script = (
        f"if test -x ~/.local/bin/{command}; then exit 0; fi; command -v {command} >/dev/null 2>&1"
    )
    result = runner.run(
        wsl_exec_command(wsl_distro, ["sh", "-c", script]),
        check=False,
        dry_run_safe=True,
    )
    return result.returncode == 0


def _commands_available(
    runner: Runner, commands: list[str], *, wsl_distro: str | None = None
) -> set[str]:
    if wsl_distro is None or is_running_in_wsl():
        return {command for command in commands if _command_available(runner, command)}
    probes = [
        f"{{ test -x ~/.local/bin/{name} || command -v {name} >/dev/null 2>&1; }} && echo {name}"
        for name in map(shlex.quote, commands)
    ]
    result = runner.run(
        wsl_exec_command(wsl_distro, ["sh", "-c", "; ".join([*probes, "true"])]),
        check=False,
        dry_run_safe=True,
    )
    return set(result.stdout.split()) & set(commands)


def _is_user_local_command_available(
    runner: Runner,
    command: str,
    *,
    wsl_distro: str | None = None,
) -> bool:
    if wsl_distro and not is_running_in_wsl():
        result = runner.run(
            wsl_exec_command(wsl_distro, ["sh", "-c", f"test -x ~/.local/bin/{command}"]),
            check=False,
            dry_run_safe=True,
        )
        return result.returncode == 0

    local_bin = Path.home() / ".local" / "bin" / command
    if runner.dry_run:
        return local_bin.exists()
    return local_bin.exists() and os.access(local_bin, os.X_OK)


def _run_shell_command(
    runner: Runner, script: str, *, label: str, wsl_distro: str | None = None
) -> None:
    command = ["sh", "-c", script]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    runner.run(command, interactive=True, label=label)


def _run_shell_read(
    runner: Runner,
    script: str,
    *,
    wsl_distro: str | None = None,
) -> subprocess.CompletedProcess[str]:
    command = ["sh", "-c", script]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    return runner.run(command, check=False, dry_run_safe=True)


UV_INSTALL_SCRIPT = installers.standalone(installers.uv_install("UV_NO_MODIFY_PATH=1 "))
_RUST_ASSETS = (
    r"[^/]*-{arch}-unknown-linux-musl\.(?:tar\.gz|zip)",
    r"[^/]*-{arch}-unknown-linux-gnu\.(?:tar\.gz|zip)",
)
RELEASE_TOOLS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "fd-find": ("sharkdp/fd", "fd", _RUST_ASSETS),
    "bat": ("sharkdp/bat", "bat", _RUST_ASSETS),
    "ripgrep": ("BurntSushi/ripgrep", "rg", _RUST_ASSETS),
    "ast-grep": ("ast-grep/ast-grep", "ast-grep", _RUST_ASSETS),
    "just": ("casey/just", "just", _RUST_ASSETS),
    "git-delta": ("dandavison/delta", "delta", _RUST_ASSETS),
    "hyperfine": ("sharkdp/hyperfine", "hyperfine", _RUST_ASSETS),
    "actionlint": (
        "rhysd/actionlint",
        "actionlint",
        (r"actionlint_[0-9.]+_linux_{arch}\.tar\.gz",),
    ),
    "gitleaks": (
        "gitleaks/gitleaks",
        "gitleaks",
        (r"gitleaks_[0-9.]+_linux_{arch}\.tar\.gz",),
    ),
    "duckdb": (
        "duckdb/duckdb",
        "duckdb",
        (r"duckdb-cli-linux-{arch}-musl\.tar\.gz", r"duckdb-cli-linux-{arch}\.tar\.gz"),
    ),
    "gh": ("cli/cli", "gh", (r"gh_[0-9.]+_linux_{arch}\.tar\.gz",)),
    "fzf": ("junegunn/fzf", "fzf", (r"fzf-[0-9.]+-linux_{arch}\.tar\.gz",)),
    "jq": ("jqlang/jq", "jq", (r"jq-linux-{arch}",)),
    "yq": ("mikefarah/yq", "yq", (r"yq_linux_{arch}",)),
    "shellcheck": (
        "koalaman/shellcheck",
        "shellcheck",
        (r"shellcheck-v[0-9.]+\.linux\.{arch}\.tar\.xz",),
    ),
    "git-lfs": ("git-lfs/git-lfs", "git-lfs", (r"git-lfs-linux-{arch}-v[0-9.]+\.tar\.gz",)),
    "direnv": ("direnv/direnv", "direnv", (r"direnv\.linux-{arch}",)),
    "lazygit": (
        "jesseduffield/lazygit",
        "lazygit",
        (r"lazygit_[0-9.]+_linux_{arch}\.tar\.gz",),
    ),
}
OPTIONAL_TOOLS: tuple[str, ...] = ("just", "direnv", "git-lfs")
CHECKED_TOOLS: dict[str, tuple[str, str]] = {"uv": ("astral-sh/uv", "uv")}
_CHECK_STATES = frozenset({"current", "stale", "missing", release_install.UNREACHED})
SKIPPED_OFFLINE = "skipped, because GitHub is unreachable"
_UNREACHABLE: dict[str, str] = {}
_NETWORK_DOC = (
    "https://github.com/niksavis/terminal/blob/main/docs/windows-wsl-setup.md#network-access"
)


def github_unreachable(wsl_distro: str | None) -> bool:
    return (wsl_distro or "") in _UNREACHABLE


def _host_side_note(wsl_distro: str | None) -> str:
    if not wsl_distro or is_running_in_wsl():
        return ""
    if release_install.unreachable_reason():
        return " Windows cannot reach GitHub either, so check the proxy or the VPN first."
    return (
        " Windows reaches GitHub but WSL cannot open a connection; WSL networking (NAT behind"
        " a VPN or proxy) is the likely cause. Run wsl --shutdown in PowerShell, open WSL"
        " again, then rerun terminal update. If it happens again, wslinfo --networking-mode"
        " in WSL shows the mode; try networkingMode=mirrored under [wsl2] in .wslconfig."
        f" See {_NETWORK_DOC}"
    )


STARSHIP_RELEASE = ("starship/starship", "starship", _RUST_ASSETS)
HERDR_RELEASE = ("herdrdev/herdr", "herdr", (r"herdr-linux-{arch}",))
_HERDR_PRESENT = 'test -x "$HOME/.local/bin/herdr" || command -v herdr >/dev/null 2>&1'


def _install_release_tool(
    runner: Runner,
    package: str,
    *,
    update: bool,
    wsl_distro: str | None = None,
    spec: tuple[str, str, tuple[str, ...]] | None = None,
) -> None:
    repo, binary, patterns = RELEASE_TOOLS[package] if spec is None else spec
    if github_unreachable(wsl_distro) and not runner.dry_run:
        raise RuntimeError(SKIPPED_OFFLINE)
    source = Path(release_install.__file__).read_text(encoding="utf-8")
    interpreter = "python3" if wsl_distro and not is_running_in_wsl() else sys.executable
    command = [interpreter, "-I", "-c", source, repo, binary, "1" if update else "0", *patterns]
    result = _run_in_wsl_or_host(runner, command, distro=wsl_distro, label=f"install {package}")
    report_release_message(runner, result.stdout or "")


def _install_release_tools(  # noqa: PLR0913
    runner: Runner,
    packages: list[str],
    *,
    update: bool,
    wsl_distro: str | None = None,
    checks: tuple[str, ...] = (),
    present_only: frozenset[str] = frozenset(),
) -> dict[str, tuple[str, str]]:
    jobs: list[dict[str, object]] = [
        {
            "repo": repo,
            "binary": binary,
            "update": update,
            "patterns": list(patterns),
            "present_only": package in present_only,
        }
        for package in packages
        for repo, binary, patterns in (RELEASE_TOOLS[package],)
    ]
    jobs += [
        {"repo": repo, "binary": binary, "check": True, "patterns": []}
        for repo, binary in (CHECKED_TOOLS[package] for package in checks)
    ]
    if not jobs:
        return {}
    lines = _run_release_jobs(
        runner, jobs, wsl_distro=wsl_distro, label=f"check {len(jobs)} release tools"
    )
    packages_by_binary = {RELEASE_TOOLS[package][1]: package for package in packages}
    packages_by_binary.update({CHECKED_TOOLS[package][1]: package for package in checks})
    checked: dict[str, tuple[str, str]] = {}
    answered: set[str] = set()
    for status, binary, text, line in lines:
        package = packages_by_binary.get(binary)
        if package is None:
            continue
        answered.add(package)
        if package in checks:
            checked[package] = (status if status in _CHECK_STATES else "fail", text)
        elif status == "ok":
            report_release_message(runner, text)
        elif status == "absent" and package in present_only:
            continue
        else:
            runner.failures.append(f"install {package}")
            if status == release_install.UNREACHED:
                continue
            runner.reporter.warn(f"install {package} failed: {text or line} (continuing)")
    for package in packages:
        if package not in answered and not runner.dry_run:
            runner.failures.append(f"install {package}")
            runner.reporter.warn(f"install {package} failed: the release check printed no result")
    return checked


def _run_release_jobs(
    runner: Runner, jobs: list[dict[str, object]], *, wsl_distro: str | None, label: str
) -> list[tuple[str, str, str, str]]:
    key = wsl_distro or ""
    source = Path(release_install.__file__).read_text(encoding="utf-8")
    interpreter = "python3" if wsl_distro and not is_running_in_wsl() else sys.executable
    command = [interpreter, "-I", "-c", source, "--batch", json.dumps(jobs)]
    if key in _UNREACHABLE:
        command.append("--offline")
    result = _run_in_wsl_or_host(runner, command, distro=wsl_distro, label=label)
    lines: list[tuple[str, str, str, str]] = []
    for line in (result.stdout or "").splitlines():
        status, _, rest = line.partition("\t")
        binary, _, text = rest.partition("\t")
        if status == release_install.OFFLINE:
            _UNREACHABLE[key] = text
            runner.reporter.warn(text + _host_side_note(wsl_distro))
            continue
        lines.append((status, binary, text, line))
    return lines


def _finish_uv(
    runner: Runner,
    platform: PlatformInfo,
    result: tuple[str, str] | None,
    *,
    update: bool,
) -> None:
    distro = _wsl_distro(platform)
    status, text = result or ("fail", "")
    if status == release_install.UNREACHED:
        if not _is_user_local_command_available(runner, "uv", wsl_distro=distro):
            raise RuntimeError(text)
        return
    if status == "current":
        runner.reporter.success(text)
        return
    if status == "stale" and not update:
        report_release_message(runner, text)
        return
    if status in {"stale", "missing"}:
        _run_shell_command(runner, UV_INSTALL_SCRIPT, label="install uv", wsl_distro=distro)
        return
    if not update and _is_user_local_command_available(runner, "uv", wsl_distro=distro):
        return
    _install_one_user_local_tool(runner, "uv", platform, update=update)


def report_release_message(runner: Runner, message: str) -> None:
    message = message.strip()
    if message.endswith(" is available"):
        message += f"; to update, run: {setup_command('--update')}"
    if message:
        runner.reporter.info(message)


def _failure_reason(error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        detail = [line.strip() for line in (error.stderr or error.stdout or "").splitlines()]
        detail = [line for line in detail if line]
        return " | ".join(detail[-3:]) if detail else f"exit code {error.returncode}"
    return str(error) or error.__class__.__name__


def attempt(runner: Runner, label: str, action: Callable[[], object]) -> bool:

    try:
        action()
    except (subprocess.CalledProcessError, RuntimeError, OSError) as error:
        runner.failures.append(label)
        runner.reporter.warn(f"{label} failed: {_failure_reason(error)} (continuing)")
        return False
    return True


def _install_apt_fallback(runner: Runner, package: str, *, wsl_distro: str | None = None) -> bool:
    if package in {
        "ast-grep",
        "git-delta",
        "actionlint",
        "gitleaks",
        "hyperfine",
        "duckdb",
        "gh",
        *OPTIONAL_TOOLS,
    }:
        _install_release_tool(runner, package, update=False, wsl_distro=wsl_distro)
        return True

    if package == "uv":
        if not _command_available(runner, "uv", wsl_distro=wsl_distro):
            _run_shell_command(
                runner,
                UV_INSTALL_SCRIPT,
                label="install uv",
                wsl_distro=wsl_distro,
            )
        return True

    if package == "lazygit":
        _install_lazygit_release(runner, wsl_distro=wsl_distro, no_sudo=False)
        return True

    return False


def update_packages(
    runner: Runner,
    package_manager: PackageManager,
    *,
    wsl_distro: str | None = None,
) -> None:
    command: list[str]
    if package_manager == PackageManager.APT:
        command = ["sudo", "apt-get", "update"]
    elif package_manager == PackageManager.HOMEBREW:
        command = ["brew", "update"]
    elif package_manager == PackageManager.PACMAN:
        command = ["sudo", "pacman", "-Sy"]
    elif package_manager == PackageManager.DNF:
        command = ["sudo", "dnf", "check-update"]
    else:
        return

    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)

    interactive = package_manager in {PackageManager.APT, PackageManager.PACMAN}
    runner.run(command, check=False, interactive=interactive)


def _wsl_apt_install_script(packages: list[str]) -> str:
    package_list = " ".join(packages)
    return (
        "set -e; "
        "sudo sh -c '"
        "set -e; "
        "export DEBIAN_FRONTEND=noninteractive; "
        "rm -f /etc/apt/sources.list.d/wezterm.list "
        "/etc/apt/sources.list.d/wezterm.sources "
        "/etc/apt/sources.list.d/wezterm-fury.list "
        "/etc/apt/sources.list.d/wezterm-fury.sources; "
        "for file in /etc/apt/sources.list.d/*; do "
        '[ -f "$file" ] || continue; '
        'if grep -Eq "fury\\\\.wez\\\\.dev|apt\\\\.fury\\\\.io/wez" "$file"; then '
        'rm -f "$file"; '
        "fi; "
        "done; "
        "if [ -f /etc/apt/sources.list ] && "
        'grep -Eq "fury\\\\.wez\\\\.dev|apt\\\\.fury\\\\.io/wez" /etc/apt/sources.list; then '
        'sed -i "/fury\\\\.wez\\\\.dev/d;/apt\\\\.fury\\\\.io\\\\/wez/d" /etc/apt/sources.list; '
        "fi; "
        "apt-get update; "
        f"apt-get install -y {package_list}"
        "'"
    )


def _run_in_wsl_or_host(
    runner: Runner,
    command: list[str],
    *,
    distro: str | None,
    label: str,
    interactive: bool = False,
) -> subprocess.CompletedProcess[str]:
    if distro and not is_running_in_wsl():
        command = wsl_exec_command(distro, command)
    return runner.run(command, interactive=interactive, label=label)


def _wsl_apt_install_command(runner: Runner, packages: list[str], distro: str) -> None:
    script = _wsl_apt_install_script(packages)
    _run_in_wsl_or_host(
        runner,
        ["sh", "-c", script],
        distro=distro,
        label=f"apt install {' '.join(packages)}",
        interactive=True,
    )


def _split_wsl_packages_by_install_path(
    runner: Runner,
    packages: list[str],
    *,
    distro: str,
) -> tuple[list[str], list[str]]:
    apt_packages: list[str] = []
    fallback_packages: list[str] = []
    for package in packages:
        if package in {"lazygit", "gitleaks", "duckdb", "gh"}:
            fallback_packages.append(package)
            continue
        if _apt_package_available(runner, package, wsl_distro=distro):
            apt_packages.append(package)
        else:
            fallback_packages.append(package)
    return apt_packages, fallback_packages


def _find_system_command_path(
    runner: Runner,
    command: str,
    *,
    wsl_distro: str | None = None,
) -> str | None:

    system_path = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    lookup_command = ["sh", "-c", f"PATH={system_path} command -v {command}"]
    if wsl_distro and not is_running_in_wsl():
        lookup_command = wsl_exec_command(wsl_distro, lookup_command)

    result = runner.run(lookup_command, check=False, dry_run_safe=True)
    if result.returncode != 0:
        return None
    path = result.stdout.strip()
    if path.startswith(("/usr/", "/bin/")) and not path.startswith(str(Path.home())):
        return path
    return None


def _find_owning_package(
    runner: Runner,
    path: str,
    package_manager: PackageManager,
    *,
    wsl_distro: str | None = None,
) -> str | None:
    command: list[str] | None = None
    if package_manager == PackageManager.APT:
        command = ["dpkg", "-S", path]
    elif package_manager == PackageManager.PACMAN:
        command = ["pacman", "-Qo", path]
    elif package_manager == PackageManager.DNF:
        command = ["rpm", "-qf", path]
    if command is None:
        return None

    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    result = runner.run(command, check=False, dry_run_safe=True)
    if result.returncode != 0:
        return None
    output = result.stdout.strip()
    if package_manager == PackageManager.APT and ":" in output:
        return output.split(":", 1)[0].strip()
    if package_manager == PackageManager.PACMAN and "owned by" in output:
        parts = output.split("owned by")
        if len(parts) >= 2:
            return parts[1].strip().split()[0]
    if package_manager == PackageManager.DNF:
        return output.split("-")[0].strip() if output else None
    return None


def _uninstall_package(
    runner: Runner,
    package: str,
    package_manager: PackageManager,
    *,
    wsl_distro: str | None = None,
) -> None:
    command: list[str]
    if package_manager == PackageManager.APT:
        command = ["sudo", "apt-get", "remove", "-y", package]
    elif package_manager == PackageManager.PACMAN:
        command = ["sudo", "pacman", "-R", "--noconfirm", package]
    elif package_manager == PackageManager.DNF:
        command = ["sudo", "dnf", "remove", "-y", package]
    else:
        raise RuntimeError(f"Unsupported package manager for removing {package}")

    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    runner.run(command, interactive=True)


def _command_version(runner: Runner, path: str, *, wsl_distro: str | None = None) -> str:

    script = (
        f'"{path}" --version 2>/dev/null | head -n 5 '
        '| grep -Eo "[0-9]+\\.[0-9]+(\\.[0-9]+)?" | head -n 1'
    )
    result = _run_shell_read(runner, script, wsl_distro=wsl_distro)
    version = result.stdout.strip()
    return version or "unknown"


def _remove_system_file(runner: Runner, path: str, *, wsl_distro: str | None = None) -> None:
    command = ["sudo", "rm", "-f", path]
    if wsl_distro and not is_running_in_wsl():
        command = wsl_exec_command(wsl_distro, command)
    runner.run(command, interactive=True)


def _handle_unowned_system_version(
    runner: Runner,
    command: str,
    path: str,
    *,
    wsl_distro: str | None = None,
    policy: SystemVersionPolicy,
) -> None:

    removable = path.startswith("/usr/local/")
    if policy.keep or not removable:
        suffix = "" if removable else " (outside /usr/local; not removed automatically)"
        runner.reporter.warn(
            f"{command} is installed system-wide at {path} and is not managed by a "
            f"package{suffix}. The user-local copy in ~/.local/bin will take precedence."
        )
        return

    if policy.uninstall:
        runner.reporter.info(
            f"Removing unowned system binary {command} at {path} because "
            "--uninstall-system-versions was requested."
        )
        _remove_system_file(runner, path, wsl_distro=wsl_distro)
        return

    prompt = (
        f"{command} is installed system-wide at {path} and is not managed by a package. "
        "Remove it so the user-local copy in ~/.local/bin takes precedence?"
    )
    if runner.dry_run:
        runner.reporter.prompt(f"{prompt} (answer 'no' by default in dry-run mode)")
        return
    if runner.confirm(prompt):
        _remove_system_file(runner, path, wsl_distro=wsl_distro)
    else:
        runner.reporter.info(f"Keeping the system binary at {path}.")


_RECONCILE_BINARIES = (
    "fd",
    "bat",
    "rg",
    "ast-grep",
    "just",
    "delta",
    "actionlint",
    "gitleaks",
    "hyperfine",
    "duckdb",
    "gh",
    "fzf",
    "jq",
    "yq",
    "shellcheck",
    "git-lfs",
    "direnv",
    "uv",
    "lazygit",
    "node",
    "starship",
)


def reconcile_probe_script() -> str:
    system_path = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    return (
        f"for b in {' '.join(_RECONCILE_BINARIES)}; do "
        '[ -x "$HOME/.local/bin/$b" ] || continue; '
        f'p=$(PATH={system_path} command -v "$b") && printf "%s %s\\n" "$b" "$p"; '
        "done; exit 0"
    )


def _reconcile_conflicts(runner: Runner, *, wsl_distro: str | None = None) -> list[tuple[str, str]]:
    result = _run_shell_read(runner, reconcile_probe_script(), wsl_distro=wsl_distro)
    home = str(Path.home())
    conflicts: list[tuple[str, str]] = []
    for line in (result.stdout or "").splitlines():
        binary, _, path = line.strip().partition(" ")
        if binary not in _RECONCILE_BINARIES:
            continue
        if path.startswith(("/usr/", "/bin/")) and not path.startswith(home):
            conflicts.append((binary, path))
    return conflicts


def _reconcile_system_versions(
    runner: Runner,
    platform: PlatformInfo,
    policy: SystemVersionPolicy,
    *,
    wsl_distro: str | None = None,
) -> None:

    package_manager = platform.package_manager
    if wsl_distro is not None and not is_running_in_wsl():
        package_manager = PackageManager.APT

    conflicts = _reconcile_conflicts(runner, wsl_distro=wsl_distro)
    if not conflicts:
        return

    runner.reporter.step(
        "Detected tools installed both in ~/.local/bin and system-wide "
        "(the user-local copy takes precedence on PATH):"
    )
    for binary, path in conflicts:
        user_version = _command_version(runner, f"$HOME/.local/bin/{binary}", wsl_distro=wsl_distro)
        system_version = _command_version(runner, path, wsl_distro=wsl_distro)
        runner.reporter.info(
            f"  {binary}: user-local {user_version} (~/.local/bin/{binary}) "
            f"vs system {system_version} ({path})"
        )

    if policy.keep:
        runner.reporter.info(
            "Keeping system copies (--system-versions keep). To remove them once the "
            f"user-local tools work, run: {setup_command('--system-versions uninstall')}"
        )
        return

    if not policy.uninstall and not _stdin_is_interactive(runner):
        runner.reporter.warn(
            "Not removing system copies: re-run from an interactive terminal to choose "
            "per tool, or remove them all with: " + setup_command("--system-versions uninstall")
        )
        return

    if policy.uninstall:
        _require_interactive_stdin_for_sudo(runner)

    for binary, _path in conflicts:
        _warn_or_uninstall_system_version(
            runner,
            binary,
            package_manager,
            wsl_distro=wsl_distro,
            policy=policy,
        )


def _warn_or_uninstall_system_version(
    runner: Runner,
    command: str,
    package_manager: PackageManager,
    *,
    wsl_distro: str | None = None,
    policy: SystemVersionPolicy | None = None,
) -> None:

    resolved_policy = policy or SystemVersionPolicy()
    path = _find_system_command_path(runner, command, wsl_distro=wsl_distro)
    if path is None:
        return

    package = _find_owning_package(runner, path, package_manager, wsl_distro=wsl_distro)
    if package is None:
        _handle_unowned_system_version(
            runner, command, path, wsl_distro=wsl_distro, policy=resolved_policy
        )
        return

    if resolved_policy.keep:
        runner.reporter.warn(
            f"{command} is already installed system-wide at {path} (package: {package}). "
            "Keeping the system version because --keep-system-versions was requested."
        )
        return

    if resolved_policy.uninstall:
        runner.reporter.info(
            f"Removing system package {package} ({command} at {path}) because "
            "--uninstall-system-versions was requested."
        )
        _uninstall_package(runner, package, package_manager, wsl_distro=wsl_distro)
        return

    prompt = (
        f"{command} is already installed system-wide at {path} (package: {package}). "
        "Remove the system version so the user-local copy in ~/.local/bin takes precedence?"
    )
    if runner.dry_run:
        runner.reporter.prompt(f"{prompt} (answer 'no' by default in dry-run mode)")
        return
    if runner.confirm(prompt):
        _uninstall_package(runner, package, package_manager, wsl_distro=wsl_distro)
    else:
        runner.reporter.info(
            f"Keeping system package {package}; the user-local copy will still be installed."
        )


NODE_LATEST_QUERY = (
    "curl -fsSL https://nodejs.org/dist/index.json "
    f'| grep -o \'"version":"v{TARGET_NODE_MAJOR}[^"]*"\' | head -n 1 | cut -d\'"\' -f4'
)
NODE_INSTALLED_QUERY = (
    'PATH="$HOME/.local/bin:$PATH"; '
    "if ! command -v node >/dev/null 2>&1; then exit 0; fi; "
    "node --version"
)
UV_LATEST_QUERY = (
    "curl -fsSLI -o /dev/null -w '%{url_effective}' "
    "https://github.com/astral-sh/uv/releases/latest "
    "| sed -n 's|.*/releases/tag/||p'"
)
UV_INSTALLED_QUERY = (
    'PATH="$HOME/.local/bin:$PATH"; '
    "if ! command -v uv >/dev/null 2>&1; then exit 0; fi; "
    "uv --version | grep -Eo '[0-9]+([.][0-9]+)+' | head -n 1"
)


def _read_version(runner: Runner, query: str, *, wsl_distro: str | None) -> str | None:
    result = _run_shell_read(runner, query, wsl_distro=wsl_distro)
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _tool_is_current(
    runner: Runner, name: str, installed_query: str, latest_query: str, *, wsl_distro: str | None
) -> bool:
    installed = _read_version(runner, installed_query, wsl_distro=wsl_distro)
    if installed is None:
        return False
    latest = _read_version(runner, latest_query, wsl_distro=wsl_distro)
    if latest is None:
        runner.reporter.warn(
            f"Could not read the latest {name} release; keeping the installed {installed}."
        )
        return True
    if _is_version_at_least(installed, latest):
        runner.reporter.success(f"{name} {installed} is up to date")
        return True
    return False


def _install_node_binary(runner: Runner, *, wsl_distro: str | None = None) -> None:

    script = (
        "set -e; "
        "arch=$(uname -m); "
        "case $arch in x86_64) arch=x64;; aarch64|arm64) arch=arm64;; esac; "
        "os=$(uname -s | tr 'A-Z' 'a-z'); "
        "case $os in darwin) os=darwin;; *) os=linux;; esac; "
        f"ver=$({NODE_LATEST_QUERY}); "
        '[ -n "$ver" ] || { echo "Unable to resolve latest Node.js version" >&2; exit 1; }; '
        "tmp=$(mktemp -d); "
        'pkg="node-${ver}-${os}-${arch}"; '
        'curl -fsSL -o "$tmp/${pkg}.tar.xz" "https://nodejs.org/dist/${ver}/${pkg}.tar.xz"; '
        'curl -fsSL -o "$tmp/SHASUMS256.txt" "https://nodejs.org/dist/${ver}/SHASUMS256.txt"; '
        '(cd "$tmp" && grep " ${pkg}.tar.xz$" SHASUMS256.txt | sha256sum -c -) '
        '|| { echo "Node.js checksum verification failed" >&2; rm -rf "$tmp"; exit 1; }; '
        'tar -xJf "$tmp/${pkg}.tar.xz" -C "$tmp"; '
        "mkdir -p ~/.local; "
        'cp -Rf "$tmp/${pkg}/." ~/.local/; '
        'rm -rf "$tmp"'
    )
    _run_shell_command(runner, script, label="install Node.js", wsl_distro=wsl_distro)


def _windows_node_version(runner: Runner) -> tuple[str | None, str | None]:
    path = runner.which("node")
    if path is None:
        return None, None
    result = runner.run([path, "--version"], check=False, dry_run_safe=True)
    if result.returncode != 0:
        return None, path
    return result.stdout.strip() or None, path


def node_meets_target(version: str | None) -> bool:
    return version is not None and _parse_version_tuple(version)[:1] >= (int(TARGET_NODE_MAJOR),)


def _ensure_node_windows(runner: Runner, platform: PlatformInfo, *, update: bool) -> None:
    target = platform.user_programs_dir / "nodejs"
    installed, path = _windows_node_version(runner)
    if path is not None and not is_user_scope(path, platform):
        minimum = None if node_meets_target(installed) else f"v{TARGET_NODE_MAJOR}"
        report_machine_scope(runner, "Node.js", installed, path, minimum=minimum)
        return
    managed = path is not None and Path(path).parent == target
    if node_meets_target(installed) and not (update and managed):
        runner.reporter.success(f"Node.js {installed} is present on Windows ({path})")
        return
    try:
        latest = windows_node.latest_version(TARGET_NODE_MAJOR)
    except (release_install.InstallError, OSError) as error:
        raise RuntimeError(f"could not read the latest Node.js release: {error}") from error
    if installed is not None and managed and _is_version_at_least(installed, latest):
        runner.reporter.success(f"Node.js {installed} is up to date on Windows")
        return
    runner.reporter.command(["nodejs.org", latest], f"install Node.js {latest} into {target}")
    if runner.dry_run:
        return
    try:
        windows_node.install(latest, host_platform.machine(), target)
    except release_install.InstallError as error:
        raise RuntimeError(str(error)) from error
    _add_to_user_path(runner, target)
    if path is not None and not managed:
        runner.reporter.warn(
            f"An older Node.js {installed or ''} at {path} may come first on PATH; "
            f"uninstall it so {target} is used."
        )


def ensure_node(runner: Runner, platform: PlatformInfo, *, update: bool = False) -> None:

    if platform.os == OperatingSystem.WINDOWS:
        distro = _wsl_distro(platform)
        if not _is_user_local_command_available(runner, "node", wsl_distro=distro) or (
            update and not _node_is_current(runner, wsl_distro=distro)
        ):
            _install_node_binary(runner, wsl_distro=distro)
        elif not update:
            installed = _read_version(runner, NODE_INSTALLED_QUERY, wsl_distro=distro)
            runner.reporter.success(f"Node.js {installed or 'unknown version'} is present in WSL")
        attempt(
            runner,
            "install Node.js on Windows",
            partial(_ensure_node_windows, runner, platform, update=update),
        )
        return
    if platform.os not in {OperatingSystem.LINUX, OperatingSystem.MACOS}:
        return
    if not _is_user_local_command_available(runner, "node") or (
        update and not _node_is_current(runner, wsl_distro=None)
    ):
        _install_node_binary(runner)
        return
    if not update:
        installed = _read_version(runner, NODE_INSTALLED_QUERY, wsl_distro=None)
        runner.reporter.success(f"Node.js {installed or 'unknown version'} is present")


def _node_is_current(runner: Runner, *, wsl_distro: str | None) -> bool:
    return _tool_is_current(
        runner, "Node.js", NODE_INSTALLED_QUERY, NODE_LATEST_QUERY, wsl_distro=wsl_distro
    )


PYTHON_VERSION_CODE = "import platform; print(platform.python_version())"
PYTHON_INSTALLED_QUERY = (
    'PATH="$HOME/.local/bin:$PATH"; '
    "for py in python3 python; do "
    'if command -v "$py" >/dev/null 2>&1; then '
    f'"$py" -c {shlex.quote(PYTHON_VERSION_CODE)} && exit 0; '
    "fi; done"
)
UV_PYTHON_INSTALL_ARGS = (
    "python",
    "install",
    TARGET_PYTHON_MINOR,
    "--default",
    "--preview-features",
    "python-install-default",
)
UV_PYTHON_MANAGED_ARGS = ("python", "find", "--managed-python", TARGET_PYTHON_MINOR)
UV_PYTHON_UPGRADE_ARGS = (*UV_PYTHON_INSTALL_ARGS, "--upgrade")
UV_PYTHON_LIST_ARGS = (
    "python",
    "list",
    TARGET_PYTHON_MINOR,
    "--managed-python",
    "--output-format",
    "json",
)
_UV_ON_PATH = 'PATH="$HOME/.local/bin:$PATH"; uv '


def python_meets_target(version: str | None) -> bool:
    if version is None:
        return False
    return _parse_version_tuple(version)[:2] >= _parse_version_tuple(TARGET_PYTHON_MINOR)


def newer_python_patch(listing: str) -> str | None:
    entries = [
        entry
        for entry in json.loads(listing)
        if entry["implementation"] == "cpython" and entry.get("variant", "default") == "default"
    ]
    installed = [_parse_version_tuple(entry["version"]) for entry in entries if entry["path"]]
    downloads = [entry["version"] for entry in entries if not entry["path"]]
    newest = max(downloads, key=_parse_version_tuple, default=None)
    if newest is None or (installed and _parse_version_tuple(newest) <= max(installed)):
        return None
    return newest


def _python_upgrade_needed(runner: Runner, listing: subprocess.CompletedProcess[str]) -> bool:
    newer: str | None = TARGET_PYTHON_MINOR
    try:
        if listing.returncode != 0:
            raise ValueError(listing.stderr.strip() or f"exit code {listing.returncode}")
        newer = newer_python_patch(listing.stdout)
    except (ValueError, KeyError, TypeError) as error:
        runner.reporter.warn(
            f"uv did not list its Python {TARGET_PYTHON_MINOR} downloads ({error}); "
            "setup upgrades without the check."
        )
    if newer is None:
        runner.reporter.info(
            f"Python {TARGET_PYTHON_MINOR} has the newest patch that uv offers; no upgrade."
        )
        return False
    runner.reporter.warn(
        f"The upgrade to Python {newer} switches every uv environment on Python "
        f"{TARGET_PYTHON_MINOR} to the new interpreter. Python sessions that run now can "
        "fail; restart them after the upgrade."
    )
    return True


def _ensure_python_shell(runner: Runner, *, update: bool, wsl_distro: str | None) -> None:
    installed = _read_version(runner, PYTHON_INSTALLED_QUERY, wsl_distro=wsl_distro)
    if not python_meets_target(installed):
        _run_shell_command(
            runner,
            _UV_ON_PATH + shlex.join(UV_PYTHON_INSTALL_ARGS),
            label=f"install Python {TARGET_PYTHON_MINOR}",
            wsl_distro=wsl_distro,
        )
        return
    runner.reporter.success(f"Python {installed} is present")
    if not update:
        return
    managed = _run_shell_read(
        runner, _UV_ON_PATH + shlex.join(UV_PYTHON_MANAGED_ARGS), wsl_distro=wsl_distro
    )
    if managed.returncode != 0:
        runner.reporter.info(f"Python {installed} is not managed by uv; leaving it as it is.")
        return
    listing = _run_shell_read(
        runner, _UV_ON_PATH + shlex.join(UV_PYTHON_LIST_ARGS), wsl_distro=wsl_distro
    )
    if not _python_upgrade_needed(runner, listing):
        return
    _run_shell_command(
        runner,
        _UV_ON_PATH + shlex.join(UV_PYTHON_UPGRADE_ARGS),
        label=f"upgrade Python {TARGET_PYTHON_MINOR}",
        wsl_distro=wsl_distro,
    )


def is_user_scope(path: str, platform: PlatformInfo) -> bool:
    return PureWindowsPath(path).is_relative_to(PureWindowsPath(str(platform.home)))


def report_machine_scope(
    runner: Runner, name: str, installed: str | None, path: str, *, minimum: str | None
) -> None:
    if minimum is None:
        tool = f"{name} {installed}" if installed else name
        runner.reporter.info(
            f"{tool} at {path} is installed machine-wide and managed by your "
            "organisation; setup leaves it as it is."
        )
        return
    runner.reporter.warn(
        f"{name} {installed or '(version unreadable)'} at {path} is older than {minimum} and is "
        f"installed machine-wide. Ask IT or use Software Center for {name} {minimum} or newer; "
        "a user copy cannot override it, because Windows puts the machine PATH first."
    )


def _windows_python_version(runner: Runner) -> tuple[str | None, str | None]:
    path = runner.which("python")
    if path is None:
        return None, None
    result = runner.run([path, "-c", PYTHON_VERSION_CODE], check=False, dry_run_safe=True)
    if result.returncode != 0:
        return None, path
    return result.stdout.strip() or None, path


def _ensure_python_windows(runner: Runner, platform: PlatformInfo, *, update: bool) -> None:
    uv = runner.which("uv")
    if uv is None:
        raise RuntimeError(
            "uv is not on PATH; install it with the install.ps1 bootstrap from the README, "
            "then run: " + rerun_command()
        )
    installed, path = _windows_python_version(runner)
    if path is not None and not is_user_scope(path, platform):
        minimum = None if python_meets_target(installed) else TARGET_PYTHON_MINOR
        report_machine_scope(runner, "Python", installed, path, minimum=minimum)
        return
    if python_meets_target(installed):
        runner.reporter.success(f"Python {installed} is present on Windows ({path})")
        managed = runner.run([uv, *UV_PYTHON_MANAGED_ARGS], check=False, dry_run_safe=True)
        if update and managed.returncode == 0:
            listing = runner.run([uv, *UV_PYTHON_LIST_ARGS], check=False, dry_run_safe=True)
            if _python_upgrade_needed(runner, listing):
                runner.run(
                    [uv, *UV_PYTHON_UPGRADE_ARGS], label=f"upgrade Python {TARGET_PYTHON_MINOR}"
                )
        return
    runner.run([uv, *UV_PYTHON_INSTALL_ARGS], label=f"install Python {TARGET_PYTHON_MINOR}")
    _add_to_user_path(runner, platform.home / ".local" / "bin")
    if installed is not None:
        runner.reporter.warn(
            f"An older Python {installed} may come first on PATH; uninstall it so "
            f"Python {TARGET_PYTHON_MINOR} in {platform.home / '.local' / 'bin'} is used."
        )
    store_alias = platform.home / "AppData" / "Local" / "Microsoft" / "WindowsApps" / "python.exe"
    if store_alias.exists():
        runner.reporter.step(
            "If 'python' opens the Microsoft Store, turn off the python.exe and python3.exe "
            "App execution aliases in Settings > Apps > Advanced app settings."
        )


def ensure_uv_windows(runner: Runner, platform: PlatformInfo) -> None:
    uv = runner.which("uv")
    if uv is None:
        raise RuntimeError(
            "uv is not on PATH; install it with the install.ps1 bootstrap from the README, "
            "then run: " + rerun_command()
        )
    if not is_user_scope(uv, platform):
        report_machine_scope(runner, "uv", "", uv, minimum=None)
        return
    runner.reporter.success(f"uv is present on Windows ({uv})")
    if os.environ.get(BOOTSTRAP_MARKER) != "1":
        runner.reporter.info(
            "uv cannot replace itself while it runs this setup; the install.ps1 bootstrap "
            "updates it before setup starts."
        )


def ensure_python(runner: Runner, platform: PlatformInfo, *, update: bool = False) -> None:
    if platform.os == OperatingSystem.WINDOWS and not is_running_in_wsl():
        _ensure_python_shell(runner, update=update, wsl_distro=_wsl_distro(platform))
        attempt(
            runner,
            "install Python on Windows",
            partial(_ensure_python_windows, runner, platform, update=update),
        )
        return
    _ensure_python_shell(runner, update=update, wsl_distro=None)


def _parse_version_tuple(version: str) -> tuple[int, ...]:
    core = version.split("-", 1)[0].split("+", 1)[0]
    values: list[int] = []
    for chunk in core.split("."):
        if chunk.isdigit():
            values.append(int(chunk))
            continue
        digits = "".join(char for char in chunk if char.isdigit())
        if digits:
            values.append(int(digits))
        else:
            break
    return tuple(values)


def _is_version_at_least(current: str, latest: str) -> bool:
    current_tuple = _parse_version_tuple(current)
    latest_tuple = _parse_version_tuple(latest)
    if not current_tuple or not latest_tuple:
        return False
    width = max(len(current_tuple), len(latest_tuple))
    padded_current = current_tuple + (0,) * (width - len(current_tuple))
    padded_latest = latest_tuple + (0,) * (width - len(latest_tuple))
    return padded_current >= padded_latest


LAZYGIT_LATEST_QUERY = (
    "curl -fsSLI -o /dev/null -w '%{url_effective}' "
    "https://github.com/jesseduffield/lazygit/releases/latest "
    "| sed -n 's|.*/releases/tag/v||p'"
)


def _latest_lazygit_version(runner: Runner, *, wsl_distro: str | None = None) -> str | None:
    result = _run_shell_read(runner, LAZYGIT_LATEST_QUERY, wsl_distro=wsl_distro)
    if result.returncode != 0:
        return None
    version = result.stdout.strip()
    return version or None


def _installed_lazygit_version(runner: Runner, *, wsl_distro: str | None = None) -> str | None:
    script = (
        'PATH="$HOME/.local/bin:$PATH"; '
        "if ! command -v lazygit >/dev/null 2>&1; then exit 0; fi; "
        "lazygit --version 2>/dev/null "
        "| grep -Eo 'version=[0-9][0-9.]*' | head -n 1 | cut -d= -f2"
    )
    result = _run_shell_read(runner, script, wsl_distro=wsl_distro)
    if result.returncode != 0:
        return None
    version = result.stdout.strip()
    return version or None


def _install_lazygit_release(
    runner: Runner,
    *,
    wsl_distro: str | None = None,
    no_sudo: bool,
) -> None:
    latest_version = _latest_lazygit_version(runner, wsl_distro=wsl_distro)
    if latest_version is None:
        raise RuntimeError("Unable to resolve latest lazygit version")

    installed_version = _installed_lazygit_version(runner, wsl_distro=wsl_distro)
    if installed_version and _is_version_at_least(installed_version, latest_version):
        message = (
            "lazygit is already up to date "
            f"(installed: {installed_version}, latest: {latest_version})"
        )
        runner.reporter.success(message)
        return

    if installed_version:
        prompt = f"Update lazygit from {installed_version} to {latest_version}?"
        if runner.dry_run:
            runner.reporter.prompt(f"{prompt} (answer 'no' by default in dry-run mode)")
            return
        if not runner.confirm(prompt):
            runner.reporter.info("Skipping lazygit update")
            return

    install_command = 'mkdir -p ~/.local/bin; install -m 0755 "$tmp/lazygit" ~/.local/bin/lazygit'
    if not no_sudo:
        install_command = 'sudo install -m 0755 "$tmp/lazygit" /usr/local/bin/lazygit'

    script = (
        "set -e; "
        'os="$(uname -s)"; '
        'if [ "$os" = "Linux" ]; then os="Linux"; '
        'elif [ "$os" = "Darwin" ]; then os="Darwin"; '
        'else echo "Unsupported OS for lazygit: $os" >&2; exit 1; fi; '
        'arch="$(uname -m)"; '
        'if [ "$arch" = "x86_64" ] || [ "$arch" = "amd64" ]; then arch="x86_64"; '
        'elif [ "$arch" = "aarch64" ] || [ "$arch" = "arm64" ]; then arch="arm64"; '
        'else echo "Unsupported arch for lazygit: $arch" >&2; exit 1; fi; '
        "tmp=$(mktemp -d); "
        f'version="{latest_version}"; '
        'pkg="lazygit_${version}_${os}_${arch}.tar.gz"; '
        'base="https://github.com/jesseduffield/lazygit/releases/download/v${version}"; '
        'curl -fsSLo "$tmp/${pkg}" "${base}/${pkg}"; '
        'curl -fsSLo "$tmp/checksums.txt" "${base}/checksums.txt"; '
        "sumname=$(printf '%s' \"$pkg\" | tr 'A-Z' 'a-z'); "
        'expected=$(grep " ${sumname}$" "$tmp/checksums.txt" | cut -d" " -f1); '
        'actual=$(sha256sum "$tmp/${pkg}" | cut -d" " -f1); '
        '{ [ -n "$expected" ] && [ "$expected" = "$actual" ]; } '
        '|| { echo "lazygit checksum verification failed" >&2; rm -rf "$tmp"; exit 1; }; '
        'tar -xf "$tmp/${pkg}" -C "$tmp" lazygit; '
        f"{install_command}; "
        'rm -rf "$tmp"'
    )
    _run_shell_command(runner, script, label="install lazygit", wsl_distro=wsl_distro)


def _command_for_package(package: str) -> str:
    mapping = {
        "fd-find": "fd",
        "bat": "bat",
        "ripgrep": "rg",
        "ast-grep": "ast-grep",
        "git-delta": "delta",
        "gnupg": "gpg",
        "gnupg2": "gpg",
        "xz-utils": "xz",
    }
    return mapping.get(package, package)


def _system_version_policy(
    *,
    uninstall_system_versions: bool = False,
    keep_system_versions: bool = False,
) -> SystemVersionPolicy:
    return SystemVersionPolicy(
        uninstall=uninstall_system_versions,
        keep=keep_system_versions,
    )


def _install_user_local_tool(
    runner: Runner,
    package: str,
    platform: PlatformInfo,
    *,
    update: bool = False,
) -> bool:
    distro = _wsl_distro(platform)
    if package in RELEASE_TOOLS:
        _install_release_tool(runner, package, update=update, wsl_distro=distro)
        return True

    if package == "uv":
        if update and _tool_is_current(
            runner, "uv", UV_INSTALLED_QUERY, UV_LATEST_QUERY, wsl_distro=distro
        ):
            return True
        _run_shell_command(
            runner,
            UV_INSTALL_SCRIPT,
            label="install uv",
            wsl_distro=distro,
        )
        return True

    if package == "lazygit":
        _install_lazygit_release(runner, wsl_distro=distro, no_sudo=True)
        return True

    return False


def _install_one_user_local_tool(
    runner: Runner, package: str, platform: PlatformInfo, *, update: bool = False
) -> None:
    if not _install_user_local_tool(runner, package, platform, update=update):
        runner.reporter.warn(f"No user-local install path known for {package}; skipping.")


def _stdin_is_interactive(runner: Runner) -> bool:
    return not runner.unattended and (runner.dry_run or sys.stdin.isatty())


def _sudo_needs_no_password(runner: Runner) -> bool:
    if runner.which("sudo") is None:
        return False
    return runner.run(["sudo", "-n", "true"], check=False, dry_run_safe=True).returncode == 0


def root_shell_command(runner: Runner, script: str, *, wsl_distro: str | None) -> list[str] | None:
    if wsl_distro and not is_running_in_wsl():
        return wsl_root_exec_command(wsl_distro, ["sh", "-c", script])
    if not _sudo_needs_no_password(runner):
        return None
    return ["sudo", "-n", "sh", "-c", script]


def _require_interactive_stdin_for_sudo(runner: Runner) -> None:

    if _stdin_is_interactive(runner) or _sudo_needs_no_password(runner):
        return
    raise RuntimeError(
        "This step may require a sudo password but stdin is not an interactive "
        "terminal. Re-run from an interactive shell, or install into user-writable "
        f"locations without sudo with: {setup_command('--no-sudo')}"
    )


AGENT_SANDBOX_PACKAGES = ("bubblewrap", "socat")
WSL_SYSTEM_PACKAGES = (
    "zsh",
    "tmux",
    "podman",
    *AGENT_SANDBOX_PACKAGES,
    "libatomic1",
    "xz-utils",
)
_DOCKER_PACKAGES = ("docker.io", "docker-ce-cli")
PODMAN_DOCKER_PACKAGE = "podman-docker"


def _dpkg_installed(runner: Runner, packages: list[str], *, wsl_distro: str | None) -> set[str]:
    script = (
        f"for p in {' '.join(map(shlex.quote, packages))}; do "
        "dpkg-query -W -f='${Status}' \"$p\" 2>/dev/null | grep -q 'install ok installed' "
        '&& echo "$p"; done; true'
    )
    result = _run_shell_read(runner, script, wsl_distro=wsl_distro)
    return set(result.stdout.split()) & set(packages)


def missing_wsl_system_packages(runner: Runner, *, wsl_distro: str | None) -> list[str]:
    installed = _dpkg_installed(
        runner,
        [*WSL_SYSTEM_PACKAGES, *_DOCKER_PACKAGES, PODMAN_DOCKER_PACKAGE],
        wsl_distro=wsl_distro,
    )
    missing = [package for package in WSL_SYSTEM_PACKAGES if package not in installed]
    if installed.isdisjoint({*_DOCKER_PACKAGES, PODMAN_DOCKER_PACKAGE}) and not _command_available(
        runner, "docker", wsl_distro=wsl_distro
    ):
        missing.append(PODMAN_DOCKER_PACKAGE)
    return missing


def _apt_system_package_steps(packages: list[str], *, upgrade: bool) -> list[str]:
    return [
        "apt-get update",
        *(["apt-get upgrade -y"] if upgrade else []),
        f"apt-get install -y {' '.join(packages)}",
    ]


def _apt_system_package_label(packages: list[str], *, upgrade: bool) -> str:
    verb = "apt update, upgrade and install" if upgrade else "apt update and install"
    return f"{verb} {' '.join(packages)}"


def wsl_system_packages_command(packages: list[str], *, upgrade: bool = False) -> str:
    return " && ".join(
        f"sudo {step}" for step in _apt_system_package_steps(packages, upgrade=upgrade)
    )


def wsl_system_packages_root_script(packages: list[str], *, upgrade: bool = False) -> str:
    return "export DEBIAN_FRONTEND=noninteractive; " + " && ".join(
        _apt_system_package_steps(packages, upgrade=upgrade)
    )


def _install_wsl_system_packages_unattended(
    runner: Runner, missing: list[str], *, distro: str, upgrade: bool
) -> bool:
    command = root_shell_command(
        runner, wsl_system_packages_root_script(missing, upgrade=upgrade), wsl_distro=distro
    )
    if command is None:
        runner.reporter.warn(
            "Unattended mode cannot install the system packages: sudo needs a password."
        )
        return False
    runner.run(command, interactive=True, label=_apt_system_package_label(missing, upgrade=upgrade))
    return True


def _print_system_packages_command(
    runner: Runner, missing: list[str], *, distro: str, upgrade: bool
) -> None:
    runner.reporter.step(
        f"To add them, run this in WSL: {wsl_system_packages_command(missing, upgrade=upgrade)}"
    )
    if is_running_in_wsl():
        return
    script = wsl_system_packages_root_script(missing, upgrade=upgrade)
    runner.reporter.step(
        f"Or in PowerShell, with no password: wsl.exe -d {distro} -u root -- sh -c '{script}'"
    )


def ensure_wsl_system_packages(
    runner: Runner,
    platform: PlatformInfo,
    *,
    allow_sudo: bool,
    assume_yes: bool,
    upgrade: bool = False,
) -> None:
    distro = _wsl_distro(platform)
    missing = missing_wsl_system_packages(runner, wsl_distro=distro)
    if not missing:
        runner.reporter.info(f"System packages present: {', '.join(WSL_SYSTEM_PACKAGES)}.")
        return
    command = wsl_system_packages_command(missing, upgrade=upgrade)
    runner.reporter.warn(f"WSL is missing system packages: {', '.join(missing)}.")
    if allow_sudo and runner.unattended:
        if not _install_wsl_system_packages_unattended(
            runner, missing, distro=distro, upgrade=upgrade
        ):
            _print_system_packages_command(runner, missing, distro=distro, upgrade=upgrade)
        return
    run_now = allow_sudo and (
        assume_yes
        or runner.dry_run
        or (
            sys.stdin.isatty()
            and runner.confirm(
                (
                    "Update the package lists, upgrade installed packages and install "
                    if upgrade
                    else "Update the package lists and install "
                )
                + f"{', '.join(missing)} with sudo apt now?"
            )
        )
    )
    if not run_now:
        _print_system_packages_command(runner, missing, distro=distro, upgrade=upgrade)
        return
    _run_shell_command(
        runner,
        command,
        label=_apt_system_package_label(missing, upgrade=upgrade),
        wsl_distro=distro,
    )


WSL_TOOL_PACKAGES: tuple[str, ...] = (
    "zsh",
    "tmux",
    "git",
    "lazygit",
    "curl",
    "wget",
    "gnupg",
    "xz-utils",
    "fzf",
    "fd-find",
    "bat",
    "ripgrep",
    "jq",
    "yq",
    "shellcheck",
    "ast-grep",
    "git-delta",
    "actionlint",
    "gitleaks",
    "hyperfine",
    "duckdb",
    "gh",
    "uv",
)


def ensure_wsl_tools(  # noqa: PLR0913
    runner: Runner,
    platform: PlatformInfo,
    *,
    no_sudo: bool = False,
    update: bool = False,
    uninstall_system_versions: bool = False,
    keep_system_versions: bool = False,
    optional_tools: Sequence[str] = (),
) -> None:

    distro = _wsl_distro(platform)
    policy = _system_version_policy(
        uninstall_system_versions=uninstall_system_versions,
        keep_system_versions=keep_system_versions,
    )
    packages = list(WSL_TOOL_PACKAGES)

    if no_sudo:
        runner.reporter.info("Installing WSL tools into ~/.local without sudo.")
        base_packages = {"zsh", "tmux", "git", "curl", "wget", "gnupg", "xz-utils"}
        release_packages: list[str] = []
        base_present = _commands_available(
            runner,
            [_command_for_package(package) for package in packages if package in base_packages],
            wsl_distro=distro,
        )
        for package in packages:
            if package in RELEASE_TOOLS:
                release_packages.append(package)
                continue
            if package in CHECKED_TOOLS:
                continue
            command = _command_for_package(package)
            if package in base_packages:
                if command not in base_present:
                    runner.reporter.warn(
                        f"{package} is not installed and requires sudo to install via apt; "
                        "skipping."
                    )
                continue
            if not update and _is_user_local_command_available(runner, command, wsl_distro=distro):
                continue
            attempt(
                runner,
                f"install {package}",
                partial(_install_one_user_local_tool, runner, package, platform, update=update),
            )
        checked: dict[str, tuple[str, str]] = {}

        def release_tools() -> None:
            checked.update(
                _install_release_tools(
                    runner,
                    [*release_packages, *OPTIONAL_TOOLS],
                    update=update,
                    wsl_distro=distro,
                    checks=tuple(CHECKED_TOOLS),
                    present_only=frozenset(OPTIONAL_TOOLS) - set(optional_tools),
                )
            )

        attempt(runner, "install the release tools", release_tools)
        attempt(
            runner,
            "install uv",
            partial(_finish_uv, runner, platform, checked.get("uv"), update=update),
        )
        _reconcile_system_versions(runner, platform, policy, wsl_distro=distro)
        return

    _require_interactive_stdin_for_sudo(runner)
    optional = _optional_tools_plan(
        runner, PackageManager.APT, optional_tools, no_sudo=False, wsl_distro=distro
    )
    apt_packages, fallback_packages = _split_wsl_packages_by_install_path(
        runner,
        [*packages, *optional.packages],
        distro=distro,
    )

    if apt_packages:
        _wsl_apt_install_command(runner, apt_packages, distro)

    for package in fallback_packages:
        if not _install_apt_fallback(runner, package, wsl_distro=distro):
            raise RuntimeError(f"Package '{package}' is not available via apt")

    _renew_optional_releases(runner, optional.releases, wsl_distro=distro)
    _reconcile_system_versions(runner, platform, policy, wsl_distro=distro)


@dataclass(frozen=True)
class OptionalToolsPlan:
    packages: tuple[str, ...]
    releases: tuple[str, ...]


def _optional_tools_plan(
    runner: Runner,
    package_manager: PackageManager,
    requested: Sequence[str],
    *,
    no_sudo: bool,
    wsl_distro: str | None = None,
) -> OptionalToolsPlan:
    present = _commands_available(runner, list(OPTIONAL_TOOLS), wsl_distro=wsl_distro)
    homebrew = package_manager == PackageManager.HOMEBREW
    packaged = homebrew or (package_manager in SUDO_PACKAGE_MANAGERS and not no_sudo)
    packages: list[str] = []
    releases: list[str] = []
    for tool in OPTIONAL_TOOLS:
        if tool not in requested and tool not in present:
            continue
        local = _is_user_local_command_available(runner, tool, wsl_distro=wsl_distro)
        if not homebrew and (local or (not packaged and tool not in present)):
            releases.append(tool)
        elif not packaged:
            if tool in requested:
                runner.reporter.info(f"{tool} has a system copy; setup leaves it as it is")
        elif (
            tool in requested
            or _package_versions(runner, package_manager, tool, wsl_distro=wsl_distro)[0]
        ):
            packages.append(tool)
    return OptionalToolsPlan(tuple(packages), tuple(releases))


def _renew_optional_releases(
    runner: Runner, tools: Sequence[str], *, wsl_distro: str | None = None
) -> None:
    for tool in tools:
        attempt(
            runner,
            f"install {tool}",
            partial(_install_release_tool, runner, tool, update=True, wsl_distro=wsl_distro),
        )


def _ensure_host_optional_tools(
    runner: Runner, platform: PlatformInfo, requested: Sequence[str], *, no_sudo: bool
) -> None:
    if platform.os == OperatingSystem.MACOS and platform.package_manager != PackageManager.HOMEBREW:
        for tool in requested:
            runner.failures.append(f"install {tool}")
            runner.reporter.warn(f"install {tool} failed: setup needs Homebrew (continuing)")
        return
    plan = _optional_tools_plan(runner, platform.package_manager, requested, no_sudo=no_sudo)
    for tool in plan.packages:
        attempt(
            runner,
            f"install {tool}",
            partial(install_package, runner, platform.package_manager, tool),
        )
    _renew_optional_releases(runner, plan.releases)


def ensure_wsl_cli_extras(runner: Runner, platform: PlatformInfo) -> None:
    _link_debian_renamed_tools(runner, _wsl_distro(platform))


def _link_debian_renamed_tools(runner: Runner, distro: str | None) -> None:
    fd_alias = (
        "[ -e ~/.local/bin/fd ] || { command -v fdfind >/dev/null "
        "&& ln -sf $(command -v fdfind) ~/.local/bin/fd; } || true"
    )
    bat_alias = (
        "[ -e ~/.local/bin/bat ] || { command -v batcat >/dev/null "
        "&& ln -sf $(command -v batcat) ~/.local/bin/bat; } || true"
    )
    _run_in_wsl_or_host(
        runner,
        ["sh", "-c", f"mkdir -p ~/.local/bin || exit 1; {fd_alias}; {bat_alias}"],
        distro=distro,
        label="create ~/.local/bin and link fd and bat",
    )


def _is_winget_package_installed(runner: Runner, package_id: str) -> bool:
    if runner.which("winget") is None:
        return False
    result = runner.run(
        ["winget", "list", "--id", package_id],
        check=False,
        dry_run_safe=True,
    )
    if result.returncode != 0:
        return False
    return package_id.lower() in result.stdout.lower()


def _add_to_process_path(directory: Path) -> None:
    directory_str = str(directory)
    current = os.environ.get("PATH", "")
    entries = current.split(";") if current else []
    if directory_str not in entries:
        os.environ["PATH"] = f"{directory_str};{current}" if current else directory_str


def _ensure_windows_command_in_path(
    runner: Runner,
    command_name: str,
    candidate_dirs: list[Path],
) -> bool:
    if runner.which(command_name):
        return True
    executable_name = f"{command_name}.exe"
    for directory in candidate_dirs:
        executable = directory / executable_name
        if not executable.exists():
            continue
        _add_to_user_path(runner, directory)
        _add_to_process_path(directory)
        return runner.which(command_name) is not None
    return False


SHELL_PACKAGES: dict[PackageManager, list[str]] = {
    PackageManager.APT: [
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
        "gnupg",
        "xz-utils",
        "libatomic1",
        *AGENT_SANDBOX_PACKAGES,
    ],
    PackageManager.HOMEBREW: ["zsh", "tmux", "git", "curl", "wget"],
    PackageManager.PACMAN: [
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
        "gnupg",
        "xz",
        *AGENT_SANDBOX_PACKAGES,
    ],
    PackageManager.DNF: [
        "zsh",
        "tmux",
        "git",
        "curl",
        "wget",
        "gnupg2",
        "xz",
        "libatomic",
        *AGENT_SANDBOX_PACKAGES,
    ],
}


def ensure_shell_tools(runner: Runner, platform: PlatformInfo, *, no_sudo: bool = False) -> None:
    if platform.os == OperatingSystem.WINDOWS:
        return
    if no_sudo and platform.package_manager in SUDO_PACKAGE_MANAGERS:
        names = SHELL_PACKAGES[platform.package_manager]
        command = [*_package_install_command(platform.package_manager, names[0])[:-1], *names]
        runner.reporter.warn(
            "--no-sudo requested: skipping the shell tools. To install them, run: "
            + shlex.join(command)
        )
        return
    if platform.package_manager == PackageManager.APT:
        update_packages(runner, PackageManager.APT)
    for package in SHELL_PACKAGES.get(platform.package_manager, []):
        attempt(
            runner,
            f"install {package}",
            partial(install_package, runner, platform.package_manager, package),
        )


HOST_EXTRA_PACKAGES: dict[PackageManager, list[str]] = {
    PackageManager.APT: [
        "fzf",
        "fd-find",
        "bat",
        "ripgrep",
        "jq",
        "shellcheck",
        "ast-grep",
        "git-delta",
        "hyperfine",
        "uv",
    ],
    PackageManager.HOMEBREW: [
        "fzf",
        "fd",
        "bat",
        "ripgrep",
        "jq",
        "yq",
        "shellcheck",
        "ast-grep",
        "git-delta",
        "actionlint",
        "gitleaks",
        "hyperfine",
        "duckdb",
        "gh",
        "uv",
    ],
    PackageManager.PACMAN: [
        "fzf",
        "fd",
        "bat",
        "ripgrep",
        "jq",
        "shellcheck",
        "ast-grep",
        "git-delta",
        "hyperfine",
        "uv",
    ],
    PackageManager.DNF: [
        "fzf",
        "fd-find",
        "bat",
        "ripgrep",
        "jq",
        "shellcheck",
        "ast-grep",
        "git-delta",
        "hyperfine",
        "uv",
    ],
}
HOST_RELEASE_TOOLS = ("yq", "actionlint", "gitleaks", "duckdb", "gh")


def ensure_host_cli_extras(
    runner: Runner,
    platform: PlatformInfo,
    *,
    no_sudo: bool = False,
    optional_tools: Sequence[str] = (),
) -> None:
    if platform.os == OperatingSystem.WINDOWS:
        return
    if no_sudo:
        runner.reporter.warn(
            "--no-sudo requested: skipping package-manager CLI extras on the host; "
            "only tools with user-local installers are handled."
        )
    else:
        for package in HOST_EXTRA_PACKAGES.get(platform.package_manager, []):
            attempt(
                runner,
                f"install {package}",
                partial(install_package, runner, platform.package_manager, package),
            )
    if platform.os == OperatingSystem.LINUX:
        for package in HOST_RELEASE_TOOLS:
            attempt(
                runner,
                f"install {package}",
                partial(_install_release_tool, runner, package, update=False),
            )
    _ensure_host_optional_tools(runner, platform, optional_tools, no_sudo=no_sudo)
    if platform.package_manager == PackageManager.APT:
        _link_debian_renamed_tools(runner, None)
    attempt(runner, "install lazygit", partial(_install_lazygit_release, runner, no_sudo=no_sudo))


def _powershell_latest_release(repo: str) -> str:
    return (
        f"$req = [System.Net.WebRequest]::Create('https://github.com/{repo}/releases/latest'); "
        "$req.Method = 'HEAD'; $req.Timeout = 5000; "
        "try { $resp = $req.GetResponse() } catch "
        f"{{ throw 'github.com did not answer the {repo} release lookup within 5 s: ' "
        "+ $_.Exception.Message }; "
        "$final = $resp.ResponseUri.AbsoluteUri; $resp.Close(); "
        "if ($final -notmatch '/releases/tag/') "
        f"{{ throw '{repo}: could not read the latest release from ' + $final }}; "
        "$release = $final.Substring($final.LastIndexOf('/') + 1); "
    )


_REPLACED_SUFFIX = ".terminal-setup-old"


def _powershell_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _powershell_skip_when_current(name: str, current: str | None) -> str:
    if current is None:
        return ""
    return (
        f"$installed = (& {_powershell_literal(current)} --version | Out-String); "
        "if ($installed.Contains($release.TrimStart('v'))) "
        f"{{ Write-Output ('{name} ' + $release + ' is up to date'); exit 0 }}; "
    )


def _powershell_replace_files(install_dir: str) -> str:
    target_dir = _powershell_literal(install_dir)
    return (
        f"Get-ChildItem -LiteralPath {target_dir} -Recurse -File -Filter '*{_REPLACED_SUFFIX}' "
        "| Remove-Item -Force -ErrorAction SilentlyContinue; "
        "$root = (Get-Item -LiteralPath $source).FullName.TrimEnd('\\'); "
        "Get-ChildItem -LiteralPath $root -Recurse -File | ForEach-Object { "
        f"$target = Join-Path {target_dir} $_.FullName.Substring($root.Length); "
        "if (Test-Path -LiteralPath $target) { Move-Item -LiteralPath $target "
        f"-Destination ($target + '.' + [guid]::NewGuid().ToString('N') + '{_REPLACED_SUFFIX}') "
        "-Force } }; "
        f"Copy-Item -Path (Join-Path $source '*') -Destination {target_dir} -Recurse -Force; "
    )


def _update_windows_release(
    runner: Runner,
    platform: PlatformInfo,
    name: str,
    own_dir: Path,
    install: Callable[[Runner, PlatformInfo, str], None],
) -> None:
    path = runner.which(name)
    if path is None:
        return
    if not is_user_scope(path, platform):
        report_machine_scope(runner, name, None, path, minimum=None)
        return
    if str(PureWindowsPath(path).parent).lower() != str(PureWindowsPath(own_dir)).lower():
        runner.reporter.info(
            f"{name} at {path} was not installed by setup, so --update leaves it as it is."
        )
        return
    install(runner, platform, path)


def _ensure_starship_wsl_guest(
    runner: Runner, platform: PlatformInfo, *, update: bool = False
) -> None:
    repo, binary, patterns = STARSHIP_RELEASE
    job: dict[str, object] = {
        "repo": repo,
        "binary": binary,
        "update": update,
        "patterns": list(patterns),
        "keep_system": True,
    }
    lines = _run_release_jobs(
        runner, [job], wsl_distro=_wsl_distro(platform), label="install starship"
    )
    for status, _binary, text, line in lines:
        if status == "ok":
            report_release_message(runner, text)
        elif status != "skip":
            raise RuntimeError(text or line)
    if not lines and not runner.dry_run:
        raise RuntimeError("the starship release check printed nothing")


def ensure_starship(runner: Runner, platform: PlatformInfo, *, update: bool = False) -> None:

    if platform.os == OperatingSystem.WINDOWS:
        _ensure_starship_wsl_guest(runner, platform, update=update)
        return
    if runner.which("starship"):
        return
    if platform.os == OperatingSystem.LINUX:
        _install_release_tool(runner, "starship", update=update, spec=STARSHIP_RELEASE)
        return
    if platform.os == OperatingSystem.MACOS and platform.package_manager == PackageManager.HOMEBREW:
        install_package(runner, PackageManager.HOMEBREW, "starship")


def ensure_herdr(runner: Runner, platform: PlatformInfo, *, update: bool = False) -> None:
    if platform.os == OperatingSystem.WINDOWS:
        _install_release_tool(
            runner, "herdr", update=update, wsl_distro=_wsl_distro(platform), spec=HERDR_RELEASE
        )
        return
    if platform.os == OperatingSystem.MACOS and platform.package_manager == PackageManager.HOMEBREW:
        install_package(runner, PackageManager.HOMEBREW, "herdr")
        return
    if platform.os == OperatingSystem.LINUX:
        _install_release_tool(runner, "herdr", update=update, spec=HERDR_RELEASE)


def _release_job(spec: tuple[str, str, tuple[str, ...]], **options: bool) -> dict[str, object]:
    repo, binary, patterns = spec
    return {"repo": repo, "binary": binary, "update": True, "patterns": list(patterns), **options}


def ensure_wsl_herdr_and_starship(
    runner: Runner, platform: PlatformInfo, *, install_herdr: bool, starship: bool
) -> bool:
    herdr_label = "install herdr" if install_herdr else "update herdr"
    jobs = [_release_job(HERDR_RELEASE, present_only=not install_herdr)]
    if starship:
        jobs.append(_release_job(STARSHIP_RELEASE, keep_system=True))
    label = "check herdr and starship" if starship else "check herdr"
    try:
        lines = _run_release_jobs(runner, jobs, wsl_distro=_wsl_distro(platform), label=label)
    except (subprocess.CalledProcessError, RuntimeError, OSError) as error:
        labels = [herdr_label, "install starship"] if starship else [herdr_label]
        for failed in labels:
            runner.failures.append(failed)
            runner.reporter.warn(f"{failed} failed: {_failure_reason(error)} (continuing)")
        return install_herdr or herdr_installed(runner, platform)
    results = {binary: (status, text or line) for status, binary, text, line in lines}
    present = _finish_release_job(runner, results.get("herdr"), herdr_label)
    if starship:
        _finish_release_job(runner, results.get("starship"), "install starship")
    if present is None:
        return install_herdr or herdr_installed(runner, platform)
    return present


def _finish_release_job(runner: Runner, result: tuple[str, str] | None, label: str) -> bool | None:
    if result is None:
        if not runner.dry_run:
            runner.failures.append(label)
            runner.reporter.warn(f"{label} failed: the release check printed no result")
        return None
    status, text = result
    if status == "absent":
        return False
    if status == release_install.UNREACHED:
        runner.failures.append(label)
        runner.reporter.warn(f"{label} failed: {text} (continuing)")
        return None
    if status == "ok":
        report_release_message(runner, text)
    elif status != "skip":
        runner.failures.append(label)
        runner.reporter.warn(f"{label} failed: {text} (continuing)")
    return True


def herdr_installed(runner: Runner, platform: PlatformInfo) -> bool:
    command = ["sh", "-c", _HERDR_PRESENT]
    if platform.os == OperatingSystem.WINDOWS and not is_running_in_wsl():
        command = wsl_exec_command(_wsl_distro(platform), command)
    return runner.run(command, check=False, dry_run_safe=True).returncode == 0


_MACHINE_ENVIRONMENT = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
_USER_PATH_READ = (
    "$key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true); "
    "$path = [string]$key.GetValue('Path', '', "
    "[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames); "
    "$parts = @($path -split ';' | Where-Object { $_ -ne '' }); "
)
_USER_PATH_BROADCAST_SCRIPT = (
    '$sig = \'[DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Auto)] '
    "public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, "
    "string lParam, uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);'; "
    "$smto = Add-Type -MemberDefinition $sig -Name 'User32' "
    "-Namespace 'Win32Broadcast' -PassThru; "
    "[UIntPtr]$out = [UIntPtr]::Zero; "
    "$smto::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, 'Environment', "
    "2, 5000, [ref]$out) | Out-Null"
)
_USER_PATH_BROADCAST = (
    "Start-Process powershell -NoNewWindow -ArgumentList "
    "'-NoProfile', '-NonInteractive', '-EncodedCommand', "
    f"'{base64.b64encode(_USER_PATH_BROADCAST_SCRIPT.encode('utf-16-le')).decode('ascii')}' "
)


def read_user_path_entries(runner: Runner) -> list[str]:
    result = runner.run(
        ["powershell", "-NoProfile", "-Command", _USER_PATH_READ + "$key.Close(); $parts"],
        check=False,
        dry_run_safe=True,
    )
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def remove_from_user_path(runner: Runner, entries: list[str], backup: Path) -> None:
    if not entries:
        return
    runner.reporter.info(f"Keep a copy of the user PATH in {backup}")
    if runner.dry_run:
        return
    backup.parent.mkdir(parents=True, exist_ok=True)
    quoted = ", ".join(_powershell_literal(entry.rstrip("\\")) for entry in entries)
    script = (
        _USER_PATH_READ + f"$drop = @({quoted}); "
        "$kept = @($parts | Where-Object { $p = $_.TrimEnd('\\'); "
        "-not ($drop | Where-Object { $_ -ieq $p }) }); "
        "if ($kept.Count -ne $parts.Count) { "
        f"Set-Content -LiteralPath {_powershell_literal(str(backup))} -Value $path -Encoding UTF8; "
        "$key.SetValue('Path', ($kept -join ';'), "
        "[Microsoft.Win32.RegistryValueKind]::ExpandString); "
        + _USER_PATH_BROADCAST
        + "}; $key.Close()"
    )
    runner.run(
        ["powershell", "-NoProfile", "-Command", script],
        interactive=True,
        label=f"remove {len(entries)} stale entries from the user PATH",
    )


def _user_path_entries() -> list[str] | None:
    if sys.platform != "win32":
        return None
    return _registry_path_entries(winreg.HKEY_CURRENT_USER, "Environment")


def _machine_path_entries() -> list[str] | None:
    if sys.platform != "win32":
        return None
    return _registry_path_entries(winreg.HKEY_LOCAL_MACHINE, _MACHINE_ENVIRONMENT)


def _registry_path_entries(root: int, name: str) -> list[str] | None:
    if sys.platform != "win32":
        return None
    try:
        with winreg.OpenKey(root, name) as key:
            value, _ = winreg.QueryValueEx(key, "Path")
    except OSError:
        return None
    return [part for part in str(value).split(";") if part]


def windows_path_entries() -> list[str] | None:
    machine, user = _machine_path_entries(), _user_path_entries()
    return None if machine is None or user is None else [*machine, *user]


def _user_path_has(directory_str: str) -> bool:
    entries = _user_path_entries()
    if entries is None:
        return False
    wanted = directory_str.rstrip("\\").casefold()
    return any(entry.rstrip("\\").casefold() == wanted for entry in entries)


def _add_to_user_path(runner: Runner, directory: Path) -> None:

    if runner.dry_run:
        return
    directory_str = str(directory).replace("/", "\\")
    if _user_path_has(directory_str):
        _add_to_process_path(directory)
        return
    script = (
        f"$dir = '{directory_str}'; " + _USER_PATH_READ + "$exists = $false; "
        "foreach ($p in $parts) { "
        "if ($p.TrimEnd('\\') -ieq $dir.TrimEnd('\\')) { $exists = $true } }; "
        "if (-not $exists) { "
        "$key.SetValue('Path', (($parts + $dir) -join ';'), "
        "[Microsoft.Win32.RegistryValueKind]::ExpandString); " + _USER_PATH_BROADCAST + "}; "
        "$key.Close()"
    )
    runner.run(
        ["powershell", "-NoProfile", "-Command", script],
        interactive=True,
        label=f"add {directory} to the user PATH",
    )
    _add_to_process_path(directory)


def _ensure_wezterm_user_install(
    runner: Runner, platform: PlatformInfo, current: str | None = None
) -> None:
    install_dir = platform.user_programs_dir / "WezTerm"
    runner.ensure_dir(install_dir)
    install_dir_str = str(install_dir).replace("\\", "/")
    base_url = "https://github.com/wezterm/wezterm/releases/download"
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$ProgressPreference = 'SilentlyContinue'; "
        f"{_powershell_latest_release('wezterm/wezterm')}"
        f"{_powershell_skip_when_current('WezTerm', current)}"
        f"$url = '{base_url}/' + $release + '/WezTerm-windows-' + $release + '.zip'; "
        f"$zip = Join-Path $env:TEMP 'wezterm.zip'; "
        f"Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing; "
        f"$expected = ((Invoke-RestMethod -Uri ($url + '.sha256') -UseBasicParsing) "
        f"-split '\\s+')[0].ToLower(); "
        f"$actual = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower(); "
        f"if ($actual -ne $expected) "
        f"{{ Remove-Item $zip; throw 'WezTerm checksum verification failed' }}; "
        f"$extract = Join-Path $env:TEMP 'wezterm-extract'; "
        f"if (Test-Path $extract) {{ Remove-Item $extract -Recurse -Force }}; "
        f"Expand-Archive -Path $zip -DestinationPath $extract -Force; "
        f"$inner = Get-ChildItem -Path $extract -Directory | Select-Object -First 1; "
        f"$source = if ($inner -and -not (Get-ChildItem -Path $extract -File)) "
        f"{{ $inner.FullName }} else {{ $extract }}; "
        f"{_powershell_replace_files(install_dir_str)}"
        f"Remove-Item $zip; "
        f"Remove-Item $extract -Recurse -Force"
    )
    runner.run(
        ["powershell", "-NoProfile", "-Command", script], interactive=True, label="install WezTerm"
    )
    _add_to_user_path(runner, install_dir)


def _wezterm_user_gui(platform: PlatformInfo) -> Path:
    return platform.user_programs_dir / "WezTerm" / "wezterm-gui.exe"


def wezterm_location(runner: Runner, platform: PlatformInfo) -> str | None:
    gui = _wezterm_user_gui(platform)
    if platform.os == OperatingSystem.WINDOWS and gui.is_file():
        return str(gui)
    return runner.which("wezterm-gui") or runner.which("wezterm")


def wezterm_start_hint(platform: PlatformInfo, location: str) -> str:
    if platform.os == OperatingSystem.WINDOWS and not is_running_in_wsl():
        return (
            "Start WezTerm the first time from Windows Terminal or PowerShell, then pin it "
            f"to the taskbar: & {_powershell_literal(str(location))}"
        )
    return f"WezTerm is installed at {location}"


def _ensure_wezterm_start_menu_entry(runner: Runner, platform: PlatformInfo) -> None:
    gui = _wezterm_user_gui(platform)
    if not gui.is_file():
        return
    script = (
        "$lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'WezTerm.lnk'; "
        "$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk); "
        f"$shortcut.TargetPath = {_powershell_literal(str(gui))}; "
        "$shortcut.Save()"
    )
    result = runner.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=False,
        label="add WezTerm to the Start menu",
    )
    if result.returncode != 0:
        runner.reporter.warn(
            f"Could not add WezTerm to the Start menu (exit code {result.returncode}). "
            f"Start it from {gui}."
        )


def _ensure_wezterm_windows(runner: Runner, platform: PlatformInfo) -> None:

    _ensure_windows_command_in_path(
        runner,
        "wezterm",
        windows_tool_candidate_dirs(platform, "wezterm"),
    )
    if runner.which("wezterm"):
        return
    if _is_winget_package_installed(runner, "wez.wezterm"):
        return
    _ensure_wezterm_user_install(runner, platform)


def ensure_wezterm(
    runner: Runner, platform: PlatformInfo, *, no_sudo: bool = False, update: bool = False
) -> None:
    if update and platform.os == OperatingSystem.WINDOWS:
        _update_windows_release(
            runner,
            platform,
            "wezterm",
            platform.user_programs_dir / "WezTerm",
            _ensure_wezterm_user_install,
        )
    if platform.os == OperatingSystem.WINDOWS:
        if not runner.which("wezterm"):
            _ensure_wezterm_windows(runner, platform)
        _ensure_wezterm_start_menu_entry(runner, platform)
        return
    if runner.which("wezterm"):
        return
    if platform.os == OperatingSystem.MACOS and platform.package_manager == PackageManager.HOMEBREW:
        runner.run(["brew", "install", "--cask", "wezterm"])
        if not runner.dry_run:
            runner.reporter.info("installed wezterm")
        return
    if platform.os != OperatingSystem.LINUX:
        return
    if no_sudo and platform.package_manager in SUDO_PACKAGE_MANAGERS:
        runner.reporter.info(
            "--no-sudo requested: skipping the package manager and using the WezTerm AppImage."
        )
        _ensure_wezterm_appimage(runner)
    elif platform.package_manager == PackageManager.APT:
        _ensure_wezterm_apt(runner)
    elif platform.package_manager == PackageManager.PACMAN:
        install_package(runner, PackageManager.PACMAN, "wezterm")
    elif platform.package_manager == PackageManager.DNF:
        install_package(runner, PackageManager.DNF, "wezterm")


def _ensure_wezterm_apt(runner: Runner) -> None:

    keyring_dir = Path("/usr/share/keyrings")
    keyring_path = keyring_dir / "wezterm-fury.gpg"
    _require_interactive_stdin_for_sudo(runner)
    if not runner.dry_run and not keyring_path.exists():
        runner.run(["sudo", "mkdir", "-p", str(keyring_dir)], interactive=True)
        gpg_script = (
            "curl -fsSL https://apt.fury.io/wez/gpg.key | "
            f"sudo gpg --yes --dearmor -o {keyring_path}"
        )
        runner.run(["bash", "-c", gpg_script], interactive=True, label="add the WezTerm apt key")
        runner.run(["sudo", "chmod", "644", str(keyring_path)], interactive=True)
    sources_line = f"deb [signed-by={keyring_path}] https://apt.fury.io/wez/ * *"
    sources_path = Path("/etc/apt/sources.list.d/wezterm.list")
    if not runner.dry_run and not sources_path.exists():
        runner.run(
            ["bash", "-c", f"echo '{sources_line}' | sudo tee {sources_path}"],
            interactive=True,
        )
    update_packages(runner, PackageManager.APT)
    if _apt_package_available(runner, "wezterm"):
        install_package(runner, PackageManager.APT, "wezterm")
        return
    runner.reporter.warn(
        "WezTerm apt package is not available (repository may be unreachable); "
        "falling back to AppImage."
    )
    _ensure_wezterm_appimage(runner)


def _ensure_wezterm_appimage(runner: Runner) -> None:
    appimage_url = (
        "https://github.com/wezterm/wezterm/releases/download/nightly/"
        "WezTerm-nightly-Ubuntu24.04.AppImage"
    )
    install_dir = Path.home() / ".local" / "bin"
    target = install_dir / "wezterm"
    script = (
        "set -e; "
        "tmp=$(mktemp -d); "
        f'curl -fsSL -o "$tmp/wezterm.AppImage" {appimage_url}; '
        f'curl -fsSL -o "$tmp/wezterm.AppImage.sha256" {appimage_url}.sha256; '
        'expected=$(cut -d" " -f1 "$tmp/wezterm.AppImage.sha256"); '
        'actual=$(sha256sum "$tmp/wezterm.AppImage" | cut -d" " -f1); '
        '{ [ -n "$expected" ] && [ "$expected" = "$actual" ]; } '
        '|| { echo "WezTerm AppImage checksum verification failed" >&2; rm -rf "$tmp"; exit 1; }; '
        f"mkdir -p {install_dir}; "
        f'install -m 0755 "$tmp/wezterm.AppImage" {target}; '
        'rm -rf "$tmp"'
    )
    runner.run(["sh", "-c", script], interactive=True)
    if not runner.dry_run:
        runner.reporter.info("installed wezterm")
