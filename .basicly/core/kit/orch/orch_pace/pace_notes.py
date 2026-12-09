from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from orch_state import store

NAME = "pace-notes.jsonl"
MARKS = ("[pace start]", "[pace done]")


def location(cwd: Path, environ: Mapping[str, str]) -> Path | None:
    base = store.find(cwd, dict(environ))
    return base / NAME if base is not None else None


def read(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.is_file():
        return []
    found: list[dict[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(item, dict)
            and isinstance(item.get("record"), str)
            and isinstance(item.get("text"), str)
        ):
            found.append({key: str(value) for key, value in item.items()})
    return found


def add(path: Path, record: str, text: str, labels: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"record": record, "text": text, "labels": labels}, sort_keys=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def texts(path: Path | None, record: str) -> list[str]:
    return [item["text"] for item in read(path) if item["record"] == record]


def entries(path: Path | None) -> list[object]:
    grouped: dict[str, dict[str, object]] = {}
    for item in read(path):
        entry = grouped.setdefault(item["record"], {"record": item["record"], "comments": []})
        comments = entry["comments"]
        if isinstance(comments, list):
            comments.append(item["text"])
        if item.get("labels"):
            entry["fields"] = {"labels": item["labels"]}
    return list(grouped.values())


def _labels(entry: dict[str, object]) -> str:
    fields = entry.get("fields")
    found = fields.get("labels") if isinstance(fields, dict) else None
    if isinstance(found, list):
        return ",".join(str(item) for item in found)
    return found if isinstance(found, str) else ""


def imported(path: Path, found: list[object]) -> int:
    held = {(item["record"], item["text"]) for item in read(path)}
    added = 0
    for entry in found:
        if not isinstance(entry, dict) or not isinstance(entry.get("record"), str):
            continue
        record = str(entry["record"])
        raw = entry.get("comments", [])
        notes = (
            [c.get("text") if isinstance(c, dict) else c for c in raw]
            if isinstance(raw, list)
            else []
        )
        for text in notes:
            if isinstance(text, str) and text.startswith(MARKS) and (record, text) not in held:
                add(path, record, text, _labels(entry))
                held.add((record, text))
                added += 1
    return added
