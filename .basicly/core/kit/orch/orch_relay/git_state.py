from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import runner

GitRead = Callable[[list[str], str], runner.Done]
ALTERNATES = (Path(".git") / "objects" / "info" / "alternates", Path("objects/info/alternates"))
NOT_A_REPOSITORY = "not a git repository"


@dataclass(frozen=True)
class Facts:
    path: Path
    dirty: list[str] = field(default_factory=list)
    unpushed: int = 0
    borrowers: list[str] = field(default_factory=list)
    repository: bool = True
    error: str = ""

    @property
    def found(self) -> bool:
        return bool(self.dirty or self.unpushed or self.borrowers or self.error)


def _names(line: str, alternates: Path, target: Path) -> bool:
    named = Path(line.strip())
    if not line.strip():
        return False
    full = named if named.is_absolute() else alternates.parent.parent / named
    return full.resolve().is_relative_to(target)


def borrowers(target: Path, scan: list[Path]) -> list[str]:
    found: list[str] = []
    for folder in scan:
        for candidate in (
            sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []
        ):
            for relative in ALTERNATES:
                alternates = candidate / relative
                if candidate.resolve() == target or not alternates.is_file():
                    continue
                text = alternates.read_text(encoding="utf-8", errors="replace")
                if any(_names(line, alternates, target) for line in text.splitlines()):
                    found.append(str(candidate))
    return found


def facts(path: Path, scan: list[Path], git: GitRead = runner.git_read) -> Facts:
    target = path.resolve()
    users = borrowers(target, scan or [target.parent])
    status = git(["status", "--porcelain"], str(target))
    if status.code != 0:
        if NOT_A_REPOSITORY in status.err:
            return Facts(target, borrowers=users, repository=False)
        return Facts(target, borrowers=users, error=status.err.strip() or f"exit {status.code}")
    count = git(["rev-list", "--count", "--branches", "--not", "--remotes"], str(target))
    unpushed = int(count.out.strip() or 0) if count.code == 0 else 0
    dirty = [line for line in status.out.splitlines() if line.strip()]
    error = "" if count.code == 0 else count.err.strip() or f"exit {count.code}"
    return Facts(target, dirty, unpushed, users, True, error)


def lines(found: Facts) -> list[str]:
    head = f"{found.path}: " + ("keep" if found.found else "no git state found")
    out = [head]
    if not found.repository:
        out.append("  not a git repository: no status and no commits to lose")
    if found.dirty:
        out.append(
            f"  {len(found.dirty)} changed or untracked path(s): {', '.join(found.dirty[:5])}"
        )
    if found.unpushed:
        out.append(f"  {found.unpushed} commit(s) on no remote branch")
    out += [f"  borrowed through objects/info/alternates by {user}" for user in found.borrowers]
    if found.error:
        out.append(f"  git could not read it: {found.error}")
    return out


def add_parser(groups: argparse._SubParsersAction) -> None:
    check = groups.add_parser("cleanup-check")
    check.add_argument("path", nargs="+", type=Path)
    check.add_argument("--scan", action="append", type=Path, default=[])


def run(args: argparse.Namespace) -> int:
    results = [facts(path, args.scan) for path in args.path]
    for found in results:
        print("\n".join(lines(found)))
    return 1 if any(found.found for found in results) else 0
