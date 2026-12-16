from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from terminal_setup import cache_cleanup
from tests.git_env import environment_without_git

ROOT = Path(__file__).resolve().parents[2]
OLD = time.time() - 30 * 86400
LINKS = pytest.mark.skipif(os.name == "nt", reason="needs POSIX symlinks or file names")


def age(path: Path) -> None:
    for item in [path, *path.rglob("*")]:
        if item.is_symlink():
            if os.utime in os.supports_follow_symlinks:
                os.utime(item, (OLD, OLD), follow_symlinks=False)
        else:
            os.utime(item, (OLD, OLD))


def entry(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setenv("XDG_CACHE_HOME", str(folder / ".cache"))
    monkeypatch.setattr(cache_cleanup, "active_paths", set)
    monkeypatch.setattr(cache_cleanup, "now", lambda: time.time() + 40 * 86400)
    return folder


def make_plan(tmp_path: Path, *extra: str) -> tuple[Path, dict]:
    target = tmp_path / f"plan-{time.monotonic_ns()}.json"
    assert cache_cleanup.main(["--no-windows", "--no-uv", "--plan", str(target), *extra]) == 0
    return target, json.loads(target.read_text(encoding="utf-8"))


def ids(plan: dict, path: Path) -> list[str]:
    return [item["id"] for item in plan["candidates"] if item["path"] == str(path)]


def reasons(plan: dict) -> str:
    return "\n".join(item["reason"] for item in plan["protected"])


def apply(target: Path, *selected: str, confirmed: bool = True) -> int:
    argv = ["--no-windows", "--no-uv", "--apply", str(target)]
    argv += [part for item in selected for part in ("--select", item)]
    return cache_cleanup.main(argv + (["--idle-confirmed"] if confirmed else []))


def test_dry_run_lists_an_old_cache_entry_and_deletes_nothing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cached = home / ".cache/pip/http"
    entry(cached / "a")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert ids(plan, cached)
    assert "DRY RUN" in capsys.readouterr().out
    assert (cached / "a").exists()


def test_dry_run_works_without_proc(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cache_cleanup, "active_paths", lambda: None)
    cached = home / ".cache/ms-playwright/chromium-1"
    entry(cached / "a")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert ids(plan, cached)
    assert plan["live_check"] is False
    assert "Live-use check: unavailable" in capsys.readouterr().out


def test_dry_run_on_macos_lists_the_library_caches(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache_cleanup.sys, "platform", "darwin")
    cached = home / "Library/Caches/pip/wheels"
    entry(cached / "a")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert ids(plan, cached)


def test_apply_deletes_only_the_selected_candidate(home: Path, tmp_path: Path) -> None:
    first, second = home / ".cache/pip/a", home / ".cache/pip/b"
    entry(first / "f")
    entry(second / "f")
    age(home / ".cache")
    target, plan = make_plan(tmp_path)
    assert apply(target, *ids(plan, first)) == 0
    assert not first.exists()
    assert second.exists()


def test_apply_refuses_without_idle_confirmed(home: Path, tmp_path: Path) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    target, plan = make_plan(tmp_path)
    assert apply(target, *ids(plan, cached), confirmed=False) == 2
    assert cached.exists()


def test_apply_refuses_an_expired_plan(home: Path, tmp_path: Path) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    target, plan = make_plan(tmp_path)
    plan["created"] -= 2 * 86400
    target.write_text(json.dumps(plan), encoding="utf-8")
    assert apply(target, *ids(plan, cached)) == 2
    assert cached.exists()


def test_apply_skips_a_target_whose_fingerprint_changed(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    target, plan = make_plan(tmp_path)
    entry(cached / "g")
    age(cached)
    capsys.readouterr()
    assert apply(target, *ids(plan, cached)) == 1
    assert "skipped" in capsys.readouterr().out
    assert (cached / "g").exists()


def test_apply_refuses_without_proc(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    target, plan = make_plan(tmp_path)
    monkeypatch.setattr(cache_cleanup, "active_paths", lambda: None)
    assert apply(target, *ids(plan, cached)) == 2
    assert "/proc" in capsys.readouterr().err
    assert cached.exists()


def test_apply_refuses_a_target_in_live_use(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    target, plan = make_plan(tmp_path)
    monkeypatch.setattr(cache_cleanup, "active_paths", lambda: {cached / "f"})
    assert apply(target, *ids(plan, cached)) == 1
    assert cached.exists()


@LINKS
@pytest.mark.usefixtures("home")
def test_apply_never_follows_a_symlink_out_of_the_root(tmp_path: Path) -> None:
    outside = entry(tmp_path / "outside/keep.txt")
    venv = tmp_path / "work/project/.venv"
    entry(venv / "pyvenv.cfg")
    (venv / "lib").symlink_to(outside.parent, target_is_directory=True)
    age(tmp_path / "work")
    target, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert apply(target, *ids(plan, venv)) == 0
    assert not venv.exists()
    assert outside.read_text(encoding="utf-8") == "x"


def test_delete_refuses_a_target_outside_the_listed_roots(home: Path, tmp_path: Path) -> None:
    other = entry(tmp_path / "elsewhere/f")
    root = str(home / ".cache/pip")
    item = {"id": "x", "kind": "cache", "path": str(other.parent), "bytes": 1}
    with pytest.raises(cache_cleanup.RefusedError, match="outside the listed"):
        cache_cleanup._delete(item, [root], set())
    with pytest.raises(cache_cleanup.RefusedError, match="outside the listed"):
        cache_cleanup._delete({**item, "path": root}, [root], set())
    assert other.exists()


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        env=environment_without_git(),
    )


@pytest.mark.usefixtures("home")
def test_plan_refuses_an_artifact_with_tracked_files(tmp_path: Path) -> None:
    repo = tmp_path / "work/repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    entry(repo / "node_modules/x.js")
    git(repo, "add", "-f", "node_modules/x.js")
    age(tmp_path / "work")
    _, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert not ids(plan, repo / "node_modules")
    assert "contains tracked files" in reasons(plan)


@LINKS
def test_plan_refuses_a_linked_cache_entry(home: Path, tmp_path: Path) -> None:
    outside = entry(tmp_path / "outside/keep.txt")
    link = home / ".cache/pip/linked"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside.parent, target_is_directory=True)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, link)
    assert "link or junction in path" in reasons(plan)


@LINKS
def test_plan_refuses_a_linked_cache_root(home: Path, tmp_path: Path) -> None:
    outside = entry(tmp_path / "outside/sub/keep.txt")
    age(tmp_path / "outside")
    (home / ".cache").mkdir()
    (home / ".cache/pip").symlink_to(tmp_path / "outside", target_is_directory=True)
    _, plan = make_plan(tmp_path)
    assert not plan["candidates"]
    assert "link or junction" in reasons(plan)
    assert outside.exists()


def test_plan_refuses_an_env_file(home: Path, tmp_path: Path) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / ".env")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert "environment data" in reasons(plan)


