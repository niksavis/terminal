from __future__ import annotations

import re
import shlex
import time
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, datetime
from itertools import takewhile
from typing import Any

from guard_git import (
    DG_ADVICE,
    DG_ASSIGNMENT,
    DG_FORCE_ADVICE,
    DG_RULES,
    DG_STASH_ADVICE,
    dg_approval_of,
    dg_command,
    dg_discards,
    dg_forces,
    dg_git_words,
    dg_wrong_date,
)
from guard_memory import ARITHMETIC, KEYWORDS, Memory
from guard_shell import BLOCK_EXIT_CODE, SHELL_RUNNERS, flat, refuse, shell_runner_inner
from guard_words import ARRAY, TICK, VARIABLE, Reader
from guard_wrappers import UNKNOWN, name_of

WORTH = re.compile("|".join(["push", *DG_RULES]))
REACH = re.compile(ARITHMETIC.pattern.removesuffix(r"*?\)\)") + "*+")
SECONDS = 10
LETTERS = 5_000_000
STARTS = frozenset({"if", "elif", "while", "until", "for", "select"})
MODIFIERS = frozenset({"nocorrect", "noglob", "coproc"})
SHELL_FILE_FLAGS = frozenset({"--rcfile", "--init-file"})
PATTERN = re.compile(r"\$\{[\w\[\]@*!]*[#%/]")
CLOSES = {"(": ")", '"': '"', TICK: TICK}
FAULTS = (
    OSError,
    ValueError,
    TypeError,
    AttributeError,
    LookupError,
    RuntimeError,
    MemoryError,
)
ALONE = (
    " An approval counts only for a git command that starts directly after a line end or a "
    "separator such as ; or &&, not after a word such as do or then and not after a bracket."
)
UNREAD = (
    "discard-guard: refusing a command that the guard cannot read to its end, with git and a "
    "word such as push or reset in it. Split it into several commands, or give a long text "
    "from a file."
)


class Budget:
    def __init__(self) -> None:
        self.letters = LETTERS
        self.end = time.monotonic() + SECONDS
        self.given: dict[int, tuple[Any, str | None, str]] = {}
        self.whole = False
        self.split = False

    def spend(self, letters: int) -> None:
        self.letters -= letters
        if self.letters < 0 or time.monotonic() > self.end:
            raise RuntimeError


def shell_script(words: list[str]) -> str:
    runs, owed, skip = False, 0, False
    for word in words[1:]:
        if skip:
            skip = False
        elif word[:1] in {"-", "+"}:
            skip = word in SHELL_FILE_FLAGS
            if word[:2] != "--":
                runs, owed = runs or "c" in word, owed + len(re.findall("[oO]", word))
        elif owed and re.fullmatch(r"\w+", word):
            owed -= 1
        else:
            return word if runs and word != shell_runner_inner(words[1:]) else ""
    return ""


def after_conditions(words: list[str], budget: Budget) -> Iterator[list[str]]:
    first = next((word for word in words if word not in KEYWORDS - STARTS), "")
    for at, word in enumerate(words[:-1]):
        opens = first in STARTS or (at > 0 and words[at - 1] == UNKNOWN)
        if word == "]]" or (opens and word in {"then", "do"}):
            budget.spend(len(words))
            yield words[at + 1 :]


