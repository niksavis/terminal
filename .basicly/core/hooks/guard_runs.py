from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from guard_memory import Command, Loop, Memory
from guard_programs import read_program
from guard_related import judged, module_test, own_test
from guard_runners import Run, python_part, test_run
from guard_shell import SHELL_RUNNERS
from guard_words import Reader, read_commands
from guard_wrappers import PYTHON, UNKNOWN, name_of, script_of

ADVICE = (
    "Local runs stay small: run each test file that you changed once, with at most 4 workers, "
    "for example uv run pytest tests/test_x.py -q -n 4, or the staged checks: "
    "uv run basicly verify --mode staged --affected. Repeated runs, timing and the full suite "
    "belong to GitHub: CI runs them on the pull request"
)
LOAD_ADVICE = (
    "Wait with sleep in the loop, or run the one test file that you changed once. Load, repeated "
    "runs and timing belong to GitHub: CI runs them on the pull request"
)
WORKERS = 4
FILES = 5
RUNS = 2
QUIET = re.compile(r"-[qvsxB]+|--|-n\d*|--(?:tb|basetemp|junitxml|durations|color)(?:=.*)?")
QUIET_VALUES = frozenset({"-n", "--tb", "--basetemp", "--junitxml", "--durations", "--color"})
EDITORS = frozenset({"sed", "perl"})
COPIERS = frozenset({"cp", "mv", "touch"})
SCRIPT_BYTES = 512_000
DEPTH = 3
STRESS = frozenset({"stress", "stress-ng"})
NULL = frozenset({"/dev/null", "$null", "NUL"})
MOVES = frozenset({"cd", "pushd", "popd"})
PARAMETER = re.compile(r"\$(?:\d+|[@*])")
IDLE = frozenset({":", "true", "false", "[", "[[", "test", "kill", "continue", "$true"})
WORTH = re.compile(
    r"pytest|py\.test|unittest|vitest|stress|basicly|python|\b(?:yes|test|while|until|for|foreach"
    r"|repeat|source|bash|zsh|dash|sh)\b|\.(?:sh|py)\b|(?:^|[;&|\s])\.\s"
)
IN_SCRIPT = re.compile(
    r"pytest|py\.test|unittest|vitest|stress|\btest\b|basicly|\byes\b|while|pass"
)


class Facts(NamedTuple):
    changed: Callable[[Path], frozenset[str] | None]
    planned: Callable[[Path], frozenset[str]]
    held: Callable[[Path, str], bool]


class Place:
    def __init__(
        self,
        cwd: Path,
        facts: Facts,
        before: Place | None = None,
        stack: tuple[Place, ...] = (),
    ) -> None:
        self.cwd = cwd
        self.facts = facts
        self.written: set[str] = before.written if before else set()
        self.before = before or self
        self.stack = stack

    @cached_property
    def changed(self) -> frozenset[str] | None:
        return self.facts.changed(self.cwd)

    @cached_property
    def planned(self) -> frozenset[str]:
        return self.facts.planned(self.cwd)

    def full(self, path: str) -> str:
        return os.path.normpath(self.cwd.absolute() / path)

    def shown(self, path: str) -> str:
        return self.full(path).removeprefix(f"{self.full('.')}/")

    def present(self, path: str) -> bool:
        return (self.cwd / path).is_file()

    def related(self, path: str) -> bool:
        return module_test(self.cwd, path, self.changed or frozenset())

    def moved(self, words: list[str]) -> Place:
        named = [word for word in words[1:] if not word.startswith("-") or word == "-"]
        if words[0] == "popd":
            return self.stack[-1] if self.stack else self
        stack = (*self.stack, self) if words[0] == "pushd" else self.stack
        try:
            folder = Path(named[0]).expanduser() if named else Path.home()
        except RuntimeError:
            return self
        target = self.before.cwd if named == ["-"] else self.cwd / folder
        return Place(target, self.facts, self, stack)

    def script(self, name: str) -> str:
        path = self.cwd / name
        try:
            if not path.is_file() or path.stat().st_size > SCRIPT_BYTES:
                return ""
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError, ValueError:
            return ""
        if not IN_SCRIPT.search(text):
            return ""
        return "" if self.facts.held(self.cwd, name) else text


def module_file(name: str, place: Place) -> str:
    if name.endswith(".py") or "/" in name:
        return name.removeprefix("./")
    parts = name.split(".")
    for count in range(len(parts), 0, -1):
        path = "/".join(parts[:count]) + ".py"
        if place.present(path):
            return path
    tests = [index for index, part in enumerate(parts) if part.startswith("test_")]
    return "/".join(parts[: tests[0] + 1]) + ".py" if tests else name


def loop_case(run: Run, loops: tuple[Loop, ...]) -> str:
    for loop in loops:
        mark = re.compile(rf"\$\{{?{re.escape(loop.name)}\b\}}?") if loop.name else None
        if mark is None or not any(mark.search(name) for name in [*run.files, *run.names]):
            return f"{run.runner} in a loop repeats the same tests"
        if loop.items is None:
            return f"{run.runner} in a loop over test files that the command does not show"
        if len(set(loop.items)) < len(loop.items):
            return f"{run.runner} in a loop that names a test file more than once"
        run.files = [
            mark.sub(lambda _, item=item: item, path) for path in run.files for item in loop.items
        ]
    return ""


