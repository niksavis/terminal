from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_copilot
from guard_commands import (
    lefthook_guard,
    lefthook_guard_could_fire,
    pkill_self_match,
    rg_replace_guard,
)
from guard_git import discard_guard, discard_guard_could_fire
from guard_github import DELETE_CHECK
from guard_paths import credential_read_guard, protect_generated, protect_generated_could_fire
from guard_redaction import token_redaction
from guard_scripts import script_check
from guard_shell import Outcome
from guard_start import start
from guard_steps import after_tool, before_write, note_refusal, on_prompt
from guard_stop import on_failure, on_stop
from guard_tests import local_test_guard, local_test_guard_could_fire
from guard_traps import bare_var_guard, pipe_status_guard, unsplit_loop_guard
from guard_windows import windows_could_fire, windows_guard

HOOKS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = HOOKS_DIR / "fixtures"
DEFAULT_WRITE_TOOLS = ("Edit", "Write", "NotebookEdit")
FAILURE_LOG = Path(".basicly") / "usage" / "guard-failures.log"
CRASHES = (
    OSError,
    ValueError,
    TypeError,
    AttributeError,
    LookupError,
    RuntimeError,
    re.error,
)
USAGE = (
    "use: guard.py claude pre|post|start|project|prompt, guard.py codex pre|start, "
    "guard.py copilot pre, guard.py --fixtures codex|copilot, or guard.py --bench [--limit-ms N] "
    "[--firing-limit-ms N] [--runs N]"
)
CODEX_TOOLS = {"Bash": "Bash", "Edit": "apply_patch", "Write": "apply_patch"}
CODEX_TOOLS["NotebookEdit"] = "apply_patch"
CODEX_FIELDS = {
    "hook_event_name": "PreToolUse",
    "model": "fixture",
    "permission_mode": "default",
    "session_id": "fixture",
    "transcript_path": None,
    "turn_id": "fixture",
    "tool_use_id": "fixture",
}
CODEX_REFUSED = "guard: refused\n"


class Check(NamedTuple):
    check_id: str
    tools: tuple[str, ...]
    run: Callable[[dict], Outcome | None]
    could_fire: Callable[[dict], bool] | None = None


PRE_CHECKS: tuple[Check, ...] = (
    Check("tier-injection", ("Agent",), script_check("../kit/tier/claude_tier_hook.py")),
    Check(
        "protect-generated", DEFAULT_WRITE_TOOLS, protect_generated, protect_generated_could_fire
    ),
    Check("unsplit-loop-guard", ("Bash",), unsplit_loop_guard),
    Check("pipe-status-guard", ("Bash",), pipe_status_guard),
    Check("pkill-self-match", ("Bash",), pkill_self_match),
    Check("lefthook-guard", ("Bash",), lefthook_guard, lefthook_guard_could_fire),
    Check("bare-var-guard", ("Bash",), bare_var_guard),
    Check("rg-replace-guard", ("Bash",), rg_replace_guard),
    Check("discard-guard", ("Bash",), discard_guard, discard_guard_could_fire),
    Check("credential-read-guard", ("Bash", "PowerShell", "Read", "Grep"), credential_read_guard),
    Check(
        "local-test-guard", ("Bash", "PowerShell"), local_test_guard, local_test_guard_could_fire
    ),
    Check(*DELETE_CHECK),
    Check("windows-program-guard", ("Bash",), windows_guard, windows_could_fire),
    Check("step-nudge", ("Edit", "Write", "MultiEdit", "NotebookEdit"), before_write),
)
CLAUDE_ONLY = frozenset({"step-nudge", "step-record"})
POST_CHECKS: tuple[Check, ...] = (
    Check("tool-usage", ("Bash", "Skill"), script_check("tool-usage.py")),
    Check("token-redaction", ("Bash",), token_redaction),
    Check("step-record", ("Skill", "Agent"), after_tool),
)
FAILURE_CHECKS: tuple[Check, ...] = (Check("step-failure", ("Bash", "PowerShell"), on_failure),)
PROJECT_CHECKS: tuple[Check, ...] = (
    Check("headroom-guard", DEFAULT_WRITE_TOOLS, script_check("headroom-guard.py")),
)
BRIEF = script_check("session-brief.py", [])


