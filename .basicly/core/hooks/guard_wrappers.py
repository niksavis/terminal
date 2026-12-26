from __future__ import annotations

import re

from guard_shell import runner_inner

UNKNOWN = "$()"
EVALUATORS = frozenset({"eval", "iex", "invoke-expression"})
POWERSHELLS = frozenset({"powershell", "pwsh"})
FINDERS = frozenset({"find", "fd", "fdfind"})
EXECUTES = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"})
PREFIXES = {
    "sudo": frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "-r", "-t"}),
    "time": frozenset({"-f", "-o"}),
    "setsid": frozenset[str](),
}
REPEATERS = {
    "watch": frozenset({"-n", "--interval"}),
    "parallel": frozenset({"-j", "--jobs", "-N", "-n", "-a", "--colsep", "--delay", "--joblog"}),
}

PYTHON = re.compile(r"(?:python|pypy)[\d.]*|py")
RUN_VALUE_FLAGS = frozenset({
    *("-p", "-w", "-c", "--with", "--from", "--python", "--group", "--extra", "--project"),
    *("--directory", "--package", "--env-file", "--index", "--with-requirements", "--rcfile"),
    *("--with-editable", "--only-group", "--no-group", "--call", "--source"),
})
LAUNCHERS = {
    **dict.fromkeys(("uv", "poetry", "pipenv", "pdm", "hatch", "rye", "coverage"), ("run",)),
    **dict.fromkeys(("npm", "pnpm", "yarn"), ("exec", "x", "dlx")),
    **dict.fromkeys(("uvx", "npx", "bunx"), ()),
}


def name_of(word: str) -> str:
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def after_flags(words: list[str], with_value: frozenset[str]) -> list[str]:
    at = 1
    while at < len(words) and words[at].startswith("-"):
        at += 2 if words[at] in with_value else 1
    return words[at:]


REPEATING = frozenset({"xargs", *REPEATERS, *FINDERS})
FOLDER_FLAGS = {"uv": ("--directory",), "env": ("-C", "--chdir")}


def script_of(words: list[str]) -> str:
    for last, word in zip(["", *words[1:]], words[1:], strict=False):
        if not word.startswith(("-", "+")) and not re.fullmatch(r"[-+][a-z]*o", last):
            return word
    return ""


def marked(words: list[str]) -> list[str]:
    for index, word in enumerate(words):
        mark = ""
        if word == "-I":
            mark = "".join(words[index + 1 : index + 2])
        elif word.startswith("-I"):
            mark = word[2:]
        elif word.startswith("--replace") or word == "-i":
            mark = word.partition("=")[2] or "{}"
        if mark:
            rest = [later.replace(mark, UNKNOWN) for later in words[index + 1 :]]
            return [*words[: index + 1], *rest]
    return words


def executed(words: list[str]) -> list[list[str]]:
    found: list[list[str]] = []
    held: list[str] | None = None
    for word in words[1:]:
        if held is None:
            held = [] if word in EXECUTES else None
        elif word in {";", "+"}:
            found.append(held)
            held = None
        else:
            held.append(word.replace("{}", UNKNOWN))
    return [*found, held] if held else found


def launched(words: list[str]) -> list[str]:
    verbs = LAUNCHERS[name_of(words[0])]
    rest = [words[0], *after_flags(words, RUN_VALUE_FLAGS)] if verbs else words
    if rest[1:3] == ["tool", "run"]:
        rest = rest[1:]
    elif verbs and rest[1:2] != [verb for verb in rest[1:2] if verb in verbs]:
        return []
    rest = rest[1:] if verbs else rest
    at = 1
    while at < len(rest) and rest[at].startswith("-"):
        if rest[at] in {"-m", "--module"}:
            return ["python", "-m", *rest[at + 1 :]]
        at += 2 if rest[at] in RUN_VALUE_FLAGS else 1
    rest = rest[at - 1 :]
    script = rest[1:2] and rest[1].endswith(".py")
    return ["python", *rest[1:]] if script else rest[1:]


def folder_of(words: list[str]) -> str:
    flags = FOLDER_FLAGS.get(name_of(words[0]), ())
    for word, after in zip(words[1:], [*words[2:], ""], strict=False):
        flag, equals, value = word.partition("=")
        if flag in flags:
            return value if equals else after
    return ""


def unwrapped(words: list[str]) -> list[list[str] | str]:
    name = name_of(words[0])
    if name in LAUNCHERS or name in PREFIXES:
        return [launched(words) if name in LAUNCHERS else after_flags(words, PREFIXES[name])]
    if name in EVALUATORS or name == "trap":
        return [" ".join(words[1:2] if name == "trap" else words[1:])]
    if name in REPEATERS:
        rest = after_flags(words, REPEATERS[name])
        ends = [index for index, word in enumerate(rest) if word.startswith(":::")]
        return [" ".join(rest[: ends[0]] if ends else rest).replace("{}", UNKNOWN)]
    if name in FINDERS:
        return list(executed(words))
    if name in POWERSHELLS:
        starts = [index for index, word in enumerate(words) if word.lower().startswith("-c")]
        return [" ".join(words[starts[0] + 1 :])] if starts else []
    asks = name == "command" and words[1:2] in (["-v"], ["-V"])
    inner = None if asks else runner_inner(marked(words) if name == "xargs" else words)
    return [inner] if inner else []
