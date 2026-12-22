from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from guard_shell import Outcome
from guard_start import FAILURES, KIT_DIR, kit

HOOKS_DIR = Path(__file__).resolve().parent
STATE_DIR = Path(".basicly/usage/steps")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
LANES = ".worktrees"
AGENT_FOLDERS = ("/scratchpad/", "/.claude/projects/")
SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
BUG_PROMPT = re.compile(
    r"^[ \t]*(?:type|issue[ _]type)[ \t]*[:=][ \t]*bug\b|^#+[ \t]*steps to reproduce",
    re.IGNORECASE | re.MULTILINE,
)
TEST_PATH = re.compile(
    r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test_[^/]*\.py$|_test\.(?:py|go)$|\.(?:test|spec)\.[jt]sx?$"
)
CLAIM_RUN = re.compile(
    r"(?:\btracker(?:/cli\.py)?\W*\s(?:claim|start)\b|\bclaim\s+\S*\.basicly/ledger)(?!\s+(?:--help|-h)\b)"
)
SHELL_TOOLS = ("Bash", "PowerShell", "REPL")
CLAIM_NOTE = (
    "basicly: the commit hook refuses a code commit without a claimed record. If this task ends in "
    "a commit and its record is not claimed yet, claim it now: {command}. Use the record that the "
    "task names; when that is not clear, ask and do not guess."
)
NUDGES = {
    "test-discipline": (
        "basicly: you are editing a test; load the test-discipline skill first "
        "(Skill tool) if you have not."
    ),
    "root-cause": (
        "basicly: this is a bug task; load the root-cause skill (Skill tool) "
        "before you name a cause or change code."
    ),
}


def state_file(payload: dict, root: Path | None = None) -> Path | None:
    session = payload.get("session_id")
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        return None
    return (root or HOOKS_DIR.parents[2]) / STATE_DIR / f"{session}.jsonl"


def load(path: Path) -> dict:
    held: dict = {}
    try:
        lines = path.read_bytes().splitlines()
    except OSError:
        return held
    for line in lines:
        try:
            delta = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        for key, value in delta.items() if isinstance(delta, dict) else ():
            fold(held, key, value)
    return held


def fold(held: dict, key: str, value: object) -> None:
    if isinstance(value, bool):
        held[key] = held.get(key) is True or value
    elif isinstance(value, int):
        prior = held.get(key)
        held[key] = (prior if type(prior) is int else 0) + value
    elif isinstance(value, list):
        raw = held.get(key)
        found = raw if isinstance(raw, list) else []
        held[key] = [*found, *(item for item in value if item not in found)]
    elif isinstance(value, dict):
        raw = held.get(key)
        inner = raw if isinstance(raw, dict) else {}
        held[key] = inner
        for name, count in value.items():
            fold(inner, str(name), count)


def save(path: Path, delta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ignore = path.parent.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    line = ("\n" + json.dumps(delta, sort_keys=True) + "\n").encode("utf-8")
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(handle, line)
    finally:
        os.close(handle)


def named(held: dict, key: str) -> set[str]:
    found = held.get(key)
    return {str(item).rsplit(":", 1)[-1] for item in found} if isinstance(found, list) else set()


def context(event: str, lines: list[str]) -> Outcome | None:
    if not lines:
        return None
    output = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(lines)}}
    return Outcome(0, json.dumps(output) + "\n", "")


