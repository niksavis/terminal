from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from orch_lessons import log
from orch_lessons.log import RefusedError
from orch_state import relay_guard, store

from orch_relay import record

FOLDER = "approvals"
SERVER = "orch_approvals"
TOOL = "approve"
PROMPT_TOOL = f"mcp__{SERVER}__{TOOL}"
ASKED = ("Write", "Edit")
ASK_TOOLS = (*ASKED, "Bash", "NotebookEdit", "WebFetch")
ASK_SETTINGS = json.dumps({"permissions": {"ask": list(ASK_TOOLS)}})
GUARDED_DIRS = (".git", ".claude", ".codex", ".github", ".agents")
GUARDED_NAMES = ("lefthook.yml", "lefthook-local.yml", ".lefthook.yml")
GUARDED_RULE = (
    "a write to settings, hooks, CI or git files stays with the person, "
    "so orch approval never asks for it"
)
WAIT = 600
POLL = 0.5
ANSWERS = ("allow", "deny")
PROTOCOL = "2025-06-18"
ID_LENGTH = 12
COMMENT_FAILED = 4
SLICE_RULE = (
    "orch approval sends only Write and Edit requests for paths inside the delegate's "
    "working directory to the Orchestrator (decided by the orchestrator, 2026-11-29, "
    "basicly-qpr2xmr.4.11)"
)
SCHEMA = {
    "type": "object",
    "properties": {
        "tool_name": {"type": "string"},
        "input": {"type": "object"},
        "tool_use_id": {"type": "string"},
    },
    "required": ["tool_name", "input"],
}

Clock = Callable[[], float]
Sleep = Callable[[float], None]


@dataclass(frozen=True)
class Asker:
    base: Path
    session: str
    record: str
    workdir: Path
    wait: float = WAIT
    clock: Clock = time.monotonic
    sleep: Sleep = time.sleep
    repo: Path | None = None


def add_parser(groups: argparse._SubParsersAction) -> None:
    given = groups.add_parser("approval", help="answer the write approvals of delegated turns")
    actions = given.add_subparsers(dest="action", required=True)
    serve = actions.add_parser("serve", help="the MCP prompt tool a delegated claude turn calls")
    serve.add_argument("--session", required=True)
    serve.add_argument("--record", required=True)
    serve.add_argument("--workdir", required=True)
    serve.add_argument("--wait", type=float, default=WAIT)
    serve.add_argument("--repo")
    actions.add_parser("list", help="the questions that wait for an answer")
    wait = actions.add_parser("wait", help="block until a question waits, then print it")
    wait.add_argument("--timeout", type=float, default=WAIT)
    answer = actions.add_parser("answer", help="answer one question once")
    answer.add_argument("id")
    answer.add_argument("answer", choices=ANSWERS)
    answer.add_argument("--reason", default="")


def folder(base: Path) -> Path:
    return base / FOLDER


def _question_path(base: Path, ident: str) -> Path:
    return folder(base) / f"{ident}.json"


def _answer_path(base: Path, ident: str) -> Path:
    return folder(base) / f"{ident}.answer.json"


