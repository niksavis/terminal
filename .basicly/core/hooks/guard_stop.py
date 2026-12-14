from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from guard_shell import Outcome
from guard_steps import load, named, save, state_file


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


def missing_steps(held: dict) -> list[str]:
    skills, agents = named(held, "skills"), named(held, "agents")
    missing = []
    if held.get("edited"):
        if not any(agent.endswith("reviewer") for agent in agents):
            missing.append(
                "start the reviewer agent (Agent tool, subagent_type reviewer) on your change"
            )
        if "validate-as-consumer" not in skills:
            missing.append("load validate-as-consumer and run the change the way a consumer does")
    if held.get("bug") and "root-cause" not in skills:
        missing.append("load root-cause and write the cause chain")
    failures = _failures(held)
    repeated = int(held.get("refusals", 0)) > 0 or any(
        int(count) >= 2 for count in failures.values()
    )
    if repeated and not {"correct", "session-finish"} & skills:
        missing.append(
            "load correct or session-finish to turn the refused or repeated failure "
            "into a skill or a rule"
        )
    return missing


def on_stop(payload: dict, root: Path | None = None) -> Outcome | None:
    path = state_file(payload, root)
    if path is None or payload.get("stop_hook_active"):
        return None
    marker = path.with_suffix(".stopped")
    if marker.exists():
        return None
    missing = missing_steps(load(path))
    if not missing:
        return None
    try:
        os.close(os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return None
    reason = "basicly: before you finish, " + "; ".join(missing) + "."
    return Outcome(0, json.dumps({"decision": "block", "reason": reason}) + "\n", "")
