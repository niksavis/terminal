from __future__ import annotations

import re

from guard_shell import Outcome, flat, refuse
from guard_words import simple_commands
from guard_wrappers import name_of

VALUE_LONG = frozenset({
    "--method",
    "--header",
    "--raw-field",
    "--field",
    "--input",
    "--jq",
    "--template",
    "--preview",
    "--hostname",
    "--cache",
})
VALUE_SHORT = frozenset("XHfFqtp")
ADDRESS = re.compile(r"^https?://[^/]+/(?:api/v3/)?", re.IGNORECASE)
ONE_PART_ENDPOINTS = frozenset({
    "automated-security-fixes",
    "immutable-releases",
    "interaction-limits",
    "pages",
    "private-vulnerability-reporting",
    "subscription",
    "vulnerability-alerts",
})
ENDPOINTS = ONE_PART_ENDPOINTS | {
    *("actions", "autolinks", "branches", "check-runs", "collaborators", "comments", "contents"),
    *("dependabot", "deployments", "environments", "hooks", "invitations", "issues", "keys"),
    *("labels", "milestones", "pulls", "rulesets", "secrets"),
}
REPOSITORY = "a delete of a repository"
HIDDEN = "a delete of a target that the command does not show"
TOO_DEEP = "a delete in a command that is nested too deep to read"
ADVICE = (
    "a delete through gh api takes shared work away and stays with the owner, as with gh repo "
    "delete and gh release delete. Read the target with gh api and no method, then ask the "
    "owner. The owner runs the command outside an agent session, in a terminal or with "
    "! <command>."
)


def short_flag(word: str) -> tuple[str, str | None]:
    for index, letter in enumerate(word[1:], start=2):
        if letter in VALUE_SHORT:
            return letter, word[index:].removeprefix("=") or None
    return "", ""


def method_and_target(arguments: list[str]) -> tuple[str, str]:
    method = target = ""
    rest = list(arguments)
    while rest:
        word = rest.pop(0)
        if word.startswith("--"):
            flag, equals, text = word.partition("=")
            if flag not in VALUE_LONG:
                continue
            value = text if equals else None
        elif word.startswith("-") and len(word) > 1:
            flag, value = short_flag(word)
            if not flag:
                continue
        else:
            target = target or word
            continue
        if value is None:
            value = rest.pop(0) if rest else ""
        if flag in {"X", "--method"}:
            method = value
    return method.lower(), target


def endpoint_deleted(tail: list[str]) -> str:
    if tail[:1] == ["releases"] and "reactions" not in tail:
        return "a delete of a release asset" if "assets" in tail else "a delete of a release"
    if tail[:1] == ["git"]:
        kind = tail[2] if len(tail) > 2 else ""
        return {"tags": "a delete of a tag", "heads": "a delete of a branch"}.get(
            kind, "a delete of a tag or a branch"
        )
    return HIDDEN if tail and "$" in tail[0] and len(tail) < 3 else ""


def possible_tails(root: str, rest: list[str]) -> list[list[str]]:
    if "$" in root:
        in_git = rest[:1] == ["refs"] or rest[0] in {"heads", "tags"}
        reference = ["git", *(rest if rest[0] == "refs" else ["refs", *rest])]
        return (
            [reference]
            if in_git
            else [rest]
            if rest[0] in ENDPOINTS
            else [rest, rest[1:], rest[2:]]
        )
    if root == "repositories":
        return [rest[1:]]
    if "$" in rest[0] and "$" not in rest[1]:
        return [rest[1:]] if rest[1] in ENDPOINTS else [rest[1:], rest[2:]]
    return [rest[2:]]


def deleted(target: str) -> str:
    path = ADDRESS.sub("", target).partition("?")[0].lower()
    root, *rest = [part for part in path.split("/") if part] or ["$"]
    if "$" in root and rest[:1] in (["repos"], ["repositories"]):
        root, *rest = rest
    if "$" not in root and root not in {"repos", "repositories"}:
        return ""
    names = {"repos": 2, "repositories": 1}.get(root, 1)
    in_one = "$" in (root if names == 1 else "".join(rest[:1]))
    if len(rest) <= names and not (in_one and rest and rest[-1] in ONE_PART_ENDPOINTS):
        return HIDDEN if "$" in root else REPOSITORY
    found = [endpoint_deleted(tail) for tail in possible_tails(root, rest)]
    return next((what for what in found if what not in {"", HIDDEN}), found[0])


def refused_delete(command: str, powershell: bool = False) -> str:
    for words in simple_commands(command, powershell):
        if name_of(words[0]) != "gh" or words[1:2] != ["api"]:
            continue
        method, target = method_and_target(words[2:])
        if (method == "delete" or "$" in method) and (what := deleted(target)):
            return what
    return ""


def command_of(payload: dict) -> str:
    if str(payload.get("tool_name", "")) not in {"Bash", "PowerShell"}:
        return ""
    arguments = payload.get("tool_input")
    command = arguments.get("command") if isinstance(arguments, dict) else None
    return command if isinstance(command, str) else ""


def could_delete(payload: dict) -> bool:
    text = flat(command_of(payload)).lower()
    return "gh" in text and "api" in text and "delete" in text


def delete_guard(payload: dict) -> Outcome | None:
    try:
        what = refused_delete(command_of(payload), payload.get("tool_name") == "PowerShell")
    except RecursionError:
        what = TOO_DEEP
    return refuse(f"github-delete-guard: refusing {what}: {ADVICE}") if what else None


DELETE_CHECK = ("github-delete-guard", ("Bash", "PowerShell"), delete_guard, could_delete)
