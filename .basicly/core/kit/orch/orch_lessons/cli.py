from __future__ import annotations

import argparse
import importlib.metadata
import shlex
import sys
from pathlib import Path

import runner
from orch_automode import commands as automode
from orch_pace import commands as pace
from orch_relay import (
    accept,
    approvals,
    brief,
    classes,
    delegate,
    git_state,
    install,
    landing,
    messages,
    owner_delete,
    record,
    relay_file,
    runnable,
    start,
    uses,
    void,
)
from orch_state import commands, goal_gate, goals, overseer, relay_guard, start_steps, store

from orch_lessons import doctor, log, retro

START_TIMEOUT = 180


def version() -> str:
    try:
        return f"orch {importlib.metadata.version('basicly-orch')}"
    except importlib.metadata.PackageNotFoundError:
        return "orch from a kit folder, not an installed package"


def _top() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="orch")
    top.add_argument("--version", action="version", version=version())
    return top


def parser() -> argparse.ArgumentParser:
    top = _top()
    groups = top.add_subparsers(dest="group", required=True)
    _lesson_parsers(groups)
    install.add_parser(groups)
    delegate.add_parser(groups)
    approvals.add_parser(groups)
    groups.add_parser("doctor")
    _relay_parsers(groups)
    commands.add_parsers(groups)
    pace.add_parsers(groups)
    automode.add_parsers(groups)
    return top


def _lesson_parsers(groups: argparse._SubParsersAction) -> None:
    lesson = groups.add_parser("lesson").add_subparsers(dest="action", required=True)
    add = lesson.add_parser("add")
    add.add_argument("--what", required=True)
    add.add_argument("--requirement", required=True)
    add.add_argument("--enforcement", required=True)
    add.add_argument("--record", required=True)
    add.add_argument("--scope")
    close = lesson.add_parser("close")
    close.add_argument("id")
    close.add_argument("--change", required=True)
    rescope = lesson.add_parser("scope")
    rescope.add_argument("id")
    rescope.add_argument("value")
    many = groups.add_parser("lessons").add_subparsers(dest="action", required=True)
    init = many.add_parser("init")
    init.add_argument("folder", type=Path)
    export = many.add_parser("export")
    export.add_argument("--target", type=Path, required=True)
    export.add_argument("--out", required=True)
    end = many.add_parser("end-session")
    end.add_argument("--record", help="default: the orchestration record")
    retro.add_parser(groups)
    goals.add_parser(groups)


def _relay_parsers(groups: argparse._SubParsersAction) -> None:
    groups.add_parser("record")
    for name in ("decide", "approve"):
        relay = groups.add_parser(name)
        relay.add_argument("--item", choices=sorted(classes.ITEMS), required=True)
        relay.add_argument(
            "--record",
            help="a record of this workspace's ledger; default: the orchestration record",
        )
        relay.add_argument(
            "--project-record",
            default="",
            help="the record of a housed project that the decision is about",
        )
        relay.add_argument("--repo", required=True)
        relay.add_argument("--action", required=True)
        relay.add_argument("--risk", action="append", default=[])
    decide = groups.choices["decide"]
    for flag in ("--rule", "--rule-date", "--reason", "--condition", "--proof", "--if-proof-fails"):
        decide.add_argument(flag, required=True)
    decide.add_argument("--council", default="")
    decide.add_argument("--pr-head", default="", help="gh pr view N --json headRefName")
    decide.add_argument("--pr-base", default="", help="gh pr view N --json baseRefName")
    decide.add_argument("--fact", action="append", default=[], help="a fact it rests on")
    git_state.add_parser(groups)
    owner_delete.add_parser(groups)
    void.add_parser(groups)
    sending = groups.add_parser("relay").add_subparsers(dest="action", required=True)
    out = sending.add_parser("send", help="send a relay file unchanged to a session")
    out.add_argument("--file", type=Path, required=True, help="a file that orch decide wrote")
    out.add_argument("--to", required=True, help="the session name")
    groups.choices["approve"].add_argument("--words", required=True)
    groups.choices["approve"].add_argument("--diff", action="store_true")
    groups.choices["approve"].add_argument(
        "--diff-file", type=Path, help="the exact diff, when its text holds angle brackets"
    )
    groups.choices["approve"].add_argument("--sha256", default="", help="the sha256 of --diff-file")
    groups.choices["approve"].add_argument("--board-task", default="", help="the board task id")
    send = groups.add_parser("send")
    send.add_argument("--order", action="store_true", required=True)
    send.add_argument("--to", required=True)
    send.add_argument("--record", required=True)
    for flag in ("--goal", "--limits", "--proof"):
        send.add_argument(flag, default="")
    goal_gate.add_flags(send, required=True)
    report = groups.add_parser("report")
    report.add_argument("--record", required=True)
    report.add_argument("--state", required=True)
    report.add_argument("--summary", required=True)
    report.add_argument("--recommend")
    launch = groups.add_parser("start")
    launch.add_argument("--vendor", choices=start.VENDORS, required=True)
    launch.add_argument("--name", required=True)
    launch.add_argument(
        "--role",
        required=True,
        help="worker starts a session through the session adapter; any other role is printed",
    )
    launch.add_argument(
        "--dir", type=Path, help="the folder a worker works in; required for worker"
    )
    launch.add_argument("--prompt", help="the start prompt file the session adapter sends")
    goal_gate.add_flags(launch, required=False)


