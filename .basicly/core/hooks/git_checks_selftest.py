from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from git_checks_launch import clean_env, project_root
from git_checks_run import SUBPROCESS_ONLY, run_specs, utf8_process
from git_checks_specs import MANAGED_CONFIG, SPECS_KEY, DispatcherMissingError, SpecError, load

GOOD_PROBE = """import os, sys
from pathlib import Path
ok = sys.argv[1:] == ["probe.txt"] and Path.cwd() == Path(__file__).parent
sys.exit(0 if ok and os.environ.get("GIT_CHECKS_PROBE") == "1" else 4)
"""
FAIL_PROBE = "raise SystemExit(3)\n"
EXPECTED = (3, "fail")
SCAN_ID = "secret-scan"
SCAN_REFUSAL = "secret-scan: possible secret(s) in staged content"


def planted_secret() -> str:
    return "aws = " + "".join(("AK", "IA", "QWERTYUIOP", "ASDFGH")) + "\n"


def _spec(name: str, files: str, *, always_run: bool) -> dict:
    return {
        "id": name,
        "script": f"{name}.py",
        "stage": "pre-commit",
        "always_run": always_run,
        "files": files,
        "manager": "git",
        **dict.fromkeys(("pass_filenames",), True),
    }


def _stage(repo: Path, env: dict[str, str], name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    for command in (["git", "init", "-q"], ["git", "add", name]):
        subprocess.run(command, cwd=repo, env=env, capture_output=True, check=True)  # nosec B603 B607


@contextmanager
def _captured(sink: IO[bytes]) -> Iterator[None]:
    sys.stdout.flush()
    sys.stderr.flush()
    saved = [os.dup(1), os.dup(2)]
    os.dup2(sink.fileno(), 1)
    os.dup2(sink.fileno(), 2)
    try:
        yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        for target, copy in zip((1, 2), saved, strict=True):
            os.dup2(copy, target)
            os.close(copy)


def _scanned(scan: dict, repo: Path, env: dict[str, str]) -> tuple[tuple[int, str], str]:
    with tempfile.TemporaryFile() as sink:
        with _captured(sink):
            outcome = run_specs([scan], repo, env, [])
        sink.seek(0)
        return outcome, sink.read().decode("utf-8", "replace")


def secret_probe(root: Path, stage: str, specs: list[dict]) -> str | None:
    scan = next((spec for spec in specs if spec["id"] == SCAN_ID), None)
    if scan is None:
        return f"the {stage} checks hold no {SCAN_ID} check, so no planted secret was tested"
    with tempfile.TemporaryDirectory(prefix="basicly-self-test-") as directory:
        repo = Path(directory).resolve()
        env = clean_env()
        (repo / scan["script"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / scan["script"], repo / scan["script"])
        _stage(repo, env, "clean.txt", "clean\n")
        clean, clean_text = _scanned(scan, repo, env)
        _stage(repo, env, "planted.txt", planted_secret())
        planted, planted_text = _scanned(scan, repo, env)
    if clean != (0, ""):
        return f"{SCAN_ID} refused a clean commit: {clean_text.strip()[:300]}"
    if planted[0] == 0 or SCAN_REFUSAL not in planted_text:
        return f"{SCAN_ID} let a planted secret through"
    return None


def probe() -> str | None:
    with tempfile.TemporaryDirectory(prefix="basicly-self-test-") as directory:
        repo = Path(directory).resolve()
        env = {**clean_env(), "GIT_CHECKS_PROBE": "1"}
        _stage(repo, env, "probe.txt", "probe\n")
        (repo / "pass.py").write_text(GOOD_PROBE, encoding="utf-8")
        (repo / "fail.py").write_text(FAIL_PROBE, encoding="utf-8")
        specs = [
            _spec("pass", r"\.txt$", always_run=False),
            _spec("skipped", r"\.none$", always_run=False),
            _spec("fail", "", always_run=True),
        ]
        before = (dict(os.environ), Path.cwd(), list(sys.path), list(sys.argv))
        outcome = run_specs(specs, repo, env, [])
        after = (dict(os.environ), Path.cwd(), list(sys.path), list(sys.argv))
    if outcome != EXPECTED:
        return f"the pipeline probe returned {outcome}, not {EXPECTED}"
    if after != before:
        return "the pipeline probe left the environment, folder, path or arguments changed"
    return None


def self_test(stage: str) -> int:
    root = project_root()
    source = SPECS_KEY if os.environ.get(SPECS_KEY) else MANAGED_CONFIG.as_posix()
    try:
        specs, _ = load(root, stage, os.environ)
    except DispatcherMissingError:
        print(f"git_checks self-test: {source} configures no {stage} checks", file=sys.stderr)
        return 1
    except SpecError as error:
        print(f"git_checks self-test: {error}", file=sys.stderr)
        return 1
    missing = [spec["script"] for spec in specs if not (root / spec["script"]).is_file()]
    problems = [f"{script} is missing" for script in missing]
    try:
        problems.append(probe() or "")
        if not missing:
            problems.append(secret_probe(root, stage, specs) or "")
    except (OSError, subprocess.CalledProcessError) as error:
        problems.append(f"the pipeline probe could not run: {error}")
    problems = [problem for problem in problems if problem]
    for problem in problems:
        print(f"git_checks self-test: {problem}", file=sys.stderr)
    if problems:
        return 1
    mode = "in-process" if utf8_process() else "as subprocesses, because the locale is not UTF-8"
    apart = (
        f"; always as subprocesses: {', '.join(sorted(SUBPROCESS_ONLY))}" if SUBPROCESS_ONLY else ""
    )
    noun = "check" if len(specs) == 1 else "checks"
    print(
        f"git_checks self-test: {stage}: {len(specs)} {noun} from {source} run {mode}{apart}; "
        f"the pipeline probe passed; {SCAN_ID} passed a clean commit and refused a planted secret"
    )
    return 0
