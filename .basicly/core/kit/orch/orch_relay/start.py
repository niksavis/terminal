from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from orch_lessons.log import RefusedError
from orch_state import overseer, store

VENDORS = ("claude", "copilot", "codex")
ROLE_FILES = Path(".agents/roles")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
SESSION_ENV = "BASICLY_TRACKER_SESSION"
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
ADAPTER = Path("bin") / "session"
WORKER = "worker"
ORCHESTRATOR = "orchestrator"
IDENTITY_VENDORS = ("claude",)
NO_IDENTITY = (
    "orch start refuses --role overseer for --vendor {vendor}: no-identity-source. The "
    "Overseer seat needs the session id of a vendor SessionStart hook, confirmed with "
    "interface-facts for {vendor}; start it with --vendor claude"
)
ADAPTER_VENDORS = ("claude", "codex")
PRINTED = (
    "printed, not started: orch start starts only --role worker, through the session "
    "adapter; run the command below to start a {vendor} session with role {role}"
)


@dataclass(frozen=True)
class Plan:
    argv: list[str]
    run: bool
    note: str
    env: dict[str, str] = field(default_factory=dict[str, str])


def _name(name: str) -> None:
    if CONTROL.search(name) or not name.strip():
        raise RefusedError(
            "orch start refuses --name: give a non-empty name with no control characters"
        )


def session_env(name: str) -> dict[str, str]:
    return {SESSION_ENV: name} if SAFE_NAME.fullmatch(name) else {}


def launch(vendor: str, role: str, name: str, repo: Path) -> list[str]:
    _name(name)
    if vendor == "claude":
        return ["claude", "--agent", role, "-n", name]
    if vendor == "copilot":
        return ["copilot", "--agent", role]
    if vendor == "codex":
        role_file = repo / ROLE_FILES / f"{role}.md"
        if not role_file.is_file():
            raise RefusedError(
                f"{ROLE_FILES / (role + '.md')} is missing in {repo}; turn on the "
                "orchestration feature of basicly and run basicly install"
            )
        text = role_file.read_text(encoding="utf-8")
        return ["codex", "-c", f"developer_instructions={json.dumps(text)}"]
    raise RefusedError(f"orch start refuses vendor {vendor!r}; use one of: {', '.join(VENDORS)}")


@dataclass(frozen=True)
class Request:
    vendor: str
    role: str
    name: str
    folder: Path | None = None
    prompt: str | None = None


def _worker(ask: Request, store_root: Path | None) -> Plan:
    _name(ask.name)
    if not SAFE_NAME.fullmatch(ask.name):
        raise RefusedError(
            f"orch start refuses --name {ask.name!r} for a worker: the name becomes "
            f"{SESSION_ENV}, which owns the worker's lanes; use letters, digits, '.', '_' "
            "and '-', starting with a letter or digit, at most 128 characters"
        )
    adapter = store_root / ADAPTER if store_root is not None else Path(".orchestrator") / ADAPTER
    usage = f"{adapter} start NAME --dir DIR [--codex] [--prompt FILE]"
    if store_root is None or not adapter.is_file():
        raise RefusedError(
            f"orch start refuses --role worker: no session adapter at {adapter}. "
            f"A worker starts only through the session adapter: {usage}"
        )
    if ask.folder is None:
        raise RefusedError(
            "orch start refuses --role worker without --dir: name the folder the worker "
            f"works in, as in {usage}"
        )
    if ask.vendor not in ADAPTER_VENDORS:
        raise RefusedError(
            f"orch start refuses --vendor {ask.vendor} for a worker: the session adapter "
            f"starts {' and '.join(ADAPTER_VENDORS)} only"
        )
    argv = [str(adapter), "start", ask.name, "--dir", str(ask.folder)]
    argv += ["--codex"] if ask.vendor == "codex" else []
    argv += ["--prompt", ask.prompt] if ask.prompt else []
    return Plan(argv, True, "", session_env(ask.name))


def _overseer(ask: Request, store_root: Path | None) -> Plan:
    if ask.vendor not in IDENTITY_VENDORS:
        raise RefusedError(NO_IDENTITY.format(vendor=ask.vendor))
    if store_root is None:
        raise RefusedError(
            "orch start refuses --role overseer: no orchestrator store; run it in the workspace"
        )
    held = overseer.seat(store_root)
    if overseer.live(held, store.utc_now(), store.alive, store.host()):
        raise RefusedError(
            f"orch start refuses --role overseer: Overseer {str(held.get('session'))[:8]} "
            "holds the seat. Run: orch overseer check"
        )
    model = overseer.rules_value(store_root, "model")
    if not model:
        raise RefusedError(
            f"orch start refuses --role overseer: {overseer.RULES} has no model in its "
            "front matter; add a line such as model: opus"
        )
    argv = ["claude", "--agent", overseer.ROLE, "-n", overseer.OVERSEER, "--model", model]
    note = PRINTED.format(vendor=ask.vendor, role=ask.role)
    return Plan(argv, False, note, session_env(overseer.OVERSEER))


def plan(ask: Request, repo: Path, store_root: Path | None, live: list[str]) -> Plan:
    if ask.role.strip().casefold() == overseer.ROLE:
        return _overseer(ask, store_root)
    if ask.role.strip().casefold() == ORCHESTRATOR and live:
        shown = ", ".join(session[:8] for session in live)
        raise RefusedError(
            f"orch start refuses --role {ORCHESTRATOR}: a live Orchestrator session holds "
            f"that role ({shown}); send the request to it instead of starting a second one"
        )
    if ask.role.strip() == WORKER:
        return _worker(ask, store_root)
    argv = launch(ask.vendor, ask.role, ask.name, repo)
    note = PRINTED.format(vendor=ask.vendor, role=ask.role)
    return Plan(argv, False, note, session_env(ask.name))
