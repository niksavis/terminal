from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

from guard_shell import (
    SHELL_RUNNERS,
    SHELL_VALUE_FLAGS,
    Outcome,
    flat,
    raw_pipeline_segments,
    refuse,
    runner_inner,
    segment_tokens,
    shell_command,
    strip_heredocs,
)

ON_LINUX = sys.platform == "linux"
EN_DASH = chr(8211)
POWERSHELLS = frozenset({"powershell", "pwsh"})
PROGRAMS = POWERSHELLS | {"cmd"}
SCRIPT_MAX = 256 * 1024
DEPTH = 4
SETTING = "refuse_every_start"
BEFORE = frozenset(
    {"sudo", "time", "setsid", "eval", "!", "{", "(", "if", "then", "else", "elif"}
    | {"do", "while", "until"}
)
ASSIGNED = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
VARIABLE = re.compile(r"^\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?$")
FUNCTION = re.compile(r"^[\w-]+\(\)$")
SUDO_VALUES = frozenset({"-u", "-g", "-h", "-p", "-C", "-T", "-D", "-R"})
LOOKUP = re.compile(
    r"\$\(\s*(?:command\s+-v|which|type\s+-P)\s+([^)\s]+)\s*(?:2>\s*/dev/null\s*)?\)"
)
WINDOWS_PATH = re.compile(r"\$\(\s*wslpath\s+(?:-\w+\s+)*([^)]*)\)")
REDIRECT = re.compile(r"^(?:\d*|&)>>?(?P<to>.*)$|^<<.*$", re.DOTALL)
VALUED = (
    "configurationfile",
    "configurationname",
    "custompipename",
    "executionpolicy",
    "inputformat",
    "outputformat",
    "psconsolefile",
    "settingsfile",
    "version",
    "windowstyle",
    "workingdirectory",
)
VALUED_SHORT = frozenset({"ep", "if", "of", "wd"})
COULD_FIRE = re.compile(
    r"(?:powershell|pwsh|cmd)\.exe|\.sh\b|(?:^|[\s;&|(])(?:bash|sh|zsh|dash|source|\.)\s|/",
    re.IGNORECASE,
)
HEREDOC = re.compile(r"<<-?\s*\\?(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
HEREDOC_TARGET = re.compile(r"(?:>\|?|\btee\s+(?:-a\s+)?)\s*['\"]?([^\s'\"<>|;&]+)")
SHEBANG = re.compile(r"^#!.*\b(?:bash|sh|zsh|dash)\b")
SCRIPT_END = r"\.(?:ps1|bat|cmd|vbs|wsf|hta)\b"
RUNS_SCRIPT = re.compile(
    r"(?:^|[;|&{]|\bcall\s|\bstart\s(?:\s*\"[^\"]*\"\s)?(?:\s*/\w+\s)*|\s-filepath\s"
    r"|(?:powershell|pwsh)(?:\.exe)?['\"]?\s(?:[^;|&]*\s)?-f(?:ile)?\s)\s*(?:\.\s+)?"
    r"(?:'[^']+|\"[^\"]+|[^\s'\";|&(){}]+)" + SCRIPT_END,
    re.IGNORECASE,
)
LOOSE_POLICY = re.compile(
    r"(?:[-/](?:ep|ex[a-z]*)[\s:=]+|\bset-executionpolicy\s(?:.*\s)?)"
    r"['\"]?(?:bypass|unrestricted)\b",
    re.IGNORECASE,
)
ENCODED = re.compile(
    r"\s[-/](?:ec?|enc?|enco|encode?|encoded[a-z]*)[\s:=]+['\"]?[A-Za-z0-9+/=]{16,}", re.IGNORECASE
)
HIDDEN = re.compile(r"\s[-/]w(?:i[a-z]*)?[\s:=]+['\"]?hidden\b", re.IGNORECASE)
ENDS_AS_SCRIPT = re.compile(
    r"^(?:(?:[A-Za-z]:|[\\/.%~]|\$[\w:{}]+[\\/])[^;|&<>\"']*|\S+)" + SCRIPT_END + r"$",
    re.IGNORECASE,
)
POLICY = "an execution policy of Bypass or Unrestricted"
CODED = "an encoded command"
UNSEEN = "a hidden window"
SCRIPT = "a script file"
ADVICE = (
    "a virus scanner reads such a start as malware and can stop the whole machine of the "
    "person. Do not start it from WSL. Ask the person to run it on Windows, or use a Windows "
    "CI job if the project has one."
)


class Place(NamedTuple):
    cwd: Path
    heredocs: dict[str, str]
    names: dict[str, str]
    seen: set[str]


def _program(part: str) -> str:
    name = PureWindowsPath(part).name.lower()
    stem = name.removesuffix(".exe")
    return stem if name.endswith(".exe") and stem in PROGRAMS else ""


def _command_text(text: str) -> str:
    spaced = f" {text}"
    if LOOSE_POLICY.search(spaced):
        return POLICY
    if ENCODED.search(spaced):
        return CODED
    if HIDDEN.search(spaced):
        return UNSEEN
    return SCRIPT if RUNS_SCRIPT.search(text) else ""


def _flag(name: str, value: str) -> str:
    loose = value.lower() in ("bypass", "unrestricted")
    if loose and (name == "ep" or (len(name) > 1 and "executionpolicy".startswith(name))):
        return POLICY
    if name in ("ec", "ea") or "encodedcommand".startswith(name) or name.startswith("encodeda"):
        return CODED
    if "windowstyle".startswith(name) and value.lower() in ("hidden", "hidde", "hidd", "hid", "1"):
        return UNSEEN
    return SCRIPT if "file".startswith(name) else ""


def _run_text(words: list[str]) -> str:
    if words and (words[0] == "-" or ENDS_AS_SCRIPT.match(words[0])):
        return SCRIPT
    return _command_text(" ".join(words))


def _powershell(arguments: list[str]) -> str:
    rest = arguments
    while rest:
        part, rest = rest[0], rest[1:]
        if part[:1] not in ("-", "/") or part == "-" or "/" in part[1:]:
            return _run_text([part, *rest])
        name, _mark, value = part.lstrip("-/").lower().partition(":")
        if name and "command".startswith(name):
            return _run_text(rest)
        if found := _flag(name, value or (rest[0] if rest else "")):
            return found
        valued = name in VALUED_SHORT or any(long.startswith(name) for long in VALUED)
        if name and valued and not value:
            rest = rest[1:]
    return ""


def _reason(program: str, arguments: list[str]) -> str:
    plain: list[str] = []
    skip = False
    for index, part in enumerate(arguments):
        if skip:
            skip = False
        elif part.startswith("<") and not part.startswith("<<"):
            source = part[1:] or next(iter(arguments[index + 1 :]), "")
            if source != "/dev/null":
                return SCRIPT
            skip = part == "<"
        elif moved := REDIRECT.match(part):
            skip = moved["to"] == ""
        else:
            plain.append(part.replace(EN_DASH, "-"))
    if program in POWERSHELLS:
        return _powershell(plain)
    while plain and re.fullmatch(r"//?[a-zA-Z](?::\w+)?", plain[0]):
        plain = plain[1:]
    return _run_text(plain)


def _path(text: str, cwd: Path) -> Path:
    try:
        return cwd / Path(text).expanduser()
    except RuntimeError:
        return cwd / text


def _script_text(name: str, place: Place, *, named_shell: bool) -> str:
    if name in place.heredocs:
        return place.heredocs[name]
    path = _path(name, place.cwd)
    if str(path) in place.seen:
        return ""
    place.seen.add(str(path))
    try:
        if not path.is_file() or path.stat().st_size > SCRIPT_MAX:
            return ""
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError, ValueError:
        return ""
    return text if named_shell or name.endswith(".sh") or SHEBANG.match(text) else ""


def _heredocs(command: str) -> dict[str, str]:
    found: dict[str, str] = {}
    lines = iter(command.split("\n"))
    for line in lines:
        mark = HEREDOC.search(line)
        if not mark:
            continue
        body: list[str] = []
        for inner in lines:
            if inner.strip() == mark[2]:
                break
            body.append(inner)
        for target in HEREDOC_TARGET.findall(HEREDOC.sub("", line)):
            found[target] = "\n".join(body)
        for segment in raw_pipeline_segments(HEREDOC.sub("", line)):
            words = segment_tokens(segment)
            if words and Path(words[0]).name in SHELL_RUNNERS and not _script_of(words)[0]:
                found["<<"] = "\n".join([found.get("<<", ""), *body])
    return found


def _plain_lines(command: str) -> str:
    text = strip_heredocs(command).replace("\\\n", " ")
    out: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and quote != "'":
            out.append(text[index : index + 2])
            index += 2
            continue
        if char == "#" and not quote and (not out or out[-1][-1] in " \t\n;|&("):
            end = text.find("\n", index)
            index = len(text) if end < 0 else end
            continue
        if char in "'\"" and quote in ("", char):
            quote = "" if quote else char
        out.append(char)
        index += 1
    return WINDOWS_PATH.sub(r"\1", LOOKUP.sub(r"\1", "".join(out)))


def _commands(segment: str) -> Iterator[list[str]]:
    words: list[str] = []
    for part in segment_tokens(segment):
        if part == "&":
            yield words
            words = []
        else:
            words.append(part)
    yield words


def _head(words: list[str], names: dict[str, str]) -> list[str]:
    while words:
        assigned = ASSIGNED.match(words[0])
        if assigned:
            names[assigned[1]] = assigned[2]
        elif words[0] == "sudo":
            while len(words) > 1 and words[1].startswith("-"):
                words = words[2 if words[1] in SUDO_VALUES else 1 :]
        elif words[0] == "function":
            words = words[1:]
        elif words[0] not in BEFORE and not FUNCTION.match(words[0]):
            break
        words = words[1:]
    if not words:
        return []
    first = words[0].lstrip("({")
    held = VARIABLE.match(first)
    if held and held[1] in names:
        return [*segment_tokens(names[held[1]]), *words[1:]]
    return [first, *words[1:]]


def _script_of(words: list[str]) -> tuple[str, bool]:
    if Path(words[0]).name in SHELL_RUNNERS or words[0] in ("source", "."):
        values = {i + 1 for i, word in enumerate(words) if word in SHELL_VALUE_FLAGS}
        files = [
            word
            for i, word in enumerate(words)
            if i and i not in values and word[:1] not in ("-", "+", "<", ">")
        ]
        return (files[0], True) if files else ("", False)
    return (words[0], False) if "/" in words[0] else ("", False)


def starts(command: str, place: Place, depth: int = DEPTH) -> Iterator[tuple[str, str]]:
    if depth == 0:
        return
    place = place._replace(heredocs={**place.heredocs, **_heredocs(command)})
    if body := place.heredocs.pop("<<", ""):
        yield from starts(body, place, depth - 1)
    for segment in raw_pipeline_segments(_plain_lines(command)):
        for raw in _commands(segment):
            words = _head(raw, place.names)
            if not words:
                continue
            if words[0] == "command" and words[1:2] in (["-v"], ["-V"]):
                continue
            if words[0] == "cd" and len(words) > 1:
                place = place._replace(cwd=_path(words[1], place.cwd))
            elif program := _program(words[0]):
                yield program, _reason(program, words[1:])
            elif inner := runner_inner(words):
                yield from starts(inner, place, depth - 1)
            else:
                name, named_shell = _script_of(words)
                text = _script_text(name, place, named_shell=named_shell) if name else ""
                if text:
                    yield from starts(text, place, depth - 1)


def _root(cwd: Path) -> Path | None:
    for folder in (cwd, *cwd.parents):
        if (folder / "basicly.toml").is_file() or (folder / "basicly.d").is_dir():
            return folder
    return None


def refuses_every_start(cwd: Path) -> bool:
    root = _root(cwd.absolute())
    if root is None:
        return False
    found = False
    for path in (
        root / "basicly.toml",
        *sorted((root / "basicly.d").glob("*.toml")),
        root / "basicly.local.toml",
    ):
        if path.is_file():
            hooks = tomllib.loads(path.read_text(encoding="utf-8")).get("hooks", {})
            found = hooks.get("windows-programs", {}).get(SETTING, found)
            if not isinstance(found, bool):
                raise ValueError(f"hooks.windows-programs.{SETTING} must be true or false")
    return found


def windows_could_fire(payload: dict) -> bool:
    return ON_LINUX and bool(COULD_FIRE.search(flat(shell_command(payload))))


def windows_guard(payload: dict) -> Outcome | None:
    cwd = Path(str(payload.get("cwd") or "."))
    found = list(starts(shell_command(payload), Place(cwd, {}, {}, set())))
    for program, reason in found:
        if reason:
            return refuse(f"windows-program-guard: refusing {program}.exe with {reason}: {ADVICE}")
    if found and refuses_every_start(cwd):
        return refuse(
            f"windows-program-guard: refusing {found[0][0]}.exe: this project refuses every start "
            f"of powershell.exe, pwsh.exe and cmd.exe ([hooks.windows-programs] {SETTING} in "
            f"basicly.toml), because {ADVICE}"
        )
    return None
