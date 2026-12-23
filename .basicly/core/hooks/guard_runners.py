from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from guard_wrappers import PYTHON, name_of

HELP = frozenset({"-h", "--help", "--version", "-V"})
PYTEST_VALUE_FLAGS = frozenset({
    *("-k", "-m", "-p", "-c", "-o", "-W", "-r", "--rootdir", "--deselect", "--ignore"),
    *("--maxfail", "--tb", "--durations", "--basetemp", "--confcutdir", "--dist", "--timeout"),
    *("--junitxml", "--override-ini", "--import-mode", "--log-level", "--log-cli-level"),
})
WORKER_FLAGS = frozenset({"-n", "--numprocesses", "-j", "--jobs"})
REPEAT_FLAGS = frozenset({"--count", "--flake-finder", "--flake-runs"})
UNITTEST_VALUE_FLAGS = frozenset({"-k", "--durations"})
DISCOVER_FLAGS = {
    **dict.fromkeys(("-s", "--start-directory"), "start"),
    **dict.fromkeys(("-p", "--pattern"), "pattern"),
    **dict.fromkeys(("-t", "--top-level-directory"), "top"),
}
CARGO_VALUE_FLAGS = frozenset({
    *("-p", "--package", "--features", "-F", "--manifest-path", "--target", "--target-dir"),
    *("--profile", "--exclude", "--color", "--config", "-Z"),
})
NODE_VALUE_FLAGS = frozenset({"-r", "--require", "--import", "--loader", "-C", "--conditions"})
VITEST_VALUE_FLAGS = frozenset({"-c", "--config", "-t", "--root", "--project"})
VITEST_VERBS = frozenset({"run", "watch", "dev", "related"})
PACKAGE_MANAGERS = frozenset({"npm", "pnpm", "yarn"})
FULL_MODE = re.compile(r"--mode[ =]full\b")
NO_FILE = "with no test file runs the whole suite"


@dataclass
class Run:
    runner: str
    files: list[str] = field(default_factory=list)
    whole: str = ""
    workers: str = ""
    repeats: str = ""
    judged: bool = False
    dotted: bool = False
    names: list[str] = field(default_factory=list)


def python_part(words: list[str]) -> tuple[str, str, list[str]]:
    rest = words[1:]
    while rest:
        word = rest.pop(0)
        if not word.startswith("-") or word == "-":
            return "script", word, rest
        if word.startswith("--"):
            continue
        for index, letter in enumerate(word[1:], start=2):
            if letter not in "mcXW":
                continue
            value = word[index:] or (rest.pop(0) if rest else "")
            if letter in "mc":
                return ("module" if letter == "m" else "code"), value, rest
            break
    return "", "", []


def split_flags(
    arguments: list[str], with_value: frozenset[str]
) -> tuple[list[str], list[tuple[str, str]]]:
    plain: list[str] = []
    flags: list[tuple[str, str]] = []
    rest = list(arguments)
    while rest:
        word = rest.pop(0)
        if not word.startswith("-") or word == "-":
            plain.append(word)
            continue
        flag, equals, value = word.partition("=")
        short = word[:2]
        if not word.startswith("--") and short in WORKER_FLAGS & with_value:
            flag, value = short, word[2:].lstrip("=")
            equals = value
        if flag in with_value and not equals:
            value = rest.pop(0) if rest else ""
        flags.append((flag, value))
    return plain, flags


def value_of(flags: list[tuple[str, str]], names: frozenset[str]) -> str:
    return next((value or flag for flag, value in reversed(flags) if flag in names), "")


def pytest_run(arguments: list[str]) -> Run:
    values = PYTEST_VALUE_FLAGS | WORKER_FLAGS | {"--count", "--flake-runs"}
    plain, flags = split_flags(arguments, values - {"-j", "--jobs"})
    files = [word.split("::", 1)[0].removeprefix("./") for word in plain]
    files = [path for path in files if "=" not in path]
    folders = [path for path in files if not path.endswith(".py") and "$" not in path]
    whole = "" if files else f"pytest {NO_FILE}"
    whole = f"pytest over the folder {folders[0]} runs a test set" if folders else whole
    repeats = next((flag for flag, value in flags if flag in REPEAT_FLAGS and value != "1"), "")
    workers = value_of(flags, WORKER_FLAGS)
    names = [word for word in plain if "::" in word] + [v for flag, v in flags if flag == "-k"]
    return Run("pytest", files, whole, workers, repeats, judged=True, names=names)