def for_codex(checks: tuple[Check, ...]) -> tuple[Check, ...]:
    found = []
    for check in checks:
        if check.check_id in CLAUDE_ONLY:
            continue
        tools = tuple(
            dict.fromkeys(CODEX_TOOLS[tool] for tool in check.tools if tool in CODEX_TOOLS)
        )
        if tools:
            found.append(check._replace(tools=tools))
    return tuple(found)


CODEX_PRE_CHECKS = for_codex(PRE_CHECKS)
COPILOT_PRE_CHECKS = guard_copilot.for_copilot(
    tuple(check for check in PRE_CHECKS if check.check_id not in CLAUDE_ONLY)
)


def failure_log(payload: dict) -> Path:
    start = Path(str(payload.get("cwd") or ".")).absolute()
    for folder in (start, *start.parents):
        if (folder / ".basicly").is_dir():
            return folder / FAILURE_LOG
    return HOOKS_DIR.parents[2] / FAILURE_LOG


def record_failure(payload: dict, check_id: str, error: Exception) -> None:
    try:
        target = failure_log(payload)
        target.parent.mkdir(parents=True, exist_ok=True)
        ignore = target.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        stamp = datetime.now(UTC).isoformat()
        with target.open("a", encoding="utf-8") as log:
            log.write(f"{stamp} {check_id} {type(error).__name__}\n")
    except OSError, ValueError:
        return


def combine_output(outputs: list[str]) -> str:
    nonempty = [out for out in outputs if out.strip()]
    if len(nonempty) < 2:
        return "".join(nonempty)
    merged: dict = {}
    for out in nonempty:
        value = json.loads(out)
        if not isinstance(value, dict):
            raise ValueError("agent hook response must be a JSON object")
        for key, item in value.items():
            if key == "hookSpecificOutput":
                target = merged.setdefault(key, {})
                for name, data in item.items():
                    if name == "additionalContext" and name in target:
                        target[name] += "\n" + data
                    elif name in target and target[name] != data:
                        raise ValueError(f"conflicting agent hook response: {name}")
                    else:
                        target[name] = data
            elif key == "additionalContext" and key in merged:
                merged[key] += "\n" + item
            elif key in merged and merged[key] != item:
                raise ValueError(f"conflicting agent hook response: {key}")
            else:
                merged[key] = item
    return json.dumps(merged) + "\n"


def evaluate(checks: tuple[Check, ...], payload: dict) -> Outcome:
    tool = str(payload.get("tool_name", ""))
    code, outs, errs = 0, [], []
    for check in checks:
        if tool not in check.tools or (code == 2 and check.check_id in CLAUDE_ONLY):
            continue
        try:
            fires = check.could_fire is None or check.could_fire(payload)
            outcome = check.run(payload) if fires else None
        except CRASHES as error:
            errs.append(f"guard: {check.check_id} failed: {type(error).__name__}\n")
            record_failure(payload, check.check_id, error)
            continue
        if outcome is not None:
            code = code or outcome.code
            outs.append(outcome.out)
            errs.append(outcome.err)
    try:
        out = combine_output(outs)
    except ValueError:
        out = "".join(outs)
    return Outcome(code, out, "".join(errs))


def read_payload() -> dict | None:
    raw = sys.stdin.buffer.read()
    try:
        payload = json.loads(raw.decode("utf-8", "surrogateescape"))
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def codex_reply(outcome: Outcome) -> Outcome:
    if outcome.code != 2:
        return outcome
    return Outcome(2, "", outcome.err if outcome.err.strip() else CODEX_REFUSED)


def dispatch(
    checks: tuple[Check, ...], reply: Callable[[Outcome], Outcome] = lambda outcome: outcome
) -> int:
    payload = read_payload()
    if payload is None:
        return 0
    code, out, err = reply(evaluate(checks, payload))
    if code == 2 and checks is PRE_CHECKS:
        try:
            note_refusal(payload)
        except CRASHES as error:
            record_failure(payload, "step-nudge", error)
    sys.stdout.write(out)
    sys.stderr.write(err)
    return code


