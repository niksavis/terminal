from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import Callable, Mapping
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
        raise ImportError(f"the tracker kit's {file_name} is missing from beside vault_clone.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner.py", "basicly_tracker_kit_git_runner")
events = _load("events.py", "basicly_tracker_kit_events")
vault_shapes = _load("vault_shapes.py", "basicly_tracker_kit_vault_shapes")
vault_copy = _load("vault_copy.py", "basicly_tracker_kit_vault_copy")
vault_config = _load("vault_config.py", "basicly_tracker_kit_vault_config")
vault_trouble = _load("vault_trouble.py", "basicly_tracker_kit_vault_trouble")

STATE_NAME = "basicly-tracker"
STATE_VARIABLE = "BASICLY_TRACKER_STATE"
FETCH_REFSPEC = "+refs/heads/main:refs/remotes/origin/main"
HEAD_REF = "refs/remotes/origin/main"
SEEN_REF = "refs/basicly/seen"
RETRACTED_PREFIX = "refs/basicly/retracted/"
REPAIRED_NAME = "repaired"
FETCHED_NAME = "fetched"
PARTIAL_NAME = "clone.partial"
FETCH_GENERATION_NAME = "fetch.generation"
VALID_NAME = vault_copy.VALID_NAME
EVENTS_NAME = vault_copy.EVENTS_NAME
COVERS_NAME = vault_copy.COVERS_NAME
QUARANTINE_NAME = vault_copy.QUARANTINE_NAME
ENDED_NAME = vault_copy.ENDED_NAME
WRITERS_NAME = vault_copy.WRITERS_NAME
durable = vault_copy.durable
ended = vault_copy.ended
writers = vault_copy.writers
valid_events = vault_copy.valid_events
valid_ids = vault_copy.valid_ids
landed = vault_copy.landed
quarantine = vault_copy.quarantine
raw_events = vault_copy.raw_events
lines_of = vault_copy.lines_of
_read = vault_copy.read
vault_sum = vault_copy.vault_sum
LOCK_WAIT = 2 * git_runner.DEFAULT_TIMEOUT + 10

Runner = Callable[..., str]


class CloneError(ValueError):
    pass


@dataclass(frozen=True)
class Clone:
    url: str
    folder: Path
    allow_file: bool

    @property
    def bare(self) -> Path:
        return self.folder / "clone"


def state_root(environ: Mapping[str, str], home: Path, *, windows: bool) -> Path:

    named = environ.get(STATE_VARIABLE, "")
    if named:
        if not Path(named).is_absolute():
            raise CloneError(f"{STATE_VARIABLE} must be an absolute path; it is {named!r}")
        return Path(named)
    base = environ.get("LOCALAPPDATA" if windows else "XDG_STATE_HOME", "")
    if base and Path(base).is_absolute():
        return Path(base) / STATE_NAME
    return home / ".local" / "state" / STATE_NAME


def _local_path(text: str) -> Path:
    if not text.startswith("file://"):
        return Path(text)
    rest = re.sub(r"%([0-9A-Fa-f]{2})", lambda hit: chr(int(hit.group(1), 16)), text[7:])
    return Path(rest[1:] if re.match(r"/[A-Za-z]:", rest) else rest)


def vault_source(text: str) -> tuple[str, bool]:

    path = _local_path(text)
    if path.is_dir():
        return git_runner.folder_url(path.resolve()), True
    try:
        return git_runner.remote_url(text), False
    except git_runner.GitValueError:
        raise CloneError(
            f"--vault {text!r} is neither a local repository folder nor an https://, "
            "ssh:// or user@host:path address"
        ) from None


def _refuse_guarded_vault(vault: str) -> None:
    for root in events.records_guard_roots():
        config = vault_config.load(root)
        if config is None:
            continue
        named = {config.vault}
        with contextlib.suppress(CloneError):
            named.add(vault_source(config.vault)[0])
        if vault in named:
            events.refuse_records_in_ci(root / ".basicly")


def locate(state: Path, vault: str) -> Clone:
    _refuse_guarded_vault(vault)
    url, allow_file = vault_source(vault)
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    clone = Clone(url, Path(state) / "vaults" / name, allow_file)
    git_runner.own_bare(clone.bare)
    git_runner.own_bare(clone.folder / PARTIAL_NAME)
    return clone


PRIVATE_MODE = 0o700