def _write(path: Path, value: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(value, out, sort_keys=True)
    Path(name).replace(path)


def _target(tool_input: dict[str, object], workdir: Path) -> Path | None:
    given = tool_input.get("file_path")
    if not isinstance(given, str) or not given or "\0" in given:
        return None
    path = Path(given)
    return (path if path.is_absolute() else workdir / path).resolve()


def screen(tool_name: object, tool_input: object, workdir: Path) -> str | None:
    if tool_name not in ASKED:
        return f"{tool_name!r} is not asked: {SLICE_RULE}"
    if not isinstance(tool_input, dict):
        return f"{tool_name} came with no input object: {SLICE_RULE}"
    target = _target(tool_input, workdir)
    if target is None:
        return f"{tool_name} came with no file_path: {SLICE_RULE}"
    root = workdir.resolve()
    if not target.is_relative_to(root):
        return f"{target} is outside {workdir}: {SLICE_RULE}"
    inside = target.relative_to(root)
    hooks = inside.as_posix().startswith(".basicly/core/hooks/")
    if hooks or inside.name in GUARDED_NAMES or set(inside.parts) & set(GUARDED_DIRS):
        return f"{inside.as_posix()}: {GUARDED_RULE}"
    return None


def _deny(message: str) -> dict[str, object]:
    return {"behavior": "deny", "message": message}


def ask(asker: Asker, tool_name: object, tool_input: object) -> dict[str, object]:
    refused = screen(tool_name, tool_input, asker.workdir)
    if refused is not None or not isinstance(tool_input, dict):
        return _deny(refused or SLICE_RULE)
    ident = uuid.uuid4().hex[:ID_LENGTH]
    target = _target(tool_input, asker.workdir)
    question: dict[str, object] = {
        "id": ident,
        "session": asker.session,
        "record": asker.record,
        "tool": tool_name,
        "path": str(target),
        "workdir": str(asker.workdir.resolve()),
        "repo": str(asker.repo) if asker.repo else "",
        "status": "waiting",
        "expires": time.time() + asker.wait,
    }
    _write(_question_path(asker.base, ident), question)
    deadline = asker.clock() + asker.wait
    while asker.clock() < deadline:
        if (found := _taken(asker.base, ident)) is not None:
            return _decided(asker.base, question, found, tool_name, tool_input)
        asker.sleep(POLL)
    timed_out: dict[str, object] = {"id": ident, "answer": "timed-out"}
    if _claim(_answer_path(asker.base, ident), timed_out):
        _write(_question_path(asker.base, ident), {**question, "status": "timed-out"})
        return _deny(f"no answer from the Orchestrator within {asker.wait:g} s, so it is denied")
    found = _taken(asker.base, ident) or {"answer": "deny"}
    return _decided(asker.base, question, found, tool_name, tool_input)


def _taken(base: Path, ident: str) -> dict[str, object] | None:
    found = store.read(_answer_path(base, ident))
    return found if found.get("answer") in ANSWERS else None


def _decided(
    base: Path,
    question: dict[str, object],
    found: dict[str, object],
    tool_name: object,
    tool_input: dict[str, object],
) -> dict[str, object]:
    _write(_question_path(base, str(question["id"])), {**question, "status": found["answer"]})
    if found["answer"] == "allow":
        return {"behavior": "allow", "updatedInput": tool_input}
    reason = str(found.get("reason") or "no reason given")
    return _deny(f"the Orchestrator denied this {tool_name}: {reason}")


def _claim(path: Path, value: dict[str, object]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(value, out, sort_keys=True)
    return True


def _expired(question: dict[str, object]) -> bool:
    expires = question.get("expires")
    return isinstance(expires, int | float) and time.time() >= expires


def questions(base: Path) -> list[dict[str, object]]:
    where = folder(base)
    found = []
    for path in sorted(where.glob("*.json")) if where.is_dir() else []:
        if path.name.endswith(".answer.json"):
            continue
        value = store.read(path)
        if value.get("id") == path.stem:
            found.append(value)
    return found


def waiting(base: Path) -> list[dict[str, object]]:
    return [
        value
        for value in questions(base)
        if value.get("status") == "waiting"
        and not _expired(value)
        and not _answer_path(base, str(value["id"])).exists()
    ]


def shown(value: dict[str, object]) -> str:
    return (
        f"{value['id']}  {value['tool']} {value['path']}  "
        f"session {value['session']}  record {value['record']}"
    )


def answer(base: Path, ident: str, given: str, reason: str) -> dict[str, object]:
    if given not in ANSWERS:
        raise RefusedError(
            f"answer {given!r} is neither allow nor deny; run: orch approval answer ID allow|deny"
        )
    if store.SAFE.search(ident) or len(ident) != ID_LENGTH:
        raise RefusedError(f"{ident!r} is not a question id; run: orch approval list")
    question = store.read(_question_path(base, ident))
    if question.get("id") != ident:
        raise RefusedError(f"no question {ident} waits; run: orch approval list")
    if question.get("status") != "waiting" or _expired(question):
        state = "expired" if question.get("status") == "waiting" else question.get("status")
        raise RefusedError(f"question {ident} is {state}, so it takes no answer")
    value: dict[str, object] = {"id": ident, "answer": given, "reason": store.clean(reason)}
    if not _claim(_answer_path(base, ident), value):
        raise RefusedError(f"question {ident} already has an answer; an answer is good once")
    return question


def wait_for(
    base: Path, timeout: float, clock: Clock = time.monotonic, sleep: Sleep = time.sleep
) -> list[dict[str, object]]:
    deadline = clock() + timeout
    while True:
        found = waiting(base)
        if found or clock() >= deadline:
            return found
        sleep(POLL)


def _text(body: dict[str, object]) -> dict[str, object]:
    return {"content": [{"type": "text", "text": json.dumps(body)}]}


def _reply(message: dict[str, object], asker: Asker) -> dict[str, object] | None:
    ident, method = message.get("id"), message.get("method")
    if ident is None:
        return None
    if method == "initialize":
        params = message.get("params")
        version = params.get("protocolVersion") if isinstance(params, dict) else None
        result: dict[str, object] = {
            "protocolVersion": version if isinstance(version, str) else PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER, "version": "1"},
        }
    elif method == "tools/list":
        tool = {"name": TOOL, "description": "Ask the Orchestrator", "inputSchema": SCHEMA}
        result = {"tools": [tool]}
    elif method == "tools/call":
        params = message.get("params")
        given = params.get("arguments") if isinstance(params, dict) else None
        given = given if isinstance(given, dict) else {}
        result = _text(ask(asker, given.get("tool_name"), given.get("input")))
    elif method == "ping":
        result = {}
    else:
        error = {"code": -32601, "message": f"method {method!r} is not served"}
        return {"jsonrpc": "2.0", "id": ident, "error": error}
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def serve(asker: Asker, lines: Iterable[str], out: IO[str]) -> None:
    for line in lines:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        reply = _reply(message, asker)
        if reply is not None:
            out.write(json.dumps(reply) + "\n")
            out.flush()


def config(asker: Asker) -> str:
    kit = Path(__file__).resolve().parents[1]
    argv = ["-c", "import sys; from orch_lessons.cli import main; sys.exit(main())"]
    argv += ["approval", "serve", "--session", asker.session, "--record", asker.record]
    argv += ["--workdir", str(asker.workdir), "--wait", f"{asker.wait:g}"]
    argv += ["--repo", str(asker.repo)] if asker.repo else []
    env = {store.ROOT_ENV: str(asker.base), "PYTHONPATH": str(kit)}
    server = {"type": "stdio", "command": sys.executable, "args": argv, "env": env}
    return json.dumps({"mcpServers": {SERVER: server}})


def tool_timeout_ms(wait: float) -> str:
    return str(int((wait + 60) * 1000))


def summary(base: Path, session: str) -> str:
    mine = [value for value in questions(base) if value.get("session") == session]
    if not mine:
        return "approvals: none asked"
    counts: dict[str, int] = {}
    for value in mine:
        counts[str(value.get("status"))] = counts.get(str(value.get("status")), 0) + 1
    return "approvals: " + ", ".join(f"{name} {count}" for name, count in sorted(counts.items()))


def lane_relative(question: dict[str, object]) -> str:
    path, workdir = Path(str(question["path"])), Path(str(question["workdir"]))
    return path.relative_to(workdir).as_posix() if path.is_relative_to(workdir) else path.name


def answered(question: dict[str, object], given: str, reason: str, session: str) -> str:
    why = f", reason: {store.clean(reason)}" if reason else ""
    return (
        f"[delegate approval {question['id']}, session {question['session']}] "
        f"{question['tool']} {lane_relative(question)} in the lane: {given} by the "
        f"Orchestrator{why}. {session}"
    )


def _record_repo(question: dict[str, object], cwd: Path) -> Path:
    given = str(question.get("repo") or "")
    return Path(given) if given else log.repo_root(cwd)


def run(
    args: argparse.Namespace,
    cwd: Path,
    environ: dict[str, str],
    tracker: Callable[[Path], record.Tracker] = record.Tracker,
) -> int:
    base = store.find(cwd, environ)
    if base is None:
        raise RefusedError(f"orch approval needs the orchestrator store; set {store.ROOT_ENV}")
    if args.action == "serve":
        repo = Path(args.repo) if args.repo else None
        asker = Asker(base, args.session, args.record, Path(args.workdir), args.wait, repo=repo)
        serve(asker, sys.stdin, sys.stdout)
        return 0
    if args.action == "list":
        found = waiting(base)
        print("\n".join(shown(value) for value in found) or "no question waits")
        return 0
    if args.action == "wait":
        found = wait_for(base, args.timeout)
        print("\n".join(shown(value) for value in found) or "no question waits")
        return 0 if found else 1
    session = relay_guard.check("approval answer", cwd, environ)
    question = answer(base, args.id, args.answer, args.reason)
    print(f"answer: {args.answer} on question {args.id} is written and in force")
    text = answered(question, args.answer, args.reason, session)
    repo = _record_repo(question, cwd)
    try:
        hit = log.scanner(repo)(text)
        if hit:
            text = f"[delegate approval {args.id}] {args.answer}; withheld by scanner rule {hit}"
        tracker(repo).comment(str(question["record"]), text)
    except RefusedError as failed:
        print(
            f"orch: the answer stands, but the comment on {question['record']} in {repo} "
            f"failed: {failed}; write it with: python3 .basicly/core/kit/tracker/cli.py "
            f"comment .basicly/ledger {question['record']} TEXT",
            file=sys.stderr,
        )
        return COMMENT_FAILED
    print(text)
    return 0
