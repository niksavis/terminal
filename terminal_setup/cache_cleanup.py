from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess  # nosec B404
import sys
import tempfile
import time
from collections.abc import Iterable, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

CACHE_PATHS = ("pip", "ms-playwright", "puppeteer")
MACOS_CACHE_PATHS = ("pip", "ms-playwright")
WIN_CACHE_PATHS = (
    ("local", "pip/Cache"),
    ("local", "pip-tools/Cache"),
    ("local", "ms-playwright"),
    ("roaming", "Code/Cache"),
    ("roaming", "Code/CachedData"),
    ("roaming", "Code/CachedExtensionVSIXs"),
    ("roaming", "Code - Insiders/Cache"),
    ("roaming", "Code - Insiders/CachedData"),
    ("roaming", "Code - Insiders/CachedExtensionVSIXs"),
)
ARTIFACTS = (
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "__pycache__",
    ".venv",
    "node_modules",
    ".import_linter_cache",
    ".hypothesis",
    ".tox",
    ".nox",
)
PLAYWRIGHT_BROWSERS = (
    "chromium-",
    "chromium_headless_shell-",
    "firefox-",
    "webkit-",
    "ffmpeg-",
    "winldd-",
)
BUNDLES = ".bundles"
SCHEMA = 1
PLAN_LIFETIME = 86400
VM_DISKS = {".vhd", ".vhdx", ".vmdk", ".qcow", ".qcow2"}
NO_PROC = (
    "apply needs the command line of every process in /proc to see which processes use a target, "
    "so it runs only on Linux and WSL; "
    "the dry run works on every platform"
)
WSL_HOST = (
    "apply cannot see Windows programs from WSL, so it refuses Windows host targets and "
    "everything on a Windows drive; the dry run lists them"
)
UV_BUSY = (
    "uv uses its cache now; uvx and uv run lock it while they run this command, "
    "so run this in a shell instead: uv cache prune --ci"
)
ROOT_OPTION = "--artifact-root"
MOUNTS = Path("/proc/self/mounts")
HOST_FILESYSTEMS = {"9p", "drvfs", "virtiofs"}
NETWORK = (
    "apply cannot see programs on another computer, so it refuses targets on a network mount; "
    "the dry run lists it"
)
NETWORK_FILESYSTEMS = {
    "afs",
    "ceph",
    "cifs",
    "davfs",
    "fuse.ceph",
    "fuse.davfs2",
    "fuse.glusterfs",
    "fuse.rclone",
    "fuse.s3fs",
    "fuse.sshfs",
    "glusterfs",
    "lustre",
    "ncpfs",
    "nfs",
    "nfs4",
    "smb3",
    "smbfs",
}
TIMEOUT = 120
PATH_LIMIT = 4096
RECHECK_KEYS = ("fingerprint", "bytes", "latest")

Plan = dict[str, Any]


class RefusedError(Exception):
    pass