def private(path: Path) -> None:
    if os.name == "nt":
        permissions = _load("windows_permissions.py", "basicly_tracker_kit_windows_permissions")
        try:
            permissions.private(path)
        except permissions.DefaultOwnerError as error:
            raise CloneError(
                "Windows uses a default owner other than the current user. "
                "Run this tracker command under an account "
                "whose default owner is its current user. "
                "Preserve existing state and queued events."
            ) from error
        except OSError as error:
            raise CloneError(
                "Windows vault state is not private. "
                "Preserve its existing folder and queued events. "
                "Check the folder selected by --state or BASICLY_TRACKER_STATE. "
                "Correct its ownership and access lists before retrying."
            ) from error
        return
    path.mkdir(parents=True, exist_ok=True)
    if stat.S_IMODE(path.stat().st_mode) != PRIVATE_MODE:
        path.chmod(PRIVATE_MODE)


def protect(clone: Clone) -> None:
    installer = _load("vault_push_hooks.py", "basicly_tracker_kit_vault_push_hooks")
    installer.install(clone.bare, owned=True)


def _ensure(clone: Clone, runner: Runner, timeout: float) -> None:

    if (clone.bare / "HEAD").is_file():
        protect(clone)
        return
    partial = clone.folder / PARTIAL_NAME
    if partial.exists():
        shutil.rmtree(partial)
    runner(["init", "--bare", "-q", str(partial)], clone.folder, timeout=timeout)
    runner(["config", "remote.origin.url", clone.url], partial, timeout=timeout)
    runner(["config", "remote.origin.fetch", FETCH_REFSPEC], partial, timeout=timeout)
    partial.rename(clone.bare)
    protect(clone)


def ref(clone: Clone, name: str, runner: Runner, timeout: float) -> str:
    try:
        return runner(["rev-parse", "--verify", "-q", name], clone.bare, timeout=timeout).strip()
    except git_runner.GitCommandError:
        return ""


def retracted(clone: Clone, runner: Runner, timeout: float) -> dict[str, str]:
    listed = ["for-each-ref", "--format=%(refname) %(objectname)", RETRACTED_PREFIX]
    out = runner(listed, clone.bare, timeout=timeout)
    return dict(line.split(" ", 1) for line in out.splitlines() if line)


def unrepaired(clone: Clone, runner: Runner, timeout: float) -> dict[str, str]:
    done = set(_read(clone.folder / REPAIRED_NAME).split())
    return {
        name: tip for name, tip in retracted(clone, runner, timeout).items() if name not in done
    }


def _retract(clone: Clone, tip: str, runner: Runner, timeout: float) -> None:
    held = retracted(clone, runner, timeout)
    if tip in held.values():
        return
    name = f"{RETRACTED_PREFIX}{len(held) + 1}"
    runner(["update-ref", name, tip, "0" * len(tip)], clone.bare, timeout=timeout)


def rebuild(
    clone: Clone, runner: Runner, timeout: float, *, keep_seen: bool = False
) -> dict[str, object]:

    (clone.folder / COVERS_NAME).unlink(missing_ok=True)
    if not keep_seen:
        runner(["update-ref", "-d", SEEN_REF], clone.bare, timeout=timeout)
    return _advance(clone, ref(clone, HEAD_REF, runner, timeout), runner, timeout)


def restore(clone: Clone, runner: Runner, timeout: float) -> None:
    head = ref(clone, HEAD_REF, runner, timeout)
    seen = ref(clone, SEEN_REF, runner, timeout)
    parents = vault_shapes.first_parent_entries(clone.bare, head)
    if seen and seen not in parents:
        head, parents = seen, vault_shapes.first_parent_entries(clone.bare, seen)
    vault_copy.write(clone, list(parents), parents, vault_copy.Before(whole=True))
    if head != seen:
        runner(["update-ref", SEEN_REF, head, seen or "0" * len(head)], clone.bare, timeout=timeout)


def _advance(clone: Clone, head: str, runner: Runner, timeout: float) -> dict[str, object]:

    seen = ref(clone, SEEN_REF, runner, timeout)
    covers = _read(clone.folder / COVERS_NAME).strip()
    held = vault_sum.read(clone.folder)
    current = bool(seen) and head == seen and covers == seen
    written = held.head if held else head
    same = current and written == head
    parents = {} if same else vault_shapes.first_parent_entries(clone.bare, head)
    if same or (current and written in parents):
        return {"seen": head, "moved": False, "retracted": False, "quarantined": []}
    chain = list(parents)
    if seen and seen not in chain:
        _retract(clone, seen, runner, timeout)
        return {"seen": seen, "moved": False, "retracted": True, "quarantined": []}
    base = vault_copy.base(covers, seen, chain)
    begins = chain.index(base) + 1 if base else 0
    before = (
        vault_copy.before(clone, base, chain, parents) if begins else vault_copy.Before(whole=True)
    )
    refused = vault_copy.write(clone, chain if before.whole else chain[begins:], parents, before)
    if head != seen:
        runner(["update-ref", SEEN_REF, head, seen or "0" * len(head)], clone.bare, timeout=timeout)
    return {"seen": head, "moved": head != seen, "retracted": False, "quarantined": refused}


