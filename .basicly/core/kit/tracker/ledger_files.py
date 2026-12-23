from __future__ import annotations

import json
from pathlib import Path

LOG_GLOB = "events-*.jsonl"
PENDING_GLOB = "pending-*.jsonl"
INITIAL_LOG_NAME = "events-0001.jsonl"
SPLITTING = {code: f"\\u{code:04x}" for code in (0x85, 0x2028, 0x2029)}


def one_line(encoded: str) -> str:
    return encoded if encoded.isascii() else encoded.translate(SPLITTING)


def lines(text: str) -> list[str]:
    return text.removesuffix("\n").split("\n") if text else []


def log_paths(directory: Path | str) -> list[Path]:
    return sorted(Path(directory).glob(LOG_GLOB))


def pending_paths(directory: Path | str) -> list[Path]:
    return sorted(Path(directory).glob(PENDING_GLOB))


def ledger_paths(directory: Path | str) -> list[Path]:
    return log_paths(directory) + pending_paths(directory)


def _bytes(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def last_line(data: bytes) -> tuple[int, bytes, bytes]:
    begin = max(data.rfind(b"\n"), data.rfind(b"\r")) + 1
    rest = data[begin:].decode("utf-8", errors="surrogateescape")
    decoder = json.JSONDecoder()
    kept = ""
    while rest := rest.lstrip():
        try:
            value, end = decoder.raw_decode(rest)
        except ValueError:
            break
        if not isinstance(value, dict) or "id" not in value:
            break
        kept += rest[:end] + "\n"
        rest = rest[end:]
    return begin, _bytes(kept), _bytes(rest)
