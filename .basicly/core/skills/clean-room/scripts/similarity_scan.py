from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = frozenset({
    ".md",
    ".py",
    ".yaml",
    ".yml",
    ".html",
    ".txt",
    ".json",
    ".js",
    ".sh",
    ".toml",
})
WORD = re.compile(r"[a-z0-9_]+")
PYTHON_IMPORT = re.compile(r"^\s*(import \S|from \S+ import )")
DEFAULT_MAX_RUN = 12
DEFAULT_SHINGLE = 8
DEFAULT_MAX_SHARE = 0.02


def files(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found.extend(
                sorted(
                    p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES
                )
            )
        else:
            raise SystemExit(f"similarity_scan: no such file or folder: {path}")
    return found


def digest(targets: list[Path]) -> str:
    hasher = hashlib.sha256()
    for target in targets:
        for path in files([target]):
            name = path.name if target.is_file() else path.relative_to(target).as_posix()
            body = path.read_bytes().replace(b"\r\n", b"\n")
            hasher.update(name.encode("utf-8") + b"\0" + body + b"\0")
    return hasher.hexdigest()


def words(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".py":
        text = "\n".join(line for line in text.splitlines() if not PYTHON_IMPORT.match(line))
    return WORD.findall(text.lower())


def shingles(tokens: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def runs(tokens: list[str], known: set[tuple[str, ...]], size: int) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    start = -1
    for i in range(len(tokens) - size + 1):
        hit = tuple(tokens[i : i + size]) in known
        if hit and start < 0:
            start = i
        if not hit and start >= 0:
            found.append((start, i - 1 + size))
            start = -1
    if start >= 0:
        found.append((start, len(tokens)))
    return found


def scan(
    sources: list[Path], targets: list[Path], max_run: int, size: int, max_share: float
) -> dict[str, Any]:
    known: set[tuple[str, ...]] = set()
    for path in files(sources):
        known |= shingles(words(path), size)
    report: list[dict[str, Any]] = []
    for path in files(targets):
        tokens = words(path)
        own = shingles(tokens, size)
        shared = len(own & known)
        spans = sorted(runs(tokens, known, size), key=lambda span: span[0] - span[1])
        longest = spans[0][1] - spans[0][0] if spans else 0
        share = shared / len(own) if own else 0.0
        report.append({
            "file": path.as_posix(),
            "longest_run": longest,
            "share": round(share, 4) or 0,
            "runs": [" ".join(tokens[a:b])[:400] for a, b in spans[:5]],
            "over": longest > max_run or share > max_share,
            "run_words": [b - a for a, b in spans[:5]],
        })
    return {
        "threshold": {
            "max_run_words": max_run,
            "shingle_words": size,
            "max_share": max_share,
            "python_imports_ignored": True,
        },
        "passed": not any(item["over"] for item in report),
        "target_sha256": digest(targets),
        "files": report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare rewritten files with outside source text; refuse long shared runs."
    )
    parser.add_argument("--source", type=Path, nargs="+", required=True)
    parser.add_argument("--target", type=Path, nargs="+", required=True)
    parser.add_argument("--max-run", type=int, default=DEFAULT_MAX_RUN)
    parser.add_argument("--shingle", type=int, default=DEFAULT_SHINGLE)
    parser.add_argument("--max-share", type=float, default=DEFAULT_MAX_SHARE)
    parser.add_argument("--json", type=Path)
    parser.add_argument(
        "--stored",
        action="store_true",
        help="write run lengths instead of shared text, the form that a repository stores",
    )
    args = parser.parse_args(argv)
    if args.shingle < 2 or args.max_run < args.shingle:
        parser.error("--shingle must be at least 2 and --max-run at least --shingle")
    result = scan(args.source, args.target, args.max_run, args.shingle, args.max_share)
    for item in result["files"]:
        if args.stored:
            item["runs"] = []
        else:
            del item["run_words"]
    text = json.dumps(result, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    for item in result["files"]:
        if item["over"]:
            sys.stderr.write(
                f"over threshold: {item['file']} longest run {item['longest_run']} words, "
                f"share {item['share']}: {str(item['runs'][0])[:160] if item['runs'] else ''}\n"
            )
    sys.stdout.write(text + "\n")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
