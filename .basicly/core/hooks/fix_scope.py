from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

Matcher = Callable[[tuple[str, ...]], Any]


def targets(
    name: str,
    suffix: str | None,
    staged: Iterable[str],
    inputs: dict[str, list[str]],
    matcher: Matcher,
) -> list[str] | None:
    covered = list(staged)
    if globs := inputs.get(name):
        match = matcher(tuple(globs))
        covered = [path for path in covered if match.match(path)]
        if not covered:
            return None
    if suffix:
        covered = [path for path in covered if path.endswith(suffix)]
        return covered or None
    return covered if name in inputs else []
