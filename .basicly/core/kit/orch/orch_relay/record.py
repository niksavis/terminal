from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import runner
from orch_lessons.log import RefusedError

RECORD_PREFIX = "orchestration-record:"
LEDGER = Path(".basicly/ledger")
TRACKER_CLI = Path(".basicly/core/kit/tracker/cli.py")
ACTIVE = ("open", "in_progress")
NO_RECORD = "holds no record"

Runner = Callable[[list[str]], str]


def run_tracker(argv: list[str]) -> str:
    done = runner.capture(argv, 60)
    if done.code != 0:
        raise RefusedError(f"the tracker refused: {done.err.strip() or done.out.strip()}")
    return done.out


class Tracker:
    def __init__(self, repo: Path, runner: Runner = run_tracker) -> None:
        cli = repo / TRACKER_CLI
        if not cli.is_file():
            raise RefusedError(
                f"{TRACKER_CLI} is missing in {repo}; install the basicly tracker kit first"
            )
        self.base = [sys.executable, str(cli)]
        self.ledger = str(repo / LEDGER)
        self.repo = str(repo)
        self.runner = runner

    def active_records(self) -> list[dict[str, object]]:
        argv = [*self.base, "list", self.ledger, "--summary"]
        for status in ACTIVE:
            argv += ["--status", status]
        records = json.loads(self.runner(argv)).get("records", [])
        return [record for record in records if isinstance(record, dict)]

    def matching(self, query: str) -> list[str]:
        argv = [*self.base, "list", self.ledger, "--query", query, "--summary"]
        records = json.loads(self.runner(argv)).get("records", [])
        return [str(item.get("record")) for item in records if isinstance(item, dict)]

    def show(self, record: str) -> dict[str, object]:
        shown = json.loads(self.runner([*self.base, "show", self.ledger, record]))
        return shown if isinstance(shown, dict) else {}

    def comments(self, record: str) -> list[str]:
        found = self.show(record).get("comments", [])
        found = found if isinstance(found, list) else []
        return [text for text in found if isinstance(text, str)]

    def notes(self, record: str) -> list[dict[str, object]]:
        shown = json.loads(self.runner([*self.base, "show", self.ledger, record]))
        found = shown.get("comment_log", []) if isinstance(shown, dict) else []
        return [note for note in found if isinstance(note, dict)]

    def comment(self, record: str, text: str) -> None:
        try:
            self.runner([*self.base, "comment", self.ledger, record, text])
        except RefusedError as refused:
            if NO_RECORD not in str(refused):
                raise
            raise RefusedError(
                f"{refused}; orch wrote to the ledger of the repository {self.repo}, "
                f"and --record names a record of {self.ledger} only; without it orch uses "
                "the orchestration record. Name a housed project's record with --project-record, "
                "or run orch from the repository that holds the record"
            ) from None


def _title(record: dict[str, object]) -> str:
    fields = record.get("fields")
    title = fields.get("title") if isinstance(fields, dict) else None
    return title if isinstance(title, str) else ""


def find(tracker: Tracker) -> str:
    matches = [
        str(record.get("record"))
        for record in tracker.active_records()
        if _title(record).startswith(RECORD_PREFIX)
    ]
    if len(matches) != 1:
        listed = f": {', '.join(matches)}" if matches else ""
        raise RefusedError(
            f"found {len(matches)} active records whose title starts with "
            f"{RECORD_PREFIX!r}{listed}; exactly one must match"
        )
    return matches[0]
