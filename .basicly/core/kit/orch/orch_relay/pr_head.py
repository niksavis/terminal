from __future__ import annotations

import re
import shlex

from orch_lessons.log import RefusedError

PULL_REQUEST = re.compile(r"\b(?:pull request|PR)\s*#?(\d+)", re.IGNORECASE)
HEADS = "refs/heads/"


def _words(line: str) -> list[str]:
    try:
        return shlex.split(line)
    except ValueError:
        return []


def _pushed(line: str) -> list[str]:
    words = _words(line)
    if "push" not in words or words[0] != "git":
        return []
    after = [w for w in words[words.index("push") + 1 :] if not w.startswith("-")]
    refs = after[1:] if len(after) > 1 else []
    return [ref.rsplit(":", 1)[-1].removeprefix(HEADS) for ref in refs]


def _merged(line: str) -> str:
    words = _words(line)
    if words[:3] != ["gh", "pr", "merge"]:
        return ""
    return next((word for word in words[3:] if word.isdigit()), "")


def check(action: str, head: str, base: str = "") -> None:
    named = PULL_REQUEST.search(action)
    lines = [line.strip() for line in action.splitlines()]
    pushed = [(n, ref) for n, line in enumerate(lines) for ref in _pushed(line)]
    if named is None or not pushed:
        return
    number = named.group(1)
    if not head.strip():
        raise RefusedError(
            f"orch decide refuses a push to pull request {number} without --pr-head: "
            f"run gh pr view {number} --json headRefName and give that branch as --pr-head"
        )
    merged = [n for n, line in enumerate(lines) if _merged(line) == number]

    def allowed(at: int, ref: str) -> bool:
        if ref == head.strip():
            return True
        return bool(base.strip()) and ref == base.strip() and any(n < at for n in merged)

    wrong = sorted({ref for at, ref in pushed if not allowed(at, ref)})
    if wrong:
        raise RefusedError(
            f"orch decide refuses the push of {', '.join(wrong)}: pull request {number} "
            f"has the head branch {head.strip()}; push to that branch. To decide the merge "
            f"and the base push in the same action, give --pr-base BASE (gh pr view {number} "
            f"--json baseRefName) and put gh pr merge {number} on a line before "
            "git push origin BASE in --action, never in --reason"
        )
