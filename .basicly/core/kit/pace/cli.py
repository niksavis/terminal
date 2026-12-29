from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pace_base
import pace_codex
import pace_config
import pace_hook
import pace_hosts
import pace_plan
import pace_resume
import pace_setup
import pace_state
import pace_text
from pace_windows import by_length

if TYPE_CHECKING:
    from pace_settings import Settings

HOSTS = pace_base.HOSTS
NEXT = -1
NO_CLAUDE = "no usage reading of Claude Code on this machine"
NO_CODEX = "no Codex session file of the last days on this machine"
NO_LIMITS = "the newest Codex session files hold no usage numbers"
FIX_CLAUDE = "run 'basicly-pace init --host claude', then send one message in Claude Code"
FIX_CODEX = "run one Codex turn, or set CODEX_HOME"


SETUP = {
    "init": "show what this user needs for the host, then write it",
    "uninstall": "remove exactly what init wrote for the host",
    "status": "say if the host is installed and current",
}


def epoch(given: str) -> int:
    if not given.isdecimal() or int(given) == 0:
        raise argparse.ArgumentTypeError(f"--wait takes a reset time in epoch seconds, not {given}")
    return int(given)


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="basicly-pace",
        description="Print each usage window, its burn, its percent at the reset and one advice.",
    )
    verbs = parser.add_subparsers(dest="verb", required=True)
    shown = verbs.add_parser("show", help="print the pace of each host (the default)")
    shown.add_argument("--host", choices=HOSTS, help="only this host")
    shown.add_argument("--json", action="store_true", help=f"print {pace_text.SCHEMA}")
    verbs.add_parser("settings", help="print the settings in use and the file that sets them")
    hooked = verbs.add_parser("hook", help="answer a host hook: one line when the advice changes")
    hooked.add_argument("--host", choices=HOSTS, required=True)
    again = verbs.add_parser("resume", help="print the next reset, or wait until it passed")
    again.add_argument("--host", choices=HOSTS, required=True)
    form = again.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true", help=f"print {pace_resume.SCHEMA}")
    form.add_argument(
        "--wait",
        type=epoch,
        nargs="?",
        const=NEXT,
        metavar="EPOCH",
        help="wait until this reset passed; without a value, the reset of the running window",
    )
    saved = verbs.add_parser("record", help="save the status line JSON on stdin; print nothing")
    saved.add_argument("--host", choices=("claude",), required=True)
    saved.add_argument("--line", action="store_true", help="then print one short status line")
    for name, text in SETUP.items():
        verb = verbs.add_parser(name, help=text)
        verb.add_argument("--host", choices=HOSTS, required=True)
        if name != "status":
            verb.add_argument("--yes", action="store_true", help="write without a question")
    bare = not argv or (argv[0].startswith("-") and argv[0] not in {"-h", "--help"})
    return parser.parse_args(["show", *argv] if bare else argv)


def gather(name: str, environ: Mapping[str, str], now: int, settings: Settings) -> pace_text.Host:
    found = pace_state.read(pace_state.folder(environ)).get(name, [])
    missing, fix = NO_CLAUDE, FIX_CLAUDE
    if name == "codex":
        files, windows = pace_codex.read(pace_codex.sessions(environ), now)
        found = [*found, *windows]
        missing, fix = NO_LIMITS if files else NO_CODEX, FIX_CODEX
    limit = settings.age_limit(name)
    windows = pace_state.drop_left(by_length(found, now))
    paces = [pace_plan.pace(w, now, limit, settings) for w in windows]
    decision = pace_plan.decide(paces, now, settings)
    if paces:
        missing = fix = ""
    working = pace_hook.at_work(pace_state.folder(environ), name, now)
    return pace_text.Host(name, tuple(paces), decision, limit, missing, fix, working)


def show(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    now: int,
    out: TextIO,
    settings: Settings,
) -> int:
    hosts = [gather(n, environ, now, settings) for n in HOSTS if args.host in {None, n}]
    hosts = [h for h in hosts if h.paces] or hosts
    if args.json:
        out.write(json.dumps(pace_text.document(hosts, now), indent=2) + "\n")
    else:
        out.write(pace_text.text(hosts, now))
    return 0


