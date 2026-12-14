from __future__ import annotations

import json
import math
import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

PAGE_STATUSES = ("open", "in_progress", "blocked", "deferred")
PAGE_READS = (
    "/ready",
    "/blocked",
    "/refine",
    *(f"/records?summary=1&status={status}" for status in PAGE_STATUSES),
)
VIEW_FILES = ("pending.key", "pending-records.json")


def read_key(path: str, query: str) -> tuple:
    return path.rstrip("/"), tuple(sorted(parse_qsl(query)))


def encoded(report: object) -> bytes:
    return json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False).encode("utf-8")


def view_stamp(vault_cli: Any, directory: Path) -> tuple:
    clone = vault_cli.view_clone(directory)
    if clone is None:
        return ()
    held = vault_cli.vault_clone
    stamps: list[tuple[int, int] | None] = []
    for name in (held.COVERS_NAME, held.EVENTS_NAME, vault_cli.vault_queue.QUEUE_NAME):
        try:
            found = (clone.folder / name).stat()
        except OSError:
            stamps.append(None)
            continue
        stamps.append((found.st_mtime_ns, found.st_size))
    return tuple(stamps)


def copy_view(vault_cli: Any, directory: Path, target: Path) -> bool:
    reached = vault_cli.presented(directory, time.time, all_projects=False, asked="", wait=True)
    if reached is None:
        return False
    source, view = reached[0], vault_cli.vault_view
    vault_cli.vault_clone.private(target)
    with view.events.LedgerLock(source, timeout_s=view.VIEW_LOCK_WAIT_S):
        names = [path.name for path in view.events.ledger_paths(source)]
        for name in [*names, view.templates.TEMPLATE_FILE, *VIEW_FILES]:
            if (source / name).is_file():
                shutil.copy2(source / name, target / name)
    return True


def fetcher(vault_cli: Any, directory: Path) -> Callable[[], bool]:

    def fetch() -> bool:
        try:
            vault_cli.presented(directory, time.time, all_projects=False, asked="", wait=True)
        except vault_cli.vault_view.ViewError, OSError, ValueError:
            return False
        return True

    return fetch


def stored_answers(
    vault_cli: Any, target: Path, ask: Callable[[str, str], tuple], api: str
) -> dict:
    stored = {}
    with vault_cli.served_view(target):
        for path in PAGE_READS:
            split = urlsplit(api + path)
            status, report = ask(split.path, split.query)
            stored[read_key(split.path, split.query)] = (status, encoded(report))
    return stored


def builder(
    vault_cli: Any, directory: Path, ask: Callable[[str, str], tuple], api: str
) -> Callable[[Path], dict | None]:

    def build(target: Path) -> dict | None:
        try:
            copied = copy_view(vault_cli, directory, target)
            answers = stored_answers(vault_cli, target, ask, api) if copied else None
        except vault_cli.vault_view.ViewError, OSError, ValueError:
            return None
        return answers

    return build


class Refresher:
    poll_s = 1.0
    fresh_s = 25.0
    kept_views = 2

    def __init__(
        self,
        stamp: Callable[[], tuple],
        build: Callable[[Path], Any],
        root: Path,
        *,
        fetch: Callable[[], object] = lambda: None,
    ) -> None:
        self.stamp = stamp
        self.build = build
        self.fetch = fetch
        self.root = root
        self.log: Callable[[str], object] = sys.stderr.write
        self.clock: Callable[[], float] = time.monotonic
        self.current: tuple[Path, dict] | None = None
        self.seen: tuple | None = None
        self.built_at = -math.inf
        self.count = 0
        self.lock = threading.Lock()
        self.kept: list[Path] = []
        self.failed = False
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> Refresher:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.stopped.set()
        shutil.rmtree(self.root, ignore_errors=True)

    def invalidate(self) -> None:
        self.current = None
        self.seen = None

    def refresh_after_write(self) -> None:
        if not self.tick(force=True):
            self.invalidate()

    def due(self, stamp: tuple) -> bool:
        if not stamp:
            return False
        if self.current is None or stamp != self.seen:
            return True
        if self.clock() - self.built_at < self.fresh_s:
            return False
        self.fetch()
        self.built_at = self.clock()
        return self.stamp() != self.seen

    def tick(self, *, force: bool = False) -> bool:
        with self.lock:
            return self._tick(force=force)

    def _tick(self, *, force: bool) -> bool:
        stamp = self.stamp()
        if not stamp or not (force or self.due(stamp)):
            return False
        stamp = self.stamp()
        self.count += 1
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = self.root / f"view-{self.count}"
        answers = self.build(target)
        if answers is None:
            shutil.rmtree(target, ignore_errors=True)
            if not self.failed:
                self.log("board: the view could not be rebuilt; reads use the last one\n")
            self.failed = True
            return False
        self.failed = False
        self.seen, self.built_at, self.current = stamp, self.clock(), (target, answers)
        self.kept.append(target)
        while len(self.kept) > self.kept_views:
            shutil.rmtree(self.kept.pop(0), ignore_errors=True)
        return True

    def _loop(self) -> None:
        while not self.stopped.wait(self.poll_s):
            self.tick()
