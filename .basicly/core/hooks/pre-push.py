from __future__ import annotations

import os
import subprocess  # nosec B404
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_runner import load_cache, load_checks, project_root, run_checks
from engine_verify import cache_savings


def _unset(sha: str) -> bool:
    return set(sha) == {"0"}


def _git(root: Path, *args: str) -> str | None:
    result = subprocess.run(  # nosec B603, B607 # fixed git argv, no shell
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout if result.returncode == 0 else None


def pushed_paths(root: Path, refs: str) -> list[str] | None:
    paths: set[str] = set()
    seen = False
    for line in refs.splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        seen = True
        if _unset(parts[1]):
            continue
        local, remote = parts[1], parts[3]
        base = remote if not _unset(remote) else _git(root, "merge-base", local, "origin/HEAD")
        listed = _git(root, "diff", "--name-only", "-z", base.strip(), local) if base else None
        if listed is None:
            return None
        paths.update(path for path in listed.split("\0") if path)
    return sorted(paths) if seen else None


def has_push_checks(root: Path) -> bool:
    return bool(load_checks(root, "push"))


def _local_push(root: Path) -> int:
    refs = os.environ.get("BASICLY_PUSH_REFS") or sys.stdin.read()
    changed = pushed_paths(root, refs)
    if changed == []:
        print("pre-push: the pushed commits change no file, so no check runs")
        return 0
    scope = "every fast check" if changed is None else f"fast checks for {len(changed)} files"
    print(f"pre-push: {scope}; continuous integration runs the full suite")
    fast = run_checks(root, "fast", changed=changed, pushed=refs)
    if fast != 0 or not has_push_checks(root):
        return fast
    return run_checks(root, "push", changed=changed, pushed=refs)


def main() -> int:
    root = project_root()
    if not os.environ.get("CI"):
        return _local_push(root)
    if load_cache(root) and cache_savings(root) > 0:
        result = subprocess.run(  # nosec B603, B607 # fixed project interpreter argv, no shell
            [
                "uv",
                "run",
                "--no-sync",
                "--no-python-downloads",
                "python",
                str(Path(__file__).with_name("engine_verify.py")),
            ],
            cwd=root,
            check=False,
        )
        if result.returncode != 125:
            return result.returncode
        print("pre-push: compatible engine unavailable; running fresh native full checks.")
    return run_checks(root, "full")


if __name__ == "__main__":
    sys.exit(main())
