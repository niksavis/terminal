from __future__ import annotations

import re
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path

import runner
from orch_lessons.log import RefusedError

PROBED = (("uv", "run", "basicly"), ("basicly",), ("orch",), ("gh",))
SUBCOMMAND = re.compile(r"[a-z]+(?:-[a-z]+)*")
SEPARATORS = frozenset({";", "&&", "||", "|", "&"})
FULL_ID = re.compile(r"\b[0-9a-f]{40}\b")
PROBE_SECONDS = 10

Which = Callable[[str], str | None]
Probe = Callable[[list[str], Path], int]
Parents = Callable[[Path, str], list[str]]


def checkout(repo: str, root: Path) -> Path:
    name = repo.strip().rstrip("/").rsplit("/", 1)[-1]
    housed = root / name
    if name and name != root.name and (housed / ".git").exists():
        return housed.resolve()
    return root.resolve()


def probe(argv: list[str], folder: Path) -> int:
    return runner.attempt(argv, PROBE_SECONDS, cwd=str(folder)).code


def _tokens(line: str) -> list[str] | None:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _segments(tokens: list[str]) -> list[list[str]]:
    found: list[list[str]] = [[]]
    for token in tokens:
        if token in SEPARATORS:
            found.append([])
        else:
            found[-1].append(token)
    return [segment for segment in found if segment]


def _lead(words: list[str]) -> list[str]:
    for prefix in PROBED:
        if tuple(words[: len(prefix)]) == prefix:
            lead = list(prefix)
            for word in words[len(prefix) :]:
                if not SUBCOMMAND.fullmatch(word):
                    break
                lead.append(word)
            return lead
    return []


def _lines(action: str) -> list[tuple[int, str]]:
    joined = action.replace("\\\n", " ")
    return [(n, line.strip()) for n, line in enumerate(joined.splitlines(), 1) if line.strip()]


def check(action: str, folder: Path, which: Which = shutil.which, run: Probe = probe) -> None:
    for number, line in _lines(action):
        tokens = _tokens(line)
        if tokens is None:
            raise RefusedError(
                f"orch decide refuses --action line {number}: it does not parse as a command: "
                f"{line!r}. Quote it as a shell command, one command per line"
            )
        for words in _segments(tokens):
            if which(words[0]) is None:
                raise RefusedError(
                    f"orch decide refuses --action line {number}: its first word {words[0]!r} "
                    f"is not a command on PATH: {line!r}. Write only commands in --action, "
                    "each on its own line, and put prose in --reason or --condition"
                )
            lead = _lead(words)
            if not lead:
                continue
            code = run([*lead, "--help"], folder)
            if code != 0:
                shown = " ".join(lead)
                hint = f"uv run {shown}" if lead[0] != "uv" else shown
                raise RefusedError(
                    f"orch decide refuses --action line {number}: {shown} --help exits {code} "
                    f"in {folder}, the checkout where the worker runs {line!r}. Name the "
                    f"command that runs in that checkout, for example {hint}"
                )


def parents(folder: Path, commit: str) -> list[str]:
    found: list[str] = []
    for number in (1, 2):
        done = runner.attempt(
            ["git", "rev-parse", "--verify", "--quiet", f"{commit}^{number}"],
            PROBE_SECONDS,
            cwd=str(folder),
            env={
                key: value for key, value in runner.environ().items() if not key.startswith("GIT_")
            },
        )
        if done.code != 0:
            break
        found.append(done.out.strip())
    return found


def _reverts(action: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for _number, line in _lines(action):
        for words in _segments(_tokens(line) or []):
            if words[:2] != ["git", "revert"] or "-m" not in words:
                continue
            at = words.index("-m")
            kept = words[at + 1] if at + 1 < len(words) else ""
            rest = [word for word in words[2:] if not word.startswith("-") and word != kept]
            if kept.isdigit() and rest:
                found.append((int(kept), rest[-1]))
    return found


def check_revert(action: str, folder: Path, read: Parents = parents) -> None:
    named = set(FULL_ID.findall(action))
    for kept, commit in _reverts(action):
        ids = read(folder, commit)
        if len(ids) >= kept and ids[kept - 1] in named:
            continue
        listed = (
            "; ".join(f"parent {n} is {sha}" for n, sha in enumerate(ids, 1))
            or f"git rev-parse found no parents of {commit} in {folder}"
        )
        raise RefusedError(
            f"orch decide refuses git revert -m {kept} {commit}: --action does not name the "
            f"full id of parent {kept}, the parent the revert keeps ({listed}). Add a line "
            f'test "$(git rev-parse {commit}^{kept})" = FULL_ID before the revert, with the '
            "id of the parent that holds the delivered work"
        )
