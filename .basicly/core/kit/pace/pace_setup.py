from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import shlex
import stat
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import pace_hosts as hosts
import pace_json
import pin
from pace_hosts import Place
from pace_json import Value

HERE = Path(__file__).resolve().parent
SKILL = "usage-pace"
MARK = "<!-- basicly-pace init --host -->"
KIT_COMMAND = re.compile(r"python3 \S+/cli\.py")
KIT_VERSION = re.compile(r'^KIT_VERSION = "([0-9.]+)"$', re.MULTILINE)
NOT_WRITTEN = 3
TRUST = {
    "claude": "a running Claude Code session reads the new settings by itself",
    "codex": "Codex skips a new hook until you trust it: start codex, run /hooks and trust both",
}


class SetupError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    where: Place
    out: TextIO
    agree: Callable[[], bool]


def _writable(target: Path) -> None:
    real = target.resolve()
    if real.exists() and not os.access(real, os.R_OK | os.W_OK):
        raise SetupError(f"{target} is not readable and writable; nothing was changed")
    if not real.parent.is_dir() or not os.access(real.parent, os.W_OK):
        raise SetupError(f"the folder {real.parent} is not writable; nothing was changed")


def _bytes(target: Path) -> bytes | None:
    try:
        return target.read_bytes()
    except FileNotFoundError:
        return None


def _value(target: Path, data: bytes | None) -> Value:
    try:
        return pace_json.parse(data or b"")
    except ValueError as error:
        raise SetupError(f"{target} is not usable JSON: {error}; nothing was changed") from None


