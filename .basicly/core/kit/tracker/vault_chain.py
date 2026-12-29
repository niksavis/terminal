from __future__ import annotations

import hashlib
import importlib.util
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

_HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's " + name + ".py is missing from beside vault_chain.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


git_runner = _load("git_runner")
vault_shapes = _load("vault_shapes")

FEW = 20
Change = Any


class _Part(NamedTuple):
    text: bytes
    start: int
    end: int


def _name_of(view: memoryview) -> str:
    made = hashlib.sha1(b"blob %d\0" % len(view), usedforsecurity=False)
    made.update(view)
    return made.hexdigest()


def _changed(vault: Path, parents: dict[str, list[str]]) -> dict[str, list[Change]]:
    pairs = "".join(f"{commit} {of[0]}\n" for commit, of in parents.items() if len(of) == 1)
    listed = ["diff-tree", "--stdin", "-r", "--no-renames", "--raw", "-z"]
    out = git_runner.feed(listed, vault, pairs.encode()).decode("utf-8", "replace")
    found: dict[str, list[str]] = {}
    fields: list[str] = []
    expect_path = False
    for field in out.split("\0"):
        if not expect_path and field in parents:
            fields = found.setdefault(field, [])
            continue
        fields.append(field)
        expect_path = not expect_path and field.startswith(":")
    return {commit: vault_shapes.changes_of([*parts, ""]) for commit, parts in found.items()}


def _sizes(vault: Path, names: Iterable[str]) -> dict[str, int]:
    asked = "".join(f"{name}\n" for name in names).encode()
    out = git_runner.feed(["cat-file", "--batch-check"], vault, asked).decode()
    rows = [line.split() for line in out.splitlines()]
    return {row[0]: int(row[2]) for row in rows if len(row) == 3 and row[1] == "blob"}


def _texts(vault: Path, names: Iterable[str]) -> dict[str, bytes]:
    asked = "".join(f"{name}\n" for name in names).encode()
    out = git_runner.feed(["cat-file", "--batch"], vault, asked)
    found: dict[str, bytes] = {}
    at = 0
    while at < len(out):
        end = out.index(b"\n", at)
        row = out[at:end].decode().split()
        at = end + 1
        if len(row) == 3:
            size = int(row[2])
            found[row[0]] = out[at : at + size]
            at += size + 1
    return found


class _Segment:
    def __init__(self, vault: Path, sizes: dict[str, int], name: str, text: bytes) -> None:
        self._vault = vault
        self._sizes = sizes
        self._take(name, text)

    def _take(self, name: str, text: bytes) -> None:
        self.text = text
        self._good = {name, vault_shapes.ZERO}

    def _begins_with(self, name: str) -> bool:
        if name in self._good:
            return True
        size = self._sizes.get(name, len(self.text) + 1)
        same = size <= len(self.text) and _name_of(memoryview(self.text)[:size]) == name
        if same:
            self._good.add(name)
        return same

    def part(self, old: str, new: str) -> _Part | None:
        if not self._begins_with(new):
            self._take(new, _texts(self._vault, [new]).get(new, b""))
        start, end = self._sizes.get(old, 0), self._sizes.get(new, -1)
        ends = not start or self.text[start - 1 : start] == b"\n"
        good = start <= end <= len(self.text) and ends and self._begins_with(old)
        return _Part(self.text, start, end) if good else None


class Chain(vault_shapes.Source):
    def __init__(self, vault: Path, parents: dict[str, list[str]]) -> None:
        super().__init__(vault)
        self._changes = _changed(vault, parents)
        steps: dict[str, list[tuple[str, str]]] = {}
        for changes in self._changes.values():
            for change in changes:
                if change.status in ("A", "M") and vault_shapes.segment_owner(change.path):
                    steps.setdefault(change.path, []).append((change.old, change.new))
        named = {name for pairs in steps.values() for pair in pairs for name in pair}
        sizes = _sizes(vault, named - {vault_shapes.ZERO})
        last = {path: pairs[-1][1] for path, pairs in steps.items()}
        texts = _texts(vault, {*last.values()})
        self._parts: dict[tuple[str, str], _Part] = {}
        for path, pairs in steps.items():
            segment = _Segment(vault, sizes, last[path], texts.get(last[path], b""))
            for old, new in reversed(pairs):
                part = segment.part(old, new)
                if part is not None:
                    self._parts[old, new] = part

    def changes(self, commit: str, parent: str | None) -> list[Change]:
        return self._changes.get(commit) or super().changes(commit, parent)

    def added(self, change: Change) -> str:
        part = self._parts.get((change.old, change.new))
        if part is None:
            return super().added(change)
        text = part.text[part.start : part.end].decode("utf-8", "replace")
        return text.replace("\r\n", "\n").replace("\r", "\n")


def source(vault: Path, parents: dict[str, list[str]], commits: list[str]) -> Any:
    if len(commits) <= FEW:
        return vault_shapes.Source(vault)
    return Chain(vault, {commit: parents[commit] for commit in commits})
