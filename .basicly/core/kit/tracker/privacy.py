from __future__ import annotations

import re
from collections.abc import Iterable

ALLOW_PRAGMA = "pragma: allow internal"
SHIPPED_RULE = "private-fact-account-wording"
SHIPPED_PHRASES = (
    "company account",
    "employer account",
    "work account",
    "corporate account",
    "business account",
    "company session",
    "employer session",
    "corporate session",
    "company subscription",
    "employer subscription",
    "corporate subscription",
    "company license",
    "employer license",
    "company seat",
    "employer seat",
)
_POSSESSIVE = re.compile(r"['\N{RIGHT SINGLE QUOTATION MARK}]s\b")
_SEPARATORS = re.compile(r"[\s_-]+")

Rule = tuple[str, re.Pattern[str]]


def normalized(text: str) -> str:
    return _SEPARATORS.sub(" ", _POSSESSIVE.sub("", text.lower()))


def shipped_rules() -> list[Rule]:
    return [
        (SHIPPED_RULE, re.compile(r"(?<![a-z0-9])" + re.escape(phrase)))
        for phrase in SHIPPED_PHRASES
    ]


def local_rules(data: object) -> list[Rule]:
    privacy = data.get("privacy", {}) if isinstance(data, dict) else {}
    entries = privacy.get("denied", []) if isinstance(privacy, dict) else []
    rules: list[Rule] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        name, token = entry.get("name"), entry.get("token")
        if isinstance(name, str) and isinstance(token, str) and name and token:
            rules.append((name, re.compile(re.escape(normalized(token)))))
    return rules


def rules(local: Iterable[Rule] = ()) -> list[Rule]:
    return [*shipped_rules(), *local]


def hit(text: str, held: Iterable[Rule]) -> str | None:
    if ALLOW_PRAGMA in text:
        return None
    plain = normalized(text)
    return next((name for name, pattern in held if pattern.search(plain)), None)
