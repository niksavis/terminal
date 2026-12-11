from __future__ import annotations

import ast
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

import runner
from orch_state import relay_guard, store
from orch_state.overseer import HANDOVER

from orch_guard import shell
from orch_guard.places import WRITE_TOOLS, housed, is_repository, repository

ROLE = "overseer"
BLOCK = 2
SHELL_TOOLS = frozenset({"Bash", "PowerShell", "Monitor"})
OTHER_TOOLS = frozenset({
    "CronCreate",
    "CronDelete",
    "CronList",
    "Glob",
    "Grep",
    "ListAgents",
    "Poll",
    "REPL",
    "Read",
    "ScheduleWakeup",
    "Skill",
    "TaskCreate",
    "TaskGet",
    "TaskList",
    "TaskOutput",
    "TaskStop",
    "TaskUpdate",
    "TodoWrite",
    "ToolSearch",
    "WebFetch",
    "WebSearch",
})
LANE_PREFIX = "overseer-"
LANES = ".worktrees"
LANE_NAME = re.compile(r"overseer-[a-z0-9][a-z0-9-]*")
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
STATE_FILES = ("memory.md", "state.json")
PART = r"(?!\.)[^/]+"
GUIDE = re.compile(
    r"(?:docs|changelog\.d|(?:\.basicly/core|\.claude|\.agents)/skills/[^/]+/references)"
    rf"(?:/{PART})*/{PART}\.md"
)
INSTRUCTIONS = re.compile(
    r"(?:.*/)?(?:claude|claude\.local|agents|agents\.override|gemini|skill)\.md", re.IGNORECASE
)
PROTECTED_REFERENCE = re.compile(r".*/skills/orchestration/references/overseer\.md", re.IGNORECASE)
TEST = re.compile(r"tests/(?:.+/)?test_[^/]+\.py")
KINDS = (
    "Markdown files in docs/, changelog.d/ and skill references except the one of the Overseer, "
    "new test files, and lines at the end of existing ones"
)
WEAKENS = re.compile(r"skip|xfail|pytestmark", re.IGNORECASE)
PLAIN = frozenset({
    "basename",
    "cat",
    "cut",
    "date",
    "diff",
    "dirname",
    "echo",
    "grep",
    "head",
    "jq",
    "ls",
    "pwd",
    "realpath",
    "stat",
    "tail",
    "tr",
    "true",
    "wc",
    "which",
})
RUNS_A_PROGRAM = ("--pre", "--hostname-bin")
GIT_READS = frozenset({
    "blame",
    "cat-file",
    "describe",
    "diff",
    "log",
    "ls-files",
    "ls-tree",
    "merge-base",
    "rev-list",
    "rev-parse",
    "shortlog",
    "show",
    "status",
})
GIT_WRITES_A_FILE = ("--ou", "--op", "--ext", "--te", "-O")
GIT_LISTS = {
    "branch": frozenset({"--list", "--show-current", "-a", "-r", "-v", "-vv"}),
    "fetch": frozenset({"-q", "--quiet", "origin"}),
    "worktree": frozenset({"list", "--porcelain"}),
}
GH_READS = frozenset({
    ("run", "list"),
    ("run", "view"),
    ("pr", "list"),
    ("pr", "view"),
    ("pr", "checks"),
})
ORCH_READS = (["brief"], ["doctor"], ["pace"], ["status"])
ORCH_SEAT = frozenset({"check", "release", "sleep"})
TRACKER_READS = frozenset({"blocked", "items", "list", "ready", "show", "stats"})
TRACKER_WRITES = frozenset({
    "child",
    "claim",
    "close",
    "comment",
    "confirm",
    "create",
    "dep",
    "mark-ready",
    "review",
    "unassign",
    "update",
})
TRACKER_CLI = ".basicly/core/kit/tracker/cli.py"
LEDGER = ".basicly/ledger"
CHECKS = frozenset({
    "agents-check",
    "build",
    "check",
    "hooks-check",
    "permissions-check",
    "skills-build",
    "skills-check",
    "styles-check",
})
STAGED = ["verify", "--mode", "staged", "--affected"]
RELAYS = ("[decision", "[approval")
CD = re.compile(r"/|\.\.?(?:/|$)")
ORDERS = (
    "overseer guard: the Overseer never decides and never sends an order. "
    "Draft the text and send it to the orchestrator session."
)
COMPLEX = (
    "overseer guard: this command is not simple enough to check. Use plain words and quoted "
    "text, joined by &&, ||, ; or |, with no redirect, variable, glob or substitution. "
    "Start the path of a cd with / or ./. Write files with the Edit and Write tools."
)


