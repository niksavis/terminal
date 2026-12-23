from __future__ import annotations

import ast
import warnings
from contextlib import suppress

from guard_memory import Loop, Memory, visible
from guard_words import Reader

STARTS = frozenset({
    *("run", "Popen", "call", "check_call", "check_output", "system", "popen", "getoutput"),
    *("getstatusoutput", "create_subprocess_exec", "create_subprocess_shell"),
})
POOLS = frozenset({
    *("ThreadPoolExecutor", "ProcessPoolExecutor", "Pool", "ThreadPool", "Thread", "Process"),
})
HIDDEN = "$()"
GROWS = frozenset({"append", "extend", "insert"})
WRITES = frozenset({"write_text", "write_bytes"})
PATHS = frozenset({"str", "fspath", "Path", "PurePath"})
Repeats = ast.For | ast.AsyncFor | ast.ListComp | ast.GeneratorExp


def called(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def is_idle(loop: ast.While) -> bool:
    constant = isinstance(loop.test, ast.Constant) and bool(loop.test.value)
    return constant and all(isinstance(line, (ast.Pass, ast.Continue)) for line in loop.body)


def header(node: Repeats) -> ast.expr:
    return node.iter if isinstance(node, (ast.For, ast.AsyncFor)) else node.generators[0].iter


def called_inside(node: ast.AST) -> set[str]:
    once = set(ast.walk(header(node))) if isinstance(node, Repeats) else set()
    calls = [part for part in ast.walk(node) if isinstance(part, ast.Call) and part not in once]
    return {call.func.id for call in calls if isinstance(call.func, ast.Name)}


class Program(ast.NodeVisitor):
    def __init__(self, tree: ast.Module, memory: Memory) -> None:
        self.memory = memory
        self.values: dict[str, ast.expr] = {}
        self.repeated: set[str] = set()
        self.grown: dict[str, list[ast.expr]] = {}
        self.seen: set[ast.AST] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                self.values |= {called(target): node.value for target in node.targets}
            elif isinstance(node, (Repeats, ast.While)):
                self.repeated |= called_inside(node)
            elif isinstance(node, ast.AugAssign):
                self.grown.setdefault(called(node.target), []).append(node.value)
            elif isinstance(node, ast.Call) and called(node.func) in GROWS:
                owner = node.func.value if isinstance(node.func, ast.Attribute) else node.func
                self.grown.setdefault(called(owner), []).extend(node.args[-1:])

    def visit(self, node: ast.AST) -> None:
        if node not in self.seen:
            super().visit(node)

    def known(self, node: ast.expr) -> ast.expr | None:
        value = self.values.get(node.id) if isinstance(node, ast.Name) else None
        if isinstance(value, ast.Call) and called(value.func) in PATHS:
            return value
        return value if isinstance(value, (ast.List, ast.Tuple, ast.Constant, ast.BinOp)) else None

    def text(self, node: ast.expr) -> str:
        if isinstance(node, ast.Constant):
            return str(node.value)
        if isinstance(node, ast.Name):
            return "$" + node.id
        if isinstance(node, ast.JoinedStr):
            return "".join(self.text(part) for part in node.values)
        if isinstance(node, ast.FormattedValue):
            return self.text(self.known(node.value) or node.value)
        return "python" if called(node) == "executable" else HIDDEN

    def converted(self, node: ast.Call, depth: int) -> list[str]:
        if called(node.func) == "split" and isinstance(node.func, ast.Attribute):
            return " ".join(self.words(node.func.value, depth)).split()
        if called(node.func) == "split" and node.args:
            return " ".join(self.words(node.args[0], depth)).split()
        if called(node.func) in PATHS and node.args:
            return ["/".join(word for part in node.args for word in self.words(part, depth))]
        return [HIDDEN]

    def words(self, node: ast.expr, depth: int = 5) -> list[str]:
        if isinstance(node, ast.Starred):
            return self.words(node.value, depth)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [word for item in node.elts for word in self.words(item, depth)]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            both = [*self.words(node.left, depth), *self.words(node.right, depth)]
            return both if isinstance(node.op, ast.Add) else ["/".join(both)]
        if isinstance(node, ast.Call):
            return self.converted(node, depth)
        value = self.known(node) if depth else None
        if value is None or not isinstance(node, ast.Name):
            return [self.text(node)]
        added = self.grown.get(node.id, [])
        return [word for part in [value, *added] for word in self.words(part, depth - 1)]

    def visit_Call(self, node: ast.Call) -> None:
        folders = [part.value for part in node.keywords if part.arg == "cwd"]
        with self.memory.apart(bool(folders)):
            if folders:
                self.memory.record(["cd", "/".join(self.words(folders[0]))])
            self.start(node)
        self.generic_visit(node)

    def start(self, node: ast.Call) -> None:
        name = called(node.func)
        owner = called(node.func.value) if isinstance(node.func, ast.Attribute) else ""
        if name in WRITES and isinstance(node.func, ast.Attribute):
            self.memory.written.update(self.words(node.func.value))
        elif name == "open" and any(self.text(mode)[:1] in {"w", "a"} for mode in node.args[1:2]):
            self.memory.written.update(self.words(node.args[0]))
        reader = Reader("", self.memory)
        if name == "main" and owner == "pytest":
            reader.command(["pytest", *(self.words(node.args[0]) if node.args else [])])
        elif name in STARTS and node.args:
            words = self.words(node.args[0])
            if name == "create_subprocess_exec":
                words = [word for argument in node.args for word in self.words(argument)]
            if len(words) == 1:
                reader.child(words[0]).read()
            elif words:
                reader.command(words)

    def inside(self, loops: list[Loop], node: ast.AST) -> None:
        if isinstance(node, Repeats):
            self.visit(header(node))
            self.seen.add(header(node))
        for loop in loops:
            self.memory.open_loop(loop)
        self.generic_visit(node)
        for _ in loops:
            self.memory.close_loop()

    def loop_of(self, target: ast.expr, source: ast.expr) -> Loop:
        known = self.values.get(source.id) if isinstance(source, ast.Name) else source
        listed = isinstance(known, (ast.List, ast.Tuple))
        return Loop(called(target), visible(self.words(known)) if known and listed else None)

    def visit_For(self, node: ast.For) -> None:
        self.inside([self.loop_of(node.target, node.iter)], node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.inside([self.loop_of(node.target, node.iter)], node)

    def visit_While(self, node: ast.While) -> None:
        self.inside([Loop(spins=is_idle(node), inner=[] if is_idle(node) else [["="]])], node)

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self.inside([self.loop_of(part.target, part.iter) for part in node.generators], node)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self.inside([self.loop_of(part.target, part.iter) for part in node.generators], node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.inside([Loop()] if node.name in self.repeated else [], node)


def read_program(text: str, memory: Memory) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except SyntaxError, ValueError, RecursionError:
        return
    pooled = any(
        isinstance(node, (ast.Name, ast.Attribute))
        and called(node) in POOLS
        and not (isinstance(node, ast.Attribute) and called(node.value) == "psutil")
        for node in ast.walk(tree)
    )
    memory.computed = True
    if pooled:
        memory.open_loop(Loop(inner=[["="]]))
    with suppress(RecursionError):
        Program(tree, memory).visit(tree)
    if pooled:
        memory.close_loop()