def unittest_run(arguments: list[str]) -> Run:
    if arguments[:1] != ["discover"]:
        plain, flags = split_flags(arguments, UNITTEST_VALUE_FLAGS)
        names = [value for flag, value in flags if flag == "-k"]
        whole = "" if plain else "unittest with no test name runs the whole suite"
        return Run("unittest", plain, whole, judged=True, dotted=True, names=names)
    plain, flags = split_flags(arguments[1:], UNITTEST_VALUE_FLAGS | frozenset(DISCOVER_FLAGS))
    named = dict(zip(("start", "pattern", "top"), plain, strict=False))
    named |= {DISCOVER_FLAGS[flag]: value for flag, value in flags if flag in DISCOVER_FLAGS}
    pattern = named.get("pattern", "")
    if not pattern or any(mark in pattern for mark in "*?["):
        return Run(
            "unittest", whole="unittest discover with no pattern of one file runs a test set"
        )
    start = named.get("start", ".").removeprefix("./").rstrip("/")
    path = pattern if start in {"", "."} else f"{start}/{pattern}"
    return Run("unittest", [path], judged=True)


def cargo_run(arguments: list[str]) -> Run | None:
    words = arguments[1:] if arguments[:1] and arguments[0].startswith("+") else arguments
    nextest = words[:2] == ["nextest", "run"]
    if (not nextest and words[:1] not in (["test"], ["t"])) or {"--no-run", "--list"} & {*words}:
        return None
    plain, flags = split_flags(words[2 if nextest else 1 :], CARGO_VALUE_FLAGS | WORKER_FLAGS)
    named = plain or any(flag in {"--test", "--doc", "--bench"} for flag, _ in flags)
    whole = "" if named else "cargo test with no test name runs the whole suite"
    return Run("cargo test", plain, whole, value_of(flags, WORKER_FLAGS))


def go_run(arguments: list[str]) -> Run | None:
    everything = any(word.endswith("...") for word in arguments)
    named = any(word.startswith(("-run", "--run")) for word in arguments)
    builds = any(re.fullmatch(r"-c|--?list(=.*)?", word) for word in arguments)
    whole = "go test ./... runs the whole suite" if everything and not named else ""
    folders = [word for word in arguments[1:] if not word.startswith("-")]
    return Run("go test", folders, whole) if arguments[:1] == ["test"] and not builds else None


def node_run(arguments: list[str]) -> Run | None:
    plain, _ = split_flags(arguments, NODE_VALUE_FLAGS)
    whole = "" if plain else f"node --test {NO_FILE}"
    return Run("node --test", plain, whole) if "--test" in arguments else None


def vitest_run(arguments: list[str]) -> Run:
    plain, _ = split_flags(arguments, VITEST_VALUE_FLAGS)
    files = [word for word in plain if word not in VITEST_VERBS]
    return Run("vitest", files, "" if files else f"vitest {NO_FILE}")


def parallel_run(_: list[str]) -> Run:
    return Run("unittest-parallel", whole="unittest-parallel runs a test set in many workers")


def package_run(name: str, arguments: list[str]) -> Run | None:
    words = arguments[1:] if arguments[:1] == ["run"] else arguments
    if words[:1] != ["test"]:
        return vitest_run(words[1:]) if name != "npm" and words[:1] == ["vitest"] else None
    files = [word for word in words[1:] if not word.startswith("-")]
    return Run(f"{name} test", files, "" if files else f"{name} test {NO_FILE}")


def basicly_run(arguments: list[str]) -> Run | None:
    if arguments[:1] == ["consumer-proof"]:
        whole = "basicly consumer-proof runs the consumer proof, which CI runs"
        return Run("basicly consumer-proof", whole=whole)
    if arguments[:1] == ["verify"] and FULL_MODE.search(" ".join(arguments)):
        return Run("basicly verify", whole="basicly verify --mode full runs the full suite")
    return None


RUNNERS: dict[str, Callable[[list[str]], Run | None]] = {
    "pytest": pytest_run,
    "py.test": pytest_run,
    "unittest": unittest_run,
    "unittest-parallel": parallel_run,
    "unittest_parallel": parallel_run,
    "cargo": cargo_run,
    "go": go_run,
    "node": node_run,
    "vitest": vitest_run,
    "basicly": basicly_run,
    **{name: partial(package_run, name) for name in PACKAGE_MANAGERS},
}


def test_run(words: list[str]) -> Run | None:
    name, arguments = name_of(words[0]), words[1:]
    if PYTHON.fullmatch(name):
        kind, value, arguments = python_part(words)
        name = value.removesuffix(".__main__") if kind == "module" else ""
    known = RUNNERS.get(name)
    return None if known is None or HELP.intersection(arguments) else known(arguments)
