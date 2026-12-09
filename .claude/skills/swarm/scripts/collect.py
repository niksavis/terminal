from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
JSON_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)


def ends_with_json(text: str) -> bool:
    blocks = JSON_BLOCK.findall(text)
    if not blocks:
        return False
    try:
        return isinstance(json.loads(blocks[-1]), dict)
    except json.JSONDecodeError:
        return False


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        str(block.get("text", ""))
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def last_reply(output: Path) -> str:
    reply = ""
    for line in output.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        if isinstance(message, dict) and message.get("role") == "assistant":
            text = _text(message.get("content"))
            if text.strip():
                reply = text
    return reply


def collect(lens: str, directory: Path, output: Path, *, replace: bool = False) -> int:
    if not NAME.match(lens):
        raise SystemExit(f"collect: lens {lens!r} must be lowercase letters, digits and hyphens")
    if not output.is_file():
        raise SystemExit(
            f"collect: no output file at {output}; "
            "pass the file that the agent's completion notice names"
        )
    reply = last_reply(output)
    if not reply.strip():
        raise SystemExit(
            f"collect: {output} holds no reply text; the agent has not returned, "
            f"so {lens}.md stays unwritten"
        )
    target = directory / f"{lens}.md"
    if not replace and target.is_file() and ends_with_json(target.read_text(encoding="utf-8")):
        print(
            f"kept {target}: the agent wrote it; pass --replace to overwrite it with the chat reply"
        )
        return 0
    if target.exists() and not replace:
        raise SystemExit(f"collect: {target} exists; pass --replace for the one rerun of this lens")
    directory.mkdir(parents=True, exist_ok=True)
    target.write_text(reply.rstrip("\n") + "\n", encoding="utf-8")
    print(f"wrote {target}; run swarm.py check once every lens is collected")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="collect.py")
    parser.add_argument("--lens", required=True)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args(argv)
    return collect(args.lens, args.dir, args.output, replace=args.replace)


if __name__ == "__main__":
    sys.exit(main())