def run_hooks(*checks: tuple[str, Callable[[dict], Outcome | None]]) -> int:
    payload = read_payload() or {}
    done = []
    for check_id, run in checks:
        try:
            outcome = run(payload)
        except CRASHES as error:
            record_failure(payload, check_id, error)
            continue
        if outcome is not None:
            done.append(outcome)
    sys.stdout.write(combine_output([outcome.out for outcome in done]))
    sys.stderr.write("".join(outcome.err for outcome in done))
    return max((outcome.code for outcome in done), default=0)


BENCH_BUDGET_SECONDS = 2.0
BENCH_NOTE = (
    "bench: gated per fixture: the non-firing path (payloads the matcher or the text test "
    "skips, and allow fixtures of a check with no text test) at p95 <= {quiet} ms; the firing "
    "path (refusal fixtures, and payloads whose text test passes, so the git, subprocess or "
    "file work runs) at p95 <= {firing} ms"
)


def load_fixtures(check_id: str) -> list[dict]:
    path = FIXTURES_DIR / f"{check_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def synthetic_fixtures(check_id: str) -> list[dict]:
    if check_id != "token-redaction":
        return []
    token = "gh" + "p_" + "0" * 36
    response = {"stdout": token + "\n", "stderr": "", "interrupted": False}
    payload = {"tool_name": "Bash", "tool_input": {"command": "gh auth token"}, "cwd": "."}
    return [{"name": "redacts a token", "payload": {**payload, "tool_response": response}}]


def on_firing_path(check: Check, payload: dict) -> bool:
    if check.could_fire is not None:
        return check.could_fire(payload)
    return check.run(payload) is not None


def timings(check: Check, payload: dict, runs: int) -> list[float]:
    evaluate((check,), payload)
    found: list[float] = []
    spent = 0.0
    while len(found) < runs and spent < BENCH_BUDGET_SECONDS:
        start = time.perf_counter()
        evaluate((check,), payload)
        took = time.perf_counter() - start
        found.append(took * 1000)
        spent += took
    return found


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


class Sampled(NamedTuple):
    path: str
    label: str
    values: list[float]


def bench_samples(check: Check, everyone: list[dict], runs: int) -> list[Sampled]:
    own = load_fixtures(check.check_id) + synthetic_fixtures(check.check_id)
    found = [
        Sampled(
            "firing" if on_firing_path(check, fixture["payload"]) else "non-firing",
            fixture["name"],
            timings(check, fixture["payload"], runs),
        )
        for fixture in own
    ]
    skipped = [
        value
        for payload in everyone
        if str(payload.get("tool_name", "")) not in check.tools
        for value in timings(check, payload, runs)
    ]
    if skipped:
        found.append(Sampled("non-firing", "payloads the matcher skips", skipped))
    return found


def worst(samples: list[Sampled], path: str) -> tuple[float, str] | None:
    held = [
        (percentile(sample.values, 0.95), sample.label) for sample in samples if sample.path == path
    ]
    return max(held) if held else None


def describe(samples: list[Sampled], path: str) -> str:
    pooled = [value for sample in samples if sample.path == path for value in sample.values]
    slowest = worst(samples, path)
    if slowest is None:
        return f"{path} no samples"
    p95, label = slowest
    return (
        f"{path} p50 {percentile(pooled, 0.5):.3f} ms, worst fixture p95 {p95:.3f} ms "
        f"({label}), n={len(pooled)}"
    )


def bench(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="guard.py --bench")
    parser.add_argument("--limit-ms", type=float, default=5.0)
    parser.add_argument("--firing-limit-ms", type=float, default=50.0)
    parser.add_argument("--runs", type=int, default=200)
    options = parser.parse_args(argv)
    os.chdir(HOOKS_DIR.parents[2])
    checks = PRE_CHECKS + POST_CHECKS
    everyone = [fixture["payload"] for check in checks for fixture in load_fixtures(check.check_id)]
    limits = {"non-firing": options.limit_ms, "firing": options.firing_limit_ms}
    print(BENCH_NOTE.format(quiet=options.limit_ms, firing=options.firing_limit_ms))
    failures: list[str] = []
    for check in checks:
        samples = bench_samples(check, everyone, options.runs)
        print(f"{check.check_id}: " + " | ".join(describe(samples, path) for path in limits))
        for path, limit in limits.items():
            slowest = worst(samples, path)
            if slowest is not None and slowest[0] > limit:
                failures.append(
                    f"bench: {check.check_id} {path} p95 {slowest[0]:.3f} ms > {limit} ms "
                    f"on {slowest[1]!r}"
                )
    for failure in failures:
        print(failure)
    return 1 if failures else 0


