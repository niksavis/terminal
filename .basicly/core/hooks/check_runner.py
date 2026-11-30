from __future__ import annotations

import importlib.util
import json
import os
import subprocess  # nosec B404
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

CONFIG_FILE = "basicly.toml"

FRAGMENT_DIR = "basicly.d"

VENV_CONFIG = Path(".venv") / "pyvenv.cfg"


def interpreter_home(repo_root: Path) -> Path:

    try:
        lines = (repo_root / VENV_CONFIG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return Path(sys.base_prefix)
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == "home" and value.strip():
            return Path(value.strip())
    return Path(sys.base_prefix)


def interpreter_target(home: Path) -> str | None:

    try:
        return home.resolve(strict=True).as_posix()
    except OSError:
        return None


def interpreter_swap_notice(home: Path, before: str | None) -> str | None:

    after = interpreter_target(home)
    if after == before:
        return None
    return (
        f"the Python behind this run changed while it ran: {before or 'missing'} -> "
        f"{after or 'missing'} (through {home}). A `uv python upgrade` or "
        "`uv python install --upgrade` moves every uv venv to the new patch release, so a "
        "check that ran during the swap fails for that reason, not for this change. "
        "Run the checks again."
    )


def project_root() -> Path:

    cwd = Path.cwd()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / ".git").exists():
            return candidate
    return cwd


def _documents(repo_root: Path) -> list[tuple[str, dict]]:
    return [
        (path.name, tomllib.loads(path.read_text(encoding="utf-8")))
        for path in (
            repo_root / CONFIG_FILE,
            *sorted((repo_root / FRAGMENT_DIR).glob("*.toml")),
            repo_root / "basicly.local.toml",
        )
        if path.exists()
    ]


def _declared_checks(repo_root: Path) -> list[tuple[str, object]]:

    found: list[tuple[str, object]] = []
    for name, document in _documents(repo_root):
        section = document.get("verify", {})
        checks = section.get("checks") if isinstance(section, dict) else None
        if isinstance(checks, list):
            additions = [(name, entry) for entry in checks]
            found = additions if name == "basicly.local.toml" else [*found, *additions]
    return found


