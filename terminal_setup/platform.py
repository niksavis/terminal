from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess  # nosec B404
import sys
from dataclasses import dataclass
from enum import Enum, auto
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path, PureWindowsPath


class OperatingSystem(Enum):
    WINDOWS = auto()
    LINUX = auto()
    MACOS = auto()
    UNKNOWN = auto()


class PackageManager(Enum):
    WINGET = auto()
    APT = auto()
    HOMEBREW = auto()
    PACMAN = auto()
    DNF = auto()
    UNKNOWN = auto()


@dataclass(frozen=True)
class PlatformInfo:
    os: OperatingSystem
    package_manager: PackageManager
    is_wsl_available: bool
    is_wsl_default_debian_family: bool
    wsl_distribution: str | None
    shell: str
    home: Path
    wezterm_config_dir: Path | None
    vscode_settings_path: Path | None
    wsl_os_id: str | None = None
    wsl_os_name: str | None = None

    @property
    def user_programs_dir(self) -> Path:
        return self.home / "AppData" / "Local" / "Programs"

    @property
    def terminal_tools_dir(self) -> Path:
        return self.user_programs_dir / "terminal-tools" / "bin"

    @property
    def setup_data_dir(self) -> Path:
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else self.home / "AppData" / "Local"
        return base / "terminal-setup"


def detect_os() -> OperatingSystem:
    system = platform.system()
    if system == "Windows":
        return OperatingSystem.WINDOWS
    if system == "Linux":
        return OperatingSystem.LINUX
    if system == "Darwin":
        return OperatingSystem.MACOS
    return OperatingSystem.UNKNOWN


def is_running_in_wsl() -> bool:
    if detect_os() != OperatingSystem.LINUX:
        return False
    try:
        osrelease = Path("/proc/sys/kernel/osrelease").read_text(encoding="utf-8")
    except OSError:
        return False
    return "microsoft" in osrelease.lower() or "wsl" in osrelease.lower()


def detect_package_manager(os: OperatingSystem) -> PackageManager:
    if os == OperatingSystem.WINDOWS and shutil.which("winget"):
        return PackageManager.WINGET
    if os == OperatingSystem.MACOS and shutil.which("brew"):
        return PackageManager.HOMEBREW
    if os == OperatingSystem.LINUX:
        if shutil.which("apt"):
            return PackageManager.APT
        if shutil.which("pacman"):
            return PackageManager.PACMAN
        if shutil.which("dnf"):
            return PackageManager.DNF
    return PackageManager.UNKNOWN


def wsl_exec_command(distro: str, command: list[str]) -> list[str]:

    return ["wsl", "-d", distro, "--exec", *command]


def is_wsl_exec_command(command: list[str]) -> bool:
    return len(command) > 3 and command[0] == "wsl" and command[3] == "--exec"


SETUP_ARCHIVES = "https://github.com/niksavis/terminal/archive/"
SETUP_SOURCE = f"{SETUP_ARCHIVES}main.zip"
WINDOWS_BOOTSTRAP = (
    "irm https://github.com/niksavis/terminal/releases/latest/download/install.ps1 | iex"
)
RELEASE_ARCHIVE = re.compile(re.escape(SETUP_ARCHIVES) + r"v\d+\.\d+\.\d+\.zip")
RELEASE_DOWNLOADS = "https://github.com/niksavis/terminal/releases/download/"
RELEASE_WHEEL = re.compile(r"(?:file|https)://.*/terminal-(\d+\.\d+\.\d+)-py3-none-any\.whl")


def installed_source(direct_url: str | None = None) -> str:
    if direct_url is None:
        try:
            direct_url = distribution("terminal").read_text("direct_url.json")
        except PackageNotFoundError:
            return SETUP_SOURCE
    try:
        record = json.loads(direct_url or "{}")
    except json.JSONDecodeError:
        return SETUP_SOURCE
    url = record.get("url", "") if isinstance(record, dict) else ""
    if "archive_info" in record and isinstance(url, str):
        wheel = RELEASE_WHEEL.fullmatch(url)
        if wheel and detect_os() != OperatingSystem.WINDOWS:
            return f"{RELEASE_DOWNLOADS}v{wheel[1]}/install.sh"
        if wheel:
            return f"{SETUP_ARCHIVES}v{wheel[1]}.zip"
        if url.startswith(SETUP_ARCHIVES):
            return url
    return SETUP_SOURCE


def setup_command(options: str = "", *, argv0: str | None = None, source: str | None = None) -> str:
    script = Path(sys.argv[0] if argv0 is None else argv0).name
    if script == "setup-terminal.py":
        base = "uv run python setup-terminal.py"
    else:
        url = installed_source() if source is None else source
        if url.endswith("/install.sh"):
            return f"curl -LsSf {url} | sh{f' -s -- {options}' if options else ''}"
        refresh = "" if RELEASE_ARCHIVE.fullmatch(url) else "--refresh-package terminal "
        base = f"uvx {refresh}--from {url} terminal-setup"
    return f"{base} {options}".rstrip()


def rerun_command() -> str:
    return setup_command(shlex.join(sys.argv[1:]))


def path_without_own_environment(path: str, executable: str, *, in_virtualenv: bool) -> str:
    if not in_virtualenv:
        return path
    own = os.path.normcase(str(Path(executable).parent))
    kept = [
        entry
        for entry in path.split(os.pathsep)
        if entry and os.path.normcase(entry.rstrip("\\/")) != own
    ]
    return os.pathsep.join(kept)


