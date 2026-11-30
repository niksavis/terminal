from __future__ import annotations

import re
import shlex

from orch_lessons.log import RefusedError

PULL_REQUEST = re.compile(r"\b(?:pull request|PR)\s*#?(\d+)", re.IGNORECASE)
HEADS = "refs/heads/"


def _pushed(line: str) -> list[str]:
    try:
        words = shlex.split(line)
    except ValueError:
        return []
    if "push" not in words or words[0] != "git":
        return []
    after = [w for w in words[words.index("push") + 1 :] if not w.startswith("-")]
    refs = after[1:] if len(after) > 1 else []
    return [ref.rsplit(":", 1)[-1].removeprefix(HEADS) for ref in refs]


def check(action: str, head: str) -> None:
    named = PULL_REQUEST.search(action)
    pushed = [ref for line in action.splitlines() for ref in _pushed(line.strip())]
    if named is None or not pushed:
        return
    number = named.group(1)
    if not head.strip():
        raise RefusedError(
            f"orch decide refuses a push to pull request {number} without --pr-head: "
            f"run gh pr view {number} --json headRefName and give that branch as --pr-head"
        )
    wrong = sorted({ref for ref in pushed if ref != head.strip()})
    if wrong:
        raise RefusedError(
            f"orch decide refuses the push of {', '.join(wrong)}: pull request {number} "
            f"has the head branch {head.strip()}; push to that branch"
        )
