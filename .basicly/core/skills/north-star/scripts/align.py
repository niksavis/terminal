from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SECTIONS = (
    "Destination",
    "Repository goals",
    "Principles",
    "Person's words",
    "Decisions so far",
    "Open questions",
    "Out of scope",
)
NOT_EMPTY = ("Destination", "Repository goals", "Principles", "Out of scope")
HEADING = re.compile(r"^##\s+(.+?)\s*$")
BULLET = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
METRIC = re.compile(r"^\s*\d+\.\s+\S")
REPO_GOAL = re.compile(r"^([A-Za-z0-9_.-]+):\s*(.+)$")
ANCHOR = re.compile(r"\(anchor:\s*([A-Za-z0-9_.-]+)\s*\)")
UTC_TIME = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|\sUTC)(?![A-Za-z])")
RECORD_LINE = re.compile(r"^([A-Za-z0-9_]+-[A-Za-z0-9_.]+)\b")
REFERENCE = "see references/goal-record.md of the north-star skill"


class InputError(Exception):
    pass


def read_json(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise InputError(f"cannot read the {what} {path}: {error.strerror}") from error
    except json.JSONDecodeError as error:
        raise InputError(f"the {what} {path} is not JSON: {error.msg}") from error


def load_goal(path: Path, goal_id: str | None) -> tuple[str, str]:
    if path.suffix.lower() != ".json":
        try:
            return goal_id or "", path.read_text(encoding="utf-8")
        except OSError as error:
            raise InputError(f"cannot read the goal record {path}: {error.strerror}") from error
    data = read_json(path, "goal record")
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if isinstance(data, dict) and "fields" not in data and "links" in data:
        shown = data.get("id") or "GOAL-ID"
        raise InputError(
            f"{path} is the summary of show --json, which holds no record body; "
            f"run basicly tracker show {shown}, or the kit show command, without --json"
        )
    fields = data.get("fields") if isinstance(data, dict) else None
    body = fields.get("description") if isinstance(fields, dict) else None
    if not isinstance(data, dict) or not isinstance(body, str):
        raise InputError(
            f"{path} holds no fields.description; pass the output of the tracker show command"
        )
    return goal_id or str(data.get("record") or ""), body


def sections(body: str) -> tuple[dict[str, list[str]], list[str]]:
    found: dict[str, list[str]] = {}
    twice: list[str] = []
    current: list[str] | None = None
    for line in body.splitlines():
        match = HEADING.match(line)
        if match:
            name = match.group(1)
            if name in found:
                twice.append(name)
            current = found.setdefault(name, [])
        elif current is not None and line.strip():
            current.append(line)
    return found, twice


def bullets(lines: list[str]) -> list[str]:
    return [m.group(1) for line in lines if (m := BULLET.match(line))]


def is_none(items: list[str]) -> bool:
    return len(items) == 1 and items[0].strip().lower().rstrip(".") == "none"


def id_lines(found: dict[str, list[str]], section: str) -> list[str]:
    items = bullets(found.get(section, []))
    if is_none(items):
        return []
    return [
        f"each line of {section} starts with its record id: {item}"
        for item in items
        if not RECORD_LINE.match(item)
    ]


def repository_goals(found: dict[str, list[str]]) -> tuple[list[dict[str, str]], list[str]]:
    goals: list[dict[str, str]] = []
    problems: list[str] = []
    for item in bullets(found.get("Repository goals", [])):
        repo_match = REPO_GOAL.match(item)
        anchors = ANCHOR.findall(item)
        if not repo_match or len(anchors) != 1:
            problems.append(
                "a repository goal has the form '- REPO: GOAL (anchor: EPIC-ID)' "
                f"with one anchor: {item}"
            )
            continue
        goals.append({"repo": repo_match.group(1), "anchor": anchors[0], "goal": item})
    anchors = [goal["anchor"] for goal in goals]
    problems.extend(
        f"anchor {anchor} appears in more than one repository goal"
        for anchor in sorted(set(anchors))
        if anchors.count(anchor) > 1
    )
    return goals, problems


def shape(body: str) -> tuple[list[dict[str, str]], list[str]]:
    found, twice = sections(body)
    problems = [f"missing section: ## {name}" for name in SECTIONS if name not in found]
    problems.extend(f"section ## {name} appears more than once" for name in twice)
    problems.extend(
        f"section ## {name} is empty" for name in NOT_EMPTY if name in found and not found[name]
    )
    if found.get("Destination") and not any(METRIC.match(line) for line in found["Destination"]):
        problems.append("## Destination names no metric; add a numbered line per metric")
    goals, goal_problems = repository_goals(found)
    problems.extend(goal_problems)
    quotes = [line for line in found.get("Person's words", []) if line.lstrip().startswith(">")]
    problems.extend(
        f"each quote in Person's words carries its UTC time: {line.strip()}"
        for line in quotes
        if not UTC_TIME.search(line)
    )
    problems.extend(id_lines(found, "Decisions so far"))
    problems.extend(id_lines(found, "Open questions"))
    return goals, problems


def checked_goal(path: Path, goal_id: str | None) -> tuple[str, list[dict[str, str]]]:
    found_id, body = load_goal(path, goal_id)
    goals, problems = shape(body)
    if problems:
        raise InputError("goal record shape (" + REFERENCE + "): " + "; ".join(problems))
    return found_id, goals


def split_spec(spec: str, option: str, known: set[str]) -> tuple[str, Path]:
    repo, sep, name = spec.partition("=")
    if not sep or not repo or not name:
        raise InputError(f"{option} takes REPO=FILE, got {spec!r}")
    if repo not in known:
        raise InputError(
            f"{option} names repository {repo!r}, which has no goal; "
            "the goal record names: " + ", ".join(sorted(known))
        )
    return repo, Path(name)


def records_of(path: Path, what: str) -> list[dict[str, Any]]:
    data = read_json(path, what)
    records = data.get("records") if isinstance(data, dict) else data
    if not isinstance(records, list) or not all(
        isinstance(r, dict) and r.get("record") for r in records
    ):
        raise InputError(
            f"the {what} {path} is not a list of records with a 'record' id; "
            "pass the JSON of the tracker ready or list command"
        )
    return records


def parents(records: list[dict[str, Any]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for record in records:
        for link in record.get("dependencies") or []:
            if isinstance(link, dict) and link.get("dependency_type") == "parent-child":
                found[str(record["record"])] = str(link.get("id"))
    return found


def lineage(rid: str, parent_of: dict[str, str]) -> list[str]:
    found: list[str] = []
    current = rid
    while True:
        above = parent_of.get(current)
        if above is None and "." in current:
            above = current.rsplit(".", 1)[0]
        if not above or above in found or above == rid:
            return found
        found.append(above)
        current = above


def classify(
    goal_id: str,
    goals: list[dict[str, str]],
    ready: dict[str, list[dict[str, Any]]],
    parent_of: dict[str, dict[str, str]],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    work: dict[str, int] = {goal["anchor"]: 0 for goal in goals}
    for repo, records in ready.items():
        anchors = [goal["anchor"] for goal in goals if goal["repo"] == repo]
        links = parent_of.get(repo, {}) | parents(records)
        for record in records:
            rid = str(record["record"])
            above = lineage(rid, links)
            row: dict[str, Any] = {
                "repo": repo,
                "record": rid,
                "title": str(record.get("title") or ""),
            }
            if rid == goal_id or goal_id in above:
                row["class"] = "goal-record"
            elif rid in anchors:
                row.update({"class": "anchor", "anchor": rid})
            elif hits := [a for a in above if a in anchors]:
                row.update({"class": "under-anchor", "anchor": hits[0]})
                work[hits[0]] += 1
            else:
                row["class"] = "orphan"
            rows.append(row)
    orphans = [row for row in rows if row["class"] == "orphan"]
    empty = [goal["anchor"] for goal in goals if work[goal["anchor"]] == 0]
    return {
        "goal": goal_id,
        "aligned": not orphans and not empty,
        "anchors": [goal | {"ready_work": work[goal["anchor"]]} for goal in goals],
        "records": rows,
        "orphans": [row["record"] for row in orphans],
        "empty_anchors": empty,
    }


def report(result: dict[str, Any]) -> str:
    lines = [f"goal record {result['goal']}: {'aligned' if result['aligned'] else 'NOT aligned'}"]
    lines.extend(
        f"anchor {a['anchor']} ({a['repo']}): {a['ready_work']} ready record(s) under it"
        for a in result["anchors"]
    )
    lines.extend(
        f"orphan {row['record']} ({row['repo']}): {row['title']}"
        for row in result["records"]
        if row["class"] == "orphan"
    )
    lines.extend(
        f"empty anchor {anchor}: no ready record serves its repository goal"
        for anchor in result["empty_anchors"]
    )
    return "\n".join(lines)


def inputs(
    goal_id: str, goals: list[dict[str, str]], ready_specs: list[str], record_specs: list[str]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, str]]]:
    if not goal_id:
        raise InputError("the goal record has no id; pass --goal-id ID or the JSON of tracker show")
    known = {goal["repo"] for goal in goals}
    ready: dict[str, list[dict[str, Any]]] = {}
    for spec in ready_specs:
        repo, path = split_spec(spec, "--ready", known)
        if repo in ready:
            raise InputError(f"--ready names {repo} twice; pass one ready set per repository")
        ready[repo] = records_of(path, "ready set")
    missing = sorted(known - set(ready))
    if missing:
        raise InputError(
            "no ready set for " + ", ".join(missing) + "; pass --ready REPO=FILE for each"
        )
    parent_of: dict[str, dict[str, str]] = {}
    for spec in record_specs:
        repo, path = split_spec(spec, "--records", known)
        parent_of[repo] = parents(records_of(path, "record list"))
    return ready, parent_of


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="align.py",
        description="Sort each ready record: under an anchor of the goal record, or orphan.",
    )
    parser.add_argument(
        "--goal",
        required=True,
        type=Path,
        help="the goal record: the JSON of the tracker show command, or markdown with --goal-id",
    )
    parser.add_argument("--goal-id", help="the goal record id; needed when --goal is markdown")
    parser.add_argument(
        "--ready",
        action="append",
        default=[],
        metavar="REPO=FILE",
        help="the JSON of the tracker ready command of one repository; repeat it",
    )
    parser.add_argument(
        "--records",
        action="append",
        default=[],
        metavar="REPO=FILE",
        help="the JSON of the tracker list --summary command; finds parents of undotted ids",
    )
    parser.add_argument(
        "--shape-only", action="store_true", help="check the goal record shape and stop"
    )
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    try:
        goal_id, goals = checked_goal(args.goal, args.goal_id)
        if args.shape_only:
            print(f"goal record {goal_id or '(no id)'}: shape ok, {len(goals)} repository goal(s)")
            return 0
        ready, parent_of = inputs(goal_id, goals, args.ready, args.records)
    except InputError as error:
        print(f"align.py: {error}", file=sys.stderr)
        return 2
    result = classify(goal_id, goals, ready, parent_of)
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0 if result["aligned"] else 1


if __name__ == "__main__":
    sys.exit(main())
