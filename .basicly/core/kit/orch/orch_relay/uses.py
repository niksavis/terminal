from __future__ import annotations

import json
from pathlib import Path

from orch_state import store

USES = "uses"


def claim(root: Path | None, stamp: str, clock: store.Clock = store.utc_now) -> str | None:
    if root is None:
        return None
    target = root / USES / f"{store.SAFE.sub('_', stamp)}.json"
    target.parent.mkdir(exist_ok=True)
    entry = {"stamp": stamp, "at": store.stamp(clock)}
    try:
        with target.open("x", encoding="utf-8") as created:
            created.write(json.dumps(entry, sort_keys=True) + "\n")
    except FileExistsError:
        said = store.read(target).get("at")
        return said if isinstance(said, str) else "an earlier time"
    return None