def resume(
    args: argparse.Namespace, environ: Mapping[str, str], now: int, settings: Settings
) -> int:
    def look(at: int) -> pace_text.Host:
        return gather(args.host, environ, at, settings)

    host = look(now)
    if args.json:
        sys.stdout.write(json.dumps(pace_resume.document(host, now, settings), indent=2) + "\n")
        return 0
    if args.wait is None:
        sys.stdout.write(pace_resume.text(host, now, settings))
        return 0
    found, _ = pace_resume.find(host, now, settings)
    until = args.wait
    if until == NEXT:
        until = found.window.resets_at if found is not None else None
    if until is None:
        shown = pace_resume.text(host, now, settings)
        sys.stderr.write(f"basicly-pace: no reset to wait for: {shown}")
        return 1
    if until > now + pace_resume.FARTHEST_S:
        sys.stderr.write(
            "basicly-pace: --wait takes a reset time of the next 24 hours in epoch seconds\n"
        )
        return 2
    code, line = pace_resume.wait(until, look, settings)
    sys.stdout.write(line)
    return code


def record(data: bytes, environ: Mapping[str, str], now: int, err: TextIO) -> int:
    try:
        pace_state.record(data, pace_state.folder(environ), now)
    except ValueError:
        err.write("basicly-pace: stdin is not the status line JSON of Claude Code\n")
        return 1
    except OSError as error:
        err.write(
            f"basicly-pace: cannot write the usage reading: {error.strerror}; "
            f"set {pace_state.DIR_ENV} to a folder that you can write\n"
        )
        return 1
    return 0


def hook(name: str, environ: Mapping[str, str], out: TextIO, err: TextIO) -> int:
    def look(now: int) -> tuple[pace_text.Host, Settings]:
        settings = pace_config.read(environ)
        return gather(name, environ, now, settings), settings

    where = pace_state.folder(environ)
    try:
        out.write(pace_hook.run(sys.stdin.buffer.read(), name, where, look))
    except (pace_config.ConfigError, OSError) as error:
        err.write(f"basicly-pace: {error}\n")
    return 0


def short(environ: Mapping[str, str], now: int, out: TextIO) -> int:
    try:
        settings = pace_config.read(environ)
    except pace_config.ConfigError:
        out.write("pace: wrong settings file, run basicly-pace settings\n")
        return 0
    out.write(pace_text.short(gather("claude", environ, now, settings)) + "\n")
    return 0


def setup(args: argparse.Namespace, environ: Mapping[str, str], out: TextIO, err: TextIO) -> int:
    where = pace_hosts.place(args.host, environ)
    agree = pace_setup.agree(out, yes=getattr(args, "yes", False))
    job = pace_setup.Job(where, out, agree)
    try:
        if args.verb == "init":
            return pace_setup.init(job, environ)
        if args.verb == "uninstall":
            return pace_setup.uninstall(job, pace_state.folder(environ))
        return pace_setup.status(job, environ)
    except pace_setup.SetupError as error:
        err.write(f"basicly-pace: {error}\n")
    except UnicodeEncodeError:
        err.write(
            f"basicly-pace: {where.settings} holds text that cannot be shown; nothing was changed\n"
        )
    except OSError as error:
        err.write(f"basicly-pace: {error.filename}: {error.strerror}\n")
    return 1


def report(args: argparse.Namespace, environ: Mapping[str, str], now: int) -> int:
    try:
        settings = pace_config.read(environ)
    except pace_config.ConfigError as error:
        sys.stderr.write(f"basicly-pace: {error}\n")
        return 2
    if args.verb == "resume":
        return resume(args, environ, now, settings)
    if args.verb == "settings":
        sys.stdout.write(pace_config.text(settings, pace_config.place(environ)))
        return 0
    return show(args, environ, now, sys.stdout, settings)


def main(argv: list[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse(given)
    except SystemExit as stop:
        if stop.code and given[:1] == ["hook"]:
            return 1
        raise
    environ, now = dict(os.environ), int(time.time())
    if args.verb == "record":
        code = record(sys.stdin.buffer.read(), environ, now, sys.stderr)
        return code or (short(environ, now, sys.stdout) if args.line else 0)
    if args.verb in SETUP:
        return setup(args, environ, sys.stdout, sys.stderr)
    if args.verb == "hook":
        return hook(args.host, environ, sys.stdout, sys.stderr)
    return report(args, environ, now)


if __name__ == "__main__":
    sys.exit(main())
