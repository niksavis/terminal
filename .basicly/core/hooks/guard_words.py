from __future__ import annotations

import re

from guard_budget import BUDGET, BudgetError
from guard_memory import (
    BLOCK_COMMENT,
    BLOCK_WORDS,
    HERE_STRING,
    KEYWORDS,
    STATE,
    Document,
    Loop,
    Memory,
)
from guard_shell import SHELL_RUNNERS
from guard_wrappers import (
    EVALUATORS,
    POWERSHELLS,
    PYTHON,
    REPEATING,
    UNKNOWN,
    folder_of,
    name_of,
    script_of,
    unwrapped,
)

ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
POWERSHELL_ASSIGNMENT = re.compile(r"\$([A-Za-z_]\w*)=(.*)", re.DOTALL)
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
ARRAY = re.compile(r"\$\{(\w+)\[[@*]\]\}")
EXPANSION = re.compile(r"\$\{[^}]*\}")
QUOTED_EXPANSION = re.compile(r"\$\{(?:[^}'\"\\]|\\.|'[^']*'|\"[^\"]*\")*\}", re.DOTALL)
ARITHMETIC = re.compile(
    r"\$?\(\((?:(?![A-Za-z_]\w*[ \t]+-?[A-Za-z_./])[\w\s$+*/%<>=!&|^~?:;,()\[\]{}#.-])*?\)\)"
)
ESCAPED_QUOTE = re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.DOTALL)
HEREDOC = re.compile(r"<<-?[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(\\?)([^\s'\"<>|;&()]+))")
REDIRECT = re.compile(r"&?[<>]{1,2}[&|]?")
TICK = chr(96)


