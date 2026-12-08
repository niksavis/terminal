from __future__ import annotations

from pathlib import Path

WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})


def is_repository(folder: Path) -> bool:
    marker = folder / ".git"
    if marker.is_dir():
        return (marker / "HEAD").is_file()
    if marker.is_file():
        try:
            return marker.read_text(encoding="utf-8", errors="replace").startswith("gitdir:")
        except OSError:
            return False
    return False


def repository(path: Path) -> Path | None:
    for folder in (path, *path.parents):
        if is_repository(folder):
            return folder
    return None


def housed(folder: Path) -> Path | None:
    project = repository(folder)
    if project is None or repository(project.parent) is None:
        return None
    return project
