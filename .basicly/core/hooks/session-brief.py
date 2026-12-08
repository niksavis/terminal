from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

BRIEF_ERRORS = (
    AttributeError,
    ImportError,
    LookupError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
BRIEFS = Path(__file__).resolve().parents[1] / "kit" / "tracker" / "briefs.py"


def briefs() -> Any:
    spec = importlib.util.spec_from_file_location("basicly_tracker_kit_briefs", BRIEFS)
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's briefs.py is missing; rerun the basicly install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _saved() -> None:
    payload = json.loads(sys.stdin.read() or "{}")
    if not isinstance(payload, dict):
        return
    session, prompt = payload.get("session_id"), payload.get("prompt")
    if not isinstance(session, str) or not isinstance(prompt, str):
        return
    cwd = payload.get("cwd")
    root = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    briefs().save(root, session, prompt, os.environ, time.time)


def main(argv: list[str]) -> int:
    if argv == ["--forget"]:
        gone = briefs().forget(Path.cwd(), os.environ)
        print(f"session-brief: deleted {gone} brief files of this clone")
        return 0
    try:
        _saved()
    except BRIEF_ERRORS:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