def run(command: Sequence[str], include_stderr: bool = False) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    words = " ".join(arg for arg in command[1:] if not arg.startswith("-") and "/" not in arg)
    name = f"{Path(command[0]).name} {words[:80]}"
    try:
        result = subprocess.run(  # nosec B603
            list(command),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise RefusedError(f"command timed out after {TIMEOUT} s: {name}") from error
    if result.returncode:
        raise RefusedError(f"command failed: {name}: {result.stderr.strip()[:400]}")
    return (result.stdout + (result.stderr if include_stderr else "")).strip()


def git(repo: Path, *args: str) -> str:
    return run(["git", "--no-pager", "-C", str(repo), *args])


def absolute(path: Path) -> Path:
    return Path(os.path.normpath(Path(path).absolute()))


def unlinked(path: Path) -> Path:
    path = absolute(path)
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise RefusedError(f"link or junction in path: {item}")
    return path


def source_marker(path: Path) -> bool:
    marker = path / ".git"
    if marker.is_dir() and not marker.is_symlink() and not any(marker.iterdir()):
        return False
    return marker.exists() or marker.is_symlink()


def repository_parent(path: Path) -> Path | None:
    return next((parent for parent in path.parents if source_marker(parent)), None)


def in_repository(path: Path) -> bool:
    return repository_parent(path) is not None


def named_paths(command: bytes, cwd: Path | None) -> set[Path]:
    paths: set[Path] = set()
    previous = ""
    for raw in command.split(b"\0"):
        option, value = previous, raw
        if raw.startswith(b"-"):
            name, _, value = raw.partition(b"=")
            option = os.fsdecode(name)
        previous = os.fsdecode(raw)
        if option == ROOT_OPTION:
            continue
        for item in {value, *value.split(b":")}:
            argument = os.fsdecode(item)
            if "/" not in argument or (cwd is None and not argument.startswith("/")):
                continue
            path = absolute((cwd or Path("/")) / os.path.normpath(argument)[:PATH_LIMIT])
            paths.update((path, Path(os.path.realpath(path))))
    return paths


def active_paths(proc_root: Path = Path("/proc")) -> set[Path] | None:
    if os.name == "nt" or not proc_root.is_dir():
        return None
    paths = {Path(sys.prefix)}
    for proc in proc_root.iterdir():
        if not proc.name.isdigit():
            continue
        for entry in (proc / "cwd", proc / "exe", *(proc / "fd").glob("*")):
            try:
                value = str(entry.readlink()).removesuffix(" (deleted)")
            except OSError:
                continue
            if value.startswith("/"):
                paths.add(Path(value))
        try:
            cwd = (proc / "cwd").readlink()
        except OSError:
            cwd = None
        try:
            command = (proc / "cmdline").read_bytes()
        except FileNotFoundError, ProcessLookupError:
            command = b""
        except OSError:
            return None
        paths |= named_paths(command, cwd)
        try:
            for line in (proc / "maps").read_text().splitlines():
                fields = line.split(maxsplit=5)
                if len(fields) == 6 and fields[5].startswith("/"):
                    paths.add(Path(fields[5].removesuffix(" (deleted)")))
        except OSError:
            continue
    return paths


def common_git_folder(root: Path) -> Path:
    folder = root / ".git"
    if folder.is_file():
        text = folder.read_text(encoding="utf-8", errors="surrogateescape")
        folder = root / text.removeprefix("gitdir:").strip()
    folder = Path(os.path.realpath(folder))
    try:
        common = (folder / "commondir").read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return folder
    return Path(os.path.realpath(folder / common.strip()))


@lru_cache(maxsize=1024)
def live_git_folder(root: Path) -> Path | None:
    try:
        return common_git_folder(root) if source_marker(root) else None
    except OSError:
        return None


def require_idle(path: Path, used: set[Path] | None, workspace: bool = False) -> None:
    if used is None:
        raise RefusedError(NO_PROC)
    anchors = [path]
    shared = None
    if workspace:
        repo = repository_parent(path)
        anchors = [path, repo or path.parent]
        if repo:
            shared = common_git_folder(repo)
            anchors.append(shared)
    if any(item == anchor or anchor in item.parents for anchor in anchors for item in used) or (
        shared
        and any(live_git_folder(root) == shared for item in used for root in (item, *item.parents))
    ):
        raise RefusedError("target is used by a live process")


def mount_points() -> list[tuple[Path, str]]:
    try:
        table = os.fsdecode(MOUNTS.read_bytes())
    except FileNotFoundError:
        return []
    rows = [line.split(" ") for line in table.split("\n") if line]
    return [
        (Path(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), row[1])), row[2])
        for row in rows
    ]


def filesystem(path: Path) -> str:
    depth, kind = 0, ""
    for mount, name in mount_points():
        if path.is_relative_to(mount) and len(mount.parts) >= depth:
            depth, kind = len(mount.parts), name
    return kind