def fail_closed(_kind: type[BaseException], error: BaseException, _trace: object) -> None:
    print(
        f"overseer guard: the check failed ({type(error).__name__}), so the call is refused. "
        "Report it to the orchestrator.",
        file=sys.stderr,
        flush=True,
    )
    os._exit(BLOCK)


def lane(path: Path) -> Path | None:
    found = repository(path)
    if found is None or LANE_NAME.fullmatch(found.name) is None:
        return None
    if not found.parent.name.endswith(LANES) or not (found / ".git").is_file():
        return None
    marker = (found / ".git").read_text(encoding="utf-8").removeprefix("gitdir:").strip()
    project = found.parent.with_name(found.parent.name.removesuffix(LANES))
    registered = (found / marker).resolve().parent == (project / ".git" / "worktrees").resolve()
    return found if registered else None


def allowed_path(name: str) -> bool:
    if PROTECTED_REFERENCE.fullmatch(name) or INSTRUCTIONS.fullmatch(name):
        return False
    return GUIDE.fullmatch(name) is not None or TEST.fullmatch(name) is not None


def _after(tool: object, tool_input: dict[str, object], before: str) -> str | None:
    if tool == "Write":
        return str(tool_input.get("content", ""))
    old = str(tool_input.get("old_string") or "")
    if tool != "Edit" or not old or old not in before:
        return None
    count = -1 if tool_input.get("replace_all") else 1
    return before.replace(old, str(tool_input.get("new_string")), count)


def _literal(node: ast.expr) -> bool:
    try:
        ast.literal_eval(node)
    except ValueError:
        return False
    return True


def _parametrize(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Call)
        and ast.unparse(node.func) == "pytest.mark.parametrize"
        and all(_literal(value) for value in [*node.args, *(k.value for k in node.keywords)])
    )


def _new_test(node: ast.stmt, before: str) -> bool:
    return (
        isinstance(node, ast.FunctionDef)
        and node.name.startswith("test_")
        and re.search(rf"\b{node.name}\b", before) is None
        and not node.args.defaults
        and not any(node.args.kw_defaults)
        and all(_parametrize(item) for item in node.decorator_list)
    )


def _only_adds(before: str, after: str | None) -> bool:
    if after is None or not after.startswith(before) or not before.endswith("\n"):
        return False
    added = after[len(before) :]
    try:
        nodes = ast.parse(added).body
    except SyntaxError:
        return False
    return WEAKENS.search(added) is None and all(_new_test(node, before) for node in nodes)


def _state_file(path: Path, cwd: Path, environ: dict[str, str]) -> bool:
    root = store.find(cwd, environ)
    if root is None:
        return False
    own = root.parent.resolve() / ".basicly-local" / "overseer"
    return path in {own / name for name in STATE_FILES}