class BoundedReader(Reader):
    def __init__(self, text: str, memory: Memory, escape: str, budget: Budget) -> None:
        super().__init__(text, memory, escape)
        self.text = self.text if escape == TICK else text
        self.ticks = False
        self.budget = budget
        self.began = 0
        self.noted: set[int] = set()

    def child(self, text: str, escape: str = "\\") -> Reader:
        return BoundedReader(text, self.memory, escape, self.budget)

    def add(self, text: str, bare: bool = False) -> None:
        self.budget.spend(len(text) + 1)
        if self.word is None and not self.words:
            self.began = self.at
        super().add(text, bare)

    def closed(self, stop: str) -> None:
        last = self.at - 1
        if last >= len(self.text) or self.text[last] != stop or self.escaped(last):
            raise ValueError

    def escaped(self, at: int) -> bool:
        first = at
        while first > 0 and self.text[first - 1] == self.escape:
            first -= 1
        self.budget.spend(at - first + 1)
        return (at - first) % 2 == 1

    def powershell(self, letter: str) -> bool:
        if letter == "#" and self.escape != TICK and self.text[self.at - 1 : self.at] == ")":
            raise ValueError
        return super().powershell(letter)

    def comment(self, stop: str) -> None:
        self.powershell("#")
        if self.at and self.text[self.at - 1] not in " \t\n;|&()" + TICK:
            self.add("#", True)
            self.at += 1
        else:
            super().comment(stop)
            self.noted.add(self.at)

    def nested(self, stop: str) -> None:
        began, held, self.documents = self.began, self.documents, []
        if stop == TICK:
            self.ticked()
        else:
            super().nested(stop)
            self.closed(stop)
        self.began, self.documents = began, [*held, *self.documents]

    def ticked(self) -> None:
        start = self.at
        while self.text[self.at] != TICK:
            self.at += 2 if self.text[self.at] == "\\" else 1
        text = re.sub(r"\\([\\$`])", r"\1", self.text[start : self.at])
        self.budget.spend(len(text) + 1)
        self.at += 1
        inner = BoundedReader(text, self.memory, "\\", self.budget)
        inner.ticks = True
        with self.memory.apart():
            inner.read()
        self.add(UNKNOWN if inner.printed is None else inner.printed)

    def array(self) -> None:
        began = self.began
        super().array()
        self.began = began

    def quoted(self, stop: str) -> None:
        super().quoted(stop)
        if stop:
            self.closed(stop)

    def plain_quote(self, letter: str) -> bool:
        found = super().plain_quote(letter)
        if self.at > len(self.text):
            raise ValueError
        return found

    def redirects(self) -> bool:
        start, known = self.at, len(self.fresh)
        found = super().redirects()
        if len(self.fresh) > known:
            tag, after = self.fresh[-1].tag, self.text[self.at : self.at + 1]
            if "\\" in tag or after.strip(" \t\r\n;|&<>()"):
                raise ValueError
            self.at += after == "\r"
            tag += after if after == "\r" else ""
            self.fresh[-1].tag = tag if self.text.startswith("<<-", start) else "\t" + tag
        return found

    def body(self, tag: str) -> str:
        lines = []
        while self.at < len(self.text):
            self.budget.spend(1)
            end = self.text.find("\n", self.at)
            line = self.text[self.at : end if end >= 0 else len(self.text)]
            self.at += len(line) + 1
            if (line if tag[:1] == "\t" else line.lstrip("\t")) == tag.removeprefix("\t"):
                return "\n".join(lines)
            lines.append(line)
        raise ValueError

    def single(self, outer: bool) -> bool:
        found = not outer and bool(PATTERN.match(self.text, self.at))
        self.budget.split = self.budget.split or found
        return outer or (found and not self.budget.whole)

    def variable(self, quoted: bool) -> None:
        array, match = (
            ARRAY.match(self.text, self.at),
            VARIABLE.match(self.text, self.at),
        )
        value = self.memory.known.get(match[1] or match[2]) if match and not quoted else None
        if value and len(value.split()) > 1:
            self.budget.split = True
            quoted = self.budget.whole
        if array or match or not self.text.startswith("${", self.at):
            super().variable(quoted)
            return
        start = self.at
        if self.text[start + 2 : start + 3] in {" ", "\t", "\n", "|"}:
            raise ValueError
        marks = [("}", self.single(not quoted))]
        self.at += 2
        while marks:
            self.budget.spend(1)
            two, letter = self.text[self.at : self.at + 2], self.text[self.at]
            stop, single = marks[-1]
            if letter == "\\":
                self.at += 1
            elif letter == stop:
                marks.pop()
            elif two == "$'" and single:
                self.at += 2
                while self.text[self.at] != "'":
                    self.at += 2 if self.text[self.at] == "\\" else 1
            elif letter == "'" and single:
                closes = self.text.find("'", self.at + 1)
                self.at = closes if closes >= 0 else self.at
            elif two == "${":
                marks.append(("}", self.single(single)))
                self.at += 1
            elif two == "$(":
                marks.append((")", True))
                self.at += 1
            elif letter in CLOSES and (letter != "(" or stop == ")"):
                marks.append((CLOSES[letter], letter != '"'))
            self.at += 1
        self.add("$@" if self.text[start + 2] in "0123456789@*" else UNKNOWN)

    def expands(self, quoted: bool) -> bool:
        tried = ARITHMETIC.match(self.text, self.at) or REACH.match(self.text, self.at)
        self.budget.spend(len(tried[0]) if tried else 1)
        if end := self.shifts(quoted):
            self.at = end
            self.add(UNKNOWN)
            return True
        return super().expands(quoted)

    def shifts(self, quoted: bool) -> int:
        start = self.at + (self.text[self.at] == "$")
        if not self.text.startswith("((", start) or (quoted and start == self.at):
            return 0
        depth, at = 0, start
        while at < len(self.text) and (depth or at == start):
            self.budget.spend(1)
            depth += {"(": 1, ")": -1}.get(self.text[at], 0)
            at += 1
        text = self.text[start + 2 : at]
        plain = not depth and text.endswith("))") and not re.search(r"[$'\"\n`]", text)
        return at if plain and "<<" in text and text[:-2].count("(") == text[:-2].count(")") else 0

    def starts_alone(self) -> bool:
        at = self.began
        while at > 0:
            joins = self.text[at - 1] == "\n" and at - 1 not in self.noted and self.escaped(at - 1)
            if not joins and self.text[at - 1] not in " \t":
                ends = self.text[at - 1] in ";|&" and not self.escaped(at - 1)
                return ends or self.text[at - 1] == "\n"
            at -= 1 + joins
        return at == 0 and not self.ticks

    def after_keywords(self, words: list[str]) -> list[str]:
        rest = super().after_keywords(words)
        while rest and rest[0] in MODIFIERS:
            rest = super().after_keywords(rest[1:])
        return rest

    def command(self, words: list[str]) -> None:
        self.judge(words)
        for inner in after_conditions(words, self.budget):
            self.judge(inner)

    def judge(self, words: list[str]) -> None:
        self.budget.spend(len(words) + 1)
        alone = self.starts_alone()
        if words and re.match(r"\{\w", words[0]):
            alone = False
            words = [words[0][1:], *words[1:]]
            words[-1] = words[-1].rstrip("}")
        given = [word for word in words if word.startswith("BASICLY_APPROVAL=")]
        assigned = list(takewhile(DG_ASSIGNMENT.match, words)) if alone else []
        before, self.began = len(self.memory.commands), -1
        super().command(words)
        if before == len(self.memory.commands):
            return
        found = self.memory.commands[before]
        if name_of(found.words[0]) in SHELL_RUNNERS and (script := shell_script(found.words)):
            known, files = dict(self.memory.known), dict(self.memory.files)
            with self.memory.apart():
                self.child(script).read()
            self.memory.known = known
            self.memory.files.update(files)
        if given:
            approval = dg_approval_of(assigned, datetime.now(UTC))
            self.budget.given[id(found)] = (
                found,
                approval,
                dg_wrong_date(shlex.join(given)),
            )


