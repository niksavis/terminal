from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from orch_state.goal_gate import DAILY as EXEMPT_DAILY

LIMIT = 30_000
STANDING_MAX = 10_000
STANDING_FILE = ".basicly-local/orchestrator/memory.md"
STANDING_HEADING = "## Principal's standing instructions"
NO_STANDING = f"none found in {STANDING_FILE}"
NOTE_MAX = 1_500
HANDOVER_MAX = 8_000
HANDOVER = "[handover"
OWNER = "[owner"
NO_SESSIONS = "no session has written its state yet"


@dataclass(frozen=True)
class Today:
    goals: Sequence[str] = ()
    exempt: Sequence[str] = ()
    standing: str = ""


NOTHING_TODAY = Today()


@dataclass(frozen=True)
class Note:
    at: str
    text: str


def notes(found: Sequence[dict[str, object]]) -> list[Note]:
    return [Note(str(note.get("at", "")), str(note.get("text", ""))) for note in found]


def _headings(lines: Sequence[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    fence = ""
    for number, line in enumerate(lines):
        marker = line.lstrip()[:3]
        if marker in {"```", "~~~"}:
            fence = marker if not fence else ("" if marker == fence else fence)
        elif not fence and line.startswith("## "):
            found.append((number, line))
    return found


def _fit(text: str, room: int) -> str:
    if len(text.encode("utf-8")) <= room:
        return text
    rest = f"\n... rest: read {STANDING_FILE}"
    kept = text.encode("utf-8")[: max(room - len(rest.encode("utf-8")), 0)]
    return kept.decode("utf-8", "ignore") + rest


def standing(text: str) -> str:
    lines = text.splitlines()
    heads = _headings(lines)
    start = next((n for n, line in heads if line.startswith(STANDING_HEADING)), None)
    others = [line[3:].strip() for n, line in heads if n != start and "principal" in line.lower()]
    tail = (
        [f"other principal sections: {'; '.join(others)}; read {STANDING_FILE}"] if others else []
    )
    note = _fit("\n".join(tail), STANDING_MAX // 2) if tail else ""
    if start is None:
        return "\n".join([NO_STANDING, note]) if note else ""
    stop = next((n for n, _ in heads if n > start), len(lines))
    room = STANDING_MAX - (len(note.encode("utf-8")) + 1 if note else 0)
    section = _fit("\n".join(lines[start:stop]).strip(), room)
    return "\n".join([section, note]) if note else section


def _cut(text: str, room: int) -> str:
    flat = text.strip()
    return flat if len(flat) <= room else flat[: room - 3] + "..."


def _row(note: Note) -> str:
    return f"- {note.at[:16]} {_cut(note.text, NOTE_MAX)}"


def _size(lines: Sequence[str]) -> int:
    return len("\n".join(lines).encode("utf-8"))


def render(
    record: str,
    found: Sequence[Note],
    sessions: Sequence[str],
    limit: int = LIMIT,
    today: Today = NOTHING_TODAY,
) -> str:
    marks = [n for n, note in enumerate(found) if note.text.startswith(HANDOVER)]
    start = marks[-1] if marks else None
    later = list(found[start + 1 :]) if start is not None else list(found)
    owner = [note for note in later if note.text.startswith(OWNER)]
    head = [
        "standing instructions:",
        today.standing or NO_STANDING,
        "",
        f"record: {record}",
        "",
        "handover:",
        _cut(found[start].text, HANDOVER_MAX) if start is not None else "none found",
        "",
        f"goals of today ({len(today.goals)}):",
        *today.goals,
        "",
        f"exempt uses of today ({len(today.exempt)} of {EXEMPT_DAILY}):",
        *today.exempt,
        "",
        f"owner items ({len(owner)}):",
        *(_row(note) for note in owner),
        "",
        "sessions:",
        *(sessions or [NO_SESSIONS]),
        "",
    ]
    rows = [_row(note) for note in later if not note.text.startswith(OWNER)]
    total = len(rows)
    left = f"{total} older note(s) left out; read them with: tracker show {record}"
    while rows and _size([*head, f"later notes ({len(rows)} of {total}):", *rows, left]) > limit:
        rows.pop(0)
    tail = [f"{total - len(rows)} older note(s) left out; read them with: tracker show {record}"]
    return "\n".join([
        *head,
        f"later notes ({len(rows)} of {total}):",
        *rows,
        *(tail if len(rows) < total else []),
    ])


def read(state: Path | None, repo: Path) -> str:
    roots = [(state.parent, "workspace root")] if state is not None else []
    roots.append((repo, "repository root"))
    for root, label in roots:
        try:
            text = (root / STANDING_FILE).read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except OSError, UnicodeDecodeError:
            return f"unreadable: {STANDING_FILE} ({label})"
        return standing(text) or f"none found in {STANDING_FILE} ({label})"
    return f"none found in {STANDING_FILE} ({', '.join(label for _, label in roots)})"