def require_visible(item: Plan) -> None:
    if os.name == "nt":
        return
    windows_tool = item.get("tool", "").lower().endswith(".exe")
    kind = filesystem(unlinked(Path(item["path"])))
    if item["kind"].startswith("windows-") or windows_tool or kind in HOST_FILESYSTEMS:
        raise RefusedError(WSL_HOST)
    if kind in NETWORK_FILESYSTEMS:
        raise RefusedError(NETWORK)


def in_bundles(path: Path) -> bool:
    return any(item.name == BUNDLES for item in (path, *path.parents))


def cache_home(home: Path) -> Path:
    value = os.environ.get("XDG_CACHE_HOME") if os.name != "nt" else None
    path = Path(value) if value else home / ".cache"
    if not path.is_absolute():
        raise RefusedError("XDG_CACHE_HOME must be absolute")
    return unlinked(path)


def artifact_locations(roots: Iterable[Path], cache_root: Path) -> list[Path]:
    found: set[Path] = set()
    uv_cache = cache_root / "uv"
    for base in dict.fromkeys(roots):
        if not base.is_dir():
            continue
        unlinked(base)
        for directory, dirs, _ in os.walk(base, followlinks=False):
            here = Path(directory)
            if here.is_relative_to(uv_cache) or in_bundles(here):
                dirs[:] = []
                continue
            dirs[:] = sorted(
                d
                for d in dirs
                if d != ".git"
                and not d.startswith(".env")
                and not (here / d).is_symlink()
                and not in_bundles(here / d)
            )
            for name in dirs[:]:
                path = here / name
                if path == uv_cache:
                    dirs.remove(name)
                elif name in ARTIFACTS:
                    dirs.remove(name)
                    found.add(path)
    return sorted(found)


def check_artifact(path: Path) -> None:
    repo = repository_parent(path)
    if repo:
        relative = path.relative_to(repo).as_posix()
        if git(repo, "--literal-pathspecs", "ls-files", "--", relative):
            raise RefusedError("contains tracked files")
        git(repo, "check-ignore", "-q", "--", f"./{relative}")
    elif path.name == ".venv":
        if not (path / "pyvenv.cfg").is_file():
            raise RefusedError("unrecognized Python environment")
    elif path.name == "__pycache__":
        if any(not p.is_file() or p.suffix not in {".pyc", ".pyo"} for p in path.iterdir()):
            raise RefusedError("unrecognized Python bytecode cache")
    elif path.name in {".pytest_cache", ".ruff_cache", ".mypy_cache"}:
        if not (path / "CACHEDIR.TAG").is_file():
            raise RefusedError("unrecognized test cache")
    else:
        raise RefusedError("artifact outside a repository lacks verified provenance")


def now() -> float:
    return time.time()


def bare_repository(item: Path) -> bool:
    return (item / "HEAD").is_file() and (item / "objects").is_dir() and (item / "refs").is_dir()


def snapshot(path: Path, allow_links: bool = False) -> dict[str, Any]:
    path = unlinked(path)
    for mount, _ in mount_points():
        if mount.is_relative_to(path):
            raise RefusedError(f"mounted folder in the target: {mount}")
    digest = hashlib.sha256()
    size = 0
    latest = 0.0
    stack = [path]
    while stack:
        item = stack.pop()
        st = item.lstat()
        if item.name.startswith(".env") or item.name == ".git":
            raise RefusedError(f"potential source or environment data: {item}")
        if item.name == BUNDLES:
            raise RefusedError(f"saved work of a deleted branch in a .bundles folder: {item}")
        if stat.S_ISLNK(st.st_mode) and allow_links:
            digest.update(
                json.dumps([
                    str(item.relative_to(path)),
                    st.st_mode,
                    st.st_mtime_ns,
                    st.st_ino,
                    str(item.readlink()),
                ]).encode()
            )
            latest = max(latest, st.st_mtime, st.st_ctime)
            continue
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            raise RefusedError(f"link or reparse point: {item}")
        if item.suffix.lower() in VM_DISKS:
            raise RefusedError(f"potential source or environment data: {item}")
        if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise RefusedError(f"special file: {item}")
        digest.update(
            json.dumps([
                str(item.relative_to(path)),
                st.st_mode,
                st.st_size,
                st.st_mtime_ns,
                st.st_ino,
            ]).encode()
        )
        latest = max(latest, st.st_mtime, st.st_ctime)
        if stat.S_ISDIR(st.st_mode) and bare_repository(item):
            raise RefusedError(f"potential source or environment data: Git repository {item}")
        if stat.S_ISDIR(st.st_mode):
            stack.extend(sorted(item.iterdir(), reverse=True))
        else:
            size += st.st_size
    return {"fingerprint": digest.hexdigest(), "bytes": size, "latest": latest}


