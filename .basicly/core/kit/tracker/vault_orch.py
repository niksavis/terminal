from __future__ import annotations

import importlib.util
import inspect
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

_HERE = Path(__file__).resolve().parent
NOTE_MODULE = "basicly_orch_note"


def after_claim(
    record: str, comment: Callable[[str, str], None], environ: Mapping[str, str]
) -> dict[str, float]:
    began = time.monotonic()
    call("note", environ, item=record, last=f"claimed {record}")
    noted = time.monotonic()
    call("pace", environ, record=record, moment="start", comment=comment)
    paced = time.monotonic()
    return {"note_s": round(noted - began, 3), "pace_s": round(paced - noted, 3)}


def call(name: str, environ: Mapping[str, str], **fields: object) -> None:
    source = _HERE.parent / "orch" / "orch_state" / "note.py"
    if not source.is_file():
        return
    spec = importlib.util.spec_from_file_location(NOTE_MODULE, source)
    if spec is None or spec.loader is None:
        return
    module = sys.modules.get(NOTE_MODULE) or importlib.util.module_from_spec(spec)
    try:
        if NOTE_MODULE not in sys.modules:
            spec.loader.exec_module(module)
            sys.modules[NOTE_MODULE] = module
        found = getattr(module, name)
        accepted = inspect.signature(found).parameters
        found(Path.cwd(), environ, **{k: v for k, v in fields.items() if k in accepted})
    except OSError, ValueError, ImportError:
        return
