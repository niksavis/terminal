from __future__ import annotations

import json
import re

from guard_shell import Outcome

TR_MARK = "[redacted:github-token]"
TR_OUTPUT_FIELDS = ("stdout", "stderr")
TR_PATTERN = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b")


def tr_redacted(response: dict, pattern: re.Pattern[str]) -> dict | None:
    changed = dict(response)
    hit = False
    for field in TR_OUTPUT_FIELDS:
        text = response.get(field)
        if isinstance(text, str):
            clean, count = pattern.subn(TR_MARK, text)
            if count:
                changed[field] = clean
                hit = True
    return changed if hit else None


def token_redaction(payload: dict) -> Outcome | None:
    if str(payload.get("tool_name", "")).lower() != "bash":
        return None
    response = payload.get("tool_response")
    if not isinstance(response, dict):
        return None
    changed = tr_redacted(response, TR_PATTERN)
    if changed is None:
        return None
    output = {"hookEventName": "PostToolUse", "updatedToolOutput": changed}
    return Outcome(0, json.dumps({"hookSpecificOutput": output}) + "\n", "")
