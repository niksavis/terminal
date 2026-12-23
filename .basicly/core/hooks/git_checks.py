from __future__ import annotations

import json
import os
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from git_checks_launch import (
    Published,
    adds_commits,
    changed_core,
    common_config,
    core_settings,
    described,
    orch_note,
    orch_refuse,
    project_root,
    run_foreign_hook,
    snapshot,
    with_project_venv,
)
from git_checks_lefthook import Hook, MissingRuntimeError, binary, record, through_lefthook
from git_checks_run import run_specs
from git_checks_selftest import self_test
from git_checks_specs import DispatcherMissingError, load

STAGES = ("pre-commit", "commit-msg", "pre-push", "post-commit", "post-merge")
MODES = ("launch", "dispatch")
USAGE = (
    "use: git_checks.py [launch|dispatch] <pre-commit|commit-msg|pre-push|post-commit|"
    "post-merge> [git hook arguments], or git_checks.py <stage> --self-test"
)
DISPATCHER_MISSING = "managed Git dispatcher did not run; run `basicly hooks-build`"
PUSH_SKIPPED = "basicly hook: pre-push skipped: the push only deletes refs or adds no commit"
FAILURES = (OSError, ValueError, KeyError, subprocess.SubprocessError)


def finish(stage: str, root: Path, outcome: tuple[int, str], published: Published | None) -> int:
    code, failed = outcome
    if published is not None and code == 0:
        module, state = published
        module.publish(state)
    if code == 0 and stage == "pre-push":
        orch_note(root, last="pushing: the pre-push checks passed")
    if code != 0:
        orch_refuse(root, f"{stage} hook {failed or 'check'} refused")
    return code


def checks(
    stage: str, run_root: Path, env: dict[str, str], arguments: list[str]
) -> tuple[int, str]:
    specs, command_env = load(run_root, stage, env)
    job_env = with_project_venv(run_root, {**env, **command_env})
    keep_going = stage in {"pre-commit", "commit-msg"}
    return run_specs(specs, run_root, job_env, arguments, keep_going=keep_going)


def in_process(hook: Hook) -> tuple[int, str]:
    return checks(hook.stage, hook.run_root, hook.env, hook.arguments)


type Runner = Callable[[Hook], tuple[int, str]]


def launch(stage: str, arguments: list[str], root: Path, runner: Runner) -> int:
    env = {**os.environ, "BASICLY_HOOK_ARGS": json.dumps(arguments)}
    raw = sys.stdin.buffer.read() if stage == "pre-push" else None
    if raw is not None:
        env["BASICLY_PUSH_REFS"] = raw.decode("utf-8", "replace")
        if not adds_commits(root, env["BASICLY_PUSH_REFS"]):
            print(PUSH_SKIPPED, file=sys.stderr)
            return 0
    foreign = run_foreign_hook(root, stage, arguments, raw)
    if foreign:
        return foreign
    with tempfile.TemporaryDirectory(prefix="basicly-hook-") as directory:
        published, run_root = snapshot(stage, root, Path(directory), env)
        hook = Hook(stage, root, run_root, env, arguments, raw, Path(directory))
        try:
            outcome = runner(hook)
        except DispatcherMissingError:
            print(DISPATCHER_MISSING, file=sys.stderr)
            return 2
        return finish(stage, root, outcome, published)


def run_stage(stage: str, arguments: list[str], runner: Runner) -> int:
    root = project_root()
    config = common_config(root)
    before = core_settings(config)
    code = launch(stage, arguments, root, runner)
    return changed_core(stage, config, before) or code


def dispatch(stage: str) -> int:
    arguments = json.loads(os.environ.get("BASICLY_HOOK_ARGS", "[]"))
    try:
        code, failed = checks(stage, project_root(), dict(os.environ), arguments)
    except DispatcherMissingError:
        print(DISPATCHER_MISSING, file=sys.stderr)
        code, failed = 2, ""
    except FAILURES as exc:
        print(f"basicly hook failed: {described(exc)}", file=sys.stderr)
        code, failed = 2, ""
    record(code, failed)
    return code


def launched(stage: str, arguments: list[str]) -> int:
    binary(project_root())
    return run_stage(stage, arguments, through_lefthook)


def run_mode(mode: str, stage: str, rest: list[str]) -> int:
    if mode == "dispatch":
        return dispatch(stage)
    if mode == "launch":
        return launched(stage, rest)
    return run_stage(stage, rest, in_process)


def main(argv: list[str]) -> int:
    mode = argv[0] if argv and argv[0] in MODES else ""
    words = argv[1:] if mode else argv
    if not words or words[0] not in STAGES:
        print(USAGE, file=sys.stderr)
        return 2
    stage, rest = words[0], words[1:]
    if not mode and rest == ["--self-test"]:
        return self_test(stage)
    try:
        return run_mode(mode, stage, rest)
    except MissingRuntimeError as exc:
        print(f"basicly hook failed: {exc}", file=sys.stderr)
        return 2
    except FAILURES as exc:
        print(f"basicly hook failed: {described(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
