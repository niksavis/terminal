from __future__ import annotations

import json
import os
import re
from pathlib import Path

from guard_shell import Outcome

HOOKS_DIR = Path(__file__).resolve().parent
STATE_DIR = Path(".basicly/usage/steps")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
BUG_PROMPT = re.compile(
    r"^[ \t]*(?:type|issue[ _]type)[ \t]*[:=][ \t]*bug\b|^#+[ \t]*steps to reproduce",
    re.IGNORECASE | re.MULTILINE,
)
TEST_PATH = re.compile(
    r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test_[^/]*\.py$|_test\.(?:py|go)$|\.(?:test|spec)\.[jt]sx?$"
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


def due(held: dict, edited: str) -> str | None:
    loaded = named(held, "skills")
    if TEST_PATH.search(edited.replace("\\", "/")):
        wanted = "test-discipline"
    elif held.get("bug"):
        wanted = "root-cause"
    else:
        return None
    return None if wanted in loaded | named(held, "nudged") else wanted


def before_write(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    tool_input = payload.get("tool_input")
    if path is None or not isinstance(tool_input, dict):
        return None
    edited = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    wanted = due(load(path), str(edited))
    save(path, {"edited": True, "nudged": [wanted]} if wanted else {"edited": True})
    return context("PreToolUse", [NUDGES[wanted]] if wanted else [])


def after_tool(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    tool_input = payload.get("tool_input")
    if path is None or not isinstance(tool_input, dict):
        return None
    tool = payload.get("tool_name")
    if tool == "Skill" and isinstance(tool_input.get("skill"), str):
        save(path, {"skills": [tool_input["skill"]]})
    elif tool == "Agent":
        save(path, {"agents": [str(tool_input.get("subagent_type") or "general-purpose")]})
    return None


def note_refusal(payload: dict, root: Path | None = None) -> None:
    path = state_file(payload, root)
    if path is None:
        return
    save(path, {"refusals": 1})
