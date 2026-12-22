from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from datetime import datetime
from pathlib import Path

from pace_windows import LOWER_AFTER_S, Window, by_length, percent, positive, reset_at

HOME_ENV = "CODEX_HOME"
DAYS_MAX = 31
FILES_MAX = 20
TAIL_BYTES = 4 * 1024 * 1024
TOTAL_BYTES = 32 * 1024 * 1024
HISTORY_S = 3600
MARK = b'"rate_limits"'

Event = tuple[int, dict[int | None, Window]]


def sessions(environ: Mapping[str, str], home: Path | None = None) -> Path:
    named = environ.get(HOME_ENV, "").strip()
    if named:
        return Path(named) / "sessions"
    return (home if home is not None else Path.home()) / ".codex" / "sessions"


def rollouts(root: Path) -> list[tuple[float, Path]]:
    try:
        days = sorted(root.glob("[0-9]*/[0-9]*/[0-9]*"), reverse=True)[:DAYS_MAX]
        paths = [path for day in days for path in day.glob("rollout-*.jsonl")]
    except OSError:
        return []
    return sorted(((_changed(path), path) for path in paths), reverse=True)[:FILES_MAX]


def _changed(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def tail(path: Path, size: int) -> bytes:
    try:
        with path.open("rb") as source:
            end = source.seek(0, 2)
            source.seek(max(0, end - size))
            return source.read(size)
    except OSError:
        return b""


def _limits(line: bytes) -> tuple[object, dict[str, object]] | None:
    try:
        found = json.loads(line)
    except ValueError, RecursionError:
        return None
    payload = found.get("payload") if isinstance(found, dict) else None
    if not isinstance(payload, dict) or found.get("type") != "event_msg":
        return None
    limits = payload.get("rate_limits")
    if payload.get("type") != "token_count" or not isinstance(limits, dict):
        return None
    return found.get("timestamp"), limits


def _moment(value: object) -> int | None:
    try:
        stamp = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return int(stamp.timestamp()) if stamp is not None and stamp.tzinfo is not None else None


def event(line: bytes) -> Event | None:
    parsed = _limits(line)
    at = _moment(parsed[0]) if parsed else None
    if parsed is None or at is None:
        return None
    found: dict[int | None, Window] = {}
    for place in ("primary", "secondary"):
        given = parsed[1].get(place)
        used = percent(given.get("used_percent")) if isinstance(given, dict) else None
        if used is None or not isinstance(given, dict):
            continue
        minutes = positive(given.get("window_minutes"))
        if minutes not in found or used > found[minutes].used:
            resets = reset_at(given.get("resets_at"), at, minutes)
            found[minutes] = Window(minutes, used, resets, at, ((float(at), used),))
    return (at, found) if found else None


def events(files: list[tuple[float, Path]]) -> Iterator[Event]:
    newest, left = 0, TOTAL_BYTES
    for changed, path in files:
        if left <= 0 or (newest and changed < newest - HISTORY_S):
            return
        data = tail(path, min(left, TAIL_BYTES))
        left -= len(data)
        for line in data.splitlines():
            found = event(line) if MARK in line else None
            if found is not None:
                newest = max(newest, found[0])
                yield found


def read(root: Path, now: int) -> tuple[int, list[Window]]:
    files = rollouts(root)
    found = list(events(files))
    if not found:
        return len(files), []
    _, shown = max(found, key=lambda e: e[0])
    windows = [w for _, e in found for m, w in e.items() if m in shown]
    return len(files), by_length(windows, now, LOWER_AFTER_S)
