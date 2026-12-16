from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

MIN_DESCRIPTION_LENGTH = 3


ALLOWED_TYPES = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)

ISSUE_ID = r"[a-z][a-z0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+)*"
HEADER_PATTERN = re.compile(
    r"^(" + "|".join(ALLOWED_TYPES) + r")(\([a-z0-9]+(?:-[a-z0-9]+)*\))?(!)?: "
    r"(.+?)(?:\s+\((" + ISSUE_ID + r"(?:,\s*" + ISSUE_ID + r")*)\))?$"
)
DESCRIPTION_PATTERN = re.compile(r"^[a-z][a-z0-9 -]*[a-z0-9]$")
_ALLOWED_DESCRIPTION_CHAR = re.compile(r"[a-z0-9 -]")

CLAUDE = r"claude(?:[ -](?:(?:code|opus|sonnet|haiku|fable)\b|v?\d)[^\[\]]*|.*\[bot\])"
OTHER_AI = r"(?:github copilot|copilot|codex|openai|anthropic|chatgpt|gpt-?\d)(?![a-z]).*"
AI_NAME = re.compile(rf"(?:{CLAUDE}|{OTHER_AI})", re.IGNORECASE)
AI_MAIL = re.compile(
    r"(?:(?:noreply|codex|claude)@(?:anthropic|openai)\.com"
    r"|(?:\d+\+)?(?:claude|codex|copilot)@users\.noreply\.github\.com)",
    re.IGNORECASE,
)
CO_AUTHOR = re.compile(r"co-authored-by:([^<]*)(?:<([^>]*)>)?", re.IGNORECASE)
AI_TOOL = (
    r"(?:Anthropic|OpenAI|(?:Anthropic )?Claude(?: (?:Code|Opus|Sonnet|Haiku|Fable))?"
    r"|(?:OpenAI )?(?:Codex(?: CLI)?|ChatGPT)|(?:GitHub )?Copilot(?: CLI)?)(?: v?\d[\w.]*)?"
)
AI_GENERATED = re.compile(
    rf"(?:[^\w\s#`'\">+-]+ *)?Generated (?:with|by|using) "
    rf"(?:\[{AI_TOOL}\]\([^)]*\)|{AI_TOOL}(?: \([^)]*\))?)[.!]?"
)
SCISSORS = "------------------------ >8 ------------------------"

ERROR_MESSAGE = """ERROR: Commit message does not follow conventional commit format.

Expected format: type(scope)!: description

Rules:
    - type must be one of the allowed types below
    - scope is optional and must be lowercase-kebab-case
    - an optional "!" before the colon marks a breaking change
    - description must be entirely lowercase (proper nouns/acronyms included)
    - description allows only letters, digits, spaces, and hyphens (no underscores)
    - description must be at least 3 characters
    - description cannot end with punctuation

Allowed types:
  feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert

Examples:
  feat(basicly): add fragment loader
  fix: correct sorting order in planner
  docs: update architecture decision record
  feat(basicly): add fragment loader (basicly-idr)
  feat(basicly)!: remove deprecated config format

Invalid examples:
    chote(word description): message;
    chore(word description): message
    chore(scope): Message
"""


def validate(message: str) -> bool:
    first_line = message.splitlines()[0] if message else ""
    if first_line.startswith(("Merge ", 'Revert "')):
        return True

    header_match = HEADER_PATTERN.match(first_line)
    if not header_match:
        return False

    description = header_match.group(4)
    if len(description) < MIN_DESCRIPTION_LENGTH:
        return False

    return bool(DESCRIPTION_PATTERN.fullmatch(description))


def _description_of(message: str) -> str | None:
    first_line = message.splitlines()[0] if message else ""
    match = HEADER_PATTERN.match(first_line)
    return match.group(4) if match else None


def disallowed_description_chars(description: str) -> list[str]:

    bad: list[str] = []
    for char in description:
        if not _ALLOWED_DESCRIPTION_CHAR.fullmatch(char) and char not in bad:
            bad.append(char)
    return bad


