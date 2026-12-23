from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

Planned = Callable[[], frozenset[str]]
Related = Callable[[str], bool]
Present = Callable[[str], bool]
TEST_PREFIX = "test_"
RELATED_CAP = 5
MIN_STEM = 4
GENERIC_STEMS = frozenset({"cli", "main", "core", "utils", "config", "conftest", "hooks"})
REASON = (
    "a local run names test files this branch changed or staged, test files of "
    "modules it changed, or ones that a record you hold plans in review"
)


def module_stems(changed: frozenset[str]) -> set[str]:
    stems = {
        Path(path).stem
        for path in changed
        if path.endswith(".py") and not Path(path).name.startswith(TEST_PREFIX)
    }
    return {stem for stem in stems if len(stem) >= MIN_STEM and stem not in GENERIC_STEMS}


def names_module(stem: str, name: str, text: str) -> bool:
    if name == TEST_PREFIX + stem or name.startswith(f"{TEST_PREFIX}{stem}_"):
        return True
    if name.endswith("_" + stem):
        return True
    word = re.escape(stem)
    found = re.search(
        rf"\bbasicly\.{word}\b|^\s*(?:from\s+\S+\s+)?import\s+[ \t\w,]*\b{word}\b",
        text,
        re.MULTILINE,
    )
    return found is not None


def own_test(path: str, changed: frozenset[str]) -> bool:
    stem = Path(path).stem
    return stem.startswith(TEST_PREFIX) and stem[len(TEST_PREFIX) :] in module_stems(changed)


def module_test(cwd: Path, path: str, changed: frozenset[str]) -> bool:
    name = Path(path).stem
    stems = module_stems(changed)
    if not name.startswith(TEST_PREFIX) or not stems:
        return False
    try:
        text = (cwd / path).read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        text = ""
    return any(names_module(stem, name, text) for stem in stems)


def judged(
    paths: list[str],
    unchanged: list[str],
    planned: Planned | None,
    related: Related | None,
    present: Present | None = None,
) -> str | None:
    missing = [path for path in unchanged if present is not None and not present(path)]
    if missing:
        return f"pytest over the missing test file {missing[0]}: {REASON}"
    held = planned() if unchanged and planned is not None else frozenset()
    left = [path for path in unchanged if path not in held]
    by_module = [path for path in left if related is not None and related(path)]
    if len(by_module) > RELATED_CAP:
        return (
            f"pytest over {len(by_module)} test files that only name a changed module; "
            f"a local run takes at most {RELATED_CAP} of them, so name the ones the change needs"
        )
    left = [path for path in left if path not in by_module]
    if not left:
        return None
    named = len(set(paths))
    if named > 1:
        return (
            f"pytest over {named} test files, {len(left)} of them unchanged and "
            f"unplanned, such as {left[0]}: {REASON}"
        )
    return f"pytest over the unchanged test file {left[0]}: {REASON}"
