from __future__ import annotations

import importlib.util
import shlex
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _load(name: str) -> Any:
    key = "basicly_tracker_kit_" + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, Path(__file__).with_name(name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError(name + ".py is missing from beside vault_join.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


vault_config = _load("vault_config")
ledger_freeze = _load("ledger_freeze")


def wanted(ledger: Path) -> Any:
    config = vault_config.load(ledger.parent.parent)
    if config is None or (config.path.parent / ledger_freeze.LEDGER).resolve() != ledger.resolve():
        return None
    if ledger.is_file() or ledger.with_name(ledger_freeze.ARCHIVE).exists():
        return None
    if ledger.is_dir() and ledger_freeze.fingerprint(ledger):
        return None
    return config


def _check_vault(config: Any) -> None:
    vault_init = _load("vault_init")
    url, allow_file = vault_init.vault_clone.vault_source(config.vault)
    with tempfile.TemporaryDirectory(prefix="basicly-vault-join-") as folder:
        try:
            found = vault_init.heads(url, allow_file, vault_init.git_runner.run, Path(folder))
        except vault_init.git_runner.GitRunnerError as exc:
            raise vault_config.ConfigError(
                f"git cannot read the vault {url} that {vault_config.CONFIG_PATH} names; "
                "check the address and your git login"
            ) from exc
    if not found:
        raise vault_config.ConfigError(
            f"the vault {url} that {vault_config.CONFIG_PATH} names is empty; remove that file, "
            f"then run vault-init --vault {url} --prefix {config.prefix} --yes"
        )


def join(ledger: Path, *, dry_run: bool) -> str:
    config = wanted(ledger)
    if config is None:
        return ""
    ledger_freeze.source_path(ledger)
    _check_vault(config)
    if dry_run:
        return f"would connect this project to its vault with the prefix {config.prefix}"
    ledger_freeze.freeze(ledger, config.vault, config.prefix, {})
    return f"connected this project to its vault with the prefix {config.prefix}"


def source(root: Path | None, prefix: str, url: str) -> Path | None:
    if not prefix:
        return None
    vault_config.text(url, prefix)
    if root is None:
        raise ValueError("vault-init --prefix needs a Git checkout; run it from the base project")
    metadata = _load("git_layout").git_dir(root)
    if metadata is None or not (metadata / "HEAD").is_file():
        raise ValueError("vault-init --prefix needs a valid Git checkout")
    if (metadata / "commondir").is_file():
        raise ValueError("vault-init --prefix must run from the base checkout, not a worktree")
    git_runner = _load("git_runner")
    try:
        actual = git_runner.run(["rev-parse", "--show-toplevel"], root).strip()
    except git_runner.GitRunnerError:
        raise ValueError("vault-init --prefix needs a valid Git checkout") from None
    if Path(actual).resolve() != root.resolve():
        raise ValueError("vault-init --prefix must run in its own base Git checkout")
    ledger = root / ledger_freeze.LEDGER
    ledger_freeze.source_path(ledger)
    if vault_config.load(root) is not None:
        raise ValueError(
            "the project already names a vault; use status instead of vault-init --prefix"
        )
    if ledger.with_name(ledger_freeze.ARCHIVE).exists():
        raise ValueError("a ledger archive already exists; finish its interrupted migration first")
    if ledger_freeze.fingerprint(ledger):
        raise ValueError(
            "the local ledger holds history or a template; initialize the vault without "
            "--prefix, then use migrate --to-vault and migrate --to-vault --freeze"
        )
    return ledger


def _is_vault(clone: Any, vault_init: Any) -> bool:
    shapes = vault_init.vault_clone.vault_shapes
    chain = shapes.first_parent_chain(clone.bare, vault_init.vault_clone.HEAD_REF)
    return bool(chain) and shapes.classify(clone.bare, chain[0]).valid


def _refusal(clone: Any, prefix: str, held: list[str], vault_init: Any) -> str:
    if not _is_vault(clone, vault_init):
        return (
            f"{clone.url} has commits and is not a tracker vault; "
            "name an existing vault or an empty repository"
        )
    if prefix in held:
        return (
            f"the vault already holds the project {prefix}; for another repository choose a new "
            f"prefix, and for a second clone of the {prefix} repository commit and push "
            f"{vault_config.CONFIG_PATH} and .basicly in the first clone, then run `git pull` here"
        )
    return ""


def attach(
    ledger: Path | None,
    clone: Any,
    prefix: str,
    *,
    confirmed: bool,
    clock: Callable[[], float],
) -> dict[str, object]:
    vault_init = _load("vault_init")
    try:
        vault_init.vault_clone.fetch(clone, clock=clock)
    except vault_init.git_runner.GitRunnerError:
        return {
            "exit": vault_init.FIX,
            "vault": clone.url,
            "fix": f"git cannot read {clone.url}; check the address and your git login",
        }
    events = vault_init.vault_clone.valid_events(clone)
    held = sorted({str(event["record"]).partition("-")[0] for event in events if "record" in event})
    refused = _refusal(clone, prefix, held, vault_init)
    if refused:
        return {
            "exit": vault_init.REFUSED,
            "vault": clone.url,
            "attached": False,
            "refused": refused,
        }
    shown: dict[str, object] = {
        "vault": clone.url,
        "joins": "joins an existing vault",
        "prefixes": held,
        "prefix": prefix,
    }
    if not confirmed or ledger is None:
        again = shlex.join(["vault-init", "--vault", clone.url, "--prefix", prefix, "--yes"])
        return {**shown, "attached": False, "next": again}
    ledger_freeze.freeze(ledger, clone.url, prefix, {})
    return {**shown, "attached": True, "config": str(vault_config.CONFIG_PATH)}