def on_prompt(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    text = payload.get("prompt")
    if path is None or not isinstance(text, str) or not BUG_PROMPT.search(text):
        return None
    held = load(path)
    told = "root-cause" in named(held, "nudged") | named(held, "skills")
    save(path, {"bug": True} if told else {"bug": True, "nudged": ["root-cause"]})
    return context("UserPromptSubmit", [] if told else [NUDGES["root-cause"]])


def rounds(held: dict) -> int:
    found = held.get("rounds")
    return found if type(found) is int else 0


def homes(project: Path) -> tuple[Path, ...]:
    main = project.parent.name.removesuffix(LANES)
    if main and main != project.parent.name:
        return project.parent, project.parent.with_name(main)
    return project, project.parent / f"{project.name}{LANES}"


def is_task_file(edited: str, root: Path | None) -> bool:
    project = (root or HOOKS_DIR.parents[2]).resolve()
    plain = Path(os.path.normpath(project / edited))
    real = plain.resolve()
    if "/.basicly/ledger/" in plain.as_posix():
        return False
    if any(path.is_relative_to(home) for path in (plain, real) for home in homes(project)):
        return True
    if real.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        return False
    return not any(folder in real.as_posix() for folder in AGENT_FOLDERS)


def due(held: dict, edited: str) -> str | None:
    loaded = named(held, "skills")
    if TEST_PATH.search(edited.replace("\\", "/")):
        wanted = "test-discipline"
    elif held.get("bug"):
        wanted = "root-cause"
    else:
        return None
    return None if wanted in loaded | named(held, "nudged") else wanted


def shell_inputs(line: str) -> list[str]:
    try:
        content = json.loads(line)["message"]["content"]
        return [
            json.dumps(block["input"], ensure_ascii=False)
            for block in content
            if block["type"] == "tool_use" and block["name"] in SHELL_TOOLS
        ]
    except ValueError, LookupError, TypeError:
        return []


def ran_claim(transcript: object) -> bool:
    if not isinstance(transcript, str):
        return False
    try:
        with Path(transcript).open(encoding="utf-8", errors="replace") as lines:
            return any(
                CLAIM_RUN.search(text)
                for line in lines
                if '"tool_use"' in line and CLAIM_RUN.search(line)
                for text in shell_inputs(line)
            )
    except OSError:
        return False


def claim_note(payload: dict, root: Path | None) -> str | None:
    project = root or HOOKS_DIR.parents[2]
    vault = (project / ".basicly-tracker.toml").is_file()
    if not (vault or (project / ".basicly/ledger").is_dir()):
        return None
    if ran_claim(payload.get("transcript_path")):
        return None
    try:
        typed = kit("locate").typed_in(KIT_DIR / "cli.py", project)
    except FAILURES:
        return None
    command = f"{typed} claim .basicly/ledger RECORD"
    if (project / ".basicly/ledger/redirect").is_file():
        shown = f"`{command}`, then commit the ledger in the checkout that its redirect file names"
    else:
        shown = f"`{command}`" if vault else f"`{command} && git add .basicly/ledger`"
    return CLAIM_NOTE.format(command=shown)


def before_write(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    tool_input = payload.get("tool_input")
    if path is None or not isinstance(tool_input, dict):
        return None
    edited = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    held = load(path)
    wanted = due(held, str(edited))
    delta: dict = {"nudged": [wanted]} if wanted else {}
    lines = [NUDGES[wanted]] if wanted else []
    if is_task_file(str(edited), root):
        if not held.get("edited") and (note := claim_note(payload, root)):
            lines.append(note)
        delta["edited"] = True
        if held.get("reviewed"):
            delta["edited_after"] = {str(rounds(held)): True}
    if delta:
        save(path, delta)
    return context("PreToolUse", lines)


def after_tool(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    tool_input = payload.get("tool_input")
    if path is None or not isinstance(tool_input, dict):
        return None
    tool = payload.get("tool_name")
    if tool == "Skill" and isinstance(tool_input.get("skill"), str):
        save(path, {"skills": [tool_input["skill"]]})
    elif tool == "Agent":
        agent = str(tool_input.get("subagent_type") or "general-purpose")
        save(path, {"agents": [agent], "reviewed": agent.endswith("reviewer")})
    return None


def note_refusal(payload: dict, root: Path | None = None) -> None:
    path = state_file(payload, root)
    if path is None:
        return
    save(path, {"refusals": 1})