def test_plan_refuses_a_recent_target(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache_cleanup, "now", time.time)
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert "updated within 7 days" in reasons(plan)


def test_plan_refuses_a_cache_inside_a_source_repository(home: Path, tmp_path: Path) -> None:
    entry(home / ".git/HEAD", "ref: refs/heads/main\n")
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert "inside a source repository" in reasons(plan)


@pytest.mark.usefixtures("home")
def test_plan_refuses_a_bundles_folder(tmp_path: Path) -> None:
    bundled = tmp_path / "work/.bundles/saved/.venv"
    entry(bundled / "pyvenv.cfg")
    age(tmp_path / "work")
    _, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert not [item for item in plan["candidates"] if ".bundles" in item["path"]]
    with pytest.raises(cache_cleanup.RefusedError, match=r"outside the listed|bundles"):
        cache_cleanup._delete(
            {"id": "x", "kind": "artifact", "path": str(bundled), "bytes": 0},
            [str(tmp_path / "work")],
            set(),
        )
    assert bundled.exists()


@pytest.mark.usefixtures("home")
def test_no_git_deletion_when_cleaning_a_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "work/repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    entry(repo / ".gitignore", "node_modules/\n")
    entry(repo / "node_modules/x.js")
    age(tmp_path / "work")
    calls: list[list[str]] = []
    real: Callable[..., str] = cache_cleanup.run

    def spy(command: list[str], include_stderr: bool = False) -> str:
        calls.append(list(command))
        return real(command, include_stderr)

    monkeypatch.setattr(cache_cleanup, "run", spy)
    target, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert {item["kind"] for item in plan["candidates"]} <= {
        "cache",
        "windows-cache",
        "windows-temp",
        "artifact",
        "uv-prune",
    }
    assert apply(target, *ids(plan, repo / "node_modules")) == 0
    assert not (repo / "node_modules").exists()
    assert (repo / ".git").is_dir()
    forbidden = {"remove", "prune", "branch", "push", "reset", "clean", "rm", "update-ref"}
    assert not [call for call in calls if call[0] == "git" and forbidden & set(call)]


