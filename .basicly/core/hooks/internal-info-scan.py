from __future__ import annotations

import importlib.util
import re
import subprocess  # nosec B404
import sys
import tomllib
from pathlib import Path
from typing import Any

ALLOW_PRAGMA = "pragma: allow internal"

CONFIG_FILE = "basicly.local.toml"
PRIVACY_SOURCE = Path(__file__).resolve().parent.parent / "kit" / "tracker" / "privacy.py"
PHRASE_FILE = ".basicly/core/kit/tracker/privacy.py"


def privacy() -> Any:
    spec = importlib.util.spec_from_file_location("basicly_hook_privacy", PRIVACY_SOURCE)
    if spec is None or spec.loader is None:
        raise ImportError(f"{PRIVACY_SOURCE} is missing; run basicly install")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main_checkout() -> Path | None:
    proc = subprocess.run(  # nosec B603 B607
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    common = proc.stdout.strip()
    return Path(common).parent if proc.returncode == 0 and common else None


def checked_rules(module: Any, here: Path) -> list:
    local = []
    for root in dict.fromkeys(filter(None, (here, main_checkout()))):
        try:
            data = tomllib.loads((root / CONFIG_FILE).read_text(encoding="utf-8"))
        except OSError, tomllib.TOMLDecodeError, UnicodeDecodeError:
            continue
        local += module.local_rules(data)
    return module.rules(local)


def staged_added_lines() -> list[tuple[str, int, str]]:

    proc = subprocess.run(  # nosec B603 B607
        ["git", "diff", "--cached", "--unified=0", "--no-color", "--diff-filter=ACM"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    added: list[tuple[str, int, str]] = []
    path: str | None = None
    lineno = 0
    in_hunk = False
    for line in proc.stdout.splitlines():
        if line.startswith("diff --git"):
            path, in_hunk = None, False
        elif not in_hunk and line.startswith("+++ "):
            target = line[4:]
            path = None if target == "/dev/null" else target[2:] if target[:2] == "b/" else target
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            lineno = int(match.group(1)) if match else 0
            in_hunk = True
        elif in_hunk and line.startswith("+") and path is not None:
            added.append((path, lineno, line[1:]))
            lineno += 1
    return added


def message_lines(path: Path) -> list[tuple[str, int, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return [
        ("commit message", number, line)
        for number, line in enumerate(text.splitlines(), start=1)
        if not line.startswith("#")
    ]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    module = privacy()
    rules = checked_rules(module, Path.cwd())
    lines = message_lines(Path(args[0])) if args else staged_added_lines()
    findings = [
        (path, lineno, rule)
        for path, lineno, text in lines
        if path != PHRASE_FILE and (rule := module.hit(text, rules))
    ]
    if not findings:
        return 0
    print(
        "internal-info-scan: a private fact or an internal identifier — commit blocked.",
        file=sys.stderr,
    )
    for path, lineno, rule in findings[:20]:
        print(f"  {path}:{lineno}: {rule}", file=sys.stderr)
    if len(findings) > 20:
        print(f"  … and {len(findings) - 20} more", file=sys.stderr)
    print(
        "Committed content and commit messages are published. Name a tool by its vendor "
        "only, never the account, plan or company that pays for it, and replace an "
        "internal identifier with a generic placeholder. For a reviewed false positive "
        f"(a public URL that happens to contain it, say) add a '{ALLOW_PRAGMA}' comment "
        f"on the line. The shipped phrases are in {PHRASE_FILE}; extra rule names come "
        f"from [[privacy.denied]] in {CONFIG_FILE}.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