def powershell() -> str | None:
    found = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    if found:
        return found
    system = os.environ.get("SYSTEMROOT") if os.name == "nt" else None
    if system:
        path = Path(system) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        if path.is_file():
            return str(path)
    return None


def native_path(value: str) -> Path:
    return Path(value) if os.name == "nt" else Path(run(["wslpath", "-u", value]))


def windows_home() -> Path | None:
    if os.name == "nt":
        return Path.home()
    ps = powershell()
    if not ps:
        return None
    value = run([
        ps,
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        '[Environment]::GetFolderPath("UserProfile")',
    ])
    return native_path(value) if value else None


@lru_cache(maxsize=4)
def windows_locations(home: Path) -> dict[str, Path]:
    if os.name == "nt":
        values = {
            "local": os.environ.get("LOCALAPPDATA", str(home / "AppData/Local")),
            "roaming": os.environ.get("APPDATA", str(home / "AppData/Roaming")),
            "temp": tempfile.gettempdir(),
        }
        layout = {key: Path(value) for key, value in values.items()}
    else:
        ps = powershell()
        if not ps:
            raise RefusedError("Windows PowerShell not found on PATH; use --no-windows")
        code = (
            "@{local=[Environment]::GetFolderPath('LocalApplicationData'); "
            "roaming=[Environment]::GetFolderPath('ApplicationData'); "
            "temp=[IO.Path]::GetTempPath()} | ConvertTo-Json -Compress"
        )
        values = json.loads(run([ps, "-NoProfile", "-NonInteractive", "-Command", code]))
        layout = {key: native_path(value) for key, value in values.items()}
    for key, value in layout.items():
        if not value.is_absolute():
            raise RefusedError(f"Windows {key} directory must be absolute")
        unlinked(value)
    return layout


def cache_bases(home: Path, winhome: Path | None) -> list[tuple[Path, str]]:
    bases = [(cache_home(home) / name, "cache") for name in CACHE_PATHS]
    if sys.platform == "darwin":
        library = home / "Library" / "Caches"
        bases.extend((library / name, "cache") for name in MACOS_CACHE_PATHS)
    if winhome:
        layout = windows_locations(winhome)
        bases.extend((layout[area] / name, "windows-cache") for area, name in WIN_CACHE_PATHS)
        bases.append((layout["temp"], "windows-temp"))
    return bases


def candidate(kind: str, path: Path, details: dict[str, Any], state: dict[str, Any]) -> Plan:
    key = hashlib.sha256((kind + "\0" + str(path)).encode()).hexdigest()[:16]
    return {"id": key, "kind": kind, "path": str(path), **details, **state}


def _options(
    bases: list[tuple[Path, str]], artifact_roots: Sequence[Path], home: Path, protected: list[Plan]
) -> list[tuple[Path, str]]:
    options: list[tuple[Path, str]] = []
    for base, kind in bases:
        if not base.exists() and not base.is_symlink():
            continue
        try:
            unlinked(base)
            print(f"Scanning {base}", file=sys.stderr, flush=True)
            options.extend((p, kind) for p in sorted(base.iterdir()))
        except (OSError, RefusedError) as error:
            protected.append({"path": str(base), "reason": str(error)})
    if artifact_roots:
        options.extend(
            (p, "artifact") for p in artifact_locations(artifact_roots, cache_home(home))
        )
    return options


