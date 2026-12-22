from __future__ import annotations

import json
import re
import shlex
import sys
import tomllib
from pathlib import Path

from orch_guard.places import WRITE_TOOLS, housed, repository

ROLE = "orchestrator"
BLOCK = 2
HOOKS_PATH = re.compile(r"core\.hookspath", re.IGNORECASE)
HOOKS_REFUSAL = (
    "orchestrator hook guard: this command sets core.hooksPath, which turns the hooks off "
    "or sends them elsewhere. Run the same command without the core.hooksPath setting; "
    "a read-only git command needs no hook change."
)


TRACKER_WRITES = frozenset({
    "assign",
    "child",
    "claim",
    "close",
    "comment",
    "confirm",
    "create",
    "dep",
    "finish",
    "mark-ready",
    "review",
    "start",
    "unassign",
    "update",
})
SUBSTITUTION = re.compile(r"\$[({]|`|[<>]\(")
FLATTEN = re.compile(r"\$\(|`|[<>]\(|\)|[\"']")
TRACKER_CONFIG = ".basicly-tracker.toml"
_WORD = r"(?:[A-Za-z0-9._/=:@,+-]+|'[^'$`\n\\]*'|\"[^\"$`\n\\]*\")"
STRICT = re.compile(
    rf"[ \t]*(?:cd[ \t]+[A-Za-z0-9._/-]+[ \t]*&&[ \t]*)?{_WORD}(?:[ \t]+{_WORD})*[ \t]*"
)
FOLDER_FLAGS = frozenset({"-C", "-D", "--directory", "--chdir", "--cwd", "--wd"})
UV_VALUE_FLAGS = frozenset({"--directory", "--project", "--python"})
UV_FLAGS = frozenset({"--no-project", "--frozen", "--locked", "--offline", "--quiet", "-q"})
PYTHON = re.compile(r"python(?:3(?:\.\d+)?)?")
PUNCTUATION = frozenset("();<>|&")
GROUPING = frozenset({"(", ")", "|", "||", "&", "|&"})
UNFOLLOWABLE = frozenset("$`*?[{")
DIRECTORY_COMMANDS = frozenset({"cd", "pushd", "popd"})


def _tracker_write(words: list[str]) -> bool:
    for at, word in enumerate(words[:-1]):
        verb = words[at + 1]
        if word == "tracker" and verb == "write":
            return True
        if verb in TRACKER_WRITES and (word == "tracker" or word.endswith("tracker/cli.py")):
            return True
    return False


def _vault_given(segment: list[str]) -> str | None:
    for at, word in enumerate(segment):
        if word == "--vault":
            return segment[at + 1] if at + 1 < len(segment) else ""
        if word.startswith("--vault="):
            return word[len("--vault=") :]
    return None


def _own_vault(folder: Path) -> str | None:
    for place in (folder, *folder.parents):
        config = place / TRACKER_CONFIG
        if config.is_file():
            try:
                found = tomllib.loads(config.read_text(encoding="utf-8")).get("vault")
            except OSError, ValueError:
                return None
            return found if isinstance(found, str) else None
    return None


