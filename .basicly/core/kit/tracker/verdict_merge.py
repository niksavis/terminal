from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

VERDICTS = ("PASS", "PASS+NOTES", "FAIL")
MERGEABLE = ("PASS", "PASS+NOTES")
VERDICT_TAG = "[verdict] "
DECISION_TAG = "[merge decision] "
GREEN = ("success", "skipped", "neutral")


class RefusedError(ValueError):
    pass


def fingerprint(diff: str) -> str:
    if not diff.strip():
        raise RefusedError("the pull request diff is empty; there is no change to judge")
    return hashlib.sha256(diff.encode("utf-8")).hexdigest()


ENTRY_KEYS = ("verdict", "pr", "head", "diff_sha256", "reviewer", "writer", "notes")


def verdict_entry(given: Mapping[str, str]) -> dict[str, str]:
    entry = {key: str(given.get(key, "")) for key in ENTRY_KEYS}
    if entry["verdict"] not in VERDICTS:
        raise RefusedError(f"verdict {entry['verdict']!r} is not one of {', '.join(VERDICTS)}")
    if not entry["reviewer"]:
        raise RefusedError("no holder name is set; run git config basicly.holder NAME first")
    return entry


def comment_text(tag: str, entry: Mapping[str, Any]) -> str:
    return tag + json.dumps(dict(entry), sort_keys=True)


def tagged(log: Sequence[Mapping[str, Any]], tag: str) -> list[dict[str, Any]]:
    found = []
    for entry in log:
        text = str(entry.get("text", ""))
        if text.startswith(tag):
            found.append(json.loads(text[len(tag) :]))
    return found


def _independent(reviewer: str, builder: str, commits: Sequence[Mapping[str, Any]]) -> None:
    if not builder:
        raise RefusedError("the record has no holder, so the builder is unknown; assign it first")
    if reviewer == builder:
        raise RefusedError(
            f"the reviewer {reviewer} is the builder {builder}; an agent that did not write "
            "the change gives the verdict"
        )
    for commit in commits:
        text = f"{commit.get('messageHeadline', '')}\n{commit.get('messageBody', '')}"
        if reviewer in text:
            raise RefusedError(
                f"the reviewer {reviewer} is named in commit {str(commit.get('oid', ''))[:12]} "
                f"of the change built by {builder}"
            )


def _green(head: str, runs: Sequence[Mapping[str, Any]]) -> list[str]:
    if not runs:
        raise RefusedError(f"no CI run exists on {head[:12]}; an empty list is not green")
    bad = [r for r in runs if r.get("status") != "completed" or r.get("conclusion") not in GREEN]
    if bad:
        named = ", ".join(f"{r.get('name')} {r.get('status')}/{r.get('conclusion')}" for r in bad)
        raise RefusedError(f"CI on {head[:12]} is not green: {named}")
    return [str(r.get("databaseId", "")) for r in runs]


@dataclass(frozen=True)
class Change:
    pr: str
    head: str
    diff_sha256: str
    commits: Sequence[Mapping[str, Any]]
    runs: Sequence[Mapping[str, Any]]


def decide(change: Change, log: Sequence[Mapping[str, Any]], builder: str) -> dict[str, Any]:
    pr, head, diff_sha256 = change.pr, change.head, change.diff_sha256
    verdicts = tagged(log, VERDICT_TAG)
    if not verdicts:
        raise RefusedError("the record holds no verdict; run verdict first")
    verdict = verdicts[-1]
    if verdict.get("diff_sha256") != diff_sha256:
        raise RefusedError(
            f"the verdict is on diff sha256 {verdict.get('diff_sha256')}, but head {head[:12]} "
            f"has diff sha256 {diff_sha256}; the verdict is void, ask for a new one"
        )
    if verdict.get("verdict") not in MERGEABLE:
        raise RefusedError(f"the verdict on diff sha256 {diff_sha256} is {verdict.get('verdict')}")
    reviewer = str(verdict.get("reviewer", ""))
    _independent(reviewer, builder, change.commits)
    command = ["gh", "pr", "merge", pr, "--merge", "--match-head-commit", head]
    return {
        "pr": pr,
        "head": head,
        "diff_sha256": diff_sha256,
        "verdict": verdict.get("verdict"),
        "notes": verdict.get("notes", ""),
        "reviewer": reviewer,
        "builder": builder,
        "writer": verdict.get("writer", ""),
        "ci_runs": _green(head, change.runs),
        "command": command,
    }


def summary(decision: Mapping[str, Any]) -> str:
    return (
        f"merged pull request {decision['pr']} at {str(decision['head'])[:12]} on verdict "
        f"{decision['verdict']} by {decision['reviewer']} (builder {decision['builder']}); "
        f"CI runs {', '.join(decision['ci_runs'])}"
    )
