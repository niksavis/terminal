from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess  # nosec B404
import sys
import traceback
from pathlib import Path
from types import ModuleType
from typing import Any

HOOKS = Path(__file__).resolve().parent
CORE_KEYS = ("core.worktree", "core.bare")
SNAPSHOT_STAGES = ("pre-commit", "pre-push")
RUNNING = "BASICLY_RUNNING_HOOKS"
type Published = tuple[ModuleType, Any]


def project_root() -> Path:
    for root in HOOKS.parents:
        if (root / ".git").exists():
            return root
    raise ValueError("hook runtime is outside a Git checkout")


def clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def _git_text(arguments: list[str], cwd: Path, *, check: bool) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603 B607
        ["git", *arguments],
        cwd=cwd,
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=check,
    )


def common_config(root: Path) -> Path:
    found = _git_text(["rev-parse", "--path-format=absolute", "--git-common-dir"], root, check=True)
    return Path(found.stdout.strip()) / "config"


def core_settings(config: Path) -> dict[str, str]:
    values = {}
    for key in CORE_KEYS:
        read = _git_text(
            ["config", "--file", str(config), "--get", key], Path(config.anchor), check=False
        )
        if read.returncode == 0:
            values[key] = read.stdout.strip()
    return values


def changed_core(stage: str, config: Path, before: dict[str, str]) -> int:
    after = core_settings(config)
    changed = [key for key in CORE_KEYS if before.get(key) != after.get(key)]
    for key in changed:
        old = before.get(key)
        repair = (
            f"git config --file {config} --unset {key}"
            if old is None
            else f"git config --file {config} {key} {old}"
        )
        print(
            f"basicly hook: the {stage} hook run changed {key} in {config} to "
            f"{after.get(key)!r}; a job ran git with the hook's GIT_ variables. "
            f"Repair it with: {repair}",
            file=sys.stderr,
        )
    return 1 if changed else 0


def adds_commits(root: Path, refs: str) -> bool:
    if not refs.strip():
        return True
    for line in refs.splitlines():
        parts = line.split()
        if len(parts) != 4:
            return True
        local, remote = parts[1], parts[3]
        if set(local) == {"0"} or local == remote:
            continue
        found = _git_text(
            ["rev-list", "--max-count=1", local, "--not", "--remotes"], root, check=False
        )
        if found.returncode != 0 or found.stdout.strip():
            return True
    return False


def run_foreign_hook(root: Path, stage: str, arguments: list[str], raw: bytes | None) -> int:
    foreign = os.environ.get("BASICLY_FOREIGN_HOOK")
    if not foreign:
        return 0
    folder = subprocess.run(  # nosec B603 B607
        ["git", "rev-parse", "--absolute-git-dir"], cwd=root, capture_output=True, check=False
    ).stdout
    checkout = hashlib.sha256(os.fsencode(root.resolve()) + b"\0" + folder).hexdigest()
    here = f"checks-{stage}-{checkout}"
    running = os.environ.get(RUNNING, "")
    if here in running.split():
        return 0
    env = os.environ | {
        "BASICLY_FOREIGN_HOOK": "",
        RUNNING: f"{running} {here}",
        "LEFTHOOK_NO_AUTO_INSTALL": "1",
        "BASICLY_HOOK_ARGS": json.dumps(arguments),
        **({"BASICLY_PUSH_REFS": raw.decode("utf-8", "replace")} if raw else {}),
    }
    env.pop("PRE_COMMIT_RUNNING_LEGACY", None)
    command = [foreign, *arguments]
    if os.name == "nt":
        command = ["sh", "-c", 'exec "$@"', "basicly-foreign-hook", *command]
    sys.stdout.flush()
    sys.stderr.flush()
    return subprocess.run(  # nosec B603
        command, cwd=root, input=raw, env=env, check=False
    ).returncode


def _module(path: Path, name: str, *, register: bool) -> ModuleType | None:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None or not path.is_file():
        return None
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _orch_state_note(root: Path, writer: str, **fields: object) -> None:
    source = HOOKS.parent / "kit" / "orch" / "orch_state" / "note.py"
    try:
        module = _module(source, "basicly_orch_note", register=False)
        if module is not None:
            getattr(module, writer)(root, os.environ, **fields)
    except OSError, ValueError, ImportError, AttributeError:
        return


def orch_note(root: Path, **fields: object) -> None:
    _orch_state_note(root, "note", **fields)


def orch_refuse(root: Path, source: str) -> None:
    _orch_state_note(root, "refuse", source=source)


def snapshot(
    stage: str, root: Path, directory: Path, env: dict[str, str]
) -> tuple[Published | None, Path]:
    if stage not in SNAPSHOT_STAGES:
        return None, root
    module = _module(HOOKS / "staged-snapshot.py", "basicly_staged-snapshot", register=True)
    if module is None:
        raise ValueError("hook runtime is missing; run basicly hooks-build")
    pushed = module.pushed_commit(env.get("BASICLY_PUSH_REFS", "")) if stage == "pre-push" else None
    if stage == "pre-push" and not pushed:
        return None, root
    state = module.prepare(root, directory, pushed)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    env.update(module.job_env(state, stage))
    return ((module, state) if stage == "pre-commit" else None), state.tree


def with_project_venv(run_root: Path, env: dict[str, str]) -> dict[str, str]:
    active = env.get("VIRTUAL_ENV", "")
    found = [Path(active)] if active else []
    found += [folder / ".venv" for folder in (run_root, *run_root.parents)]
    venv = next((path for path in found if (path / "pyvenv.cfg").is_file()), None)
    if venv is None:
        return env
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    path = env.get("PATH", "")
    if path.split(os.pathsep)[0] != str(scripts):
        path = os.pathsep.join(part for part in (str(scripts), path) if part)
    return {**env, "VIRTUAL_ENV": str(venv), "PATH": path}


def described(exc: BaseException) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    own = [frame for frame in frames if Path(frame.filename).resolve().parent == HOOKS] or frames
    place = f" at {Path(own[-1].filename).name}:{own[-1].lineno}" if own else ""
    text = str(exc)
    for private in (str(Path.cwd()), str(Path.home())):
        text = text.replace(private, ".")
    return f"{type(exc).__name__}: {text}{place}" if text else f"{type(exc).__name__}{place}"
