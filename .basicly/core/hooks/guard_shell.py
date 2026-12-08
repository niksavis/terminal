from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import NamedTuple

BLOCK_EXIT_CODE = 2
RULES = json.loads(Path(__file__).with_name("guard_rules.json").read_text(encoding="utf-8"))


class Outcome(NamedTuple):
    code: int
    out: str
    err: str


def refuse(message: str, out: str = "") -> Outcome:
    return Outcome(BLOCK_EXIT_CODE, out, message + "\n")


def flat(command: str) -> str:
    return command.replace("'", "").replace('"', "").replace("\\", "")


_HEREDOC = re.compile(r"<<-?\s*\\?(['\"]?)(?P<tag>[A-Za-z_][A-Za-z0-9_]*)\1")


def split_pipeline_segments(command: str) -> list[str]:
    segments: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == "\\" and quote != "'" and i + 1 < n:
            buf.append(ch)
            buf.append(command[i + 1])
            i += 2
            continue
        if quote != "'" and (command[i : i + 2] == "$(" or ch == "`"):
            segments.append("".join(buf))
            buf = []
            i += 2 if ch == "$" else 1
            continue
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if command[i : i + 2] in ("||", "&&"):
            segments.append("".join(buf))
            buf = []
            i += 2
            continue
        if ch in (";", "|", "\n"):
            segments.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    segments.append("".join(buf))
    return segments


def strip_heredocs(command: str) -> str:
    out: list[str] = []
    terminator: str | None = None
    for line in command.split("\n"):
        if terminator is not None:
            if line.strip() == terminator:
                terminator = None
            continue
        match = _HEREDOC.search(line)
        if match:
            terminator = match.group("tag")
        out.append(line)
    return "\n".join(out)


def segment_tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def shell_words(command: str) -> list[str]:
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    return list(lexer)


def shell_command(payload: dict) -> str:
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if str(tool).lower() not in {"bash", "shell"}:
        return ""
    args = payload.get("tool_input") or payload.get("toolArgs") or {}
    command = args.get("command") if isinstance(args, dict) else None
    return command if isinstance(command, str) else ""


SHELL_SEPARATORS = frozenset({";", "&&", "||", "|", "&", "\n", "(", ")"})


def loose_command(payload: dict) -> str:
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if str(tool).lower() not in {"bash", "shell"}:
        return ""
    args = payload.get("tool_input") or payload.get("toolArgs") or {}
    return (args.get("command") or "") if isinstance(args, dict) else ""


def tool_arguments(payload: dict) -> object:
    held = payload.get("tool_input", payload.get("toolArgs"))
    if isinstance(held, str):
        try:
            return json.loads(held)
        except ValueError:
            return None
    return held


def deny_json(payload: dict, reason: str) -> str:
    if "toolName" not in payload:
        return ""
    return json.dumps({"permissionDecision": "deny", "permissionDecisionReason": reason}) + "\n"