def credits_ai(line: str) -> bool:
    if AI_GENERATED.fullmatch(line.strip(" \t_*")):
        return True
    found = CO_AUTHOR.match(line.strip())
    if found is None:
        return False
    name, mail = found[1].strip(" \t@"), (found[2] or "").strip()
    if AI_MAIL.fullmatch(mail) or AI_NAME.fullmatch(name):
        return True
    return name.lower() == "claude" and not mail


def ai_credit_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if credits_ai(line)]


def ai_credit_enabled(root: Path) -> bool:
    enabled = True
    local = root / "basicly.local.toml"
    for path in (
        root / "basicly.toml",
        *sorted((root / "basicly.d").glob("*.toml")),
        local,
    ):
        if not path.is_file():
            continue
        try:
            hooks = tomllib.loads(path.read_text(encoding="utf-8")).get("hooks", {})
        except (OSError, ValueError) as error:
            raise ValueError(f"{path.name}: cannot read hooks.ai-credit: {error}") from error
        settings = hooks.get("ai-credit", {}) if isinstance(hooks, dict) else None
        if not isinstance(settings, dict) or set(settings) - {"enabled"}:
            raise ValueError(f"{path.name}: hooks.ai-credit accepts only enabled")
        if settings and path == local:
            raise ValueError(
                f"{path.name}: move hooks.ai-credit to basicly.toml; the instruction files that "
                "every clone shares follow it"
            )
        enabled = settings.get("enabled", enabled)
        if not isinstance(enabled, bool):
            raise ValueError(f"{path.name}: hooks.ai-credit.enabled must be true or false")
    return enabled


def pull_request_text(event_path: str) -> str:
    if not event_path or not Path(event_path).is_file():
        return ""
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pull = event.get("pull_request") or {}
    return f"{pull.get('title') or ''}\n{pull.get('body') or ''}"


def _refuse_ai_credit(message: str) -> bool:
    commit = ai_credit_lines(message.partition(f"# {SCISSORS}\n")[0])
    pull = ai_credit_lines(pull_request_text(os.environ.get("GITHUB_EVENT_PATH", "")))
    for line in commit:
        print(f"ERROR: remove this line from the commit message: {line}", file=sys.stderr)
    for line in pull:
        print(f"ERROR: remove this line from the pull request text: {line}", file=sys.stderr)
    if commit or pull:
        print(
            "An AI tool or its vendor is not an author here. A human co-author is allowed.",
            file=sys.stderr,
        )
    if pull:
        print(
            "Edit the pull request, then push a commit or close and reopen the pull request. "
            "A rerun of the job reads the old text.",
            file=sys.stderr,
        )
    return bool(commit or pull)


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: commit-msg.py <commit-msg-file>", file=sys.stderr)
        return 1

    commit_msg_file = Path(sys.argv[1])
    message = commit_msg_file.read_text(encoding="utf-8").strip()

    try:
        if ai_credit_enabled(Path.cwd()) and _refuse_ai_credit(message):
            return 1
    except ValueError as error:
        print(f"commit-msg: {error}", file=sys.stderr)
        return 1

    if validate(message):
        print("Commit message format is valid.")
        return 0

    print(ERROR_MESSAGE, file=sys.stderr)
    description = _description_of(message)
    if description:
        bad = disallowed_description_chars(description)
        if bad:
            rendered = ", ".join(repr(char) for char in bad)
            print(
                f"\nDescription has disallowed character(s): {rendered}. "
                "Use only lowercase letters, digits, spaces, and hyphens; put version "
                "numbers, filenames, and proper-noun capitalization in the commit body.",
                file=sys.stderr,
            )
            if "." in bad:
                print(
                    "A record id goes only in the trailing (id) of the subject, for example "
                    "(basicly-x1y2.3); name other records and versions in the body.",
                    file=sys.stderr,
                )
    return 1


if __name__ == "__main__":
    sys.exit(main())
