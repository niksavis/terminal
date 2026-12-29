from __future__ import annotations

import argparse
import importlib.util
import json
import re
import secrets
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + name + ".py is missing from beside it")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


later = _load("lazily").later
commands = _load("commands")
settings = later("settings")
shaping = _load("shaping")
evidence_checks = _load("evidence_checks")
small_task = _load("small_task")

Step = Callable[[list[str]], tuple[int, dict[str, Any]]]
VERBS = frozenset({"start", "finish"})
FOREIGN_TRACKERS = (".beads",)
SUBJECT_TYPES = {"bug": "fix", "chore": "chore"}
SUBJECT_LIMIT = 60
_OUTSIDE_SUBJECT = re.compile(r"[^a-z0-9 -]+")


def add_parsers(sub: Any) -> None:
    begin = sub.add_parser("start", help="make one task and claim it, in one command")
    begin.add_argument("directory", help="the ledger directory")
    begin.add_argument("--title", required=True, help="what the change does")
    begin.add_argument("--why", required=True, help="the problem and the intended outcome")
    begin.add_argument("--check", required=True, help="the one criterion that a command can prove")
    begin.add_argument("--type", choices=small_task.TYPES, default="task")
    end = sub.add_parser(
        "finish", help="record a passed check as evidence, close the task and stage the ledger"
    )
    end.add_argument("directory", help="the ledger directory")
    end.add_argument("record", help="the record id")
    end.add_argument("--result", required=True, help="what the check printed")
    end.add_argument("check", nargs="*", metavar="-- COMMAND", help="the check, always after --")


def split_check(given: Sequence[str]) -> tuple[list[str], list[str]]:
    argv = list(given)
    if argv[:1] != ["finish"] or "--" not in argv:
        return argv, []
    at = argv.index("--")
    return argv[:at], argv[at + 1 :]


def _tool() -> str:
    return commands.holders.kit_cli()


start_command = commands.claims.start_command


def _refuse(text: str) -> Exception:
    return commands.TrackerCommandError(text)


def _vault(directory: str) -> Any:
    return commands.vault_write.config_of(directory)


def _missing_prefix(directory: str) -> str:
    try:
        settings.create_prefix(directory, "")
    except settings.SettingError:
        pass
    else:
        return ""
    ledger = Path(directory).resolve()
    root = next((one for one in ledger.parents if (one / ".git").exists()), ledger.parent.parent)
    name = settings.derived_prefix(root.name)
    if found := next((one for one in FOREIGN_TRACKERS if (root / one).exists()), ""):
        raise _refuse(
            f"{found} holds another tracker, and an import keeps its own id prefix; choose the "
            f"prefix first with `{_tool()} config {directory} set prefix {name}`"
        )
    return name


def _claimed(
    record: str, step: Step, places: tuple[str, Path], missing: tuple[str, str]
) -> tuple[int, dict[str, Any]]:
    directory, ledger = places
    prefix, holder = missing
    try:
        if prefix:
            settings.write(ledger, "prefix", prefix)
        if holder:
            commands.closing.git_runner.run(["config", "basicly.holder", holder], Path.cwd())
    except (settings.SettingError, commands.closing.git_runner.GitRunnerError) as error:
        return 1, {"refused": str(error)}
    code, report = step(["claim", directory, record])
    if code or _vault(directory) is None:
        return code, report
    return step(["update", directory, record, "--status=in_progress"])


def _start(args: argparse.Namespace, step: Step) -> tuple[int, dict[str, Any]]:
    directory = args.directory
    fields = {
        "title": args.title,
        shaping.TYPE_FIELD: args.type,
        shaping.DESCRIPTION_FIELD: f"{shaping.CONTEXT_HEADING}\n\n{args.why.strip()}",
        shaping.ACCEPTANCE_FIELD: " ".join(args.check.split()),
    }
    ledger = commands.resolve_ledger(directory, starts=True)
    if missing := shaping.refused(fields, template=commands.templates.load(ledger)):
        note = shaping.placeholder_note(fields, missing)
        raise _refuse(
            f"nothing is written: the task owes {', '.join(missing)}; "
            f"{note or shaping.remedy(missing)}"
        )
    local = _vault(directory) is None
    prefix = _missing_prefix(directory) if local else ""
    unnamed = not commands.holders.chosen_holder(Path.cwd(), commands.environment())
    holder = f"dev-{secrets.token_hex(3)}" if unnamed else ""
    plan = [f"set the id prefix {prefix}"] if prefix else []
    plan += [f"set git config basicly.holder {holder}"] if holder else []
    sys.stderr.write(f"start: will {', '.join([*plan, 'create the task', 'claim it'])}\n")
    code, made = step([
        "create",
        directory,
        *([f"--prefix={prefix}"] if prefix else []),
        f"--title={args.title}",
        f"--field={shaping.TYPE_FIELD}={args.type}",
        f"--description={fields[shaping.DESCRIPTION_FIELD]}",
        f"--acceptance={fields[shaping.ACCEPTANCE_FIELD]}",
    ])
    if code:
        return code, made
    record = str(made["record"])
    code, report = _claimed(record, step, (directory, ledger), (prefix, holder))
    if code:
        return code, {
            **report,
            "record": record,
            "next": f"the task exists, so do not run start again; run: {_tool()} claim "
            f"{directory} {record}",
        }
    return 0, {
        "record": record,
        "next": f"edit and run the check, then: {_tool()} finish {directory} {record} "
        '--result "WHAT-IT-PRINTED" -- CHECK-COMMAND',
    }