def _mode_entries(repo_root: Path, mode: str | None) -> list[dict]:

    entries: list[dict] = []
    for source, entry in _declared_checks(repo_root):
        if not isinstance(entry, dict):
            raise SystemExit(f"{source}: [[verify.checks]] entry must be a table")
        name = entry.get("name")
        command = entry.get("command")
        modes = entry.get("modes")
        fix_command = entry.get("fix_command")
        if not (isinstance(name, str) and name.strip()):
            raise SystemExit(f"{source}: a [[verify.checks]] entry is missing 'name'")
        if not (isinstance(command, list) and command and all(isinstance(a, str) for a in command)):
            raise SystemExit(f"{source}: check {name!r} needs a 'command' list of strings")
        if not (isinstance(modes, list) and all(isinstance(m, str) for m in modes)):
            raise SystemExit(f"{source}: check {name!r} needs a 'modes' list of strings")
        if fix_command is not None and not (
            isinstance(fix_command, list)
            and fix_command
            and all(isinstance(a, str) for a in fix_command)
        ):
            raise SystemExit(f"{source}: check {name!r} 'fix_command' must be a list of strings")
        try:
            _hook_module("change_scope").parse_inputs(
                entry.get("inputs"), f"{source}: check {name!r}"
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        for flag in ("exclusive", "fix_paths"):
            if not isinstance(entry.get(flag, False), bool):
                raise SystemExit(f"{source}: check {name!r} '{flag}' must be true or false")
        if mode is None or mode in modes:
            entries.append(entry)
    return entries


def _hook_module(name: str) -> Any:
    source = Path(__file__).with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"basicly_hook_{name}", source)
    if spec is None or spec.loader is None:
        raise ValueError(f"hook runtime {name}.py is missing; run basicly install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def resolve_command(command: list[str], repo_root: Path) -> list[str]:
    return _hook_module("command_paths").resolve_command(command, repo_root)


def load_checks(repo_root: Path, mode: str) -> list[tuple[str, list[str]]]:
    return [
        (str(entry["name"]).strip(), list(entry["command"]))
        for entry in _mode_entries(repo_root, mode)
    ]


def load_exclusive(repo_root: Path, mode: str) -> frozenset[str]:
    return frozenset(
        str(entry["name"]).strip()
        for entry in _mode_entries(repo_root, mode)
        if entry.get("exclusive", False)
    )


Fix = tuple[str, list[str], str | None, bool]


def load_fixes(repo_root: Path, mode: str) -> list[Fix]:

    fixes: list[Fix] = []
    for entry in _mode_entries(repo_root, mode):
        fix_command = entry.get("fix_command")
        if not fix_command:
            continue
        suffix = entry.get("staged_suffix")
        fixes.append((
            str(entry["name"]).strip(),
            list(fix_command),
            suffix if isinstance(suffix, str) and suffix else None,
            entry.get("fix_paths", False) is True,
        ))
    return fixes


def load_inputs(repo_root: Path, mode: str) -> dict[str, list[str]]:

    declared: dict[str, list[str]] = {}
    for entry in _mode_entries(repo_root, mode):
        globs = entry.get("inputs")
        if globs:
            declared[str(entry["name"]).strip()] = [str(g) for g in globs]
    return declared


def _affected_module() -> Any:
    source = Path(__file__).with_name("affected_checks.py")
    spec = importlib.util.spec_from_file_location("basicly_hook_affected_checks", source)
    if spec is None or spec.loader is None:
        raise ValueError("affected check runtime is missing; run basicly install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _selection(repo_root: Path, checks: list[tuple[str, list[str]]]) -> dict | None:
    section = None
    for _, document in _documents(repo_root):
        verify = document.get("verify", {})
        if isinstance(verify, dict) and "affected" in verify:
            section = verify["affected"]
    if section is None:
        return None
    module = _affected_module()
    names = [entry["name"].strip() for entry in _mode_entries(repo_root, None)]
    provider = module.parse_provider(section, names)
    return module.select(
        repo_root,
        provider,
        [name for name, _ in checks],
        snapshot_tree=os.environ.get("BASICLY_SNAPSHOT_TREE"),
    )


def _record_selection(repo_root: Path, plan: dict, outcomes: list[dict]) -> None:
    path = repo_root / ".basicly/usage/affected-run.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps({"selection": plan, "checks": outcomes}, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _git_output(repo_root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(  # nosec B603 B607
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError:
        return None
    return None if proc.returncode != 0 else proc.stdout


def _git_lines(repo_root: Path, *args: str) -> list[str] | None:
    out = _git_output(repo_root, *args)
    return None if out is None else [line for line in out.splitlines() if line]


def diff_paths(repo_root: Path) -> list[str] | None:

    out = _git_output(repo_root, "diff", "--cached", "--name-only", "-z")
    return None if out is None else [path for path in out.split("\0") if path]


def scoped_skips(repo_root: Path, mode: str, changed: list[str] | None = None) -> dict[str, str]:

    if not (declared := load_inputs(repo_root, mode)):
        return {}
    changed = diff_paths(repo_root) if changed is None else changed
    if not changed:
        return {}
    skips: dict[str, str] = {}
    matcher = _hook_module("check_reuse").matcher
    for name, globs in declared.items():
        if not any(matcher(tuple(globs)).match(path) for path in changed):
            skips[name] = f"no changed path matches its inputs ({' '.join(globs)})"
    return skips


def apply_fixes(repo_root: Path, mode: str) -> int:

    fixes = load_fixes(repo_root, mode)
    if not fixes:
        return 0

    staged = _git_lines(repo_root, "diff", "--cached", "--name-only", "--diff-filter=ACM")
    dirty_before = _git_lines(repo_root, "diff", "--name-only")
    if staged is None or dirty_before is None:
        print("skipping auto-fix: cannot read the git index", file=sys.stderr)
        return 0
    if not staged:
        return 0

    applied, failed = _run_fixers(repo_root, fixes, staged, load_inputs(repo_root, mode))
    if applied:
        _restage_fixed(repo_root, dirty_before, applied)
    for failure in failed:
        print(f"{failure}; the commit stops: repair it, then commit again", file=sys.stderr)
    return 1 if failed else 0


def _run_fixers(
    repo_root: Path,
    fixes: list[Fix],
    staged: list[str],
    inputs: dict[str, list[str]] | None = None,
) -> tuple[list[str], list[str]]:
    applied: list[str] = []
    failed: list[str] = []
    for name, command, suffix, paths in fixes:
        targets = _hook_module("fix_scope").targets(
            name, suffix, staged, inputs or {}, _hook_module("check_reuse").matcher
        )
        if targets and suffix is None and not paths:
            targets = []
        if targets is None:
            continue
        print(f"auto-fix {name}: {len(targets) or 'its own'} staged file(s)")
        try:
            result = subprocess.run(
                resolve_command(command, repo_root) + targets, cwd=repo_root, check=False
            )  # nosec B603
        except OSError as exc:
            failed.append(f"auto-fix {name} could not run: {exc.strerror or exc}")
            continue
        if result.returncode != 0:
            failed.append(f"auto-fix {name} exited {result.returncode}")
            continue
        applied.append(name)
    return applied, failed


def _restage_fixed(repo_root: Path, dirty_before: list[str], applied: list[str]) -> None:
    dirty_after = _git_lines(repo_root, "diff", "--name-only")
    if dirty_after is None:
        print("skipping re-stage: cannot read the git working tree", file=sys.stderr)
        return
    restage = sorted(set(dirty_after) - set(dirty_before))
    if not restage:
        return
    if _git_lines(repo_root, "add", "--", *restage) is None:
        print(f"auto-fix changed {', '.join(restage)} but re-staging failed", file=sys.stderr)
        return
    print(f"auto-fixed and re-staged ({', '.join(applied)}): {', '.join(restage)}")


def _planned_skips(
    repo_root: Path,
    mode: str,
    checks: list[tuple[str, list[str]]],
    scope: tuple[bool, list[str] | None],
) -> tuple[dict | None, dict[str, str]]:
    scope_to_diff, changed = scope
    if changed is not None:
        return None, scoped_skips(repo_root, mode, changed)
    selection = _selection(repo_root, checks) if scope_to_diff else None
    if selection is not None:
        skips = {
            name: selection["reasons"][name]
            for name, _ in checks
            if name not in selection["selected"]
        }
        if selection["fallback"]:
            print(f"affected checks: {selection['fallback']}")
    else:
        skips = scoped_skips(repo_root, mode) if scope_to_diff else {}
    return selection, skips


def run_checks(
    repo_root: Path, mode: str, *, scope_to_diff: bool = False, changed: list[str] | None = None
) -> int:

    fail_fast = load_fail_fast(repo_root)
    checks = load_checks(repo_root, mode)
    if not checks:
        print(f"No verify checks configured for mode '{mode}' in {CONFIG_FILE}; nothing to gate.")
        return 0
    selection, skips = _planned_skips(repo_root, mode, checks, (scope_to_diff, changed))
    known = changed if changed is not None else diff_paths(repo_root) if scope_to_diff else None
    scope = _hook_module("change_scope")
    checks = scope.file_scoped(repo_root, _mode_entries(repo_root, mode), checks, known, skips)
    if selection and selection["invalid_snapshot"]:
        print(f"affected checks failed: {selection['fallback']}", file=sys.stderr)
        _record_selection(repo_root, selection, [])
        return 1
    home = interpreter_home(repo_root)
    interpreter_before = interpreter_target(home)
    reuse = _hook_module("check_reuse")
    at = reuse.key(repo_root, interpreter_before)
    declared = load_inputs(repo_root, mode)
    scoped = reuse.input_keys(
        repo_root,
        at,
        [(name, command, declared[name]) for name, command in checks if name in declared],
    )
    keys = {name: scoped.get(name, at) for name, _ in checks}
    for name, key in keys.items():
        if key is not None and name in reuse.passed(repo_root, key):
            skips.setdefault(name, "passed with these inputs in an earlier hook run")
    total_start = time.perf_counter()
    execution = _hook_module("check_execution")
    share = _hook_module("cpu_share")
    jobs = load_jobs(repo_root)
    outcomes, failed = execution.run(
        repo_root,
        execution.Plan(checks, skips, fail_fast, jobs, load_exclusive(repo_root, mode)),
        lambda command, root: share.expand(resolve_command(command, root), jobs),
    )
    total_elapsed = time.perf_counter() - total_start
    passes: dict[str, list[str]] = {}
    for r in outcomes:
        if r["disposition"] == "executed" and r["returncode"] == 0 and keys[r["name"]]:
            passes.setdefault(keys[r["name"]], []).append(r["name"])
    reuse.record(repo_root, passes)
    if selection is not None:
        _record_selection(repo_root, selection, outcomes)
    blocked = [r["name"] for r in outcomes if r["disposition"] == "not-run"]
    ran = len(checks) - len(skips) - len(blocked)
    tail = f" ({len(skips)} skipped: {', '.join(sorted(skips))})" if skips else ""
    tail += f" ({len(blocked)} not run: {', '.join(blocked)})" if blocked else ""
    if failed:
        print(
            f"checks failed: {ran - len(failed)}/{ran} passed in {total_elapsed:.2f}s "
            f"(failed: {', '.join(failed)}){tail}",
            file=sys.stderr,
        )
        notice = interpreter_swap_notice(home, interpreter_before)
        if notice:
            print(f"checks: {notice}", file=sys.stderr)
        return 1
    print(f"checks passed: {ran}/{ran} in {total_elapsed:.2f}s{tail}")
    return 0


def load_fail_fast(repo_root: Path) -> bool:
    return _boolean_option(repo_root, "fail_fast")


def load_jobs(repo_root: Path) -> int:
    jobs: object = 1
    for _, document in _documents(repo_root):
        section = document.get("verify", {})
        if isinstance(section, dict) and "jobs" in section:
            jobs = section["jobs"]
    try:
        return _hook_module("cpu_share").resolve_jobs(jobs)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def load_cache(repo_root: Path) -> bool:
    return _boolean_option(repo_root, "cache")


def _boolean_option(repo_root: Path, name: str) -> bool:
    enabled = False
    for _, document in _documents(repo_root):
        section = document.get("verify", {})
        if isinstance(section, dict) and name in section:
            enabled = section[name]
    if not isinstance(enabled, bool):
        raise SystemExit(f"verify.{name} must be true or false")
    return enabled
