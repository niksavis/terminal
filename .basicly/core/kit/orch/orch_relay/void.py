from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from orch_lessons.log import RefusedError
from orch_state import store

VOIDS = "voids"
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}")


def _path(root: Path, stamp: str) -> Path:
    return root / VOIDS / f"{store.SAFE.sub('_', stamp)}.json"


def add_parser(groups: argparse._SubParsersAction) -> None:
    void = groups.add_parser("void")
    void.add_argument("--stamp", required=True)
    void.add_argument("--reason", required=True)
    void.add_argument("--record")


def mark(root: Path, stamp: str, reason: str, clock: store.Clock = store.utc_now) -> str:
    if not STAMP.fullmatch(stamp.strip()):
        raise RefusedError(
            f"orch void refuses --stamp {stamp!r}: give the entry stamp of the relay, "
            "as in 2026-11-28T12:38:42+00:00"
        )
    if not reason.strip():
        raise RefusedError("orch void refuses an empty --reason: name the fact that changed")
    target = _path(root, stamp.strip())
    target.parent.mkdir(exist_ok=True)
    entry = {"stamp": stamp.strip(), "reason": store.clean(reason), "at": store.stamp(clock)}
    target.write_text(json.dumps(entry, sort_keys=True) + "\n", encoding="utf-8")
    return f"[void {stamp.strip()}] {entry['reason']}"


def reason(root: Path | None, stamp: str) -> str | None:
    if root is None:
        return None
    found = store.read(_path(root, stamp))
    said = found.get("reason")
    return said if isinstance(said, str) else None
