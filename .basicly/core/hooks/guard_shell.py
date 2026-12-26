from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import NamedTuple, TextIO

BLOCK_EXIT_CODE = 2
RULES = json.loads(Path(__file__).with_name("guard_rules.json").read_text(encoding="utf-8"))


class Outcome(NamedTuple):
    code: int
    out: str
    err: str


def refuse(message: str, out: str = "") -> Outcome:
    return Outcome(BLOCK_EXIT_CODE, out, message + "\n")


def write_refusal(out: str, err: str) -> int:
    for stream, text in ((sys.stderr, err), (sys.stdout, out)):
        try:
            stream.write(text)
            stream.flush()
        except AttributeError, OSError, ValueError:
            silence(stream)
    return BLOCK_EXIT_CODE


def silence(stream: TextIO) -> None:
    try:
        os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
    except AttributeError, OSError, ValueError:
        return


def combine_output(outputs: list[str]) -> str:
    nonempty = [out for out in outputs if out.strip()]
    if len(nonempty) < 2:
        return "".join(nonempty)
    merged: dict = {}
    for out in nonempty:
        value = json.loads(out)
        if not isinstance(value, dict):
            raise ValueError("agent hook response must be a JSON object")
        for key, item in value.items():
            if key == "hookSpecificOutput":
                target = merged.setdefault(key, {})
                for name, data in item.items():
                    if name == "additionalContext" and name in target:
                        target[name] += "\n" + data
                    elif name in target and target[name] != data:
                        raise ValueError(f"conflicting agent hook response: {name}")
                    else:
                        target[name] = data
            elif key == "additionalContext" and key in merged:
                merged[key] += "\n" + item
            elif key in merged and merged[key] != item:
                raise ValueError(f"conflicting agent hook response: {key}")
            else:
                merged[key] = item
    return json.dumps(merged) + "\n"


def flat(command: str) -> str:
    return command.replace("'", "").replace('"', "").replace("\\", "")


_HEREDOC = re.compile(r"<<-?\s*\\?(['\"]?)(?P<tag>[A-Za-z_][A-Za-z0-9_]*)\1")


SHELL_RUNNERS = frozenset({"bash", "sh", "zsh", "dash"})
SHELL_VALUE_FLAGS = frozenset({"-o", "+o", "-O", "+O"})
RUNNER_VALUE_FLAGS = {
    "trun": frozenset({"-d", "-a"}),
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "nice": frozenset({"-n", "--adjustment"}),
    "taskset": frozenset(),
    "nohup": frozenset(),
    "exec": frozenset({"-a"}),
    "command": frozenset(),
    "stdbuf": frozenset({"-i", "-o", "-e", "--input", "--output", "--error"}),
    "xargs": frozenset(
        {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "--max-args", "--max-procs"}
        | {"--delimiter", "--arg-file", "--max-lines", "--max-chars", "--eof"}
    ),
}
RUNNER_POSITIONALS = {
    "timeout": re.compile(r"^\d+(?:\.\d+)?[smhd]?$"),
    "taskset": re.compile(r"^(?:0x)?[0-9a-fA-F,:-]+$"),
}
UNWRAP_DEPTH = 8


def shell_runner_inner(arguments: list[str]) -> str | None:
    index = 0
    while index < len(arguments) and arguments[index][:1] in ("-", "+"):
        option = arguments[index]
        if option in SHELL_VALUE_FLAGS:
            index += 2
            continue
        if not option.startswith("--") and "c" in option[1:]:
            return arguments[index + 1] if index + 1 < len(arguments) else None
        index += 1
    return None


def runner_inner(tokens: list[str]) -> str | None:
    while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
        tokens = tokens[1:]
    name = Path(tokens[0]).name if tokens else ""
    if name in SHELL_RUNNERS:
        return shell_runner_inner(tokens[1:])
    if name not in RUNNER_VALUE_FLAGS:
        return None
    rest = tokens[1:]
    while rest:
        head = rest[0]
        if name == "env" and head in ("-S", "--split-string"):
            return " ".join(rest[1:]) or None
        if name == "env" and head.startswith("--split-string="):
            return " ".join([head.partition("=")[2], *rest[1:]])
        if head == "--":
            rest = rest[1:]
            break
        if head in RUNNER_VALUE_FLAGS[name]:
            rest = rest[2:]
        elif (head.startswith("-") and len(head) > 1) or (name == "env" and "=" in head):
            rest = rest[1:]
        else:
            break
    positional = RUNNER_POSITIONALS.get(name)
    if positional and rest and positional.match(rest[0]):
        rest = rest[1:]
    if not rest:
        return None
    return rest[0] if len(rest) == 1 else shlex.join(rest)


def split_pipeline_segments(command: str, depth: int = UNWRAP_DEPTH) -> list[str]:
    segments: list[str] = []
    for segment in raw_pipeline_segments(command):
        segments.append(segment)
        inner = runner_inner(segment_tokens(segment)) if depth > 0 else None
        if inner:
            segments.extend(split_pipeline_segments(inner, depth - 1))
    return segments


def runner_depth_exceeded(command: str, depth: int = UNWRAP_DEPTH) -> bool:
    for segment in raw_pipeline_segments(command):
        inner = runner_inner(segment_tokens(segment))
        if inner and (depth == 0 or runner_depth_exceeded(inner, depth - 1)):
            return True
    return False


def nesting_refusal(command: str | None) -> Outcome | None:
    if not command or not runner_depth_exceeded(strip_heredocs(command)):
        return None
    return refuse(
        f"runner-nesting: refusing a command nested in more than {UNWRAP_DEPTH} runners "
        "(trun, bash -c, env, timeout and the like): the guards cannot see it. "
        "Run the inner command with fewer wrappers."
    )


def raw_pipeline_segments(command: str) -> list[str]:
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
