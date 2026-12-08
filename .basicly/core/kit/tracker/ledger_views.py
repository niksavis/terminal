from __future__ import annotations

import argparse
import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside ledger_views.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


snapshot = _load("snapshot.py", "basicly_tracker_kit_snapshot")
queries = _load("queries.py", "basicly_tracker_kit_queries")
fsck = _load("fsck.py", "basicly_tracker_kit_fsck")
board = _load("board.py", "basicly_tracker_kit_board")
flow = _load("flow.py", "basicly_tracker_kit_flow")


def _compacted(args: argparse.Namespace) -> dict[str, object]:
    done = snapshot.compact(args.directory, writers=tuple(args.writer))
    return {
        "trunk": done.trunk.name,
        "shards": [path.name for path in done.shards],
        "appended": done.appended,
        "duplicates": done.duplicates,
    }


VIEWS: dict[str, Callable[[argparse.Namespace, Any], dict[str, object]]] = {
    "blocked": lambda a, _r: queries.blocked(a.directory),
    "stats": lambda a, _r: queries.stats(a.directory),
    "flow": lambda a, c: flow.report(
        a.directory, now=flow.at(c.clock()), starts=flow.claim_starts(), days=a.days
    ),
    "compact": lambda a, _r: _compacted(a),
    "shards": lambda a, _r: fsck.shards_report(a.directory),
    "board": lambda a, _r: {"written": board.write(a.directory, a.out).as_posix()},
}
