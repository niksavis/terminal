from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping, MutableMapping

SESSION = "BASICLY_TRACKER_SESSION"
CODEX = "CODEX_THREAD_ID"
COPILOT = "COPILOT_AGENT_SESSION_ID"
FALLBACKS = ("ORCH_SESSION_ID", CODEX, COPILOT, "CLAUDE_CODE_SESSION_ID")


def session_of(environ: Mapping[str, str], given: str | None = None) -> str:
    held = (environ.get(name, "") for name in (SESSION, *FALLBACKS))
    return given or next((one for one in held if one and not one.startswith("${")), "")


@contextlib.contextmanager
def given_session(environ: MutableMapping[str, str], given: str | None) -> Iterator[None]:
    if not given:
        yield
        return
    before = environ.get(SESSION)
    environ[SESSION] = given
    try:
        yield
    finally:
        if before is None:
            environ.pop(SESSION, None)
        else:
            environ[SESSION] = before
