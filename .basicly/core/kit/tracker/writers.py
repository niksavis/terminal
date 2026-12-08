from __future__ import annotations

import re
from collections.abc import Mapping

AGENT = "agent:"
OPERATOR = "operator"
CLIENTS = {"CODEX_THREAD_ID": "codex", "COPILOT_AGENT_SESSION_ID": "copilot"}
AGENT_MARKERS = ("BR_AGENT_NAME", *CLIENTS, "AI_AGENT")
CLAUDE_CODE_MARKER = "CLAUDECODE"
CLAUDE_CODE = "claude-code"
MAX_NAME_CHARS = 64

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _name(raw: str) -> str:
    return _UNSAFE.sub("-", raw.strip()).strip("-")[:MAX_NAME_CHARS]


def writer_class(environ: Mapping[str, str]) -> str:

    values = environ
    for marker in AGENT_MARKERS:
        name = _name(values.get(marker, ""))
        if name:
            return AGENT + CLIENTS.get(marker, name)
    if values.get(CLAUDE_CODE_MARKER) == "1":
        return AGENT + CLAUDE_CODE
    return OPERATOR