def _words(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:
        return command.split()


def _segments(words: list[str]) -> list[tuple[str, list[str], str]]:
    found: list[tuple[str, list[str], str]] = []
    before, current = "", []
    for word in words:
        if word and set(word) <= PUNCTUATION:
            found.append((before, current, word))
            before, current = word, []
        else:
            current.append(word)
    found.append((before, current, ""))
    return found


def _plain(word: str) -> bool:
    return bool(word) and not word.startswith(("-", "~")) and not set(word) & UNFOLLOWABLE


def _followable(target: str) -> bool:
    parts = Path(target).parts
    if not _plain(target) or not parts or parts[0] not in {"/", ".", ".."}:
        return False
    named = [part for part in parts[1:] if part != ".."]
    return ".." not in parts[parts.index(named[0]) :] if named else True


def _option(segment: list[str], at: int) -> str | None:
    word = segment[at]
    for flag in FOLDER_FLAGS:
        if word == flag and at + 1 < len(segment):
            return segment[at + 1]
        glued = flag + "=" if flag.startswith("--") else flag
        if word.startswith(glued) and len(word) > len(glued):
            return word[len(glued) :]
    return None


def _command_at(segment: list[str], at: int) -> bool:
    rest = segment[at:]
    if rest[:2] == ["basicly", "tracker"]:
        return True
    return len(rest) > 1 and bool(PYTHON.fullmatch(rest[0])) and rest[1].endswith("tracker/cli.py")


def _direct(segment: list[str]) -> bool:
    if segment[:2] != ["uv", "run"]:
        return _command_at(segment, 0)
    at = 2
    while at < len(segment):
        word = segment[at]
        if word in UV_VALUE_FLAGS:
            at += 2
        elif word in UV_FLAGS or any(word.startswith(flag + "=") for flag in UV_VALUE_FLAGS):
            at += 1
        else:
            break
    return _command_at(segment, at)


def _write_folder(segment: list[str], here: Path) -> tuple[Path, bool]:
    folder, plain = here, True
    for at, word in enumerate(segment):
        if word == "tracker" or word.endswith("tracker/cli.py"):
            if word.endswith("tracker/cli.py") and at + 2 < len(segment):
                ledger = segment[at + 2]
                folder, plain = folder / ledger, plain and _plain(ledger)
            break
        option = _option(segment, at)
        if option is not None:
            folder, plain = folder / option, plain and _plain(option)
    return folder, plain


def _targets(words: list[str], cwd: Path, followed: bool, foreign: list[str]) -> list[Path]:
    found: list[Path] = []
    moves: list[Path] = []
    here = cwd
    if any(word in GROUPING or "`" in word for word in words):
        followed = False
    for before, segment, after in _segments(words):
        head = segment[0] if segment else ""
        for at, word in enumerate(segment[1:], start=1):
            if word in DIRECTORY_COMMANDS:
                followed = False
                if at + 1 < len(segment):
                    moves.append(here / segment[at + 1])
        if head in DIRECTORY_COMMANDS:
            target = segment[1] if len(segment) == 2 else ""
            folder = here / target
            if (
                head != "cd"
                or not _followable(target)
                or before not in {"", "&&"}
                or after != "&&"
                or not folder.is_dir()
            ):
                followed = False
            here = folder
            moves.append(folder)
        elif _tracker_write(segment):
            folder, plain = _write_folder(segment, here)
            followed = followed and plain
            if not _direct(segment) or before not in {"", "&&"}:
                followed = False
                moves += [here / word for word in segment if (here / word).is_dir()]
            vault = _vault_given(segment)
            if vault is not None:
                followed = False
                if vault != _own_vault(folder.resolve()):
                    foreign.append(vault)
            found.append(folder)
    return found if followed else [cwd, *moves, *found]


def tracker_refusal(event: dict[str, object]) -> str | None:
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    cwd = event.get("cwd")
    if not isinstance(command, str) or not cwd:
        return None
    hidden = SUBSTITUTION.search(command) is not None
    words = _words(FLATTEN.sub(" ; ", command) if hidden else command)
    if not _tracker_write(words):
        return None
    here = Path(str(cwd))
    foreign: list[str] = []
    strict = not hidden and STRICT.fullmatch(command) is not None
    targets = _targets(words, here, strict, foreign)
    if not strict:
        bases = [here, *targets]
        targets += [base / word for base in bases for word in words if (base / word).is_dir()]
    if foreign:
        return (
            f"orchestrator tracker guard: this tracker write names --vault {foreign[0]}, which "
            "is not the vault of the folder it runs in. The orchestrator writes only its own "
            "vault. Send the exact comment or change to the session of that vault's project."
        )
    for folder in targets:
        project = housed(folder.resolve())
        if project is None:
            continue
        message = (
            f"orchestrator tracker guard: this tracker write lands in the project {project}. "
            "The orchestrator does not write a project's tracker. Send the exact comment or "
            "change to that project's session; a read (show, list, ready) needs no change."
        )
        if housed(here.resolve()) == project:
            message += (
                f" The session cwd is {here}, inside that project; run "
                f"`cd {repository(project.parent)}` to reset it to the workspace."
            )
        return message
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