def _criterion(shown: dict[str, Any], record: str, directory: str) -> str:
    fields = shown.get("fields") or {}
    if shown.get("status") != commands.holders.IN_PROGRESS:
        raise _refuse(
            f"{record} is {shown.get('status') or 'not in this ledger'}; claim it first with "
            f"`{_tool()} claim {directory} {record}`"
        )
    mine, _source = commands.holders.holder_and_source(Path.cwd(), commands.environment())
    held = str(fields.get(commands.holders.HOLDER_FIELD) or "")
    if held != mine:
        raise _refuse(f"{record} is held by {held or 'nobody'}, not by {mine or 'you'}")
    found = evidence_checks.criteria(fields)
    if len(found) != 1:
        raise _refuse(
            f"finish proves one criterion with one command, and {record} holds {len(found)}; "
            "record them with review and confirm, then close"
        )
    return found[0]


def _stage(directory: str) -> bool:
    if _vault(directory) is not None:
        return False
    git = commands.closing.git_runner.run
    root = Path(git(["rev-parse", "--show-toplevel"], Path.cwd()).strip()).resolve()
    ledger = Path(commands.git_layout.shared_ledger(directory)).resolve()
    if not ledger.is_relative_to(root):
        return False
    git(["add", "--", ledger.relative_to(root).as_posix()], root)
    return True


def subject(fields: dict[str, Any], record: str) -> str:
    kind = SUBJECT_TYPES.get(str(fields.get(shaping.TYPE_FIELD)), "feat")
    words = _OUTSIDE_SUBJECT.sub(" ", str(fields.get("title") or "").lower()).split()
    text = ""
    for word in words:
        if len(text) + len(word) >= SUBJECT_LIMIT:
            break
        text = f"{text} {word}".strip()
    return f"{kind}: {text or 'deliver the task'} ({record})"


def _planned(shown: dict[str, Any], check: dict[str, Any], redo: str) -> bool:
    saved = shown["fields"].get("process_review")
    if not saved:
        return False
    plan = [(one["criterion"], one["command"]) for one in json.loads(saved)["checks"]]
    if plan == [(check["criterion"], check["command"])] and shown["process"]["review_current"]:
        return True
    raise _refuse(
        "nothing is written: the saved review plans another check or an older version of the "
        f"task. Run its command {plan[0][1]}, or agree on a new plan with `{redo}`"
    )


def _finish(args: argparse.Namespace, step: Step) -> tuple[int, dict[str, Any]]:
    directory, record = args.directory, args.record
    command = args.after_dashes
    if args.check:
        raise _refuse(f"nothing is written: put the check after --, not {args.check[0]}")
    if not command:
        raise _refuse("finish needs the check command after --, for example: -- python3 test_x.py")
    _code, shown = step(["show", directory, record])
    if "refused" in shown:
        return 1, shown
    criterion = _criterion(shown, record, directory)
    fields = shown["fields"]
    check = {"criterion": criterion, "command": list(command)}
    planned = {**check, "expected": "the command ends with 0 and prints its result"}
    seen = {**check, "result": args.result.strip(), "exit_code": 0}
    if fault := evidence_checks.check_fault(fields, [seen], completed=True):
        raise _refuse(f"nothing is written: {fault}")
    steps = []
    if not small_task.small(fields) and not _planned(
        shown, check, f"{_tool()} review {directory} {record}"
    ):
        steps.append([
            "review",
            directory,
            record,
            f"--evidence={json.dumps({'checks': [planned]})}",
        ])
    steps.append(["confirm", directory, record, f"--evidence={json.dumps({'checks': [seen]})}"])
    steps.append(["close", directory, record, f"--reason={fields['title']}: the check passed"])
    for at, argv in enumerate(steps):
        code, report = step(argv)
        if code and not at:
            return code, report
        if code:
            return code, {
                **report,
                "record": record,
                "next": f"{argv[0]} was refused; the steps before it are saved and the task "
                "stays yours. Repair what the refusal names, then run the same finish again",
            }
    try:
        staged = _stage(directory)
    except commands.closing.git_runner.GitRunnerError:
        staged = False
    added = "your files" if staged or _vault(directory) else f"{directory} and your files"
    return 0, {
        "record": record,
        "staged": staged,
        "next": f'git add {added}, then run: git commit -m "{subject(fields, record)}"',
    }


def run(args: argparse.Namespace, step: Step) -> tuple[int, dict[str, Any]]:
    try:
        return (_start if args.command == "start" else _finish)(args, step)
    except commands.closing.git_runner.GitRunnerError as error:
        raise _refuse(f"git refused: {error}") from None
