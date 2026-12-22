from __future__ import annotations

import copy
import hashlib
import json
import re
import shlex
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EVENTS = ("UserPromptSubmit", "PostToolUse")
TIMEOUT_S = 10
HOOKS = "hooks"
STATUS_LINE = "statusLine"
RECORD = "record --host claude"
GUARDED = (
    "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];"
    "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')"
)

Value = dict[str, Any]


@dataclass(frozen=True)
class Place:
    host: str
    folder: Path
    settings: Path
    skills: Path
    data: Path

    @property
    def kit(self) -> Path:
        return self.data / "kit"

    @property
    def cli(self) -> str:
        return (self.kit / "cli.py").as_posix()

    @property
    def note(self) -> Path:
        digest = hashlib.sha256(str(self.settings.absolute()).encode("utf-8", "replace"))
        return self.data / f"{self.host}-{digest.hexdigest()[:12]}.json"


def _named(environ: Mapping[str, str], name: str, other: Path) -> Path:
    given = environ.get(name, "").strip()
    return Path(given) if given and Path(given).is_absolute() else other


def place(
    host: str, environ: Mapping[str, str], platform: str = sys.platform, home: Path | None = None
) -> Place:
    root = home if home is not None else Path.home()
    if platform == "win32":
        data = _named(environ, "LOCALAPPDATA", root / "AppData" / "Local")
    else:
        data = _named(environ, "XDG_DATA_HOME", root / ".local" / "share")
    data = data / "basicly" / "pace"
    if host == "codex":
        folder = _named(environ, "CODEX_HOME", root / ".codex")
        return Place(host, folder, folder / "hooks.json", root / ".agents" / "skills", data)
    folder = _named(environ, "CLAUDE_CONFIG_DIR", root / ".claude")
    return Place(host, folder, folder / "settings.json", folder / "skills", data)


def interpreter() -> str:
    if sys.prefix == sys.base_prefix:
        return Path(sys.executable).as_posix()
    base = Path(sys.base_prefix)
    shared = base.with_name(re.sub(r"^(cpython-\d+\.\d+)\.\d+", r"\1", base.name))
    name = f"python{sys.version_info[0]}.{sys.version_info[1]}"
    for root in (shared, base):
        for found in (root / "bin" / name, root / "python.exe"):
            if found.is_file():
                return found.as_posix()
    return Path(sys.executable).as_posix()


def handler(where: Place, python: str, platform: str = sys.platform) -> Value:
    run = {"type": "command", "timeout": TIMEOUT_S}
    if platform != "win32":
        cli = shlex.quote(where.cli)
        command = f"[ ! -f {cli} ] || {shlex.quote(python)} {cli} hook --host {where.host}"
        return {**run, "command": command}
    if where.host == "claude":
        args = ["-c", GUARDED, where.cli, "hook", "--host", where.host]
        return {**run, "command": python, "args": args}
    start, cli = (f'"{x}"' if " " in x else x for x in (python, where.cli))
    return {**run, "command": f'{start} -c "{GUARDED}" {cli} hook --host {where.host}'}


def wrap(original: str | None, where: Place, python: str) -> str:
    save = f"{shlex.quote(python)} {shlex.quote(where.cli)} {RECORD}"
    if original is None:
        return f"{save} --line"
    given = "printf '%s' \"$pace_in\""
    return (
        "pace_in=$(cat; printf x); pace_in=${pace_in%x}; "
        f"{given} | {save} >/dev/null 2>&1; {given} | eval {shlex.quote(original)}"
    )


def calls(text: str, where: Place) -> bool:
    forms = (where.cli, shlex.quote(where.cli))
    return any(form in text or json.dumps(form, ensure_ascii=False)[1:-1] in text for form in forms)


def mentions(value: Value, where: Place) -> bool:
    return calls(json.dumps(value, ensure_ascii=False), where)


def _groups(value: Value, event: str) -> list[Any]:
    section = value.get(HOOKS, {})
    if not isinstance(section, dict):
        raise ValueError(f"'{HOOKS}' is not an object")
    groups = section.get(event, [])
    if not isinstance(groups, list):
        raise ValueError(f"'{HOOKS}.{event}' is not a list")
    return groups


