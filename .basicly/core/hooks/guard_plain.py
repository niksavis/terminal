from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from guard_related import RELATED_CAP, own_test

ONE_RUN = re.compile(
    r"(?!.*\.\.)(?:cd \.?/[\w./-]* && )?"
    r"(?:uv run )?(?:python3? -m )?pytest"
    r"(?P<arguments>(?: -(?:-help|h|-version|V)|"
    r"(?: -(?:[qvsxl]+|[kmn]|n\d+|r\w+|-maxfail=\d+|-tb=\w+)| [\w./:,+][\w./:,+-]*)*))"
    r"(?: 2>&1)?(?: \| (?:head|tail)(?: -\d+| -n \d+)?)?",
    re.ASCII,
)
LONGEST = 4000
ASKS = (["--help"], ["-h"], ["--version"], ["-V"])

Changed = Callable[[], frozenset[str] | None]
Asked = Callable[[list[str], frozenset[str]], str | None]


def grown(files: set[str], changed: frozenset[str]) -> frozenset[str]:
    own = {path for path in files if own_test(path, changed)}
    single = len({Path(path).name for path in own}) == len(own)
    many = single and len(files) > RELATED_CAP and changed | own >= files
    return changed | own if many else changed


def real(path: str, folder: Path) -> bool:
    place = folder.resolve() / path
    return not path.startswith("/") and place.is_file() and place.resolve() == place


def lifted(
    command: str,
    folder: Path,
    changed_of: Changed,
    files_of: Callable[[list[str]], list[str]],
    asked: Asked,
) -> bool:
    run = ONE_RUN.fullmatch(command)
    if run is None or len(command) > LONGEST or folder.resolve() != folder.absolute():
        return False
    words = run["arguments"].split()
    if words in ASKS:
        return True
    changed, root = changed_of(), f"{folder.absolute().as_posix()}/"
    inside = [word.removeprefix(root) for word in words]
    moved = {*files_of(inside)} - {*files_of(words)}
    options = [word for word in words if word.startswith("-")]
    same = options == [word for word in inside if word.startswith("-")]
    if changed is None or not same or not moved <= changed:
        return False
    files = {path.removeprefix("./") for path in files_of(inside)}
    held = all(real(path, folder) for path in files)
    return held and not asked(inside, grown(files, changed))
