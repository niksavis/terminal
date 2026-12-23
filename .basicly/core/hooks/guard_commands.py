from __future__ import annotations

import re
from pathlib import Path

from guard_shell import (
    SHELL_SEPARATORS,
    Outcome,
    flat,
    loose_command,
    refuse,
    shell_command,
    shell_words,
    split_pipeline_segments,
    strip_heredocs,
)

PK_KILLERS = frozenset({"pkill", "pgrep"})
PK_PREFIXES = frozenset({"sudo", "exec", "xargs", "command", "nohup"})
PK_ADVICE = (
    "the pattern is also in the command line of the shell that runs this command, so "
    "it matches that shell and kills it (Exit code 144). Use one of:\n"
    "  pkill -f '[m]argin'      # a bracket class does not match its own text\n"
    "  kill <pid>               # take the PID from pgrep -a '[m]argin' or a pid file"
)
PG_ADVICE = (
    "the pattern is also in the command line of the shell that runs this command, so "
    "pgrep can list that shell too. It then ends with exit 0 when nothing else matches, and "
    "a loop that waits for no match never ends. Use one of:\n"
    "  pgrep -af '[m]argin'     # a bracket class does not match its own text\n"
    "  kill -0 <pid>            # exit 0 while your process with this PID runs"
)


def pk_matches_full_line(options: list[str]) -> bool:
    for option in options:
        if option == "--full":
            return True
        if option.startswith("-") and not option.startswith("--") and "f" in option[1:]:
            return True
    return False


def pk_in_command_position(tokens: list[str], index: int) -> bool:
    before = index - 1
    while before >= 0 and tokens[before] in PK_PREFIXES:
        before -= 1
    return before < 0 or tokens[before] in SHELL_SEPARATORS


def pk_self_matching(command: str) -> tuple[str, ...]:
    try:
        tokens = shell_words(command)
    except ValueError:
        return ()
    found: list[str] = []
    index = 0
    while index < len(tokens):
        name = tokens[index].rsplit("/", maxsplit=1)[-1]
        if name not in PK_KILLERS or not pk_in_command_position(tokens, index):
            index += 1
            continue
        end = index + 1
        while end < len(tokens) and tokens[end] not in SHELL_SEPARATORS:
            end += 1
        arguments = tokens[index + 1 : end]
        options = [token for token in arguments if token.startswith("-")]
        patterns = [token for token in arguments if not token.startswith("-")]
        if pk_matches_full_line(options) and patterns and "[" not in patterns[-1]:
            found.append(f"{name} -f {patterns[-1]}")
        index = end
    return tuple(found)


def pkill_self_match(payload: dict) -> Outcome | None:
    command = shell_command(payload)
    if not command:
        return None
    found = pk_self_matching(command)
    if not found:
        return None
    subject = ", ".join(f"`{item}`" for item in found)
    advice = PK_ADVICE if any(item.startswith("pkill") for item in found) else PG_ADVICE
    return refuse(f"pkill-self-match: refusing {subject}: {advice}")


LH_PREFIXES = frozenset({"sudo", "exec", "command", "nohup", "npx", "env"})
LH_NAMES = frozenset({"lefthook", "lefthook.exe"})
LH_CONFIG = Path(".basicly") / "lefthook.yml"
LH_ADVICE = (
    "in a basicly checkout a lefthook run without --no-auto-install, and every lefthook "
    "install, rewrites the git hooks that every worktree shares, so the next commit-msg "
    "gets no message file. Use one of:\n"
    "  python3 .basicly/core/hooks/HOOK.py FILE   # one check, as the hook runs it\n"
    "  git commit                                # every hook, through basicly's launcher\n"
    "  uv run basicly hooks-build                # reinstall basicly's hooks"
)


def lh_basicly_checkout(cwd: str) -> bool:
    start = Path(cwd)
    return any((folder / LH_CONFIG).is_file() for folder in (start, *start.parents))


def lh_in_command_position(tokens: list[str], index: int) -> bool:
    before = index - 1
    while before >= 0 and (tokens[before] in LH_PREFIXES or "=" in tokens[before]):
        before -= 1
    return before < 0 or tokens[before] in SHELL_SEPARATORS


def lh_rewriting(command: str) -> tuple[str, ...]:
    try:
        tokens = shell_words(command)
    except ValueError:
        return ()
    found: list[str] = []
    index = 0
    while index < len(tokens):
        name = tokens[index].rsplit("/", maxsplit=1)[-1]
        if name not in LH_NAMES or not lh_in_command_position(tokens, index):
            index += 1
            continue
        end = index + 1
        while end < len(tokens) and tokens[end] not in SHELL_SEPARATORS:
            end += 1
        arguments = tokens[index + 1 : end]
        verbs = [token for token in arguments if not token.startswith("-")]
        verb = verbs[0] if verbs else ""
        if verb == "install" or (verb == "run" and "--no-auto-install" not in arguments):
            found.append(f"lefthook {verb}")
        index = end
    return tuple(found)


def lefthook_guard_could_fire(payload: dict) -> bool:
    return "lefthook" in flat(shell_command(payload))


def lefthook_guard(payload: dict) -> Outcome | None:
    command = shell_command(payload)
    if not command:
        return None
    if not lh_basicly_checkout(str(payload.get("cwd") or ".")):
        return None
    found = lh_rewriting(command)
    if not found:
        return None
    subject = ", ".join(f"`{item}`" for item in found)
    return refuse(f"lefthook-guard: refusing {subject}: {LH_ADVICE}")


RG_TRAP_CLUSTER = re.compile(r"^-[a-qs-zA-Z]*r[a-zA-Z]+$")
RG_NAMES = frozenset({"rg", "ripgrep"})
RG_ADVICE = (
    "`-r` is `--replace` and takes a value, so the letters after it BECOME the "
    "replacement: the pattern is substituted in every printed line, the line numbers "
    "vanish, and the output still reads as a real finding. Measured here: 92 of 2977 "
    "rg calls did this and only 6 wanted --replace, which is why this is a hook.\n"
    "Ripgrep recurses by default, so drop the r:\n"
    "  rg -n <pattern> <path>        # line numbers, recursive already\n"
    "  rg -l <pattern> <path>        # names only\n"
    "  rg --replace '' <pattern> .   # when you really do want a replacement"
)


def rg_swallowed_replacements(command: str) -> tuple[str, ...]:
    found: list[str] = []
    for segment in split_pipeline_segments(strip_heredocs(command)):
        tokens = segment.split()
        index = 0
        while index < len(tokens) and "=" in tokens[index] and not tokens[index].startswith("-"):
            index += 1
        if index >= len(tokens) or tokens[index].rsplit("/", maxsplit=1)[-1] not in RG_NAMES:
            continue
        found.extend(token for token in tokens[index + 1 :] if RG_TRAP_CLUSTER.match(token))
    return tuple(dict.fromkeys(found))


def rg_replace_guard(payload: dict) -> Outcome | None:
    command = loose_command(payload)
    if not command:
        return None
    clusters = rg_swallowed_replacements(command)
    if not clusters:
        return None
    subject = ", ".join(f"`{cluster}`" for cluster in clusters)
    return refuse(f"rg-replace-guard: refusing {subject}: {RG_ADVICE}")
