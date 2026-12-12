from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HEADING = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
FIELD = r"^\s*(?:[-*]\s+)?\**{name}\**:\**\s*\S"
ACTION = re.compile(FIELD.format(name="Action"), re.IGNORECASE)
FAILS = re.compile(FIELD.format(name="Fails when"), re.IGNORECASE)
COST = {name: re.compile(FIELD.format(name=name), re.IGNORECASE) for name in ("Tokens", "Time")}
DISPATCHES = re.compile(r"^(\s*)(?:[-*]\s+)?\**Dispatches\**:\**\s*(\S?)", re.IGNORECASE)
NESTED = re.compile(r"^\s+[-*]\s+\S")
BARE_NONE = re.compile(r"^\s*(?:[-*]\s+)?none\.?\s*$", re.IGNORECASE)
MAX_ALTERNATIVES = 3
REQUIRED = ("Recommendation", "Alternatives", "Dissent", "Cost")
REFERENCE = "see references/package.md of the north-star skill"


def parts(text: str) -> tuple[dict[str, list[str]], list[list[str]], list[str]]:
    found: dict[str, list[str]] = {}
    alternatives: list[list[str]] = []
    loose: list[str] = []
    section: str | None = None
    for line in text.splitlines():
        match = HEADING.match(line)
        if match and match.group(1) == "##":
            name = match.group(2)
            found.setdefault(name, [])
            section = name
            continue
        if match and section == "Alternatives":
            alternatives.append([])
            continue
        if section is None or not line.strip():
            continue
        found[section].append(line)
        if section == "Alternatives":
            (alternatives[-1] if alternatives else loose).append(line)
    return found, alternatives, loose


def has(lines: list[str], pattern: re.Pattern[str]) -> bool:
    return any(pattern.match(line) for line in lines)


def has_dispatches(lines: list[str]) -> bool:
    for index, line in enumerate(lines):
        match = DISPATCHES.match(line)
        if match and (match.group(2) or any(NESTED.match(n) for n in lines[index + 1 : index + 2])):
            return True
    return False


def option_problems(name: str, lines: list[str]) -> list[str]:
    issues: list[str] = []
    if not has(lines, ACTION):
        issues.append(f"{name} names no exact action (an 'Action:' line)")
    if not has(lines, FAILS):
        issues.append(f"{name} does not say how it can fail (a 'Fails when:' line)")
    return issues


def problems(text: str) -> list[str]:
    found, alternatives, loose = parts(text)
    issues = [f"missing section: ## {name}" for name in REQUIRED if name not in found]
    if "Recommendation" in found:
        issues.extend(option_problems("the recommendation", found["Recommendation"]))
    if "Alternatives" in found and not alternatives:
        issues.append("## Alternatives holds no alternative under a '### N. NAME' heading")
    if loose:
        issues.append("## Alternatives holds text before its first '### N. NAME' heading")
    if len(alternatives) > MAX_ALTERNATIVES:
        issues.append(
            f"{len(alternatives)} alternatives; the package holds at most {MAX_ALTERNATIVES}"
        )
    for number, lines in enumerate(alternatives, start=1):
        issues.extend(option_problems(f"alternative {number}", lines))
    dissent = found.get("Dissent", [])
    if "Dissent" in found and (not dissent or all(BARE_NONE.match(line) for line in dissent)):
        issues.append("## Dissent needs the dissent, or 'none' with the vote that was unanimous")
    cost = found.get("Cost", [])
    missing = [name for name, pattern in COST.items() if not has(cost, pattern)]
    if not has_dispatches(cost):
        missing.append("Dispatches")
    if "Cost" in found and missing:
        issues.append(
            "## Cost needs a line for " + ", ".join(missing) + "; write unknown when not measured"
        )
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="package_check.py",
        description="Check that a decision package has the form the north-star skill requires.",
    )
    parser.add_argument("package", type=Path, help="the decision package, markdown")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    try:
        text = args.package.read_text(encoding="utf-8")
    except OSError as error:
        print(f"package_check.py: cannot read {args.package}: {error.strerror}", file=sys.stderr)
        return 2
    issues = problems(text)
    if args.json:
        print(json.dumps({"package": str(args.package), "ok": not issues, "problems": issues}))
    elif issues:
        print("\n".join([*issues, REFERENCE]))
    else:
        print("package ok")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