def _metadata_reason(path: Path, kind: str) -> str | None:
    if kind == "artifact":
        return None
    if path.name.startswith(".") or path.name == "CACHEDIR.TAG" or path.suffix in {".lock", ".pid"}:
        return "cache metadata or lock; preserve it"
    if path.parent.name == "ms-playwright" and not path.name.startswith(PLAYWRIGHT_BROWSERS):
        return "browser profile or unknown browser cache entry"
    return None


def file_candidates(  # noqa: PLR0913
    home: Path,
    winhome: Path | None,
    days: int,
    artifact_roots: Sequence[Path],
    used: set[Path] | None,
    selected: set[str] | None = None,
) -> tuple[list[Plan], list[Plan], list[str]]:
    cutoff = now() - days * 86400
    bases = cache_bases(home, winhome)
    protected: list[Plan] = []
    eligible: list[Plan] = []
    for path, kind in _options(bases, artifact_roots, home, protected):
        if reason := _metadata_reason(path, kind):
            protected.append({"path": str(path), "reason": reason})
            continue
        if selected is not None and candidate(kind, path, {}, {})["id"] not in selected:
            continue
        try:
            if in_bundles(path):
                raise RefusedError(
                    "saved work of a deleted branch in a .bundles folder; never a candidate"
                )
            if kind != "artifact" and in_repository(path):
                raise RefusedError("cache or temp target is inside a source repository")
            if kind == "artifact":
                check_artifact(path)
            if used is not None:
                require_idle(path, used, workspace=kind == "artifact")
            state = snapshot(path, allow_links=kind == "artifact")
            if state["latest"] > cutoff:
                raise RefusedError(f"updated within {days} days")
            eligible.append(candidate(kind, path, {"allow_links": kind == "artifact"}, state))
        except (OSError, RefusedError) as error:
            protected.append({"path": str(path), "reason": str(error)})
    paths = {Path(item["path"]) for item in eligible}
    eligible = [
        item
        for item in eligible
        if not any(parent in paths for parent in Path(item["path"]).parents)
    ]
    roots = [str(base) for base, _ in bases] + [str(root) for root in artifact_roots]
    return eligible, protected, roots


def uv_candidates(home: Path, winhome: Path | None) -> list[Plan]:
    targets: list[tuple[Path, str, str]] = []
    uv = shutil.which("uv")
    if not uv:
        local = home / ".local/bin/uv"
        if local.is_file() and os.access(local, os.X_OK):
            uv = str(local)
    if uv:
        native = run([uv, "cache", "dir"])
        targets.append((Path(native), uv, native))
    if winhome and os.name != "nt":
        ps = powershell()
        if ps:
            value = run([
                ps,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-Command uv.exe -ErrorAction SilentlyContinue).Source",
            ])
            if value:
                winuv = native_path(value)
                native = run([str(winuv), "cache", "dir"])
                targets.append((native_path(native), str(winuv), native))
    result = []
    for path, tool, native in targets:
        if not path.is_absolute():
            raise RefusedError("uv cache dir must return an absolute directory")
        if not path.is_dir():
            continue
        unlinked(path)
        if source_marker(path) or in_repository(path):
            continue
        st = path.stat()
        result.append(
            candidate(
                "uv-prune",
                path,
                {"tool": tool, "native_cache": native, "version": run([tool, "--version"])},
                {"bytes": 0, "fingerprint": f"{st.st_dev}:{st.st_ino}"},
            )
        )
    return result