def write_refusal(event: dict[str, object], environ: dict[str, str]) -> str | None:
    tool_input, cwd = event["tool_input"], Path(str(event["cwd"]))
    if not isinstance(tool_input, dict):
        raise TypeError("tool_input")
    raw = str(tool_input.get("file_path") or tool_input["notebook_path"])
    if raw.startswith("~"):
        return "overseer guard: write the full path, without ~."
    path = (cwd / raw).resolve()
    if _state_file(path, cwd, environ):
        return None
    home = lane(path.parent)
    if home is None:
        return (
            f"overseer guard: {path} is outside your lane. Make a lane with "
            f"`basicly worktree create {LANE_PREFIX}NAME --record RECORD` and write there, "
            "or file a record."
        )
    name = path.relative_to(home.resolve()).as_posix()
    if not allowed_path(name):
        return (
            f"overseer guard: {name} is not yours to change. You may change {KINDS}. File a record."
        )
    if TEST.fullmatch(name) and path.exists():
        before = path.read_text(encoding="utf-8")
        if not _only_adds(before, _after(event.get("tool_name"), tool_input, before)):
            return (
                f"overseer guard: {name} exists, so you may only add new test functions at its end."
            )
    return None


def _commit(args: list[str], here: Path) -> str | None:
    names = args[3:]
    if args[:1] != ["-m"] or args[2:3] != ["--"] or not names or not is_repository(here):
        return (
            "overseer guard: name each file of the commit, from the top folder of your lane. "
            "Run: git commit -m 'MESSAGE' -- FILE"
        )
    for name in names:
        literal = not set(name) & set("*?[:\\") and ".." not in name.split("/")
        if not literal or str(PurePosixPath(name)) != name or not allowed_path(name):
            return f"overseer guard: {name} is not yours to commit. You may change {KINDS}."
    return None


def _git(args: list[str], here: Path, alone: bool) -> str | None:
    if args[:1] == ["-C"] and len(args) > 1:
        here, args = (here / args[1]).resolve(), args[2:]
    verb, rest = (args[0], args[1:]) if args else ("", [])
    if verb in GIT_READS and not any(arg.startswith(GIT_WRITES_A_FILE) for arg in rest):
        return None
    if verb in GIT_LISTS and rest and set(rest) <= GIT_LISTS[verb]:
        return None
    home = lane(here)
    adds = verb == "add" and all(arg == "-A" or not arg.startswith("-") for arg in rest)
    if home is not None and adds:
        return None
    if home is not None and verb == "commit" and alone:
        return _commit(rest, here)
    if verb == "commit":
        return "overseer guard: run git commit alone, in your lane, after git add in its own call."
    return f"overseer guard: git {verb} is not allowed here."


def _writes_here(args: list[str], here: Path) -> bool:
    relays = any(relay in arg.lower() for arg in args for relay in RELAYS)
    return not relays and (lane(here) is not None or housed(here) is None)


def _tracker(args: list[str], here: Path) -> bool:
    if len(args) < 2 or args[1] != LEDGER or any(arg.startswith("--vault") for arg in args):
        return False
    return args[0] in TRACKER_READS or (args[0] in TRACKER_WRITES and _writes_here(args, here))


def _orch(args: list[str], here: Path) -> bool:
    if args[:2] == ["state", "set"]:
        return not any(arg.startswith("--se") for arg in args)
    if args[:1] == ["report"] or args[:2] == ["pace", "note"]:
        return _writes_here(args, here)
    return args in ORCH_READS or _seat(args)


def _seat(args: list[str]) -> bool:
    if args[:1] != ["overseer"] or args[1:2] == [] or args[1] not in ORCH_SEAT:
        return False
    rest = args[2:]
    if rest in ([], ["--help"]):
        return True
    if args[1] != "release":
        return False
    if len(rest) == 2 and rest[0] == "--handover":
        given = rest[1]
    elif len(rest) == 1 and rest[0].startswith("--handover="):
        given = rest[0].partition("=")[2]
    else:
        return False
    return HANDOVER.fullmatch(given) is not None