def file_case(run: Run, place: Place, computed: bool = False) -> str:
    shown = [path for path in run.files if not (PARAMETER.search(path) or computed & ("$" in path))]
    if run.files and not shown:
        return ""
    files = [module_file(path, place) if run.dotted else path for path in shown]
    files = list(dict.fromkeys(path.split("::", 1)[0].removeprefix("./") for path in files))
    files = [place.shown(path) if path.startswith("/") else path for path in files]
    hidden = [path for path in files if "$" in path]
    folders = [path for path in files if not path.endswith(".py")]
    if hidden:
        return f"{run.runner} over a test file that the command does not show"
    if folders:
        return f"{run.runner} over {folders[0]} runs a test set"
    changed = None if run.runner != "pytest" and len(files) <= FILES else place.changed
    if changed is None:
        return count_case(run.runner, files, place)
    changed |= {path for path in files if place.full(path) in place.written}
    own = [path for path in files if place.present(path) and own_test(path, changed)]
    unchanged = [path for path in files if path not in changed and path not in own]
    found = judged(files, unchanged, lambda: place.planned, place.related, place.present)
    return (found or "").replace("pytest", run.runner, 1)


def count_case(runner: str, files: list[str], place: Place) -> str:
    named = {path.removeprefix("./") for path in files if "." in path or "/" in path}
    if len(named) <= FILES or runner == "cargo test":
        return ""
    if all(path in (place.changed or ()) or place.full(path) in place.written for path in named):
        return ""
    return f"{runner} over {len(named)} test files is a test set"


def again_case(run: Run, words: list[str], seen: Counter[tuple[str, ...]]) -> str:
    pairs = zip(["", *words], words, strict=False)
    key = tuple(
        word for last, word in pairs if not QUIET.fullmatch(word) and last not in QUIET_VALUES
    )
    seen[key] += 1
    again = run.files and seen[key] > RUNS and not any("$" in part for part in key)
    return f"{run.runner} runs the same tests more than {RUNS} times" if again else ""


def case(run: Run, command: Command, place: Place) -> str:
    if run.repeats:
        return f"{run.runner} with {run.repeats} repeats the same tests"
    if found := loop_case(run, command.loops) or run.whole:
        return found
    if run.workers and not (run.workers.isdecimal() and int(run.workers) <= WORKERS):
        return f"{run.runner} with {run.workers} workers, more than {WORKERS}"
    if run.judged:
        return file_case(run, place, command.computed)
    return count_case(run.runner, run.files, place)


def load(memory: Memory) -> str:
    for command in memory.commands:
        name = name_of(command.words[0])
        if name in STRESS and not {"--help", "--version"}.intersection(command.words):
            return f"{name} makes artificial load"
        if name == "yes" and NULL.intersection(command.targets):
            return "yes into the null device makes artificial load"
    for loop in memory.every_loop:
        if loop.spins and all(words[0] in IDLE for words in loop.inner):
            return "a loop that does nothing makes artificial load"
    return ""


def started(command: Command, memory: Memory, place: Place) -> Memory | None:
    words, name = command.words, name_of(command.words[0])
    inner = Memory(loops=list(command.loops))
    kind, value, _ = python_part(words) if PYTHON.fullmatch(name) else ("", "", [])
    if kind == "code":
        read_program(value, inner)
        return inner
    script = value if kind == "script" else ""
    if name in SHELL_RUNNERS or name in {".", "source"}:
        script = script_of(words)
    elif not kind and "/" in words[0]:
        script = words[0]
    known = script.removeprefix("./")
    held = memory.files.get(known, "")
    hidden = "$" in script and (not held or UNKNOWN in script)
    if not script or hidden or (known in memory.written and not held):
        return None
    text = held or place.script(script)
    if kind == "script" or re.match(r"#!.*python", text):
        read_program(text, inner)
    elif text and (
        name in SHELL_RUNNERS | {".", "source"} or script.endswith("sh") or text[:2] == "#!"
    ):
        Reader(text, inner).read()
    return inner


def written(words: list[str]) -> list[str]:
    name = name_of(words[0])
    if name in EDITORS and any(word.startswith("-i") for word in words):
        return words[1:]
    if name not in COPIERS:
        return []
    return [words[-1], *(f"{words[-1]}/{Path(word).name}" for word in words[1:-1])]


def refusal(
    memory: Memory,
    place: Place,
    depth: int = DEPTH,
    seen: Counter[tuple[str, ...]] | None = None,
) -> tuple[str, str]:
    seen = Counter() if seen is None else seen
    place.written.update(place.full(path) for path in memory.written if memory.computed)
    if found := load(memory):
        return found, LOAD_ADVICE
    places: list[tuple[tuple[int, ...], Place]] = [((), place)]
    for command in memory.commands:
        while len(places) > 1 and command.scope[: len(places[-1][0])] != places[-1][0]:
            places.pop()
        place = places[-1][1]
        made = [*command.targets, *written(command.words)]
        place.written.update(place.full(path) for path in made)
        if command.words[0] in MOVES:
            if len(places) > 1 and places[-1][0] == command.scope:
                places.pop()
            places.append((command.scope, place.moved(command.words)))
            continue
        shown = " ".join(command.words)[:200]
        run = test_run(command.words)
        if run and (found := case(run, command, place) or again_case(run, command.words, seen)):
            return f"{found}: {shown!r}", ADVICE
        inner = started(command, memory, place) if depth else None
        found, advice = refusal(inner, place, depth - 1, seen) if inner else ("", "")
        if found:
            return f"{found}, started by {shown.splitlines()[0]!r}", advice
    return "", ""


def added_refusal(command: str, powershell: bool, cwd: Path, facts: Facts) -> tuple[str, str]:
    return refusal(read_commands(command, powershell), Place(cwd, facts))