def relay(args: argparse.Namespace, writer: messages.Writer) -> str:
    act = messages.Action(
        args.item,
        args.record or record.find(writer.tracker),
        args.repo,
        args.action,
        args.risk,
        args.project_record.strip(),
    )
    if args.group == "approve":
        if args.sha256.strip() and args.diff_file is None:
            raise log.RefusedError("orch approve refuses --sha256 without --diff-file FILE")
        exact = messages.ExactDiff(args.diff_file, args.sha256) if args.diff_file else None
        return writer.approve(act, args.words, args.diff, args.board_task, exact)
    why = messages.Decision(
        args.rule,
        args.rule_date,
        args.reason,
        args.condition,
        args.proof,
        args.if_proof_fails,
        args.council,
        args.pr_head,
        tuple(args.fact),
        args.pr_base,
    )
    return writer.decide(act, why)


def _read(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> str | None:
    if args.group == "accept":
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        root = store.find(cwd, environ)
        seen = accept.Seen(
            voided=lambda stamp: void.reason(root, stamp),
            claimed=lambda stamp: uses.claim(root, stamp),
        )
        return accept.check(text, args.record, args.repo, args.action, seen)
    if args.group == "brief":
        tracker = record.Tracker(log.repo_root(cwd))
        found = record.find(tracker)
        held = tracker.notes(found)
        day = log.utc_now().date().isoformat()
        rendered = brief.render(
            found,
            brief.notes(held),
            commands.session_lines(cwd, environ),
            today=brief.Today(
                goals.brief_lines(held, day),
                goal_gate.brief_lines(held, day),
                brief.read(store.find(cwd, environ), log.repo_root(cwd)),
            ),
        )
        start_steps.mark(cwd, environ)
        return rendered
    return None


def run_install(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    found = store.find(cwd, environ)
    if found is None:
        raise log.RefusedError(commands.NO_STORE.format(cwd=cwd))
    for line in install.run(found.parent, args.release, args.repo, args.dry_run):
        print(line, flush=True)
    return 0


def stop_gate(command: str, args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> str:
    exempt = goal_gate.check(command, args, cwd)
    line, over = pace.order_stop(environ, pace.now_s(), cwd)
    if over and not exempt:
        exempt = goal_gate.spend(
            command,
            args,
            cwd,
            f"{command} refuses a new order: seven_day is at or over today's stop ({line}). "
            "Run orch pace; only the repair of a red CI run or a stop order passes: add "
            f"--purpose repair|stop --purpose-record ID, at most {goal_gate.DAILY} times a day",
        )
    if exempt:
        print(exempt, file=sys.stderr)
    return line


def run_send(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    messages.order(args.to, args.record, args.goal, args.limits, args.proof)
    line = stop_gate("orch send --order", args, cwd, environ)
    limits = f"{args.limits}; {line}"
    text = messages.order(args.to, args.record, args.goal, limits, args.proof)
    print(messages.order_step(args.to))
    print(text)
    return 0


def run_start(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    repo = log.repo_root(cwd)
    root = store.find(cwd, environ)
    live = relay_guard.live_orchestrators(root) if root is not None else []
    ask = start.Request(args.vendor, args.role, args.name, args.dir, args.prompt)
    found = start.plan(ask, repo, root, live)
    if not found.run:
        print(found.note)
        pairs = [f"{key}={value}" for key, value in found.env.items()]
        prefix = ["env", *pairs] if pairs else []
        print(shlex.join([*prefix, *found.argv]))
        return 0
    stop_gate("orch start --role worker", args, cwd, environ)
    done = runner.bounded(found.argv, START_TIMEOUT, env={**environ, **found.env})
    if done.code == runner.TIMED_OUT and not done.out:
        raise log.RefusedError(
            f"the session adapter did not finish within {START_TIMEOUT} s: "
            f"{shlex.join(found.argv)}; check the live list before you start it again"
        )
    sys.stdout.write(done.out)
    sys.stderr.write(done.err)
    return done.code


def run_delegate(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    if args.list:
        print("\n".join(delegate.listing(args)))
        return 0
    found = store.find(cwd, environ)
    if found is None:
        raise log.RefusedError(commands.NO_STORE.format(cwd=cwd))
    ports = delegate.Ports(record.Tracker, log.scanner)
    try:
        lines = delegate.run(args, log.repo_root(cwd), found, ports)
    except delegate.adapters.UsageLimitError as limited:
        print(f"orch: {limited}", file=sys.stderr)
        return 3
    print("\n".join(lines))
    return 0


def run_relay_send(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    print(relay_file.send(store.find(cwd, environ), args.file, args.to))
    return 0


def run_void(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int:
    relay_guard.check("void", cwd, environ)
    tracker = record.Tracker(log.repo_root(cwd))
    text = void.mark(commands.base(cwd, environ), args.stamp, args.reason)
    tracker.comment(args.record or record.find(tracker), text)
    print(text)
    return 0


DIRECT = {
    "install": run_install,
    "send": run_send,
    "delegate": run_delegate,
    "approval": approvals.run,
    "start": run_start,
    "void": run_void,
    "relay": run_relay_send,
    "retro": retro.run,
    "goal": goals.run,
    "cleanup-check": lambda args, _cwd, _environ: git_state.run(args),
    "owner-delete": lambda args, _cwd, _environ: print(owner_delete.run(args)) or 0,
}


def run_relay(args: argparse.Namespace, cwd: Path, environ: dict[str, str]) -> int | None:
    start_steps.gate(args.group, cwd, environ)
    retro.lock(args.group, cwd, environ)
    if (direct := DIRECT.get(args.group)) is not None:
        return direct(args, cwd, environ)
    if (shown := _read(args, cwd, environ)) is not None:
        print(shown)
        return 0
    if args.group not in ("record", "decide", "approve", "report"):
        return None
    session = (
        relay_guard.check(args.group, cwd, environ) if args.group in ("decide", "approve") else ""
    )
    repo = log.repo_root(cwd)
    tracker = record.Tracker(repo)
    if args.group == "record":
        print(record.find(tracker))
        return 0
    found = store.find(cwd, environ)
    clock = relay_file.unique_clock(found)
    writer = messages.Writer(tracker, log.scanner(repo), clock=clock, session=session)
    if args.group == "report":
        print(writer.report(args.record, args.state, args.summary, args.recommend))
        print(messages.send_step(args.record))
        commands.after_relay(args, cwd, environ)
        return 0
    if args.group == "decide":
        landing.check(args.item, args.action)
        folder = runnable.checkout(args.repo, repo)
        runnable.check(args.action, folder)
        runnable.check_revert(args.action, folder)
    text = relay(args, writer)
    commands.after_relay(args, cwd, environ)
    named = args.project_record.strip() or args.record or args.item
    print(relay_file.publish(found, text, named))
    return 0


def _add(args: argparse.Namespace, writer: log.Writer) -> str:
    lesson_id = writer.add(args.what, args.requirement, args.enforcement, args.record, args.scope)
    return f"lesson {lesson_id} added"


def _close(args: argparse.Namespace, writer: log.Writer) -> str:
    writer.close(args.id, args.change)
    return f"lesson {args.id} closed"


def _scope(args: argparse.Namespace, writer: log.Writer) -> str:
    writer.scope(args.id, args.value)
    return f"lesson {args.id} scoped {args.value}"


def _end_session(_args: argparse.Namespace, writer: log.Writer) -> str:
    return f"session ended with {writer.end_session()} lesson(s)"


WRITES = {
    ("lesson", "add"): _add,
    ("lesson", "close"): _close,
    ("lesson", "scope"): _scope,
    ("lessons", "end-session"): _end_session,
}


def run(argv: list[str], cwd: Path, environ: dict[str, str]) -> int:
    args = parser().parse_args(argv)
    if args.group == "lessons" and args.action == "init":
        print(f"lessons folder ready: {log.init(args.folder)}")
        return 0
    relayed = run_relay(args, cwd, environ)
    if relayed is not None:
        return relayed
    shown = commands.run(args, cwd, environ)
    if shown is None:
        shown = pace.run(args, cwd, environ)
    if shown is None:
        shown = automode.run(args, cwd, environ)
    if shown is not None:
        print(shown)
        return 0
    if args.group == "doctor":
        report = doctor.run(cwd, environ)
        print("\n".join(report.lines))
        return 1 if report.failed else 0
    if (args.group, args.action) == ("lessons", "end-session"):
        overseer.require_stopped(store.find(cwd, environ), log.utc_now(), store.alive, store.host())
    root = log.find_root(cwd, environ)
    scan = log.scanner(log.repo_root(cwd))
    if (args.group, args.action) == ("lessons", "end-session"):
        retro.require(cwd, environ, args.record)
    if (args.group, args.action) in WRITES:
        print(
            WRITES[args.group, args.action](
                args, log.Writer(root, scan, commands.member_name(cwd, environ))
            )
        )
        return 0
    repo = log.repo_root(cwd)
    target = args.target.resolve()
    patch = log.export(root, scan, target, target.relative_to(repo).as_posix())
    if missing := log.unscoped(root):
        print(
            f"{len(missing)} open lesson(s) have no scope and were left out: {', '.join(missing)}; "
            "scope each with: orch lesson scope ID local|basicly",
            file=sys.stderr,
        )
    if args.out == "-":
        sys.stdout.write(patch)
    else:
        Path(args.out).write_text(patch, encoding="utf-8")
        print(f"patch written: {args.out}")
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:], Path.cwd(), log.environ())
    except log.RefusedError as refusal:
        print(f"orch: {refusal}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