def _put(target: Path, data: bytes, mode: int) -> None:
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=".basicly-pace.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        Path(name).chmod(mode)
        Path(name).replace(target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def write(target: Path, data: bytes, mode: int = 0o644) -> None:
    real = target.resolve()
    if real.exists():
        mode = stat.S_IMODE(real.stat().st_mode)
    _put(real, data, mode)


def _unchanged(target: Path, before: bytes | None) -> None:
    if _bytes(target) != before:
        raise SetupError(f"{target} changed while this command ran; run it again")


def _swap(target: Path, before: bytes | None, after: bytes | None) -> None:
    _unchanged(target, before)
    if after is None:
        target.resolve().unlink()
    elif after != before:
        write(target, after, 0o600)


def _missing(*targets: Path) -> list[str]:
    found: list[str] = []
    for start in targets:
        chain, target = [], start
        while not target.is_dir():
            chain.append(str(target))
            target = target.parent
        found += [x for x in reversed(chain) if x not in found]
    return found


def _known(note: object) -> bool:
    if not isinstance(note, dict):
        return False
    line = note.get("line")
    lists = [note.get(k) for k in ("hooks", "empty", "written", "folders")]
    lists.append(line.get("commands", []) if isinstance(line, dict) else None)
    return all(isinstance(x, list) for x in lists)


def _read(target: Path) -> Value:
    data = _bytes(target)
    if data is None:
        return {}
    try:
        found = json.loads(data)
    except ValueError, RecursionError:
        found = None
    if not isinstance(found, dict) or not _known(found):
        raise SetupError(f"{target} is damaged; move it aside and run this command again")
    return found


def _note(where: Place) -> Value:
    return _read(where.note)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sources(kit: Path) -> list[Path]:
    return sorted(p for p in kit.iterdir() if p.is_file() and p.suffix in {".py", ".md"})


def skill_text(where: Place) -> bytes:
    text = (HERE / "GUIDANCE.md").read_text(encoding="utf-8")
    command = shlex.join([hosts.interpreter(), where.cli])
    text = KIT_COMMAND.sub(lambda _: command, text).replace("\n---\n", f"\n---\n{MARK}\n", 1)
    return text.encode("utf-8")


def _skill(where: Place) -> Path:
    return where.skills / SKILL / "SKILL.md"


def _free(target: Path) -> bool:
    data = _bytes(target)
    return data is None or MARK.encode() in data


def _stale(where: Place) -> list[Path]:
    if where.kit.resolve() == HERE:
        return []
    return [p for p in sources(HERE) if _bytes(where.kit / p.name) != p.read_bytes()]


def _version(kit: Path) -> str:
    found = KIT_VERSION.search((_bytes(kit / "pin.py") or b"").decode("utf-8", "replace"))
    return f"version {found[1]}" if found else "a version before 0.81.9"


def _has_shell(environ: Mapping[str, str], platform: str = sys.platform) -> bool:
    if platform != "win32" or environ.get("CLAUDE_CODE_GIT_BASH_PATH"):
        return True
    roots = [environ.get(n) for n in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    places = [Path(r) / part for r in roots if r for part in ("Git", "Programs/Git")]
    return any((p / "bin" / "bash.exe").is_file() for p in places)


def _others(where: Place) -> list[Path]:
    return [p for p in sorted(where.data.glob("*.json")) if p != where.note]


def _wanted(
    where: Place, value: Value, note: Value, *, line: bool
) -> tuple[Value, Value, list[str]]:
    python = hosts.interpreter()
    fresh, shown = copy.deepcopy(value), []
    kept = note if hosts.installed(value, note) else {}
    status = kept.get("line") or {}
    if where.host == "claude" and line:
        status, shown = hosts.add_line(fresh, where, python, status)
    old = kept.get("hooks", [])
    shown += hosts.add_hooks(fresh, where, python, old)
    ours = hosts.handler(where, python)
    return fresh, {**kept, "line": status, "hooks": [ours, *(h for h in old if h != ours)]}, shown


def _rendered(where: Place, before: bytes | None, value: Value, fresh: Value) -> tuple[bytes, bool]:
    style = pace_json.Style() if before is None else pace_json.exact(before, value)
    try:
        return pace_json.render(fresh, style or pace_json.near(before or b"")), style is not None
    except ValueError:
        raise SetupError(
            f"{where.settings} holds text that is not valid; nothing was changed"
        ) from None


def _say(where: Place, out: TextIO, before: bytes | None, shown: list[str]) -> None:
    if shown:
        state = "change" if before is not None else "create"
        out.write(f"{where.host}: {state} {where.settings}; each other key stays\n")
        out.writelines(f"  {x}\n" for x in shown)


def init(job: Job, environ: Mapping[str, str]) -> int:
    where, out = job.where, job.out
    if not where.folder.is_dir():
        raise SetupError(f"no folder {where.folder}; start {where.host} once, then run this again")
    _writable(where.settings)
    before, old = _bytes(where.settings), _note(where)
    value = _value(where.settings, before)
    line = _has_shell(environ)
    try:
        fresh, note, shown = _wanted(where, value, old, line=line)
    except ValueError as error:
        raise SetupError(f"{where.settings}: {error}; nothing was changed") from None
    if where.host == "claude" and not line:
        out.write("claude: no Git Bash here, so the status line stays and the usage is unknown\n")
    stale, skill, text = _stale(where), _skill(where), skill_text(where)
    if not _free(skill):
        raise SetupError(f"{skill} is not from this kit; move it aside and run this again")
    new_skill = _bytes(skill) != text
    if not shown and not stale and not new_skill and old:
        out.write(f"{where.host}: installed and current; nothing to change\n")
        return 0
    _say(where, out, before, shown)
    if stale:
        out.write(f"{where.host}: write {len(stale)} file(s) of the kit to {where.kit}\n")
    if new_skill:
        out.write(f"{where.host}: write the skill {skill}\n")
    after, exact = _rendered(where, before, value, fresh)
    after = before if before is not None and not shown else after
    if not job.agree():
        return NOT_WRITTEN
    _unchanged(where.settings, before)
    folders = [str(x) for x in old.get("folders", [])]
    folders += [x for x in _missing(where.data, where.kit, skill.parent) if x not in folders]
    first = "created" not in note
    was = _digest(before or b"")
    untouched = first or was in note.get("written", [])
    saved = base64.b64encode(before or b"").decode() if first and not exact else None
    note = {
        "created": before is None,
        "empty": hosts.empties(value),
        **note,
        "original": (saved if first else note.get("original")) if untouched else None,
        "written": [_digest(after), *([was] if untouched else [])],
        "folders": folders,
        "skill": str(skill),
    }
    where.data.mkdir(parents=True, exist_ok=True)
    _put(where.note, json.dumps(note, indent=2).encode(), 0o600)
    where.kit.mkdir(exist_ok=True)
    for source in stale:
        write(where.kit / source.name, source.read_bytes())
    skill.parent.mkdir(parents=True, exist_ok=True)
    if new_skill:
        write(skill, text)
    _swap(where.settings, before, after)
    out.write(f"{where.host}: done; {TRUST[where.host]}\n")
    return 0


def _restored(note: Value, before: bytes, value: Value, fresh: Value) -> bytes | None:
    if _digest(before) in note["written"] and isinstance(note.get("original"), str):
        return base64.b64decode(note["original"])
    if note.get("created") and not fresh:
        return None
    return pace_json.render(fresh, pace_json.exact(before, value) or pace_json.near(before))


def _drop(targets: list[Path]) -> None:
    for target in targets:
        target.unlink(missing_ok=True)


def _prune(folders: list[str]) -> list[str]:
    left = []
    for folder in reversed(folders):
        try:
            Path(folder).rmdir()
        except FileNotFoundError:
            continue
        except OSError:
            left.append(folder)
    return left[::-1]


def _hand_over(other: Path, folders: list[str]) -> None:
    note = _read(other)
    note["folders"] = [*folders, *(x for x in note.get("folders", []) if x not in folders)]
    _put(other, json.dumps(note, indent=2).encode(), 0o600)


def _remove_files(where: Place, state: Path, note: Value, *, skill: bool) -> None:
    others = _others(where)
    if skill:
        _skill(where).unlink()
    if not any(p.name.startswith(f"{where.host}-") for p in others):
        _drop(sorted((state / "sessions").glob(f"{where.host}-*")))
        _prune([str(state / "sessions")])
    if not others:
        cache = where.kit / "__pycache__"
        _drop([*(sources(where.kit) if where.kit.is_dir() else []), *cache.glob("*.pyc")])
        _prune([str(where.kit), str(cache)])
    _drop([where.note])
    left = _prune([str(x) for x in note.get("folders", [])])
    if others and left:
        _hand_over(others[0], left)


def uninstall(job: Job, state: Path) -> int:
    where, out = job.where, job.out
    if where.folder.is_dir():
        _writable(where.settings)
    note, before = _note(where), _bytes(where.settings)
    value = _value(where.settings, before)
    skill, others = _skill(where), _others(where)
    shared = any(_read(p).get("skill") == str(skill) for p in others)
    has_skill = bool(note) and _bytes(skill) is not None and _free(skill) and not shared
    if not note and hosts.mentions(value, where):
        raise SetupError(
            f"{where.settings} still calls {where.cli}, and the note of init is gone; "
            f"run 'basicly-pace init --host {where.host}' and then this command again"
        )
    if not note:
        out.write(f"{where.host}: not installed; nothing to remove\n")
        return 0
    try:
        fresh, shown = hosts.strip(value, note)
    except ValueError as error:
        raise SetupError(f"{where.settings}: {error}; nothing was changed") from None
    if hosts.mentions(fresh, where):
        raise SetupError(
            f"a command that you changed or added in {where.settings} still calls {where.cli}; "
            "take that call out and run this again; nothing was changed"
        )
    _say(where, out, before, shown)
    if has_skill:
        out.write(f"{where.host}: remove the skill {skill}\n")
    if not others:
        out.write(f"{where.host}: remove the kit folder {where.kit}\n")
    if not job.agree():
        return NOT_WRITTEN
    if shown and before is not None:
        _swap(where.settings, before, _restored(note, before, value, fresh))
    _remove_files(where, state, note, skill=has_skill)
    out.write(f"{where.host}: removed; the usage readings stay in {state}\n")
    return 0


def status(job: Job, environ: Mapping[str, str]) -> int:
    where, note = job.where, _note(job.where)
    value = _value(where.settings, _bytes(where.settings))
    try:
        _, _, shown = _wanted(where, value, note, line=_has_shell(environ))
    except ValueError as error:
        raise SetupError(f"{where.settings}: {error}") from None
    current = not shown and not _stale(where) and _bytes(_skill(where)) == skill_text(where)
    if note and current:
        same = f"{where.host}: installed, version {pin.KIT_VERSION}"
        job.out.write(
            f"{same}, the same as this command. This command uses no network, so it cannot see a "
            "newer release: install the newest basicly-pace first, then run status again\n"
        )
        return 0
    state = "not installed"
    if note:
        state = f"not current, installed is {_version(where.kit)}, this is {pin.KIT_VERSION}"
    job.out.write(f"{where.host}: {state}; run 'basicly-pace init --host {where.host}'\n")
    return 1


def agree(out: TextIO, *, yes: bool) -> Callable[[], bool]:
    def ask() -> bool:
        if yes:
            return True
        if sys.stdin.isatty() and sys.stdout.isatty():
            out.write("Write these changes? [y/N] ")
            out.flush()
            if sys.stdin.readline().strip().lower() in {"y", "yes"}:
                return True
            out.write("Nothing was written.\n")
            return False
        out.write("Nothing was written. Run the same command with --yes to write these changes.\n")
        return False

    return ask
