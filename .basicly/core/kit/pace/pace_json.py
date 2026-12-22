from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import product
from typing import Any

Value = dict[str, Any]


@dataclass(frozen=True)
class Style:
    indent: int | str | None = 2
    ascii_only: bool = False
    end: str = "\n"
    line: str = "\n"


def _once(pairs: list[tuple[str, Any]]) -> Value:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a key is there twice")
    return found


def _real(text: str) -> float:
    found = float(text)
    if found in {float("inf"), float("-inf")}:
        raise ValueError(f"the number {text[:20]} is too large")
    return found


def _no_constant(text: str) -> float:
    raise ValueError(f"{text} is not JSON")


def parse(data: bytes) -> Value:
    text = data.decode("utf-8-sig")
    if not text.strip():
        return {}
    try:
        found = json.loads(
            text, object_pairs_hook=_once, parse_float=_real, parse_constant=_no_constant
        )
    except RecursionError:
        raise ValueError("it is nested too deeply") from None
    if not isinstance(found, dict):
        raise ValueError("it is not a JSON object")
    return found


def render(value: Value, style: Style) -> bytes:
    text = json.dumps(value, indent=style.indent, ensure_ascii=style.ascii_only) + style.end
    return text.replace("\n", style.line).encode("utf-8")


def exact(data: bytes, value: Value) -> Style | None:
    line = "\r\n" if b"\r\n" in data else "\n"
    for indent, ascii_only, end in product((2, 4, "\t", 3, 1, None), (False, True), ("\n", "")):
        style = Style(indent, ascii_only, end, line)
        try:
            if render(value, style) == data:
                return style
        except UnicodeEncodeError:
            continue
    return None


def near(data: bytes) -> Style:
    text = data.decode("utf-8-sig")
    line = "\r\n" if "\r\n" in text else "\n"
    first = next((x for x in text.splitlines()[1:] if x.strip()), "")
    blank = first[: len(first) - len(first.lstrip())]
    indent: int | str = "\t" if blank.startswith("\t") else len(blank) or 2
    return Style(indent, end="\n" if text.endswith("\n") else "", line=line)