def test_entry_pyproject_names_the_command() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    scripts = project["project"]["scripts"]
    assert scripts["terminal-cache-cleanup"] == "terminal_setup.cache_cleanup:main"


def test_entry_module_runs_from_a_clone() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "terminal_setup.cache_cleanup", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=environment_without_git(),
    )
    assert result.returncode == 0
    assert "terminal-cache-cleanup" in result.stdout


def test_plan_refuses_a_recently_unpacked_target_with_old_mtimes(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache_cleanup, "now", time.time)
    cached = home / ".cache/ms-playwright/chromium-999"
    entry(cached / "f")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert "updated within 7 days" in reasons(plan)


@LINKS
@pytest.mark.usefixtures("home")
def test_plan_refuses_tracked_files_behind_a_pathspec_like_name(tmp_path: Path) -> None:
    repo = tmp_path / "work/repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    entry(repo / ".gitignore", "node_modules\n")
    tracked = entry(repo / ":(top)x/node_modules/tracked.js")
    git(repo, "add", "-f", "--", ":(literal):(top)x/node_modules/tracked.js")
    age(tmp_path / "work")
    _, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert not ids(plan, tracked.parent)
    assert "contains tracked files" in reasons(plan)


def test_plan_refuses_a_bundles_folder_inside_a_target(home: Path, tmp_path: Path) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / ".bundles/harness__x.bundle")
    age(cached)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert ".bundles folder" in reasons(plan)


def test_plan_refuses_a_bare_git_repository(home: Path, tmp_path: Path) -> None:
    mirror = home / ".cache/pip/mirror.git"
    entry(mirror / "HEAD", "ref: refs/heads/main\n")
    (mirror / "objects").mkdir()
    (mirror / "refs").mkdir()
    age(mirror)
    _, plan = make_plan(tmp_path)
    assert not ids(plan, mirror)
    assert "Git repository" in reasons(plan)


@pytest.mark.skipif(os.name == "nt", reason="the WSL host rule applies off Windows only")
def test_apply_refuses_a_windows_host_target_from_wsl(tmp_path: Path) -> None:
    target = entry(tmp_path / "temp/old/f")
    item = {"id": "x", "kind": "windows-temp", "path": str(target.parent), "bytes": 1}
    with pytest.raises(cache_cleanup.RefusedError, match="Windows programs"):
        cache_cleanup._delete(item, [str(tmp_path / "temp")], set())
    assert target.exists()


def fake_proc(tmp_path: Path, links: dict[str, Path]) -> Path:
    proc = tmp_path / "proc"
    pid = os.getpid()
    entry(proc / str(pid) / "stat", f"{pid} (python) S 42 0")
    entry(proc / "42/stat", "42 (uv run) S 1 0")
    for name, target in links.items():
        link = proc / "42" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    return proc


@LINKS
def test_apply_counts_the_working_folder_of_a_parent_shell_as_live_use(tmp_path: Path) -> None:
    target = tmp_path / "cache/pip/a"
    target.mkdir(parents=True)
    used = cache_cleanup.active_paths(fake_proc(tmp_path, {"cwd": target}))
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, used)


def live(tmp_path: Path, command: list[str], links: dict[str, Path]) -> set[Path]:
    proc = fake_proc(tmp_path, links)
    (proc / "42/cmdline").write_bytes(b"\0".join(os.fsencode(word) for word in command))
    used = cache_cleanup.active_paths(proc)
    assert used is not None
    return used


@LINKS
def test_apply_ignores_an_artifact_root_argument(tmp_path: Path) -> None:
    root = tmp_path / "work"
    command = ["terminal-cache-cleanup", "--artifact-root", str(root), "--plan", "/x/plan.json"]
    used = live(tmp_path, command, {"cwd": tmp_path})
    assert root not in used
    assert Path("/x/plan.json") in used