def windows_powershell_module_path(value: str) -> str:
    return ";".join(
        entry
        for entry in value.split(";")
        if entry and "powershell" not in (part.lower() for part in PureWindowsPath(entry).parts)
    )


def wsl_root_exec_command(distro: str, command: list[str]) -> list[str]:
    return ["wsl", "-d", distro, "-u", "root", "--exec", *command]


def _wsl_command(args: list[str]) -> subprocess.CompletedProcess[str]:

    result = subprocess.run(  # nosec
        ["wsl", *args],
        capture_output=True,
        check=False,
    )
    return subprocess.CompletedProcess(
        args=result.args,
        returncode=result.returncode,
        stdout=result.stdout.decode("utf-16le", errors="replace").replace("\x00", ""),
        stderr=result.stderr.decode("utf-8", errors="replace"),
    )


def is_wsl_available() -> bool:
    if detect_os() != OperatingSystem.WINDOWS:
        return False
    if not shutil.which("wsl"):
        return False
    result = _wsl_command(["--status"])
    return result.returncode == 0


def get_wsl_default_distribution() -> str | None:
    if not is_wsl_available():
        return None
    result = _wsl_command(["--list", "--verbose"])
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if "*" in line:
            return line.replace("*", "").split()[0]
    return None


DEBIAN_FAMILY = frozenset({"debian", "ubuntu"})


def os_release_ids(text: str) -> tuple[str, ...]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip().strip("\"'").lower()
    own = values.get("ID", "")
    return (own, *values.get("ID_LIKE", "").split()) if own else ()


_PRETTY_NAME = re.compile(r"[A-Za-z0-9 ._()/+-]{1,80}")


def os_release_name(text: str) -> str | None:
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "PRETTY_NAME":
            name = value.strip().strip("\"'").strip()
            return name if _PRETTY_NAME.fullmatch(name) else None
    return None


def is_debian_family(ids: tuple[str, ...]) -> bool:
    return any(name in DEBIAN_FAMILY for name in ids)


def read_os_release(distro: str | None) -> str:
    if distro is None:
        try:
            return Path("/etc/os-release").read_text(encoding="utf-8")
        except OSError:
            return ""
    try:
        result = subprocess.run(  # nosec B603
            wsl_exec_command(distro, ["cat", "/etc/os-release"]),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return ""
    return result.stdout if result.returncode == 0 else ""


def detect_shell() -> str:
    if detect_os() == OperatingSystem.WINDOWS:
        return "powershell" if shutil.which("powershell") else "cmd"
    shell = shutil.which("zsh") or shutil.which("bash")
    return shell or "/bin/sh"


def get_home_directory() -> Path:
    return Path.home()


def get_wezterm_config_dir() -> Path | None:
    os = detect_os()  # noqa: F841
    home = get_home_directory()
    if detect_os() == OperatingSystem.WINDOWS:
        config_home = Path.home() / ".config"
        return config_home / "wezterm"
    if detect_os() == OperatingSystem.MACOS:
        return home / ".config" / "wezterm"
    return home / ".config" / "wezterm"


def get_vscode_settings_path() -> Path | None:

    home = get_home_directory()
    os = detect_os()
    if os == OperatingSystem.WINDOWS:
        default = home / "AppData" / "Roaming" / "Code" / "User" / "settings.json"
    elif os == OperatingSystem.MACOS:
        default = home / "Library" / "Application Support" / "Code" / "User" / "settings.json"
    else:
        default = home / ".config" / "Code" / "User" / "settings.json"
    candidates = [
        default,
        home / "AppData" / "Roaming" / "Code" / "User" / "settings.json",
        home / "Library" / "Application Support" / "Code" / "User" / "settings.json",
        home / ".config" / "Code" / "User" / "settings.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return default


def detect_platform() -> PlatformInfo:
    os = detect_os()
    in_wsl = is_running_in_wsl()
    wsl_available = is_wsl_available() or in_wsl
    default_distro = get_wsl_default_distribution() if wsl_available else None
    if default_distro is None and in_wsl:
        default_distro = _detect_wsl_distro_from_command() or _detect_wsl_distro_from_proc()
    if in_wsl:
        os_release = read_os_release(None)
    elif default_distro is not None:
        os_release = read_os_release(default_distro)
    else:
        os_release = ""
    ids = os_release_ids(os_release)
    return PlatformInfo(
        os=os,
        package_manager=detect_package_manager(os),
        is_wsl_available=wsl_available,
        is_wsl_default_debian_family=is_debian_family(ids),
        wsl_distribution=default_distro,
        shell=detect_shell(),  # nosec B604
        home=get_home_directory(),
        wezterm_config_dir=get_wezterm_config_dir(),
        vscode_settings_path=get_vscode_settings_path(),
        wsl_os_id=ids[0] if ids else None,
        wsl_os_name=os_release_name(os_release),
    )


def _detect_wsl_distro_from_proc() -> str | None:
    try:
        osrelease = Path("/proc/sys/kernel/osrelease").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    parts = osrelease.split("-")
    if len(parts) >= 2 and parts[-1].lower().startswith("wsl"):
        return parts[-2]
    return None


def _detect_wsl_distro_from_command() -> str | None:
    distro = os.environ.get("WSL_DISTRO_NAME")
    if distro:
        return distro
    return None