def build_plan(  # noqa: PLR0913
    home: Path,
    winhome: Path | None,
    days: int,
    artifact_roots: Sequence[Path],
    include_uv: bool,
    used: set[Path] | None,
    selected: set[str] | None = None,
) -> Plan:
    home = unlinked(home)
    roots_in = [unlinked(root) for root in artifact_roots]
    eligible, protected, roots = file_candidates(home, winhome, days, roots_in, used, selected)
    uv = uv_candidates(home, winhome) if include_uv else []
    return {
        "schema": SCHEMA,
        "created": now(),
        "home": str(home),
        "windows_home": str(winhome) if winhome else None,
        "cache_home": str(cache_home(home)),
        "windows_locations": {k: str(v) for k, v in windows_locations(winhome).items()}
        if winhome
        else {},
        "days": days,
        "artifact_roots": [str(root) for root in roots_in],
        "include_uv": include_uv,
        "roots": roots,
        "live_check": used is not None,
        "candidates": eligible + uv,
        "protected": protected,
    }


def inside_roots(path: Path, roots: Iterable[str]) -> bool:
    return any(path != Path(root) and path.is_relative_to(Path(root)) for root in roots)


def _prune_uv(new: Plan, used: set[Path] | None) -> Plan:
    require_visible(new)
    path = unlinked(Path(new["path"]))
    st = path.stat()
    if f"{st.st_dev}:{st.st_ino}" != new["fingerprint"]:
        raise RefusedError("uv cache directory replaced during recheck")
    if used and any(item == path or path in item.parents for item in used):
        raise RefusedError(UV_BUSY)
    require_idle(path, used)
    output = run(
        [new["tool"], "cache", "prune", "--ci", "--offline", "--cache-dir", new["native_cache"]],
        include_stderr=True,
    )
    return {"id": new["id"], "path": new["path"], "status": "pruned", "output": output}


def _delete(new: Plan, roots: Iterable[str], used: set[Path] | None) -> Plan:
    require_visible(new)
    path = unlinked(Path(new["path"]))
    if not inside_roots(path, roots):
        raise RefusedError("target is outside the listed cache and artifact roots")
    require_idle(path, used, workspace=new["kind"] == "artifact")
    if in_bundles(path):
        raise RefusedError("saved work of a deleted branch in a .bundles folder")
    if new["kind"] == "artifact":
        check_artifact(path)
    state = snapshot(path, new.get("allow_links", False))
    if any(state[key] != new[key] for key in RECHECK_KEYS):
        raise RefusedError("target changed during recheck")
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return {"id": new["id"], "path": new["path"], "status": "deleted", "bytes": new["bytes"]}


def execute(saved: Plan, current: Plan, selected: set[str], used: set[Path] | None) -> list[Plan]:
    fresh = {item["id"]: item for item in current["candidates"]}
    results: list[Plan] = []
    for old in saved["candidates"]:
        if old["id"] not in selected:
            continue
        new = fresh.get(old["id"])
        if new is None or new != old:
            results.append({
                "id": old["id"],
                "status": "skipped",
                "reason": "target changed or no longer eligible",
            })
            continue
        try:
            if new["kind"] == "uv-prune":
                results.append(_prune_uv(new, used))
            else:
                results.append(_delete(new, saved["roots"], used))
        except (OSError, RefusedError) as error:
            results.append({"id": old["id"], "status": "failed", "reason": str(error)})
    return results


def write_plan(path: Path, plan: Plan) -> None:
    path = unlinked(Path(absolute(path)))
    if in_repository(path) or any(path.is_relative_to(Path(root)) for root in plan["roots"]):
        raise RefusedError(
            "--plan holds machine-local paths; save it outside every Git repository and cache root"
        )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(plan, stream, indent=2)
        stream.write("\n")


def _check_saved(saved: Plan, home: Path, winhome: Path | None) -> None:
    if saved.get("schema") != SCHEMA or saved.get("home") != str(home):
        raise RefusedError("plan belongs to another account or schema; create a new plan")
    if saved["windows_home"] != (str(winhome) if winhome else None):
        raise RefusedError("Windows profile changed; create a new plan")
    if saved["cache_home"] != str(cache_home(home)):
        raise RefusedError("cache directory changed; create a new plan")
    layout = {k: str(v) for k, v in windows_locations(winhome).items()} if winhome else {}
    if saved["windows_locations"] != layout:
        raise RefusedError("Windows cache or temp directories changed; create a new plan")
    if not 0 <= now() - saved["created"] <= PLAN_LIFETIME:
        raise RefusedError("plan expired; create a new dry-run plan (valid for 24 hours)")
    if not isinstance(saved["days"], int) or saved["days"] < 1:
        raise RefusedError("invalid plan age")


