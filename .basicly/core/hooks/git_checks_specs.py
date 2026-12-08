from __future__ import annotations

import json
import os
import re
import subprocess  # nosec B404
from collections.abc import Mapping
from pathlib import Path

MANAGED_CONFIG = Path(".basicly") / "lefthook.yml"
EXCLUDE_KEY = "BASICLY_SECRET_EXCLUDE"
COMMAND = "basicly-dispatch"
SPECS_KEY = "BASICLY_HOOK_SPECS"
FIELDS = {
    "id": str,
    "script": str,
    "stage": str,
    "pass_filenames": bool,
    "always_run": bool,
    "files": str,
}
_KEY = re.compile(r"( *)([^\s'\"#:-][^:]*?):(?: +(.*?))?\s*")
_ESCAPED = re.compile(r"\\(x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)")
_ESCAPES = {
    "0": chr(0),
    "a": chr(7),
    "b": chr(8),
    "t": chr(9),
    chr(9): chr(9),
    "n": chr(10),
    "v": chr(11),
    "f": chr(12),
    "r": chr(13),
    "e": chr(27),
    " ": " ",
    '"': '"',
    "/": "/",
    chr(92): chr(92),
    "N": chr(0x85),
    "_": chr(0xA0),
    "L": chr(0x2028),
    "P": chr(0x2029),
}
_UNREADABLE_STARTS = frozenset("|>&*!{[%@" + chr(96))


class SpecError(ValueError):
    pass


class DispatcherMissingError(SpecError):
    pass


def _fold(lines: list[str], *, double: bool) -> str:
    text = lines[0].rstrip(" \t")
    breaks = 0
    for line in lines[1:]:
        piece = line.strip(" \t")
        if not piece:
            breaks += 1
            continue
        backslashes = len(text) - len(text.rstrip(chr(92)))
        if double and backslashes % 2 and not breaks:
            text = text[:-1] + piece
        else:
            text += "\n" * breaks if breaks else " "
            text += piece
        breaks = 0
    return text


def _unescape(match: re.Match[str]) -> str:
    code = match[1]
    if len(code) > 1:
        return chr(int(code[1:], 16))
    if code not in _ESCAPES:
        raise SpecError(f"an unknown escape in {MANAGED_CONFIG.as_posix()}")
    return _ESCAPES[code]


def scalar(lines: list[str]) -> str:
    head = lines[0][:1]
    if head in ("'", '"'):
        text = _fold(lines, double=head == '"')
        if len(text) < 2 or text[-1] != head:
            raise SpecError(f"an unterminated quoted value in {MANAGED_CONFIG.as_posix()}")
        inner = text[1:-1]
        return inner.replace("''", "'") if head == "'" else _ESCAPED.sub(_unescape, inner)
    if head in _UNREADABLE_STARTS:
        raise SpecError(f"a YAML form git_checks cannot read in {MANAGED_CONFIG.as_posix()}")
    return _fold(lines, double=False)


def command_env(text: str, stage: str) -> dict[str, str] | None:
    target = (stage, "commands", COMMAND, "env")
    path: list[tuple[int, str]] = []
    values: dict[str, list[str]] = {}
    held: tuple[int, list[str]] | None = None
    seen = False
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip(" "))
        if held is not None and (not line.strip() or indent > held[0]):
            held[1].append(line)
            continue
        held = None
        match = _KEY.fullmatch(line)
        if match is None:
            continue
        while path and path[-1][0] >= indent:
            path.pop()
        path.append((indent, match[2]))
        keys = tuple(key for _, key in path)
        seen = seen or keys == target
        if match[3]:
            held = (indent, [match[3]])
            if keys[:-1] == target:
                values[match[2]] = held[1]
    return {key: scalar(lines) for key, lines in values.items()} if seen else None


def checked(raw: str, source: str) -> list[dict]:
    try:
        specs = json.loads(raw)
    except ValueError as error:
        raise SpecError(f"{source} is not a JSON list of checks: {error}") from None
    if not isinstance(specs, list):
        raise SpecError(f"{source} is not a JSON list of checks")
    for spec in specs:
        if not isinstance(spec, dict) or any(
            not isinstance(spec.get(name), kind) for name, kind in FIELDS.items()
        ):
            raise SpecError(f"{source} holds a check without {', '.join(FIELDS)}")
        if spec.get("manager", "git") != "git":
            raise SpecError(f"{source} holds {spec['id']}, which is not a git check")
        re.compile(spec["files"])
    return specs


def load(run_root: Path, stage: str, environ: Mapping[str, str]) -> tuple[list[dict], dict]:
    config = run_root / MANAGED_CONFIG
    env = command_env(config.read_text(encoding="utf-8") if config.is_file() else "", stage)
    if env is not None and SPECS_KEY in env:
        if EXCLUDE_KEY in environ:
            env[EXCLUDE_KEY] = environ[EXCLUDE_KEY]
        return checked(env[SPECS_KEY], MANAGED_CONFIG.as_posix()), env
    if environ.get(SPECS_KEY):
        return checked(environ[SPECS_KEY], SPECS_KEY), {}
    raise DispatcherMissingError(stage)


def staged_paths(root: Path, env: Mapping[str, str]) -> list[str]:
    proc = subprocess.run(  # nosec B603 B607
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        cwd=root,
        env=dict(env),
        capture_output=True,
        check=True,
    )
    return [os.fsdecode(path) for path in proc.stdout.split(b"\0") if path]


def kept(paths: list[str], exclude: str) -> list[str]:
    return [path for path in paths if not exclude or not re.search(exclude, path)]


def arguments_for(spec: dict, paths: list[str], hook_args: list[str]) -> list[str] | None:
    files = [path for path in paths if not spec["files"] or re.search(spec["files"], path)]
    if spec["stage"] == "pre-commit" and not files and not spec["always_run"]:
        return None
    chosen = hook_args if spec["stage"] == "commit-msg" else files
    return list(chosen) if spec["pass_filenames"] else []