@LINKS
def test_apply_reads_the_arguments_of_a_process_with_an_unreadable_folder(tmp_path: Path) -> None:
    script = tmp_path / "work/node_modules/f.js"
    assert script in live(tmp_path, ["node", str(script)], {})


@LINKS
def test_apply_reads_only_the_start_of_an_argument_longer_than_a_path(tmp_path: Path) -> None:
    target = tmp_path / "work/node_modules"
    target.mkdir(parents=True)
    long = "/a" * 20000
    used = live(tmp_path, ["node", long, str(target / "f.js")], {})
    assert max(len(str(path)) for path in used) <= 4096
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, used, workspace=True)


@LINKS
def test_apply_sees_live_use_in_a_path_list_longer_than_a_path(tmp_path: Path) -> None:
    target = tmp_path / "work/node_modules"
    target.mkdir(parents=True)
    (tmp_path / "other").mkdir()
    filler = ":/opt/lib/a.jar" * 400
    for command in (
        [f"{target}/classes{filler}"],
        [f"/opt/x{filler}:{target}/classes{filler}"],
        [f"/opt/x{filler}:{target}/classes"],
        [f"--class-path=/opt/x{filler}:{target}/classes"],
        ["/." * 2100 + f"{target}/f.js"],
    ):
        used = live(tmp_path / f"case{len(command[0])}", ["java", "-cp", *command], {})
        with pytest.raises(cache_cleanup.RefusedError, match="live process"):
            cache_cleanup.require_idle(target, used)
        cache_cleanup.require_idle(tmp_path / "other", used)


@LINKS
def test_apply_sees_live_use_in_a_folder_with_a_colon_in_its_name(tmp_path: Path) -> None:
    target = tmp_path / "a:b/node_modules"
    target.mkdir(parents=True)
    used = live(tmp_path, ["node", str(target / "f.js")], {})
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, used)


@LINKS
def test_apply_ignores_an_artifact_root_option_with_an_equals_sign(tmp_path: Path) -> None:
    root = tmp_path / "work"
    used = live(tmp_path, ["terminal-cache-cleanup", f"--artifact-root={root}"], {})
    assert root not in used


@LINKS
@pytest.mark.parametrize(
    ("error", "refused"), [(PermissionError, True), (OSError, True), (ProcessLookupError, False)]
)
def test_apply_keeps_every_target_when_a_command_line_is_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[OSError], refused: bool
) -> None:
    proc = fake_proc(tmp_path, {})
    for pid in ("42", str(os.getpid())):
        (proc / pid / "cmdline").write_bytes(b"x")
    read = Path.read_bytes

    def read_bytes(path: Path) -> bytes:
        if path == proc / "42/cmdline":
            raise error
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    used = cache_cleanup.active_paths(proc)
    if refused:
        with pytest.raises(cache_cleanup.RefusedError, match="apply needs"):
            cache_cleanup.require_idle(tmp_path / "work", used)
    else:
        cache_cleanup.require_idle(tmp_path / "work", used)


@LINKS
def test_live_use_check_keeps_few_parent_folders_of_long_arguments(tmp_path: Path) -> None:
    repo = tmp_path / "work/repo"
    (repo / "node_modules").mkdir(parents=True)
    git(repo, "init", "-q")
    cache_cleanup.live_git_folder.cache_clear()
    command = ["node", *(f"/{index}" + "/a" * 2000 for index in range(3))]
    used = live(tmp_path, command, {})
    cache_cleanup.require_idle(repo / "node_modules", used, workspace=True)
    assert cache_cleanup.live_git_folder.cache_info().currsize <= 1024


@LINKS
def test_apply_resolves_a_linked_argument(tmp_path: Path) -> None:
    script = entry(tmp_path / "work/node_modules/f.js")
    (tmp_path / "lnk").symlink_to(tmp_path / "work", target_is_directory=True)
    command = ["node", str(tmp_path / "lnk/node_modules/f.js")]
    assert script.resolve() in live(tmp_path, command, {})