def settle(
    clone: Clone,
    *,
    runner: Runner = git_runner.run,
    timeout: float = git_runner.DEFAULT_TIMEOUT,
    lock_wait: float = LOCK_WAIT,
) -> dict[str, object]:

    asked = time.monotonic()
    with events.LedgerLock(clone.folder / "fetch", timeout_s=lock_wait):
        waited = round(time.monotonic() - asked, 3)
        shown = _advance(clone, ref(clone, HEAD_REF, runner, timeout), runner, timeout)
    return {**shown, "fetch_lock_wait_s": waited}


@dataclass(frozen=True)
class Fetch:
    clock: Callable[[], float]
    runner: Runner = git_runner.run
    timeout: float = git_runner.DEFAULT_TIMEOUT
    lock_wait: float = LOCK_WAIT
    coalesce: bool = False
    previous_generation: str | None = None


def fetch(
    clone: Clone,
    *,
    runner: Runner = git_runner.run,
    timeout: float = git_runner.DEFAULT_TIMEOUT,
    lock_wait: float = LOCK_WAIT,
    clock: Callable[[], float],
) -> dict[str, object]:
    return fetch_with(clone, Fetch(clock, runner, timeout, lock_wait))


def _covered_head(clone: Clone, runner: Runner, timeout: float) -> str:
    head = ref(clone, HEAD_REF, runner, timeout)
    if (
        head
        and _read(clone.folder / COVERS_NAME).strip() == head
        and ref(clone, SEEN_REF, runner, timeout) == head
    ):
        return head
    return ""


def _advanced_head(clone: Clone, previous: str, runner: Runner, timeout: float) -> str:
    try:
        with events.LedgerLock(clone.folder / "fetch", timeout_s=0):
            covered = _read(clone.folder / COVERS_NAME).strip()
            if not covered or covered == previous:
                return ""
            head = _covered_head(clone, runner, timeout)
            return head if head != previous else ""
    except events.LockUnavailableError:
        return ""


def fetch_with(clone: Clone, request: Fetch) -> dict[str, object]:
    _refuse_guarded_vault(clone.url)

    runner, timeout, lock_wait, clock, coalesce = (
        request.runner,
        request.timeout,
        request.lock_wait,
        request.clock,
        request.coalesce,
    )

    private(clone.folder.parent.parent)
    private(clone.folder)
    stamp = clone.folder / FETCHED_NAME
    generation = clone.folder / FETCH_GENERATION_NAME
    before = request.previous_generation
    if before is None:
        before = _read(generation) if coalesce else ""
    asked = time.monotonic()
    with events.LedgerLock(clone.folder / "fetch", timeout_s=lock_wait):
        waited = round(time.monotonic() - asked, 3)
        _ensure(clone, runner, timeout)
        latest = _read(generation) if coalesce else ""
        joined = bool(latest and latest != before)
        if joined:
            try:
                git_runner.writer_id(latest.strip())
            except git_runner.GitValueError:
                joined = False
        covered = _covered_head(clone, runner, timeout) if joined else ""
        joined = bool(covered)
        began = clock()
        failed = (
            None
            if joined
            else vault_trouble.fetch_twice(clone, FETCH_REFSPEC, runner, timeout, clock)
        )
        fetched = failed is None
        head = covered if joined else ref(clone, HEAD_REF, runner, timeout)
        if not head:
            why = f"; git said: {vault_trouble.said(clone, failed)}" if failed else ""
            message = f"could not fetch {clone.url} and no earlier fetch exists{why}; retry"
            raise CloneError(message) from failed
        if joined:
            seen = {"seen": head, "moved": False}
        elif fetched:
            seen = _advance(clone, head, runner, timeout)
            stamp.write_text(f"{began}\n", encoding="utf-8")
            durable(generation, git_runner.new_writer_id() + "\n")
        else:
            seen = {"seen": ref(clone, SEEN_REF, runner, timeout), "moved": False}
    stamped = _read(stamp).strip()
    age = round(max(0.0, clock() - float(stamped)), 1) if stamped else None
    return {
        "clone": str(clone.bare),
        "head": head,
        "fetched": fetched,
        "age_s": age,
        "fetch_lock_wait_s": waited,
        **({"coalesced": True} if joined else {}),
        **(
            {"fetch_error": f"{type(failed).__name__}: {vault_trouble.said(clone, failed)}"}
            if failed
            else {}
        ),
        **seen,
    }
