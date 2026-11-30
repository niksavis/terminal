from __future__ import annotations

import json
from pathlib import Path

from orch_lessons.log import RefusedError

CONFIG = "landing.json"
KEY = "tool_repos"
BARE = "gh pr merge"
TOOL = "basicly worktree merge"
WARNING = (
    "orch decide warns: the push action for {repo} names a bare gh pr merge, but {repo} lands "
    "through its landing tool ({config} in the orch store); a gh pr merge writes no "
    "landing-verification artifact, so the tracker close refuses --landed. Name the tool "
    "instead: basicly worktree merge LANE --bead ID --delivery pr"
)
EXAMPLE = 'for example {"tool_repos": ["niksavis/basicly"]}'


def tool_repos(root: Path | None) -> frozenset[str]:
    path = root / CONFIG if root is not None else None
    if path is None or not path.is_file():
        return frozenset()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RefusedError(f"{path} is not readable JSON; {EXAMPLE}") from error
    found = value.get(KEY) if isinstance(value, dict) else None
    if not isinstance(found, list) or not all(isinstance(r, str) and r for r in found):
        raise RefusedError(f"{path} needs {KEY} as a list of repository names; {EXAMPLE}")
    return frozenset(found)


def warning(root: Path | None, item: str, repo: str, action: str) -> str | None:
    if item != "push" or BARE not in action or TOOL in action:
        return None
    return WARNING.format(repo=repo, config=CONFIG) if repo in tool_repos(root) else None