@pytest.mark.parametrize("where", ["node_modules", "src"])
def test_apply_sees_live_use_in_a_repository_with_a_separate_git_dir(
    tmp_path: Path, where: str
) -> None:
    repo = tmp_path / "work/repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "--separate-git-dir", str(tmp_path / "gitdir"))
    (repo / "node_modules").mkdir()
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(repo / "node_modules", {repo / where}, workspace=True)


@LINKS
def test_plan_refuses_a_mount_inside_a_target(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "m/precious")
    age(cached)
    table = f"none / ext4 rw 0 0\nnone /odd\x85name ext4 rw 0 0\nx {cached / 'm'} ext4 rw 0 0\n"
    monkeypatch.setattr(cache_cleanup, "MOUNTS", entry(tmp_path / "mounts", table))
    _, plan = make_plan(tmp_path)
    assert not ids(plan, cached)
    assert "mounted folder" in reasons(plan)


@LINKS
def test_apply_refuses_the_environment_that_runs_the_command(tmp_path: Path) -> None:
    used = cache_cleanup.active_paths(fake_proc(tmp_path, {}))
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(Path(sys.prefix), used)


def prune_item(cache: Path, tool: str = "uv") -> dict:
    st = cache.stat()
    return {
        "id": "uv",
        "kind": "uv-prune",
        "path": str(cache),
        "tool": tool,
        "native_cache": str(cache),
        "fingerprint": f"{st.st_dev}:{st.st_ino}",
    }


def execute(items: list[dict], roots: list[Path], used: set[Path]) -> list[dict]:
    plan = {"candidates": items, "roots": [str(root) for root in roots]}
    return cache_cleanup.execute(plan, plan, {item["id"] for item in items}, used)


def test_apply_refuses_the_uv_prune_while_uv_holds_the_cache_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "uv"
    cache.mkdir()
    calls: list[object] = []
    monkeypatch.setattr(cache_cleanup, "run", lambda *a, **_: calls.append(a) or "")
    results = execute([prune_item(cache)], [], {cache / ".lock"})
    assert results[0]["status"] == "failed"
    assert "uv cache prune --ci" in results[0]["reason"]
    assert not calls


def test_apply_reports_earlier_deletes_when_the_uv_prune_times_out(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = home / ".cache/pip/a"
    entry(cached / "f")
    age(cached)
    _, plan = make_plan(tmp_path)
    cache = tmp_path / "uv"
    cache.mkdir()

    def slow(command: list[str], **_: object) -> None:
        raise subprocess.TimeoutExpired(command, 120)

    monkeypatch.setattr(cache_cleanup.subprocess, "run", slow)
    items = [item for item in plan["candidates"] if item["path"] == str(cached)]
    results = execute([*items, prune_item(cache)], [cached.parent], set())
    assert [item["status"] for item in results] == ["deleted", "failed"]
    assert "timed out" in results[1]["reason"]
    assert not cached.exists()


@LINKS
def test_apply_refuses_targets_on_a_windows_drive_from_wsl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drive = tmp_path / "drive c"
    venv = drive / "work/.venv"
    entry(venv / "pyvenv.cfg")
    cache = drive / "uv"
    cache.mkdir()
    escaped = str(drive).replace(" ", "\\040")
    mounts = entry(tmp_path / "mounts", f"none / ext4 rw 0 0\nC: {escaped} 9p rw 0 0\n")
    monkeypatch.setattr(cache_cleanup, "MOUNTS", mounts)
    artifact = {"id": "a", "kind": "artifact", "path": str(venv), "bytes": 1}
    results = execute([artifact, prune_item(cache)], [drive / "work"], set())
    assert [item["status"] for item in results] == ["failed", "failed"]
    assert all("Windows programs" in item["reason"] for item in results)
    assert venv.exists()


@pytest.mark.skipif(os.name == "nt", reason="the WSL host rule applies off Windows only")
def test_apply_refuses_the_windows_uv_from_wsl(tmp_path: Path) -> None:
    cache = tmp_path / "uv"
    cache.mkdir()
    results = execute([prune_item(cache, "/somewhere/uv.exe")], [], set())
    assert "Windows programs" in results[0]["reason"]


@LINKS
@pytest.mark.usefixtures("home")
def test_plan_refuses_a_user_file_behind_a_pathspec_like_name(tmp_path: Path) -> None:
    repo = tmp_path / "work/repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    entry(repo / ".gitignore", "/x/\n")
    mine = entry(repo / ":(top)x/node_modules/mine.js")
    ignored = entry(repo / "x/node_modules/lib.js")
    age(tmp_path / "work")
    _, plan = make_plan(tmp_path, "--artifact-root", str(tmp_path / "work"))
    assert not ids(plan, mine.parent)
    assert ids(plan, ignored.parent)


def linked_worktree(tmp_path: Path) -> tuple[Path, Path]:
    source, parent = tmp_path / "source", tmp_path / "parent"
    for repo in (source, parent):
        repo.mkdir()
        git(repo, "init", "-q")
        commit(repo)
    git(parent, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "sub")
    linked = tmp_path / "linked"
    git(parent / "sub", "worktree", "add", "-q", "--detach", str(linked))
    (linked / "node_modules").mkdir()
    return parent / "sub", linked / "node_modules"


def commit(repo: Path) -> None:
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
    git(repo, *identity, "commit", "-q", "--allow-empty", "-m", "first")


def test_apply_sees_live_use_in_the_main_folder_of_a_submodule_worktree(tmp_path: Path) -> None:
    main, target = linked_worktree(tmp_path)
    cache_cleanup.require_idle(target, {tmp_path / "other"}, workspace=True)
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, {main / "src"}, workspace=True)