def nested_refusal(command: str) -> str:
    budget = Budget()
    found = refusal(command, budget)
    if budget.split and not found:
        budget.whole = True
        with suppress(ValueError, IndexError):
            found = refusal(command, budget)
    return found


def refusal(command: str, budget: Budget) -> str:
    memory = BoundedReader(command, Memory(), "\\", budget).read()
    found = [found for found in memory.commands if name_of(found.words[0]) == "git"]
    read = [(" ".join(one.words)[:200], dg_git_words(one.words), id(one)) for one in found]
    if forced := [shown for shown, words, _key in read if dg_forces(words)]:
        return f"discard-guard: refusing {forced[0]!r}: {DG_FORCE_ADVICE}"
    for shown, words, key in read:
        _found, approval, wrong = budget.given.get(key, (None, None, ""))
        if dg_discards(words) and not approval:
            advice = DG_STASH_ADVICE if words[0] == "stash" else DG_ADVICE
            return f"discard-guard: refusing {shown!r}: {wrong}{advice}{ALONE}"
    return ""


def nested(checks: tuple[Any, ...], payload: dict, errors: list[str]) -> int:
    known = "discard-guard" in [check.check_id for check in checks]
    command = dg_command(payload) if known else None
    text = flat((command or "").replace("\\\n", ""))
    if command is None or "git" not in text or not WORTH.search(text):
        return 0
    try:
        found = nested_refusal(command)
    except FAULTS:
        found = UNREAD
    if found:
        errors.append(refuse(found).err)
    return BLOCK_EXIT_CODE if found else 0
