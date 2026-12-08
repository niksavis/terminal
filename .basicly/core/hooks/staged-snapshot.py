from __future__ import annotations

import hashlib
import os
import shutil
import subprocess  # nosec B404
from dataclasses import dataclass
from pathlib import Path

if os.name == "nt":
    import _winapi


LINKED = (".venv", "node_modules", "build/lefthook")
USAGE = ".basicly/usage"
HOOK_KIT = ".basicly/core/hooks"
MANAGED_HOOK_CONFIG = ".basicly/lefthook.yml"
LEFTHOOK_CONFIGS = tuple(
    f"{stem}.{suffix}"
    for stem in ("lefthook", ".lefthook", ".config/lefthook")
    for suffix in ("yml", "yaml", "json", "jsonc", "toml")
)


@dataclass(frozen=True)
class Snapshot:
    root: Path
    tree: Path
    index: Path
    before: bytes
    env: dict[str, str]
    original_tree: bytes


def git(root: Path, *arguments: str, env: dict | None = None, data: bytes | None = None) -> bytes:
    return subprocess.run(  # nosec B603 B607
        ["git", *arguments], cwd=root, env=env, input=data, capture_output=True, check=True
    ).stdout


def index_path(root: Path) -> Path:
    path = Path(os.fsdecode(git(root, "rev-parse", "--git-path", "index")).strip())
    return path if path.is_absolute() else root / path


def digest(path: Path) -> bytes:
    return hashlib.sha256(path.read_bytes()).digest()


