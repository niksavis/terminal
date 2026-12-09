from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SEVERITIES = ("important", "nit", "pre-existing")
VERDICTS = ("pass", "fail", "inconclusive")
JSON_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)


@dataclass
class Report:
    lens: str
    status: str
    data: dict = field(default_factory=dict)
    problem: str = ""


def _findings_problem(findings: object) -> str:
    if not isinstance(findings, list) or not all(isinstance(item, dict) for item in findings):
        return "findings is not a list of objects"
    if any(item.get("severity") not in SEVERITIES for item in findings):
        return f"severity must be one of {', '.join(SEVERITIES)}"
    return ""


def _shape_problem(data: object, lens: str, required: str) -> str:
    if not isinstance(data, dict):
        return "the json block is not an object"
    if data.get("lens") != lens:
        return f"the json block's lens is {data.get('lens')!r}, not {lens!r}"
    for field_name in dict.fromkeys((required, "findings")):
        if field_name not in data and not (field_name == "findings" and required == "vote"):
            return f"the json block has no {field_name!r} field"
    if data.get("verdict", "pass") not in VERDICTS:
        return "verdict must be pass, fail or inconclusive"
    return _findings_problem(data.get("findings", []))


def read_report(directory: Path, lens: str, required: str = "verdict") -> Report:
    path = directory / f"{lens}.md"
    if not path.is_file():
        return Report(lens, "not run", problem=f"no {path.name}")
    blocks = JSON_BLOCK.findall(path.read_text(encoding="utf-8"))
    if not blocks:
        return Report(lens, "malformed", problem="no ```json block at the end")
    try:
        data = json.loads(blocks[-1])
    except json.JSONDecodeError as exc:
        return Report(lens, "malformed", problem=f"json error at line {exc.lineno}")
    problem = _shape_problem(data, lens, required)
    if problem:
        return Report(lens, "malformed", problem=problem)
    return Report(lens, "ok", data)
