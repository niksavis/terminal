from __future__ import annotations

import getpass
import importlib.util
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside vault_queue.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
events = _load("events.py", "basicly_tracker_kit_events")
redact = _load("redact.py", "basicly_tracker_kit_redact")
vault_clone = _load("vault_clone.py", "basicly_tracker_kit_vault_clone")
vault_personal = _load("vault_personal.py", "basicly_tracker_kit_vault_personal")

QUEUE_NAME = "queue.jsonl"
WRITER_NAME = "writer.id"
SHARED_BY = "the next Stop or SessionEnd hook"
_MAX_RECORD = 200
KEEP_BYTES = "surrogateescape"
APPEND_WAIT_S = 0.05
START_MAX = 80
_NAMED: set[str] = set()


def share_command(url: str) -> str:
    return f"sync --vault {url}"


class QueueError(ValueError):
    pass


@dataclass(frozen=True)
class Origin:
    session: str
    immediate: bool
    clock: Callable[[], float]


def writer_of(state: Path) -> str:

    vault_clone.private(state)
    path = state / WRITER_NAME
    if not path.exists():
        draft = state / f"{WRITER_NAME}.{uuid.uuid4().hex}"
        handle = os.open(str(draft), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(f"{git_runner.new_writer_id()}\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(draft, path)
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    try:
        return git_runner.writer_id(path.read_text(encoding="utf-8").strip())
    except git_runner.GitValueError:
        raise QueueError(f"{path} holds no writer id; move it away and run again") from None


def comment(record: str, body: str) -> dict[str, object]:

    if not record or len(record) > _MAX_RECORD or not record.isprintable():
        raise QueueError("comment --vault needs a record id of printable characters")
    if not body.strip():
        raise QueueError("comment --vault needs --text with the comment")
    return {"kind": "comment", "record": record, "payload": {"text": body}}


def end_last_line(queue: Path) -> None:

    if not queue.exists():
        return
    with queue.open("r+b") as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            return
        stream.seek(-1, os.SEEK_END)
        if stream.read(1) == b"\n":
            return
        stream.seek(0, os.SEEK_END)
        stream.write(b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def _append(queue: Path, lines: Sequence[Mapping[str, object]]) -> None:
    encoded = (json.dumps(line, sort_keys=True, ensure_ascii=False) for line in lines)
    text = "".join(events.ledger_files.one_line(line) + "\n" for line in encoded)
    with queue.open("ab") as stream:
        stream.write(text.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def _event(line: str) -> dict[str, object] | None:
    try:
        line.encode("utf-8")
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _text(queue: Path) -> str:
    return queue.read_bytes().decode("utf-8", KEEP_BYTES) if queue.exists() else ""


def _settled(queue: Path) -> str:
    text = _text(queue)
    while (last := text.rpartition("\n")[2]) and _event(last) is None:
        time.sleep(APPEND_WAIT_S)
        before, text = text, _text(queue)
        if text == before:
            break
    return text


def _name_damage(queue: Path, lines: Sequence[str]) -> None:
    if not lines or sys.stderr is None:
        return
    first = redact.text(lines[0].encode("utf-8", "replace").decode("utf-8"))[:START_MAX]
    said = (
        f"tracker: damaged lines in the vault queue, kept and not shared: {len(lines)}, "
        f"the first begins with {first!a}; write its text again, then remove the line "
        f"from {queue}"
    )
    if said not in _NAMED:
        _NAMED.add(said)
        print(said, file=sys.stderr)


def rows(queue: Path) -> list[tuple[str, dict[str, object] | None]]:
    found = [(line, _event(line)) for line in _settled(queue).split("\n")]
    _name_damage(queue, [line for line, event in found if event is None and line.strip()])
    return found


def pending(queue: Path) -> list[dict[str, object]]:
    return [event for _line, event in rows(queue) if event is not None]


def requeue(clone: Any, lines: Sequence[Mapping[str, object]]) -> int:

    vault_clone.private(clone.folder)
    queue = clone.folder / QUEUE_NAME
    with events.LedgerLock(clone.folder):
        end_last_line(queue)
        held = {str(line.get("id")) for line in pending(queue)}
        fresh = [line for line in lines if str(line.get("id")) not in held]
        _append(queue, fresh)
    return len(fresh)


HOLDER_KINDS = frozenset({"claim", "take"})
HOLDER_NAME = "name"


def _redacted(draft: Mapping[str, object]) -> dict[str, object]:

    line = dict(redact.event(dict(draft)))
    payload = draft.get("payload")
    if draft.get("kind") not in HOLDER_KINDS or not isinstance(payload, Mapping):
        return line
    named = payload.get(HOLDER_NAME)
    if isinstance(named, str) and isinstance(line.get("payload"), dict):
        line["payload"] = {**line["payload"], HOLDER_NAME: named}
    return line


def _machine_user() -> re.Pattern[str] | None:
    try:
        name = getpass.getuser()
    except KeyError, OSError:
        return None
    if len(name) < vault_personal.MIN_IDENTITY_LENGTH:
        return None
    return re.compile(rf"\b{re.escape(name)}\b")


def _texts(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _texts(item)]
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return []


def _outside_holder(line: Mapping[str, object]) -> object:
    nested = line.get("ledger")
    if line.get("kind") == "ledger" and isinstance(nested, Mapping):
        return {**line, "ledger": _outside_holder(nested)}
    payload = line.get("payload")
    if not isinstance(payload, Mapping):
        return line
    kind = line.get("kind")
    if kind in HOLDER_KINDS:
        hidden = HOLDER_NAME
    elif kind == "field" and payload.get("name") == "assignee":
        hidden = "value"
    elif kind == "created":
        hidden = "assignee"
    else:
        return line
    return {**line, "payload": {k: v for k, v in payload.items() if k != hidden}}


def _refuse_machine_user(line: Mapping[str, object]) -> None:
    identity = _machine_user()
    if identity is None:
        return
    if any(identity.search(text) for text in _texts(_outside_holder(line))):
        raise QueueError(
            f"the {line.get('kind')} names this machine's user name, which the shared vault "
            "queue must not hold; rewrite the text without it and run the command again"
        )


def checked(drafts: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    lines = [_redacted(draft) for draft in drafts]
    for line in lines:
        _refuse_machine_user(line)
        if (
            len(json.dumps(line.get("payload"), ensure_ascii=False).encode("utf-8"))
            > events.MAX_TEXT_BYTES
        ):
            cap = events.MAX_TEXT_BYTES
            raise QueueError(f"the {line['kind']} is above {cap} bytes after redaction; shorten it")
    return lines


def write(
    clone: Any,
    drafts: Sequence[Mapping[str, object]],
    *,
    state: Path,
    origin: Origin,
) -> dict[str, object]:

    writer = writer_of(state)
    vault_clone.private(clone.folder)
    now = origin.clock()
    lines = [
        {
            **draft,
            "id": uuid.uuid4().hex,
            "writer": writer,
            "session": redact.text(origin.session),
            "at": now,
        }
        for draft in checked(drafts)
    ]
    queue = clone.folder / QUEUE_NAME
    asked = time.monotonic()
    with events.LedgerLock(clone.folder):
        waited = time.monotonic() - asked
        end_last_line(queue)
        _append(queue, lines)
    waiting = pending(queue)
    times = [at for line in waiting if isinstance(at := line.get("at"), (int, float))]
    return {
        "queued": len(lines),
        "events": [line["id"] for line in lines],
        "pending": len(waiting),
        "oldest_age_s": round(max(0.0, now - min(times)), 1) if times else 0.0,
        "share": "immediate"
        if origin.immediate
        else f"{SHARED_BY}, or `{share_command(clone.url)}`",
        "lock_wait_s": round(waited, 3),
    }