def _basicly(args: list[str], here: Path) -> bool:
    if args[:1] == ["tracker"]:
        return args[1:2] != [] and args[1] in TRACKER_READS
    if args[:1] == ["worktree"] and len(args) == 5 and args[1:2] == ["create"]:
        named = args[3] == "--record" and RECORD_ID.fullmatch(args[4]) is not None
        return named and LANE_NAME.fullmatch(args[2]) is not None
    if args[:1] == ["worktree"] and len(args) == 3:
        return args[1] == "cleanup" and LANE_NAME.fullmatch(args[2]) is not None
    return lane(here) is not None and (args == STAGED or (len(args) == 1 and args[0] in CHECKS))


def _allowed(words: list[str], here: Path) -> bool:
    head, args = words[0], words[1:]
    if head == "uv" and args[:1] == ["run"] and lane(here) is not None:
        return args[1:2] == ["basicly"] and _basicly(args[2:], here)
    checks = {
        "rg": lambda: not any(arg.startswith(RUNS_A_PROGRAM) for arg in args),
        "gh": lambda: tuple(args[:2]) in GH_READS,
        "orch": lambda: _orch(args, here),
        "basicly": lambda: _basicly(args, here),
        "python3": lambda: (
            args[:1] == [TRACKER_CLI] and is_repository(here) and _tracker(args[1:], here)
        ),
    }
    return head in PLAIN or (head in checks and checks[head]())


def _part_refusal(words: list[str], here: Path, alone: bool) -> str | None:
    if words[0] == "git":
        return _git(words[1:], here, alone)
    if words[0] == "orch" and words[1:2] in (["decide"], ["approve"], ["send"]):
        return ORDERS
    if _allowed(words, here):
        return None
    return (
        f"overseer guard: `{' '.join(words[:3])}` is not on the list of commands that the "
        "Overseer may run here. Use a read command, or work in your own lane."
    )


def shell_refusal(event: dict[str, object]) -> str | None:
    tool_input, here = event["tool_input"], Path(str(event["cwd"])).resolve()
    if event.get("tool_name") != "Bash" or not isinstance(tool_input, dict):
        return "overseer guard: the Overseer runs shell commands only with the Bash tool."
    parts = shell.segments(str(tool_input["command"]))
    if parts is None or not all(part.words for part in parts):
        return COMPLEX
    if parts[0].words[0] == "cd":
        here = (here / parts[0].words[-1]).resolve()
        moves = len(parts) > 1 and parts[1].before == "&&" and here.is_dir()
        if len(parts[0].words) != 2 or not moves or CD.match(parts[0].words[1]) is None:
            return COMPLEX
        parts = parts[1:]
    found = (_part_refusal(part.words, here, len(parts) == 1) for part in parts)
    return next((refused for refused in found if refused is not None), None)


def send_refusal(event: dict[str, object]) -> str | None:
    tool_input = event["tool_input"]
    to = tool_input.get("to") if isinstance(tool_input, dict) else None
    return None if to == relay_guard.ORCHESTRATOR else ORDERS


def _durable(event: dict[str, object]) -> bool:
    tool_input = event["tool_input"]
    return not isinstance(tool_input, dict) or bool(tool_input.get("durable"))


def refusal(event: dict[str, object], environ: dict[str, str]) -> str | None:
    tool = event.get("tool_name")
    if tool in SHELL_TOOLS:
        return shell_refusal(event)
    if tool in WRITE_TOOLS:
        return write_refusal(event, environ)
    if tool == "SendMessage":
        return send_refusal(event)
    if tool == "CronCreate" and _durable(event):
        return "overseer guard: a timer must end with your session. Leave out durable."
    if tool not in OTHER_TOOLS:
        return (
            f"overseer guard: the Overseer does not use the tool {tool}. "
            "Ask the orchestrator to have a worker do it."
        )
    return None


def main() -> int:
    sys.excepthook = fail_closed
    event = json.loads(sys.stdin.read())
    message = refusal(event, runner.environ())
    if message is None:
        return 0
    print(message, file=sys.stderr)
    return BLOCK
