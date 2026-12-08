from __future__ import annotations

import importlib.util
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

CLAIM_BEGIN = "# >>> basicly-tracker claim >>>"
CLAIM_END = "# <<< basicly-tracker claim <<<"
CLI_FILE = "cli.py"
INSTALLED_SKILLS = ("tracker", "board")
INSTALLED_FILES = (".gitignore", ".gitattributes")

_HERE = Path(__file__).resolve().parent
NOTICE = (
    'import json, sys; report = json.load(sys.stdin); warning = report.get("warning"); '
    'nxt = report.get("next", ""); '
    'print(f"notice: {warning}; run `{nxt}`") if warning else None'
)


def _locate() -> Any:

    cached = sys.modules.get("basicly_tracker_kit_locate")
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location("basicly_tracker_kit_locate", _HERE / "locate.py")
    if spec is None or spec.loader is None:
        raise ImportError("the tracker kit's locate.py is missing from beside claim_block.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["basicly_tracker_kit_locate"] = module
    spec.loader.exec_module(module)
    return module


def default_places(root: Path, kit: Path) -> list[str]:

    try:
        return [(kit / CLI_FILE).resolve().relative_to(Path(root).resolve()).as_posix()]
    except ValueError:
        return []


def default_managed(places: Sequence[str]) -> list[str]:

    return [f"{Path(place).parent.parent.as_posix()}/" for place in places]


def claim_body(raw: str, places: Sequence[str], managed: Sequence[str]) -> str:
    locate = _locate()
    ledger = locate.quoted(raw)
    installed = [*managed, *INSTALLED_FILES]
    for agents in (".claude", ".agents"):
        installed += [f"{agents}/skills/{name}/" for name in INSTALLED_SKILLS]
    flags = " ".join(f'--installed "{locate.quoted(one)}"' for one in installed)
    check = (
        f'"$@" commit-check "$tracker_source" "$tracker_message" --stdin '
        f'--ledger-label "{ledger}" --runner "$tracker_typed"'
    )
    return "\n".join((
        CLAIM_BEGIN,
        "if [ -f .basicly-tracker.toml ] || "
        f'{{ [ -e "{ledger}" ] && '
        "! git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1; }; then",
        '  tracker_message="$1"',
        "  tracker_check() (",
        '    tracker_index="$(mktemp -d)" || exit 1',
        "    trap 'find \"$tracker_index\" -depth -delete' 0",
        f'    tracker_source="{ledger}"',
        "    if [ ! -f .basicly-tracker.toml ]; then",
        f'    tracker_source="$tracker_index/{ledger}"',
        f'    mkdir -p "$tracker_index/{ledger}" || exit 1',
        f'    git ls-files --stage -- "{ledger}/events-*.jsonl" "{ledger}/pending-*.jsonl" '
        '>"$tracker_index/modes" || exit 1',
        "    while read -r tracker_mode tracker_rest; do",
        '      [ "$tracker_mode" != 120000 ] ||',
        '        { echo "the staged ledger contains a symlink; '
        'stage regular event files" >&2; exit 1; }',
        '    done <"$tracker_index/modes"',
        f'    git ls-files -z -- "{ledger}/events-*.jsonl" "{ledger}/pending-*.jsonl" '
        '>"$tracker_index/files" || exit 1',
        '    git checkout-index --stdin -z --prefix="$tracker_index/" '
        '<"$tracker_index/files" || exit 1',
        "    fi",
        '    git diff --cached --name-only >"$tracker_index/paths" || exit 1',
        f'    {check} {flags} <"$tracker_index/paths"',
        "  )",
        *locate.shell_lines(raw, places),
        '  tracker_python=""',
        "  for tracker_try in python3 python; do",
        '    command -v "$tracker_try" >/dev/null 2>&1 || continue',
        '    "$tracker_try" -c "import sys; sys.exit(sys.version_info < (3, 9))" '
        ">/dev/null 2>&1 || continue",
        '    tracker_python="$tracker_try"',
        "    break",
        "  done",
        "  tracker_notice() {",
        "    [ -f .basicly-tracker.toml ] || return 0",
        '    if [ -n "$tracker_python" ] &&',
        '      tracker_line=$(printf \'%s\' "$1" | "$tracker_python" -I -c '
        f"{shlex.quote(NOTICE)}); then",
        '      [ -z "$tracker_line" ] || printf \'%s\\n\' "$tracker_line" >&2',
        "    else",
        "      printf '%s\\n' \"$1\" >&2",
        "    fi",
        "  }",
        '  if [ -n "$tracker_file" ] && [ -n "$tracker_python" ]; then',
        '    tracker_typed="$tracker_python $tracker_file"',
        '    tracker_out=$(tracker_check "$tracker_python" "$tracker_file") ||',
        '      { echo "$tracker_out" >&2; exit 1; }',
        '    tracker_notice "$tracker_out"',
        f'  elif [ -z "$tracker_file" ] && command -v {locate.COMMAND} >/dev/null 2>&1; then',
        f'    tracker_typed="{locate.COMMAND}"',
        f"    tracker_out=$(tracker_check {locate.COMMAND}) ||",
        '      { echo "$tracker_out" >&2; exit 1; }',
        '    tracker_notice "$tracker_out"',
        "  else",
        '    echo "$tracker_missing" >&2',
        "    exit 1",
        "  fi",
        "fi",
        CLAIM_END,
    ))