def _apply(args: argparse.Namespace, home: Path, winhome: Path | None) -> int:
    if not args.idle_confirmed:
        raise RefusedError(
            "--apply requires --idle-confirmed; "
            "stop the programs that use the selected targets first"
        )
    used = active_paths()
    if used is None:
        raise RefusedError(NO_PROC)
    saved = json.loads(args.apply.read_text(encoding="utf-8"))
    _check_saved(saved, home, winhome)
    selected = set(args.select)
    if not selected or not selected <= {item["id"] for item in saved["candidates"]}:
        raise RefusedError("select one or more candidate IDs from the saved plan with --select ID")
    current = build_plan(
        home,
        winhome,
        saved["days"],
        [Path(p) for p in saved["artifact_roots"]],
        saved["include_uv"],
        used,
        selected,
    )
    results = execute(saved, current, selected, used)
    print(json.dumps({"results": results}, indent=2))
    return int(any(r["status"] not in {"deleted", "pruned"} for r in results))


def _report(plan: Plan) -> None:
    print("DRY RUN: no files deleted")
    if not plan["live_check"]:
        print(f"Live-use check: unavailable; {NO_PROC}")
    for item in plan["candidates"]:
        print(f"{item['id']}  {item['bytes'] / 2**30:.3f} GiB  {item['kind']}  {item['path']}")
    total = sum(item["bytes"] for item in plan["candidates"]) / 2**30
    print(f"Candidates: {len(plan['candidates'])}; logical size: {total:.3f} GiB")
    print(f"Protected entries: {len(plan['protected'])}; details in the --plan JSON")
    print("Logical sizes are not guaranteed reclaimed bytes (hardlinks, sparse files).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terminal-cache-cleanup",
        allow_abbrev=False,
        description=(
            "Plan and apply a cleanup of tool caches and rebuildable artifacts; "
            "no deletion by default."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--plan", type=Path, help="write a new JSON dry-run plan; refuses to overwrite a file"
    )
    mode.add_argument(
        "--apply", type=Path, help="recheck and delete the selected IDs of a JSON plan"
    )
    parser.add_argument("--select", action="append", default=[], metavar="ID")
    parser.add_argument(
        "--idle-confirmed",
        action="store_true",
        help="confirm that no program uses the selected targets",
    )
    parser.add_argument("--min-age-days", type=int, default=7)
    parser.add_argument(
        ROOT_OPTION,
        action="append",
        type=Path,
        default=[],
        help=(
            "also find rebuildable artifacts (.venv, node_modules, test caches) "
            "under this folder; repeatable"
        ),
    )
    parser.add_argument(
        "--no-windows", action="store_true", help="skip the Windows host caches when run in WSL"
    )
    parser.add_argument("--no-uv", action="store_true", help="do not offer a uv cache prune")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.min_age_days < 1:
            raise RefusedError("--min-age-days must be at least 1")
        home = unlinked(Path.home())
        winhome = None if args.no_windows else windows_home()
        if args.apply:
            return _apply(args, home, winhome)
        if args.select or args.idle_confirmed:
            raise RefusedError("--select and --idle-confirmed require --apply")
        plan = build_plan(
            home, winhome, args.min_age_days, args.artifact_root, not args.no_uv, active_paths()
        )
        if args.plan:
            write_plan(args.plan, plan)
        _report(plan)
        return 0
    except (OSError, RefusedError, ValueError, KeyError, TypeError) as error:
        print(f"terminal-cache-cleanup: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
