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
LINKS = pytest.mark.skipif(os.name == "nt", reason="symlinks need extra rights on Windows")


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


@pytest.mark.usefixtures("home")
def test_plan_refuses_a_cache_inside_a_source_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    entry(repo / ".git/HEAD", "ref: refs/heads/main\n")
    monkeypatch.setenv("XDG_CACHE_HOME", str(repo / ".cache"))
    cached = repo / ".cache/pip/a"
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


def test_apply_ignores_its_own_parent_processes(tmp_path: Path) -> None:
    proc = tmp_path / "proc"
    pid = os.getpid()
    entry(proc / str(pid) / "stat", f"{pid} (python) S 42 0")
    entry(proc / "42/stat", "42 (uv run) S 1 0")
    assert cache_cleanup.own_processes(proc) == {pid, 42, 1}
