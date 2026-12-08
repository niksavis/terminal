from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from guard_shell import Outcome

CLAUDE_NAMES = {
    "bash": "Bash",
    "powershell": "PowerShell",
    "view": "Read",
    "grep": "Grep",
    "rg": "Grep",
    "edit": "Edit",
    "create": "Write",
    "str_replace_editor": "Edit",
}
COPILOT_NAMES = {"Bash": "bash", "Read": "view", "Grep": "grep", "Edit": "edit", "Write": "create"}
PATH_TOOLS = frozenset({"Read", "Edit", "Write"})
REFUSED = "guard: refused"
FORMAT = "a refusal is exit 0 with one permissionDecision deny object on stdout"


def for_copilot(checks: tuple[Any, ...]) -> tuple[Any, ...]:
    known = set(CLAUDE_NAMES.values())
    found = []
    for check in checks:
        tools = tuple(tool for tool in check.tools if tool in known)
        if tools:
            found.append(check._replace(tools=tools))
    return tuple(found)


def arguments(payload: dict) -> dict:
    held = payload.get("toolArgs")
    if isinstance(held, str):
        try:
            held = json.loads(held)
        except ValueError:
            return {}
    return dict(held) if isinstance(held, dict) else {}


def claude_payload(payload: dict) -> dict:
    tool = str(payload.get("toolName") or "")
    args = arguments(payload)
    name = CLAUDE_NAMES.get(tool, tool)
    if tool == "str_replace_editor":
        name = "Read" if args.pop("command", None) == "view" else "Edit"
    if name in PATH_TOOLS and isinstance(args.get("path"), str):
        args["file_path"] = args["path"]
    return {
        "tool_name": name,
        "tool_input": args,
        "cwd": payload.get("cwd") or ".",
        "session_id": payload.get("sessionId"),
    }


def reply(outcome: Outcome) -> Outcome:
    if outcome.code != 2:
        return Outcome(0, "", outcome.err)
    reason = outcome.err.strip() or REFUSED
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    return Outcome(0, json.dumps(decision) + "\n", "")


def copilot_payload(payload: dict, as_text: bool) -> dict | None:
    tool = COPILOT_NAMES.get(str(payload.get("tool_name", "")))
    held = payload.get("tool_input")
    if tool is None or not isinstance(held, dict):
        return None
    args = {("path" if key == "file_path" else key): value for key, value in held.items()}
    return {
        "sessionId": "fixture",
        "timestamp": 0,
        "cwd": payload.get("cwd", "."),
        "toolName": tool,
        "toolArgs": json.dumps(args) if as_text else args,
    }


def denied(outcome: Outcome) -> bool:
    try:
        decision = json.loads(outcome.out)
    except ValueError:
        return False
    return (
        outcome.code == 0
        and isinstance(decision, dict)
        and decision.get("permissionDecision") == "deny"
        and bool(str(decision.get("permissionDecisionReason", "")).strip())
    )


def cases(
    checks: tuple[Any, ...], load: Callable[[str], list[dict]]
) -> tuple[list[tuple[str, str, dict, str]], list[str]]:
    found: list[tuple[str, str, dict, str]] = []
    skipped: list[str] = []
    for check in checks:
        for position, fixture in enumerate(load(check.check_id)):
            payload = copilot_payload(fixture["payload"], position % 2 == 0)
            if payload is None:
                tool = fixture["payload"].get("tool_name", "")
                skipped.append(f"{check.check_id} {fixture['name']!r} ({tool})")
            else:
                found.append((check.check_id, fixture["name"], payload, fixture["expect"]))
    found.extend(
        (fixture["check"], fixture["name"], fixture["payload"], fixture["expect"])
        for fixture in load("copilot")
    )
    return found, skipped


def replay(
    pre: Callable[[dict], Outcome],
    checks: tuple[Any, ...],
    shared: tuple[Any, ...],
    load: Callable[[str], list[dict]],
) -> int:
    found, skipped = cases(shared, load)
    counts = dict.fromkeys((check.check_id for check in checks), 0)
    failures: list[str] = []
    for check_id, name, payload, expect in found:
        outcome = pre(payload)
        counts[check_id] = counts.get(check_id, 0) + 1
        passed = denied(outcome) if expect == "block" else outcome == Outcome(0, "", "")
        if not passed:
            failures.append(f"fixtures: {check_id} {name!r} expected {expect}, got {outcome!r}")
    failures.extend(
        f"fixtures: {check_id} replays no Copilot fixture"
        for check_id, n in counts.items()
        if not n
    )
    blocks = sum(1 for case in found if case[3] == "block")
    print(
        f"copilot: {len(found)} fixtures replayed ({blocks} refusals, "
        f"{len(found) - blocks} allows) over {len(counts)} checks; {FORMAT}"
    )
    print("copilot: " + ", ".join(f"{check_id} {n}" for check_id, n in counts.items()))
    for line in skipped:
        print(f"copilot: not applicable, no such Copilot tool: {line}")
    for failure in failures:
        print(failure)
    return 1 if failures else 0
