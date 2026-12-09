from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

UNKNOWN = "unknown"


@dataclass(frozen=True)
class Run:
    rate: float
    seconds: float | None
    tokens: float | None


class RunFileError(ValueError):
    pass


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sum graded runs laid out as CASE/ARM/RUN.json, per arm and per case."
    )
    parser.add_argument("results", type=Path, help="folder that holds CASE/ARM/RUN.json")
    parser.add_argument("--with-arm", default="with", help='changed arm (default "with")')
    parser.add_argument("--without-arm", default="without", help='control arm (default "without")')
    parser.add_argument("--markdown", type=Path, default=None, help="also write the table to PATH")
    return parser.parse_args(argv)


def _number(data: dict[str, object], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _whole(path: Path, data: dict[str, object], key: str) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise RunFileError(f'{path}: "{key}" is missing or not a whole number')
    return value


def _read_run(path: Path) -> Run:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RunFileError(f"{path}: not valid JSON ({error})") from error
    if not isinstance(data, dict):
        raise RunFileError(f'{path}: must be a JSON object with "passed" and "total"')
    passed = _whole(path, data, "passed")
    total = _whole(path, data, "total")
    if total <= 0 or passed < 0 or passed > total:
        raise RunFileError(f'{path}: needs 0 <= "passed" <= "total" and "total" above 0')
    return Run(passed / total, _number(data, "seconds"), _number(data, "tokens"))


def _collect(root: Path) -> dict[str, dict[str, list[Run]]]:
    found: dict[str, dict[str, list[Run]]] = {}
    for path in sorted(root.glob("*/*/*.json")):
        case, arm = path.parent.parent.name, path.parent.name
        found.setdefault(case, {}).setdefault(arm, []).append(_read_run(path))
    return found


def _mean_or_unknown(values: list[float | None]) -> str:
    if not values or any(value is None for value in values):
        return UNKNOWN
    known = [value for value in values if value is not None]
    return f"{statistics.fmean(known):.1f}"


def _row(case: str, arm: str, runs: list[Run]) -> list[str]:
    rates = [run.rate for run in runs]
    return [
        case,
        arm,
        f"{statistics.fmean(rates):.2f}",
        f"{min(rates):.2f}",
        f"{max(rates):.2f}",
        str(len(runs)),
        _mean_or_unknown([run.seconds for run in runs]),
        _mean_or_unknown([run.tokens for run in runs]),
    ]


def _delta(arms: dict[str, list[Run]], changed: str, control: str) -> str:
    if changed not in arms or control not in arms:
        return UNKNOWN
    gap = statistics.fmean(r.rate for r in arms[changed]) - statistics.fmean(
        r.rate for r in arms[control]
    )
    return f"{gap:+.2f}"


def _table(found: dict[str, dict[str, list[Run]]], changed: str, control: str) -> str:
    header = ["case", "arm", "mean pass rate", "min", "max", "runs", "mean seconds", "mean tokens"]
    rows: list[list[str]] = []
    every: dict[str, list[Run]] = {}
    for case, arms in sorted(found.items()):
        for arm, runs in sorted(arms.items()):
            rows.append(_row(case, arm, runs))
            every.setdefault(arm, []).extend(runs)
    for arm, runs in sorted(every.items()):
        rows.append(_row("all cases", arm, runs))
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join(" --- " for _ in header) + "|",
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
        f"| case | {changed} minus {control} |",
        "| --- | --- |",
        *(f"| {case} | {_delta(arms, changed, control)} |" for case, arms in sorted(found.items())),
        f"| all cases | {_delta(every, changed, control)} |",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    args = _parse_args(argv)
    if not args.results.is_dir():
        print(
            f"benchmark: {args.results} is not a folder; pass the results folder", file=sys.stderr
        )
        return 2
    try:
        found = _collect(args.results)
    except RunFileError as error:
        print(f"benchmark: refused {error}", file=sys.stderr)
        return 2
    if not found:
        print(f"benchmark: {args.results} holds no CASE/ARM/RUN.json file", file=sys.stderr)
        return 2
    table = _table(found, args.with_arm, args.without_arm)
    sys.stdout.write(table)
    if args.markdown is not None:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(table, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
