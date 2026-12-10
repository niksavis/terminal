from __future__ import annotations

import re
from dataclasses import dataclass, field

TOKEN = re.compile(
    r"(?P<op>&&|\|\||\||;)"
    r"|(?P<gap>[ \t]+(?:2>(?:&1|/dev/null)(?=[ \t|;]|&&|$))?)"
    r"|'(?P<single>[^']*)'"
    r'|"(?P<double>[^"$`\\]*)"'
    r"|(?P<bare>[A-Za-z0-9._/:@,+%=-][A-Za-z0-9._/:@,+%=#-]*)"
)


@dataclass
class Segment:
    before: str = ""
    words: list[str] = field(default_factory=list)


def segments(command: str) -> list[Segment] | None:
    found = [Segment()]
    word: str | None = None
    at = 0
    text = command.strip()
    while at < len(text):
        token = TOKEN.match(text, at)
        if token is None:
            return None
        at = token.end()
        kind = str(token.lastgroup)
        if kind not in {"op", "gap"}:
            word = (word or "") + token[kind]
            continue
        if word is not None:
            found[-1].words.append(word)
            word = None
        if kind == "op":
            found.append(Segment(before=token["op"]))
    if word is not None:
        found[-1].words.append(word)
    return found
