from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import runner
from orch_lessons.log import Clock, RefusedError, utc_now

FOLDER = "relays"
MAIL = Path("bin") / "mail"
HEAD = re.compile(r"\[(?:decision|approval) (?P<stamp>[^\]\s]+)\]")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
UNSAFE = re.compile(r"[^A-Za-z0-9._-]")
TIMEOUT = 30.0
USAGE = "orch relay send --file PATH --to NAME"

Feed = Callable[[list[str], bytes, float], runner.Done]


def entry_stamp(text: str) -> str:
    found = HEAD.match(text)
    if found is None:
        raise RefusedError("the text is not a relayed decision or approval")
    return found["stamp"]


def _taken(folder: Path, moment: datetime) -> bool:
    safe = UNSAFE.sub("-", moment.isoformat(timespec="seconds"))
    return any(folder.glob(f"{safe}-*.txt"))


def unique_clock(root: Path | None, clock: Clock = utc_now) -> Clock:
    def tick() -> datetime:
        moment = clock().replace(microsecond=0)
        if root is None:
            return moment
        while _taken(root / FOLDER, moment):
            moment += timedelta(seconds=1)
        return moment

    return tick


def publish(root: Path | None, text: str, record: str) -> str:
    stamp = entry_stamp(text)
    failed = (
        f"the entry {stamp} is written on the record, but its relay file is not, so do not "
        f"send it; void it with orch void --stamp {stamp} --reason TEXT and decide again"
    )
    if root is None:
        raise RefusedError(f"{failed} (no orch store)")
    folder = root / FOLDER
    path = folder / f"{UNSAFE.sub('-', stamp)}-{UNSAFE.sub('-', record)}.txt"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(text.encode("utf-8"))
    except OSError as broken:
        raise RefusedError(f"{failed} ({broken.strerror or broken})") from None
    return "\n".join([
        f"relay written: {path}",
        f"Entry stamp: {stamp}",
        f"next: orch relay send --file {path} --to NAME",
    ])


def send(root: Path | None, file: Path, to: str, feed: Feed | None = None) -> str:
    if root is None:
        raise RefusedError(
            f"orch relay send needs the orch store; run it in the workspace: {USAGE}"
        )
    if not NAME.fullmatch(to):
        raise RefusedError(f"--to {to!r} is not a session name; run: {USAGE}")
    folder = (root / FOLDER).resolve()
    path = file.resolve()
    if path.parent != folder or not path.is_file():
        raise RefusedError(
            f"--file {file} is not a relay file in {folder}; orch decide and orch approve "
            "write each relay there"
        )
    data = path.read_bytes()
    stamp = entry_stamp(data.decode("utf-8"))
    remedy = (
        "for a Claude session, send it from a REPL script: "
        f"SendMessage({{to: {to!r}, message: await file({path.as_posix()!r}).text()}})"
    )
    mail = root / MAIL
    if not mail.is_file():
        raise RefusedError(f"no mail adapter at {mail}; {remedy}")
    argv = [str(mail), "send", "orchestrator", to, f"relay {stamp}"]
    done = (feed or runner.feed)(argv, data, TIMEOUT)
    if done.code != 0:
        said = (done.err or done.out).strip()[:200]
        raise RefusedError(f"the mail adapter refused with exit {done.code}: {said}; {remedy}")
    return f"relay {stamp} sent to {to} through the mail adapter, unchanged"
