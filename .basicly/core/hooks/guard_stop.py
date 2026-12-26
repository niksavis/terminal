from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

from guard_shell import Outcome
from guard_steps import HOOKS_DIR, load, named, rounds, save, state_file

REFUSALS_THAT_ASK = 3
RECHECK = (
    "you changed files after the last review: run each acceptance criterion of the task again on "
    "the changed code, with the exact inputs that its text names; undo a change that breaks one "
    "or adds behavior that they exclude, report that conflict, and name each criterion that you "
    "could not check"
)
TIER_HOOK = HOOKS_DIR.parent / "kit" / "tier" / "claude_tier_hook.py"


def _failures(held: dict) -> dict:
    raw = held.get("failures")
    return raw if isinstance(raw, dict) else {}


def on_failure(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if path is None or not isinstance(command, str) or not command.strip():
        return None
    key = hashlib.sha256(" ".join(command.split()).encode("utf-8")).hexdigest()[:16]
    save(path, {"failures": {key: 1}})
    return None


def reviewer_call(root: Path | None = None) -> dict:
    call = {"subagent_type": "reviewer"}
    if not TIER_HOOK.is_file():
        return call
    try:
        spec = importlib.util.spec_from_file_location("guard_stop_tier_hook", TIER_HOOK)
        if spec is None or spec.loader is None:
            return call
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        alias, _ = module.resolve_alias(call, root or HOOKS_DIR.parents[2])
    except Exception as exc:  # noqa: BLE001 - a type list missed two kit faults; the nudge must survive any
        print(
            f"basicly: {TIER_HOOK.name} failed ({type(exc).__name__}); "
            "the reviewer step names no model",
            file=sys.stderr,
        )
        return call
    return {**call, "model": alias} if isinstance(alias, str) and alias else call


def _reviewer_step(root: Path | None) -> str:
    call = reviewer_call(root)
    named_call = (
        f'subagent_type reviewer, model "{call["model"]}"'
        if "model" in call
        else "subagent_type reviewer"
    )
    return (
        f"start the reviewer agent (Agent tool, {named_call}) on your change and give it the "
        "acceptance criteria of the task; if the guard of your role forbids agents, ask the "
        "session that directs you to have a worker review it, and report that no reviewer ran "
        "until it has; when a finding asks for behavior that the criteria exclude, "
        "report the conflict and keep the accepted behavior"
    )


def missing_steps(held: dict, root: Path | None = None) -> list[str]:
    skills, agents = named(held, "skills"), named(held, "agents")
    missing = []
    if held.get("edited"):
        if not any(agent.endswith("reviewer") for agent in agents):
            missing.append(_reviewer_step(root))
        if "validate-as-consumer" not in skills:
            missing.append("load validate-as-consumer and run the change the way a consumer does")
    if held.get("bug") and "root-cause" not in skills:
        missing.append("load root-cause and write the cause chain")
    failures = _failures(held)
    repeated = int(held.get("refusals", 0)) >= REFUSALS_THAT_ASK or any(
        int(count) >= 2 for count in failures.values()
    )
    if repeated and not {"correct", "session-finish"} & skills:
        missing.append(
            "load correct or session-finish to turn the refused or repeated failure "
            "into a skill or a rule"
        )
    return missing


def changed_after_review(held: dict) -> bool:
    edits = held.get("edited_after")
    return isinstance(edits, dict) and edits.get(str(rounds(held))) is True


def claim(marker: Path) -> bool:
    try:
        os.close(os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return False
    return True


def on_stop(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    if path is None:
        return None
    held = load(path)
    missing = [] if payload.get("stop_hook_active") else missing_steps(held, root)
    if missing and not claim(path.with_suffix(".stopped")):
        missing = []
    if changed_after_review(held):
        save(path, {"rounds": 1})
        missing.insert(0, RECHECK)
    if not missing:
        return None
    reason = "basicly: before you finish, " + "; ".join(missing) + "."
    return Outcome(0, json.dumps({"decision": "block", "reason": reason}) + "\n", "")