def link_directory(source: Path, destination: Path) -> None:
    try:
        destination.symlink_to(source, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise ValueError(
                "cannot share a snapshot directory; enable directory symlinks"
            ) from None
        try:
            _winapi.CreateJunction(str(source.resolve()), str(destination))
        except OSError as err:
            raise ValueError(
                "cannot share a snapshot directory; enable symlinks or use a volume "
                "supporting junctions"
            ) from err


def reuse_prepared_environment(snapshot: Path, env: dict[str, str]) -> None:
    if not (snapshot / ".venv").is_dir():
        return
    env["UV_NO_SYNC"] = "1"
    if (snapshot / "uv.lock").is_file():
        subprocess.run(  # nosec B603 B607
            ["uv", "sync", "--check", "--inexact", "--no-install-project", "--locked"],
            cwd=snapshot,
            env=env,
            check=True,
        )


def normalize_checkout(root: Path, paths: list[bytes], env: dict, original_tree: bytes) -> None:
    if os.name != "nt":
        return
    git(
        root,
        "add",
        "--renormalize",
        "--pathspec-from-file=-",
        "--pathspec-file-nul",
        env=env,
        data=b"\0".join(paths) + b"\0",
    )
    if git(root, "write-tree", env=env).strip() != original_tree:
        raise ValueError(
            "snapshot normalization changed staged content; "
            "check line-ending attributes and restage"
        )


def pushed_commit(refs: str) -> str | None:
    commits = {
        parts[1]
        for parts in (line.split() for line in refs.splitlines())
        if len(parts) == 4 and set(parts[1]) != {"0"}
    }
    return commits.pop() if len(commits) == 1 else None


def seed_index(root: Path, index: Path, temporary_index: Path, commit: str | None) -> None:
    if commit is None:
        shutil.copyfile(index, temporary_index)
        return
    git(root, "read-tree", commit, env={**os.environ, "GIT_INDEX_FILE": str(temporary_index)})


def unstaged_hook_config(root: Path, snapshot: Path) -> list[str]:
    present = [name for name in (*LEFTHOOK_CONFIGS, MANAGED_HOOK_CONFIG) if (root / name).is_file()]
    return [name for name in present if not (snapshot / name).is_file()]


def prepare(root: Path, directory: Path, commit: str | None = None) -> Snapshot:
    index = index_path(root)
    before = digest(index)
    temporary_index = directory / "index"
    seed_index(root, index, temporary_index, commit)
    snapshot = directory / "tree"
    snapshot.mkdir()
    common = os.fsdecode(git(root, "rev-parse", "--absolute-git-dir")).strip()
    env = {
        **os.environ,
        "GIT_INDEX_FILE": str(temporary_index),
        "GIT_WORK_TREE": str(snapshot),
        "GIT_DIR": common,
        "BASICLY_CHECKOUT": str(root),
        "PYTHONPATH": str(snapshot / "src") + os.pathsep + os.environ.get("PYTHONPATH", ""),
    }
    original_tree = git(root, "write-tree", env=env).strip()
    env["BASICLY_SNAPSHOT_TREE"] = original_tree.decode("ascii")
    env["BASICLY_SNAPSHOT_LINKS"] = "\n".join((*LINKED, USAGE))
    files = git(root, "ls-files", "-z", env=env).split(b"\0")
    changed = git(root, "diff", "--cached", "--name-only", "-z", env=env).split(b"\0")
    if any(Path(os.fsdecode(path)).name.startswith(".env") for path in changed if path):
        raise ValueError("staged dotenv changes cannot enter a hook snapshot")
    paths = [path for path in files if path and not Path(os.fsdecode(path)).name.startswith(".env")]
    git(
        root,
        "checkout-index",
        "--force",
        "--prefix=" + snapshot.as_posix() + "/",
        "-z",
        "--stdin",
        env=env,
        data=b"\0".join(paths) + b"\0",
    )
    normalize_checkout(root, paths, env, original_tree)
    if commit is None and (missing := unstaged_hook_config(root, snapshot)):
        raise ValueError(
            f"the commit lacks the hook configuration {', '.join(missing)}, so no hook can "
            f"judge it; stage the hook files with: git add {' '.join(missing)} {HOOK_KIT}, "
            "then commit again"
        )
    (snapshot / ".git").write_text(f"gitdir: {common}\n", encoding="utf-8")
    for name in LINKED:
        source = root / name
        if source.is_dir() and not (snapshot / name).exists():
            (snapshot / name).parent.mkdir(parents=True, exist_ok=True)
            link_directory(source, snapshot / name)
    reuse_prepared_environment(snapshot, env)
    usage = root / USAGE
    usage.mkdir(parents=True, exist_ok=True)
    if not (usage / ".gitignore").exists():
        (usage / ".gitignore").write_text("*\n", encoding="utf-8")
    (snapshot / ".basicly").mkdir(exist_ok=True)
    destination = snapshot / USAGE
    if not destination.exists():
        link_directory(usage, destination)
    for name in (".basicly/bin",):
        source = root / name
        destination = snapshot / name
        if source.is_dir() and not destination.exists():
            shutil.copytree(source, destination)
    local_config = root / "basicly.local.toml"
    if local_config.is_file() and not (snapshot / local_config.name).exists():
        shutil.copyfile(local_config, snapshot / local_config.name)
    return Snapshot(root, snapshot, temporary_index, before, env, original_tree)


JOB_DROPPED = ("GIT_DIR", "GIT_WORK_TREE")


def job_env(state: Snapshot, stage: str) -> dict[str, str]:
    dropped = (*JOB_DROPPED, "GIT_INDEX_FILE") if stage == "pre-push" else JOB_DROPPED
    return {key: value for key, value in state.env.items() if key not in dropped}


def publish_actions(snapshot: Path, changes: bytes, dirty: set[bytes]) -> list[tuple[Path, bool]]:
    fields = changes.split(b"\0")
    actions: list[tuple[Path, bool]] = []
    for status, name in zip(fields[0::2], fields[1::2], strict=False):
        if not name or name in dirty:
            continue
        relative = Path(os.fsdecode(name))
        if status == b"D":
            actions.append((relative, False))
            continue
        if not (snapshot / relative).exists():
            raise ValueError(
                f"the hook snapshot lost {relative.as_posix()} without staging its deletion; "
                "restage it or stage its removal, then rerun the commit"
            )
        actions.append((relative, True))
    return actions


def publish(state: Snapshot) -> None:
    root, snapshot, temporary_index = state.root, state.tree, state.index
    before, env, old = state.before, state.env, state.original_tree
    index = index_path(root)
    if digest(index) != before:
        raise ValueError("Git index changed during hook validation; rerun the commit")
    new = git(snapshot, "write-tree", env=env).strip()
    if new == old:
        return
    changed = git(
        root,
        "diff",
        "--name-status",
        "--no-renames",
        "-z",
        os.fsdecode(old),
        os.fsdecode(new),
        env=env,
    )
    dirty = set(git(root, "diff", "--name-only", "-z").split(b"\0"))
    actions = publish_actions(snapshot, changed, dirty)
    lock = index.with_name(index.name + ".lock")
    created = False
    try:
        with lock.open("xb") as handle:
            created = True
            if digest(index) != before:
                raise ValueError("Git index changed during hook validation; rerun the commit")
            handle.write(temporary_index.read_bytes())
            for relative, present in actions:
                if not present:
                    (root / relative).unlink(missing_ok=True)
                    continue
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(snapshot / relative, root / relative)
        lock.chmod(index.stat().st_mode)
        lock.replace(index)
    finally:
        if created and lock.exists():
            lock.unlink()
