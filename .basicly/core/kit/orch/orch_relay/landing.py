from __future__ import annotations

import shlex

from orch_lessons.log import RefusedError

TOOL = ("basicly", "worktree", "merge")
REFUSAL = (
    "orch decide refuses basicly worktree merge: basicly no longer lands a branch; push the "
    "branch, open a pull request and name gh pr merge N --match-head-commit SHA in the action"
)


def _words(line: str) -> list[str]:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return line.split()


def check(item: str, action: str) -> None:
    if item != "push":
        return
    for line in action.replace("\\\n", " ").splitlines():
        words = _words(line)
        if any(tuple(words[at : at + len(TOOL)]) == TOOL for at in range(len(words))):
            raise RefusedError(REFUSAL)