def test_apply_accepts_an_idle_submodule_worktree_with_its_own_config(tmp_path: Path) -> None:
    main, target = linked_worktree(tmp_path)
    git(target.parent, "sparse-checkout", "set", "--no-cone", "/*")
    cache_cleanup.require_idle(target, {tmp_path / "other"}, workspace=True)
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, {main / "src"}, workspace=True)


@pytest.mark.parametrize("folder", ["store/.git", "gitdir"])
def test_apply_sees_live_use_in_the_main_folder_next_to_a_submodule_worktree_like_git_folder(
    tmp_path: Path, folder: str
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    (tmp_path / "store").mkdir()
    git(main, "init", "-q", "--separate-git-dir", str(tmp_path / folder))
    commit(main)
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "--detach", str(linked))
    target = linked / "node_modules"
    target.mkdir()
    cache_cleanup.require_idle(target, {tmp_path / "other"}, workspace=True)
    for used in (main / "src", tmp_path / folder / "index.lock"):
        with pytest.raises(cache_cleanup.RefusedError, match="live process"):
            cache_cleanup.require_idle(target, {used}, workspace=True)


@pytest.mark.parametrize("nested", ["clone", "stray"])
def test_apply_sees_live_use_in_a_repository_nested_in_the_main_folder(
    tmp_path: Path, nested: str
) -> None:
    main = tmp_path / "main"
    inner = main / "vendor/inner"
    inner.mkdir(parents=True)
    git(main, "init", "-q")
    commit(main)
    if nested == "clone":
        git(inner, "init", "-q")
    else:
        entry(inner / ".git", "stray")
    linked = tmp_path / "linked"
    git(main, "worktree", "add", "-q", "--detach", str(linked))
    target = linked / "node_modules"
    target.mkdir()
    with pytest.raises(cache_cleanup.RefusedError, match="live process"):
        cache_cleanup.require_idle(target, {inner / "src"}, workspace=True)


def test_apply_accepts_a_live_path_with_thousands_of_folders(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    git(repo, "init", "-q")
    deep = Path("/" + "a/" * 3000)
    cache_cleanup.require_idle(repo / "node_modules", {deep}, workspace=True)


@LINKS
@pytest.mark.parametrize("kind", ["cifs", "nfs4", "lustre", "fuse.sshfs", "fuse.s3fs"])
def test_apply_refuses_a_target_on_a_network_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    share = tmp_path / "share"
    cached = entry(share / "pip/a/f").parent
    table = f"none / ext4 rw 0 0\nserver {share} {kind} rw 0 0\n"
    monkeypatch.setattr(cache_cleanup, "MOUNTS", entry(tmp_path / "mounts", table))
    item = {"id": "a", "kind": "cache", "path": str(cached), "bytes": 1}
    results = execute([item], [share / "pip"], set())
    assert results[0]["status"] == "failed"
    assert "another computer" in results[0]["reason"]
    assert cached.exists()
