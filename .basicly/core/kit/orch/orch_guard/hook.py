from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

ROLE = "orchestrator"
WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
BLOCK = 2
HOOKS_PATH = re.compile(r"core\.hookspath", re.IGNORECASE)
HOOKS_REFUSAL = (
    "orchestrator hook guard: this command sets core.hooksPath, which turns the hooks off "
    "or sends them elsewhere. Run the same command without the core.hooksPath setting; "
    "a read-only git command needs no hook change."
)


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


TRACKER_WRITES = frozenset({"comment", "create", "claim", "close", "update"})
FOLDER_FLAGS = frozenset({"-C", "--directory", "--project"})


def _tracker_write(words: list[str]) -> bool:
    for at, word in enumerate(words[:-1]):
        verb = words[at + 1]
        if verb in TRACKER_WRITES and (word == "tracker" or word.endswith("tracker/cli.py")):
            return True
    return False


def _folders(words: list[str], cwd: Path) -> list[Path]:
    found, here = [], cwd
    for at, word in enumerate(words):
        following = words[at + 1] if at + 1 < len(words) else ""
        if word == "cd" and following:
            here = here / following
            found.append(here)
        elif word in FOLDER_FLAGS and following:
            found.append(here / following)
        elif word.endswith(".basicly/ledger"):
            found.append(here / word)
    return [cwd, *found]


def tracker_refusal(event: dict[str, object]) -> str | None:
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    cwd = event.get("cwd")
    if not isinstance(command, str) or not cwd:
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    if not _tracker_write(words):
        return None
    for folder in _folders(words, Path(str(cwd))):
        project = housed(folder.resolve())
        if project is not None:
            return (
                f"orchestrator tracker guard: this tracker write lands in the project {project}. "
                "The orchestrator does not write a project's tracker. Send the exact comment or "
                "change to that project's session; a read (show, list, ready) needs no change."
            )
    return None


def target(event: dict[str, object]) -> Path | None:
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    return Path(str(raw)) if raw else None


def hooks_refusal(event: dict[str, object]) -> str | None:
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if isinstance(command, str) and HOOKS_PATH.search(command):
        return HOOKS_REFUSAL
    return None


def refusal(event: dict[str, object]) -> str | None:
    if event.get("agent_type") != ROLE or event.get("agent_id"):
        return None
    if event.get("tool_name") == "Bash":
        return hooks_refusal(event) or tracker_refusal(event)
    if event.get("tool_name") not in WRITE_TOOLS:
        return None
    path, cwd = target(event), event.get("cwd")
    if path is None or not cwd:
        return None
    home = repository(Path(str(cwd)))
    owner = repository(path.parent)
    if owner is None or home is None or (owner == home and housed(owner) is None):
        return None
    where = f"the workspace {home}" if owner != home else "the workspace that houses it"
    return (
        f"orchestrator write guard: {path} belongs to the project repository {owner}, "
        f"not to {where}. The orchestrator does not implement. Send the exact "
        "change to that project's session instead."
    )


def main() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    message = refusal(event)
    if message is None:
        return 0
    print(message, file=sys.stderr)
    return BLOCK


if __name__ == "__main__":
    raise SystemExit(main())
