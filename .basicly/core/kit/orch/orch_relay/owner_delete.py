from __future__ import annotations

import argparse
import shlex
from pathlib import Path

from orch_lessons.log import RefusedError

RUN_LINE = "run line for the owner: sh {script}"
BUNDLE = ".bundle"


def _pair(raw: str) -> tuple[Path, Path]:
    target, separator, archive = raw.partition("=")
    if not separator or not target.strip() or not archive.strip():
        raise RefusedError(
            f"orch owner-delete refuses --pair {raw!r}: write it as --pair TARGET=ARCHIVE, "
            "both absolute paths"
        )
    pair = Path(target.strip()), Path(archive.strip())
    if not all(path.is_absolute() for path in pair):
        raise RefusedError(f"orch owner-delete refuses --pair {raw!r}: give absolute paths")
    if pair[0] == Path(pair[0].anchor) or pair[1].is_relative_to(pair[0]):
        raise RefusedError(
            f"orch owner-delete refuses --pair {raw!r}: the archive must lie outside the "
            "target, and the target cannot be a file system root"
        )
    return pair


def _verify(target: str, archive: Path) -> str:
    quoted = shlex.quote(str(archive))
    if archive.name.endswith(BUNDLE):
        return f"git -C {target} bundle verify {quoted} >/dev/null"
    if ".tar" in archive.name:
        return f"tar -tf {quoted} >/dev/null"
    return f"test -r {quoted}"


def script(pairs: list[tuple[Path, Path]]) -> str:
    lines = ["#!/bin/sh", "set -eu"]
    for target, archive in pairs:
        quoted, kept = shlex.quote(str(target)), shlex.quote(str(archive))
        lines += [
            f"test -s {kept} || {{ echo 'archive missing or empty:' {kept} >&2; exit 1; }}",
            _verify(quoted, archive),
        ]
    for target, _archive in pairs:
        quoted = shlex.quote(str(target))
        lines += [f"rm -rf -- {quoted}", f"echo 'deleted:' {quoted}"]
    return "\n".join(lines) + "\n"


def add_parser(groups: argparse._SubParsersAction) -> None:
    delete = groups.add_parser("owner-delete")
    delete.add_argument("--pair", action="append", required=True, metavar="TARGET=ARCHIVE")
    delete.add_argument("--out", type=Path, required=True)


def run(args: argparse.Namespace) -> str:
    pairs = [_pair(raw) for raw in args.pair]
    args.out.write_text(script(pairs), encoding="utf-8")
    return "\n".join([
        f"wrote {args.out}: {len(pairs)} delete(s), run only after every archive check passes",
        RUN_LINE.format(script=shlex.quote(str(args.out))),
        "assign that line to the owner on the board as a task of kind do; "
        "never run the delete from an agent window",
    ])
