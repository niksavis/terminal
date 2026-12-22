from __future__ import annotations

import re
import shlex

from guard_shell import (
    Outcome,
    loose_command,
    refuse,
    split_pipeline_segments,
    strip_heredocs,
)

UL_SCALAR_ASSIGN = re.compile(
    r"""(?:^|[;&|\s])([A-Za-z_][A-Za-z0-9_]*)=(?P<q>["'])(?P<value>[^"']*)(?P=q)""",
    re.MULTILINE,
)
UL_UNSPLIT_LOOP = re.compile(
    r"""\bfor\s+[A-Za-z_][A-Za-z0-9_]*\s+in\s+\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?(?![\[\w])"""
)
UL_ADVICE = (
    "zsh does not word-split an unquoted scalar, so this loop runs ONCE with the whole "
    "string and exits 0 — it writes nothing and reports success.\n"
    "Use one of:\n"
    "  for x in a b c ...                 # an inline list\n"
    '  arr=(a b c); for x in "${arr[@]}"  # an array\n'
    "  <one batch command over all items>\n"
    "Then check the count actually changed — an unexpected count is a stop, not a footnote."
)


def ul_command_text(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    command = tool_input.get("command")
    return command if isinstance(command, str) else ""


def ul_names(command: str) -> tuple[str, ...]:
    scalars = {
        match.group(1)
        for match in UL_SCALAR_ASSIGN.finditer(command)
        if match.group("value").strip() and len(match.group("value").split()) > 1
    }
    if not scalars:
        return ()
    looped = {match.group(1) for match in UL_UNSPLIT_LOOP.finditer(command)}
    return tuple(sorted(scalars & looped))


def unsplit_loop_guard(payload: dict) -> Outcome | None:
    names = ul_names(ul_command_text(payload))
    if not names:
        return None
    subject = ", ".join(f"${name}" for name in names)
    return refuse(f"unsplit-loop-guard: refusing a for-loop over {subject}.\n{UL_ADVICE}")


PS_PASS_THROUGH = frozenset({
    "head",
    "tail",
    "cat",
    "tee",
    "nl",
    "wc",
    "sort",
    "uniq",
    "column",
    "less",
    "more",
    "fold",
    "rev",
})
PS_LISTERS = frozenset({"ls", "cat", "rg", "grep"})
PS_GIT_LISTERS = frozenset({"ls-files", "log", "show", "status"})
PS_FILTERS = PS_PASS_THROUGH - {"tee", "less", "more"} | {"rg", "grep", "cut", "tr"}
PS_NOT_PLAIN = re.compile(r"[`<>&]|\$\(")
PS_QUIET = re.compile(r"\s2>/dev/null(?=\s|$)")
PS_RUNS_OR_WRITES = {
    "rg": ("--pre", "--hostname-bin"),
    "git": ("--output", "--ext-diff", "--textconv", "--paginate"),
    "sort": ("-o", "--output", "--compress-program"),
}
PS_HANDLED = re.compile(r"\bPIPESTATUS\b|\bpipefail\b")
PS_CONDITION_HEAD = re.compile(r"^\s*(?:if|while|until)\b")
PS_OPERATORS = ("||", "&&")
PS_ADVICE = (
    "the pipeline's exit status is the FILTER's, not the command's, so a failing gate "
    "reports success — head is this repo's most-used tool at 16394 calls and tail is "
    "third at 13960, which is why this is a hook and not a note.\n"
    "Use one of:\n"
    "  <cmd> > out.txt 2>&1; echo $?; tail -5 out.txt   # no pipe to mis-read\n"
    "  set -o pipefail; <cmd> | tail -5                 # leftmost failure wins\n"
    "  <cmd> | tail -5; <next>                          # status not needed: ; not &&\n"
    "In a Code Mode REPL script, cut the output in JavaScript so .exitCode stays the command's:\n"
    "  const r = await $`<cmd>`.nothrow(); [r.exitCode, r.stdout.split('\\n').slice(-5)]\n"
    "A plain list, such as git ls-files | head, may stand before && only when each command "
    "after it also only lists. Else split the commands or use set -o pipefail.\n"
    "Then confirm the result from the explicit pass/fail summary line, not from the "
    "exit code alone — truncated output hides failures."
)


def ps_tool_input(payload: dict) -> dict:
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if str(tool).lower() not in {"bash", "shell"}:
        return {}
    args = payload.get("tool_input") or payload.get("toolArgs") or {}
    return args if isinstance(args, dict) else {}


def ps_split_with_operators(command: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    buf: list[str] = []
    quote: str | None = None
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == "\\" and quote != "'" and i + 1 < n:
            buf.append(ch + command[i + 1])
            i += 2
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
        if command[i : i + 2] in PS_OPERATORS:
            out.append(("".join(buf), command[i : i + 2]))
            buf = []
            i += 2
            continue
        if ch in (";", "|", "\n", "&"):
            out.append(("".join(buf), ch))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    out.append(("".join(buf), ""))
    return out


def ps_head_token(segment: str) -> str:
    for token in segment.strip().split():
        if token and "=" not in token:
            return token.rsplit("/", maxsplit=1)[-1].lower()
    return ""


def ps_next_command(parts: list[tuple[str, str]], index: int) -> str | None:
    for segment, _ in parts[index + 1 :]:
        stripped = segment.strip()
        if stripped and not stripped.startswith("#"):
            return segment
    return None


def ps_reads_status(parts: list[tuple[str, str]], index: int) -> bool:
    following = ps_next_command(parts, index)
    if following is not None and "$?" in following:
        return True
    start = index
    while start > 0 and parts[start - 1][1] == "|":
        start -= 1
    return bool(PS_CONDITION_HEAD.match(parts[start][0]))


def ps_words(stage: str) -> list[str]:
    try:
        return shlex.split(PS_QUIET.sub(" ", stage))
    except ValueError:
        return []


def ps_runs_or_writes(words: list[str]) -> bool:
    options = [word for word in words[1:] if word.startswith("-")]
    if words[0] == "uniq":
        return len(words) - len(options) > 1
    if words[0] == "sort" and any(re.match(r"-[A-Za-z]*o", option) for option in options):
        return True
    named = PS_RUNS_OR_WRITES.get(words[0], ())
    return any(
        len(full := option.partition("=")[0]) > 2 and (full.startswith(one) or one.startswith(full))
        for option in options
        for one in named
    )


def ps_stage_lists(stage: str, *, first: bool) -> bool:
    words = [] if PS_NOT_PLAIN.search(PS_QUIET.sub(" ", stage)) else ps_words(stage)
    if not words or ps_runs_or_writes(words):
        return False
    if not first:
        return words[0] in PS_FILTERS
    if words[0] == "git":
        return words[1:] == ["remote", "-v"] or (len(words) > 1 and words[1] in PS_GIT_LISTERS)
    return words[0] in PS_LISTERS


def ps_chain_lists(parts: list[tuple[str, str]], index: int) -> bool:
    start = index
    while start > 0 and parts[start - 1][1] == "|":
        start -= 1
    for at in range(start, len(parts)):
        segment, operator = parts[at]
        first = at == start or parts[at - 1][1] != "|"
        if not ps_stage_lists(segment, first=first):
            return False
        if operator not in {"|", "&&"}:
            return operator in {"", ";", "\n"}
    return False


def ps_unread_pipe_filters(command: str, *, background: bool = False) -> tuple[str, ...]:
    text = strip_heredocs(command)
    if PS_HANDLED.search(text):
        return ()
    parts = ps_split_with_operators(text)
    found: list[str] = []
    for index, (segment, operator) in enumerate(parts):
        if index == 0 or parts[index - 1][1] != "|":
            continue
        name = ps_head_token(segment)
        if name not in PS_PASS_THROUGH:
            continue
        unread = operator == "&&" and not ps_chain_lists(parts, index)
        if background or operator == "||" or unread or ps_reads_status(parts, index):
            found.append(name)
    return tuple(dict.fromkeys(found))


def pipe_status_guard(payload: dict) -> Outcome | None:
    args = ps_tool_input(payload)
    command = args.get("command") or "" if args else ""
    if not command:
        return None
    names = ps_unread_pipe_filters(command, background=args.get("run_in_background") is True)
    if not names:
        return None
    subject = ", ".join(f"`{name}`" for name in names)
    return refuse(f"pipe-status-guard: refusing a status read after {subject}: {PS_ADVICE}")


BV_BARE_HEAD = re.compile(r"^\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?$")
BV_ASSIGN_PREFIX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
BV_ASSIGNED = re.compile(r"(?:^|[\s;&|(])([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|\S*)")
BV_ADVICE = (
    "zsh does not word-split an unquoted expansion, so the whole value becomes ONE "
    "command name and the call exits 127 while the rest of the chain runs on — a "
    "consumer hit this eight times in a row after reading the rule, which is why this "
    "is a hook and not a note.\n"
    "Use one of:\n"
    "  uv run basicly tracker write -- dep add a b       # write the prefix out\n"
    '  args=(uv run basicly tracker write --); "${args[@]}" dep add a b\n'
    "  alias-free: put the repeated prefix in a shell function, then call the function\n"
    "Then check the command actually ran, not just that the chain returned."
)


def bv_assigned_phrases(command: str) -> set[str]:
    names: set[str] = set()
    for match in BV_ASSIGNED.finditer(command):
        value = match.group(2)
        if value[:1] in {'"', "'"}:
            value = value[1:-1]
        if " " in value or "\t" in value:
            names.add(match.group(1))
    return names


def bv_head_token(segment: str) -> str:
    for token in segment.strip().split():
        if not BV_ASSIGN_PREFIX.match(token):
            return token
    return ""


def bv_unsplit_command_vars(command: str) -> tuple[str, ...]:
    phrases = bv_assigned_phrases(command)
    if not phrases:
        return ()
    found: list[str] = []
    for segment in split_pipeline_segments(strip_heredocs(command)):
        match = BV_BARE_HEAD.match(bv_head_token(segment))
        if match and match.group(1) in phrases:
            found.append(match.group(1))
    return tuple(dict.fromkeys(found))


def bare_var_guard(payload: dict) -> Outcome | None:
    command = loose_command(payload)
    if not command:
        return None
    names = bv_unsplit_command_vars(command)
    if not names:
        return None
    subject = ", ".join(f"`${name}`" for name in names)
    return refuse(f"bare-var-guard: refusing {subject} in command position: {BV_ADVICE}")