class Reader:
    def __init__(self, text: str, memory: Memory, escape: str = "\\") -> None:
        self.text = text.replace("\r\n", "\n")
        self.memory = memory
        self.escape = escape
        self.at = 0
        self.documents: list[Document] = []
        self.printed: str | None = None
        self.clear()

    def clear(self) -> None:
        self.words: list[str] = []
        self.word: str | None = None
        self.bare = True
        self.dropping = ""
        self.targets: list[str] = []
        self.fresh: list[Document] = []
        self.piped: list[Document] = []
        self.collected: list[str] | None = None
        self.braces = 0

    def add(self, text: str, bare: bool = False) -> None:
        BUDGET.letters -= len(text) + 1
        if BUDGET.letters < 0:
            raise BudgetError
        self.word = (self.word or "") + text
        self.bare = self.bare and bare

    def end_word(self) -> None:
        word, bare = self.word, self.bare
        self.word, self.bare = None, True
        if word is None:
            return
        if self.dropping == "<<<":
            self.fresh.append(Document("", True, word))
        elif self.dropping:
            kept = ">" in self.dropping and self.dropping[0] != "2"
            self.targets += [word.removeprefix("./")] if kept else []
        elif bare and word in {"{", "}"}:
            self.end_command()
        else:
            closes = word == "done" and not self.words and self.collected is None
            if bare and closes and self.escape != TICK:
                self.memory.close_loop()
            self.words.append(word)
        self.dropping = ""

    def end_command(self, piped: bool = False) -> None:
        self.end_word()
        words, targets, fresh = self.words, self.targets, self.fresh
        self.words, self.targets, self.fresh, self.dropping = [], [], [], ""
        if self.collected is not None:
            self.collected += words
            return
        before, recorded = len(self.memory.heads), len(self.memory.commands)
        self.command(words)
        heads = self.memory.heads[before:]
        targets += words[1:] if words[:1] == ["tee"] else []
        for command in self.memory.commands[recorded:]:
            command.targets = [*command.targets, *targets]
        self.piped += fresh
        for document in self.piped:
            document.runs = document.runs or not SHELL_RUNNERS.isdisjoint(heads)
            document.program = document.program or any(PYTHON.fullmatch(head) for head in heads)
        for document in fresh:
            document.targets = targets
            document.printed = words == ["cat"] and not targets
        self.documents += fresh
        self.piped = self.piped if piped else []

    def after_assignments(self, words: list[str]) -> list[str]:
        if joined := POWERSHELL_ASSIGNMENT.fullmatch(words[0]) if words else None:
            words = ["$" + joined[1], "=", *([joined[2]] if joined[2] else []), *words[1:]]
        if len(words) > 1 and words[0].startswith(("$", "[")) and words[1] in {"=", "+="}:
            if len(words) == 3:
                self.memory.learn(words[0].partition("$")[2], words[2])
            return words[2:]
        index = 0
        pairs = [ASSIGNMENT.fullmatch(word) for word in words]
        while index < len(pairs) and pairs[index]:
            index += 1
        for pair in pairs if index == len(pairs) else []:
            if pair:
                self.memory.learn(pair[1], pair[2])
        return words[index:]

    def start(self, script: str) -> None:
        name = script.removeprefix("./")
        self.memory.started.add(name)
        if text := self.memory.files.pop(name, ""):
            with self.memory.apart():
                self.child(text).read()

    def child(self, text: str, escape: str = "\\") -> Reader:
        return Reader(text, self.memory, escape)

    def after_keywords(self, words: list[str]) -> list[str]:
        memory = self.memory
        after_do, memory.after_do = memory.after_do, memory.after_do and not words
        if self.escape == TICK and [word.lower() for word in words] == ["do"]:
            memory.pending = Loop(spins=True, tests_last=True)
        while words and words[0].lower() in KEYWORDS:
            if words[0].lower() in {"while", "until"} and not after_do:
                memory.pending = Loop(spins=True)
                if self.escape != TICK:
                    memory.open_loop(memory.pending)
                    memory.pending = None
            words = words[1:]
        return words

    def command(self, words: list[str]) -> None:
        kept = self.after_keywords(words)
        words = self.after_assignments(kept)
        if not words:
            self.memory.note(["="]) if kept else None
            return
        if words[0] == "repeat" and self.escape != TICK:
            self.memory.open_loop(Loop())
            if len(words) > 2:
                self.command(words[2:])
                self.memory.close_loop()
            return
        if words[0] in {"for", "read"}:
            for name in words[1:2] if words[0] == "for" else words[1:]:
                self.memory.known[name] = None
        self.memory.record(words)
        self.memory.enter(words, self.escape == TICK)
        name = name_of(words[0])
        self.memory.heads.append(name)
        self.start(words[0])
        if name in SHELL_RUNNERS or name in {".", "source"}:
            self.start(script_of(words))
        same = name in POWERSHELLS or (name in EVALUATORS and self.escape == TICK)
        if name in REPEATING:
            self.memory.open_loop(Loop())
        folder = folder_of(words)
        with self.memory.apart(bool(folder) or name in SHELL_RUNNERS | POWERSHELLS | REPEATING):
            if folder:
                self.memory.record(["cd", folder])
            for inner in unwrapped(words):
                if isinstance(inner, str):
                    self.child(inner, TICK if same else "\\").read()
                else:
                    self.command(inner)
        if name in REPEATING:
            self.memory.close_loop()

    def nested(self, stop: str) -> None:
        held = [getattr(self, name) for name in STATE]
        self.clear()
        self.printed = None
        with self.memory.apart(self.escape != TICK):
            self.read_until(stop)
        for name, value in zip(STATE, held, strict=True):
            setattr(self, name, value)
        self.add(UNKNOWN if self.printed is None else self.printed)

    def array(self) -> None:
        name, adds = (self.word or "").rstrip("+="), (self.word or "").endswith("+=")
        held = [getattr(self, state) for state in STATE]
        self.clear()
        self.collected = values = []
        self.read_until(")")
        for state, value in zip(STATE, held, strict=True):
            setattr(self, state, value)
        self.word = None
        self.memory.arrays[name] = [*(self.memory.arrays.get(name, []) if adds else []), *values]

    def pieces(self, values: list[str]) -> None:
        for index, value in enumerate(values):
            if index:
                self.end_word()
            self.add(value)

    def variable(self, quoted: bool) -> None:
        if array := ARRAY.match(self.text, self.at):
            self.at = array.end()
            self.pieces(self.memory.arrays.get(array[1], [UNKNOWN]))
            return
        match = VARIABLE.match(self.text, self.at)
        if match is None:
            other = None if quoted else QUOTED_EXPANSION.match(self.text, self.at)
            other = other or EXPANSION.match(self.text, self.at)
            self.at = other.end() if other else self.at + 1
            argument = other and re.match(r"\$\{[\d@*]", other[0])
            self.add("$@" if argument else UNKNOWN if other else "$")
            return
        self.at = match.end()
        name = match[1] or match[2]
        value = self.memory.known.get(name)
        if value is None or quoted:
            self.add("$" + name if value is None else value)
        else:
            self.pieces(value.split())

    def expands(self, quoted: bool) -> bool:
        BUDGET.letters -= 1
        if BUDGET.letters < 0:
            raise BudgetError
        letter = self.text[self.at]
        arithmetic = ARITHMETIC.match(self.text, self.at)
        if arithmetic and (letter == "$" or not quoted):
            self.at = arithmetic.end()
            self.add(UNKNOWN)
        elif self.text.startswith("$(", self.at):
            self.at += 2
            self.nested(")")
        elif letter == TICK and self.escape != TICK:
            self.at += 1
            self.nested(TICK)
        elif letter == "$":
            self.variable(quoted)
        else:
            return False
        return True

    def quoted(self, stop: str) -> None:
        self.add("")
        while self.at < len(self.text):
            letter = self.text[self.at]
            if letter == stop:
                self.at += 1
                return
            if letter == self.escape:
                after = self.text[self.at + 1 : self.at + 2]
                self.at += 2
                if after != "\n":
                    self.add(after if after in {'"', "$", TICK, "\\"} else letter + after)
            elif not self.expands(True):
                self.add(letter)
                self.at += 1

    def body(self, tag: str) -> str:
        lines = []
        while self.at < len(self.text):
            end = self.text.find("\n", self.at)
            end = len(self.text) if end < 0 else end
            line = self.text[self.at : end]
            self.at = end + 1
            if line.lstrip("\t") == tag:
                break
            lines.append(line)
        return "\n".join(lines)

    def end_line(self) -> None:
        documents, self.documents = self.documents, []
        for document in documents:
            text = self.body(document.tag) if document.text is None else document.text
            if document.program:
                self.memory.record(["python", "-c", text])
            elif document.runs or not self.memory.started.isdisjoint(document.targets):
                with self.memory.apart():
                    self.child(text).read()
            elif not document.literal:
                self.child(text).quoted("")
            self.memory.files.update(dict.fromkeys(document.targets, text))
            self.memory.written.update(document.targets)
            self.printed = text if document.printed else self.printed

    def redirects(self) -> bool:
        document = HEREDOC.match(self.text, self.at)
        operator = REDIRECT.match(self.text, self.at)
        if operator is None:
            return False
        errors = self.bare and self.word == "2"
        if self.bare and self.word and self.word.isdigit():
            self.word = None
        self.end_word()
        if document:
            tag = document[1] or document[2] or document[4] or ""
            self.fresh.append(Document(tag, not document[4] or bool(document[3])))
            self.at = document.end()
            return True
        self.dropping = "<<<" if self.text.startswith("<<<", self.at) else operator[0]
        self.at += max(len(self.dropping), len(operator[0]))
        self.dropping = "2" * errors + self.dropping
        return True

    def separates(self, letter: str) -> bool:
        if letter in " \t":
            self.end_word()
        elif letter in ";|&)\n":
            self.end_command(letter == "|" and not self.text.startswith("||", self.at))
        elif letter != "(":
            return False
        self.at += 1
        if letter == "\n":
            self.end_line()
        elif letter == "(" and self.word and self.word.endswith("="):
            self.nested(")") if self.escape == TICK else self.array()
        elif letter == "(":
            self.end_command()
            with self.memory.apart(self.escape != TICK):
                self.read_until(")")
        return True

    def powershell(self, letter: str) -> bool:
        if self.escape != TICK:
            return False
        if comment := BLOCK_COMMENT.match(self.text, self.at):
            self.at = comment.end()
            return True
        if string := HERE_STRING.match(self.text, self.at):
            self.at = string.end()
            self.add(string[2])
            if string[1] == '"':
                self.child(string[2], TICK).quoted("")
            return True
        opens = self.bare and (self.word is None or self.word.lower() in BLOCK_WORDS)
        if letter == "{" and not opens:
            self.braces += 1
        elif letter == "}" and self.braces:
            self.braces -= 1
        elif letter in "{}":
            self.end_command()
            if letter == "{":
                self.memory.open_block()
            else:
                self.memory.close_block()
            self.at += 1
            return True
        return False

    def plain_quote(self, letter: str) -> bool:
        if letter == "'":
            end = self.text.find("'", self.at + 1)
            end = len(self.text) if end < 0 else end
            self.add(self.text[self.at + 1 : end])
            self.at = end + 1
        elif letter == '"':
            self.at += 1
            self.quoted('"')
        elif self.escape != TICK and self.text.startswith('$"', self.at):
            self.at += 1
        elif match := ESCAPED_QUOTE.match(self.text, self.at) if self.escape != TICK else None:
            self.at = match.end()
            self.add(re.sub(r"\\(.)", r"\1", match[1], flags=re.DOTALL))
        else:
            return False
        return True

    def comment(self, stop: str) -> None:
        ends = [self.text.find(mark, self.at) for mark in ("\n", stop if stop == TICK else "\n")]
        self.at = min([end for end in ends if end >= 0], default=len(self.text))

    def read_until(self, stop: str) -> None:
        while self.at < len(self.text):
            letter = self.text[self.at]
            if letter == stop:
                self.at += 1
                break
            if letter == self.escape:
                after = self.text[self.at + 1 : self.at + 2]
                self.at += 2
                if after != "\n":
                    self.add(after)
            elif letter == "#" and self.word is None:
                self.comment(stop)
            elif self.text.startswith(("<(", ">("), self.at):
                self.at += 2
                self.nested(")")
            elif not (
                self.powershell(letter)
                or self.plain_quote(letter)
                or self.expands(False)
                or self.redirects()
                or self.separates(letter)
            ):
                self.add(letter, True)
                self.at += 1
        self.end_command()

    def read(self) -> Memory:
        self.read_until("")
        self.end_line()
        return self.memory


def read_commands(command: str, powershell: bool = False) -> Memory:
    return Reader(command, Memory(), TICK if powershell else "\\").read()


def simple_commands(command: str, powershell: bool = False) -> list[list[str]]:
    return [found.words for found in read_commands(command, powershell).commands]