def _handlers(group: object) -> list[Any]:
    inner = group.get(HOOKS) if isinstance(group, dict) else None
    return inner if isinstance(inner, list) else []


def _same(found: object, ours: list[Value]) -> bool:
    if not isinstance(found, dict):
        return False
    return any(all(found.get(k) == our.get(k) for k in ("command", "args")) for our in ours)


def has_hook(value: Value, event: str, ours: list[Value]) -> bool:
    return any(_same(h, ours) for group in _groups(value, event) for h in _handlers(group))


def _without(groups: list[Any], ours: list[Value]) -> list[Any]:
    kept = []
    for group in groups:
        inner = _handlers(group)
        left = [h for h in inner if not _same(h, ours)]
        if left == inner:
            kept.append(group)
        elif left:
            kept.append({**group, HOOKS: left})
    return kept


def command_of(value: object) -> str | None:
    if value is None:
        return None
    command = value.get("command") if isinstance(value, dict) else None
    if not isinstance(command, str):
        raise ValueError(f"'{STATUS_LINE}' has no command")
    return command


def add_line(value: Value, where: Place, python: str, line: Value) -> tuple[Value, list[str]]:
    found = value.get(STATUS_LINE)
    before = command_of(found)
    ours = bool(line) and before in line["commands"]
    if not ours and before is not None and calls(before, where):
        return line, []
    if not ours:
        line = {"had": STATUS_LINE in value, "before": copy.deepcopy(found), "commands": []}
    command = wrap(command_of(line["before"]), where, python)
    if command == before:
        return line, []
    value[STATUS_LINE] = {**(found or {"type": "command"}), "command": command}
    shown = [
        f"{STATUS_LINE}.command",
        f"  from: {before if before is not None else '(no status line)'}",
        f"  to:   {command}",
    ]
    return {**line, "commands": [command, *(c for c in line["commands"] if c != command)]}, shown


def add_hooks(value: Value, where: Place, python: str, old: list[Value]) -> list[str]:
    ours, shown = handler(where, python), []
    for event in EVENTS:
        if has_hook(value, event, [ours]):
            continue
        groups = _groups(value, event)
        if has_hook(value, event, old):
            shown.append(f"{HOOKS}.{event}: remove the older hook of this kit")
        group = {HOOKS: [ours]}
        value.setdefault(HOOKS, {})[event] = [*_without(groups, old), group]
        shown.append(f"{HOOKS}.{event}")
        shown.append(f"  add:  {json.dumps(group, ensure_ascii=False)}")
    return shown


def empties(value: Value) -> list[str]:
    section = value.get(HOOKS)
    if not isinstance(section, dict):
        return []
    return [HOOKS, *(event for event in EVENTS if section.get(event) == [])]


def installed(value: Value, note: Value) -> bool:
    line, found = note.get("line") or {}, value.get(STATUS_LINE)
    mine = isinstance(found, dict) and bool(line) and found.get("command") in line["commands"]
    return mine or any(has_hook(value, event, note.get("hooks", [])) for event in EVENTS)


def strip(value: Value, note: Value) -> tuple[Value, list[str]]:
    fresh, shown = copy.deepcopy(value), []
    line, found = note.get("line") or {}, fresh.get(STATUS_LINE)
    if line and isinstance(found, dict) and found.get("command") in line["commands"]:
        original = command_of(line["before"])
        shown.append(f"{STATUS_LINE}.command")
        shown.append(f"  from: {found['command']}")
        shown.append(f"  to:   {original if original is not None else '(no status line)'}")
        if original is not None:
            found["command"] = original
        elif line["had"]:
            fresh[STATUS_LINE] = line["before"]
        else:
            del fresh[STATUS_LINE]
    ours, kept = note.get("hooks", []), note.get("empty", [])
    for event in EVENTS:
        if not has_hook(fresh, event, ours):
            continue
        left = _without(_groups(fresh, event), ours)
        shown.append(f"{HOOKS}.{event}: remove the hook of this kit")
        fresh[HOOKS][event] = left
        if not left and event not in kept:
            del fresh[HOOKS][event]
    if shown and fresh.get(HOOKS) == {} and HOOKS not in kept:
        del fresh[HOOKS]
    return fresh, shown
