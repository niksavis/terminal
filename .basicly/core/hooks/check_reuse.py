from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import subprocess  # nosec B404
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

STORE = Path(".basicly/usage/check-passes.json")
KEEP = 400


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(  # nosec B603 B607
        ["git", *args], cwd=root, capture_output=True, check=False
    )
    return os.fsdecode(done.stdout) if done.returncode == 0 else None


def _unset(sha: str) -> bool:
    return set(sha) == {"0"}


def pushed_range(root: Path, refs: str) -> str | None:
    spans: list[str] = []
    for line in refs.splitlines():
        parts = line.split()
        if len(parts) != 4 or _unset(parts[1]):
            continue
        local, remote = parts[1], parts[3]
        base = remote if not _unset(remote) else _git(root, "merge-base", local, "origin/HEAD")
        if not base or not base.strip():
            return None
        spans.append(f"{base.strip()}..{local}")
    if not spans:
        return None
    return hashlib.sha256("\n".join(sorted(spans)).encode()).hexdigest()


def hooks_owner(root: Path) -> Path:
    named = os.environ.get("BASICLY_CHECKOUT")
    if not named or not Path(named).is_dir():
        return root
    held = _git(root, "rev-parse", "--absolute-git-dir")
    same = held and held == _git(Path(named), "rev-parse", "--absolute-git-dir")
    return Path(named) if same else root


def git_hooks_digest(root: Path) -> str | None:
    found = _git(root, "rev-parse", "--git-path", "hooks")
    if not found or not found.strip():
        return None
    digest = hashlib.sha256()
    try:
        for path in sorted((hooks_owner(root) / found.strip()).glob("*")):
            if path.is_file() and path.suffix != ".sample":
                digest.update(os.fsencode(path.name) + b"\0")
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    except OSError:
        return None
    return digest.hexdigest()


def key(root: Path, interpreter: str | None, pushed: str | None = None) -> str | None:
    if os.environ.get("CI") or not os.environ.get("BASICLY_SNAPSHOT_TREE") or not interpreter:
        return None
    span = "" if pushed is None else pushed_range(root, pushed)
    if span is None:
        return None
    listed = _git(root, "ls-files", "--others", "--exclude-standard")
    tree = _git(root, "write-tree")
    hooks = git_hooks_digest(root)
    linked = set(os.environ.get("BASICLY_SNAPSHOT_LINKS", "").splitlines())
    if listed is None or set(listed.splitlines()) - linked or not tree or not hooks:
        return None
    scope = f"+{span}" if span else ""
    return f"{tree.strip()}{scope}:{interpreter}:{hooks}"


@cache
def matcher(globs: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(
        "|".join(f"(?:{glob.translate(g, recursive=True, include_hidden=True)})" for g in globs)
    )


def input_keys(
    root: Path, at: str | None, checks: Sequence[tuple[str, list[str], list[str]]]
) -> dict[str, str]:
    listed = _git(root, "ls-files", "-s", "-z") if at is not None and checks else None
    if listed is None or at is None:
        return {}
    entries = [line.partition("\t") for line in listed.split("\0") if line]
    head, _, interpreter = at.partition(":")
    span = head.partition("+")[2]
    keys: dict[str, str] = {}
    for name, command, globs in checks:
        digest = hashlib.sha256(json.dumps([name, command, interpreter, span]).encode())
        pattern = matcher(tuple(globs))
        for meta, _, path in entries:
            if pattern.match(path):
                digest.update(f"{meta}\t{path}\0".encode())
        keys[name] = f"inputs:{digest.hexdigest()}"
    return keys


def check_keys(
    root: Path,
    at: str | None,
    checks: Sequence[tuple[str, list[str]]],
    declared: Mapping[str, list[str]],
) -> dict[str, str | None]:
    scoped = input_keys(
        root, at, [(name, command, declared[name]) for name, command in checks if name in declared]
    )
    return {name: scoped.get(name, at) for name, _ in checks}


def _load(root: Path) -> dict[str, dict]:
    try:
        held = json.loads((root / STORE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return held if isinstance(held, dict) else {}


def passed(root: Path, at: str | None) -> frozenset[str]:
    entry = _load(root).get(at or "")
    names = entry.get("checks") if isinstance(entry, dict) else None
    return frozenset(str(name) for name in names) if isinstance(names, list) else frozenset()


def record(root: Path, passes: Mapping[str, list[str]]) -> None:
    if not passes:
        return
    held = _load(root)
    now = datetime.now(UTC).isoformat()
    for at, names in passes.items():
        held[at] = {"checks": sorted(set(names) | passed(root, at)), "at": now}
    kept = dict(sorted(held.items(), key=lambda item: str(item[1].get("at", "")))[-KEEP:])
    path = root / STORE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        marker = path.parent / ".gitignore"
        if not marker.exists():
            marker.write_text("*\n", encoding="utf-8")
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    except OSError:
        return