def codex_cases() -> tuple[list[tuple[str, str, dict, str]], list[str]]:
    cases: list[tuple[str, str, dict, str]] = []
    skipped: list[str] = []
    for check in PRE_CHECKS:
        for fixture in load_fixtures(check.check_id):
            payload = fixture["payload"]
            tool = str(payload.get("tool_name", ""))
            if tool == "Bash":
                cases.append((
                    check.check_id,
                    fixture["name"],
                    {**payload, **CODEX_FIELDS},
                    fixture["expect"],
                ))
            else:
                skipped.append(f"{check.check_id} {fixture['name']!r} ({tool})")
    for fixture in load_fixtures("codex"):
        payload = {**fixture["payload"], **CODEX_FIELDS}
        cases.append((fixture["check"], fixture["name"], payload, fixture["expect"]))
    return cases, skipped


def replay_codex() -> int:
    os.chdir(HOOKS_DIR.parents[2])
    cases, skipped = codex_cases()
    counts = dict.fromkeys((check.check_id for check in CODEX_PRE_CHECKS), 0)
    failures: list[str] = []
    for check_id, name, payload, expect in cases:
        code, out, err = codex_reply(evaluate(CODEX_PRE_CHECKS, payload))
        counts[check_id] = counts.get(check_id, 0) + 1
        blocked = code == 2 and bool(err.strip()) and not out
        if blocked != (expect == "block") or code not in (0, 2):
            failures.append(f"fixtures: {check_id} {name!r} expected {expect}, got exit {code}")
    failures.extend(
        f"fixtures: {check_id} replays no Codex fixture" for check_id, n in counts.items() if not n
    )
    blocks = sum(1 for case in cases if case[3] == "block")
    print(
        f"codex: {len(cases)} fixtures replayed ({blocks} refusals, {len(cases) - blocks} allows) "
        f"over {len(counts)} checks; a refusal is exit 2 with the reason on stderr"
    )
    print("codex: " + ", ".join(f"{check_id} {n}" for check_id, n in counts.items()))
    for line in skipped:
        print(f"codex: not applicable, no such Codex tool: {line}")
    for failure in failures:
        print(failure)
    return 1 if failures else 0


def copilot_pre(payload: dict) -> Outcome:
    return guard_copilot.reply(evaluate(COPILOT_PRE_CHECKS, guard_copilot.claude_payload(payload)))


def copilot() -> int:
    payload = read_payload()
    if payload is None:
        return 0
    code, out, err = copilot_pre(payload)
    sys.stdout.write(out)
    sys.stderr.write(err)
    return code


def replay_copilot() -> int:
    os.chdir(HOOKS_DIR.parents[2])
    return guard_copilot.replay(copilot_pre, COPILOT_PRE_CHECKS, PRE_CHECKS, load_fixtures)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--bench"]:
        return bench(argv[1:])
    agents: dict[str, dict[str, Callable[[], int]]] = {
        "--fixtures": {"codex": replay_codex, "copilot": replay_copilot},
        "codex": {
            "pre": lambda: dispatch(CODEX_PRE_CHECKS, codex_reply),
            "start": lambda: start(read_payload() or {}),
        },
        "copilot": {"pre": copilot},
        "claude": {
            "pre": lambda: dispatch(PRE_CHECKS),
            "post": lambda: dispatch(POST_CHECKS),
            "project": lambda: dispatch(PROJECT_CHECKS),
            "start": lambda: start(read_payload() or {}),
            "prompt": lambda: run_hooks(("step-prompt", on_prompt), ("session-brief", BRIEF)),
            "failure": lambda: dispatch(FAILURE_CHECKS),
            "stop": lambda: run_hooks(("step-stop", on_stop)),
        },
    }
    if len(argv) == 2 and argv[1] in agents.get(argv[0], {}):
        return agents[argv[0]][argv[1]]()
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
