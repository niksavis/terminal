from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

MARK = "[redacted:github-token]"
OUTPUT_FIELDS = ("stdout", "stderr")


def token_pattern() -> re.Pattern[str]:
    source = Path(__file__).resolve().with_name("secret-scan.py")
    spec = importlib.util.spec_from_file_location("basicly_secret_scan", source)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {source.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return dict(module._RULES)["github-token"]


def redacted(response: dict[str, object], pattern: re.Pattern[str]) -> dict[str, object] | None:
    changed = dict(response)
    hit = False
    for field in OUTPUT_FIELDS:
        text = response.get(field)
        if isinstance(text, str):
            clean, count = pattern.subn(MARK, text)
            if count:
                changed[field] = clean
                hit = True
    return changed if hit else None


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
    except json.JSONDecodeError, ValueError:
        return 0
    if not isinstance(payload, dict) or str(payload.get("tool_name", "")).lower() != "bash":
        return 0
    response = payload.get("tool_response")
    if not isinstance(response, dict):
        return 0
    changed = redacted(response, token_pattern())
    if changed is None:
        return 0
    output = {"hookEventName": "PostToolUse", "updatedToolOutput": changed}
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
