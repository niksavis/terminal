from __future__ import annotations

import importlib.util
import json
import os
import shlex
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {file_name} is missing from beside settings.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


templates = _load("templates.py", "basicly_tracker_kit_templates")
holders = _load("holders.py", "basicly_tracker_kit_holders")
pin = _load("pin.py", "basicly_tracker_kit_pin")
install_hook = _load("install_hook.py", "basicly_tracker_kit_install_hook")
vault_config = _load("vault_config.py", "basicly_tracker_kit_vault_config")
events = holders.events
ids = events.ids

LEDGER_FILE = "ledger file"
DEFAULT_SOURCE = "default"
FOLD_SOURCE = f"git hook {install_hook.HOOK_NAME}"
TEMPLATE_HOME = f"{templates.TEMPLATE_FILE} in the ledger"
VAULT_HOME = "the template that the migration stored in the vault"
UPDATE = "basicly-tracker init --scope project"


class SettingError(ValueError):
    pass


def _json(raw: str) -> object:

    try:
        return json.loads(raw)
    except ValueError as exc:
        raise SettingError(f"{raw!r} is not a JSON value: {exc}") from exc


_IN_TEMPLATE: dict[str, Callable[[str], object]] = {
    "mode": str,
    "prefix": ids.validate_prefix,
    "sections": _json,
    "stale_days": _json,
    "overseer_check": _json,
    "types": _json,
}

_ELSEWHERE: dict[str, tuple[str, Callable[[str], str]]] = {
    "fold_on_merge": (
        "the post-merge git hook",
        lambda value: f"{UPDATE} --fold-on-merge" if value.lower() == "true" else UPDATE,
    ),
    "holder": (
        holders.HOLDER_GIT_CONFIG,
        lambda value: f"{holders.HOLDER_GIT_CONFIG} {shlex.quote(value)}",
    ),
    "pin": (f"{pin.PIN_FILE} in the ledger", lambda _value: UPDATE),
}

NAMES = tuple(sorted({*_IN_TEMPLATE, *_ELSEWHERE, vault_config.BRIEF}))


def _repository_root(ledger: Path) -> Path | None:

    resolved = ledger.resolve()
    return next(
        (one for one in (resolved, *resolved.parents) if install_hook.git_dir(one) is not None),
        None,
    )


def _folds_on_merge(ledger: Path) -> bool:

    root = _repository_root(ledger)
    hooks = install_hook.hooks_dir(root) if root is not None else None
    hook = hooks / install_hook.HOOK_NAME if hooks is not None else None
    return hook is not None and hook.is_file() and install_hook.BEGIN in hook.read_text("utf-8")


def _template_values(template: Any) -> dict[str, object]:
    return {
        "mode": template.mode,
        "prefix": template.prefix or None,
        "sections": list(template.sections),
        "stale_days": template.stale_days,
        "overseer_check": template.overseer_check,
        "types": {kind: list(headings) for kind, headings in template.types},
    }


def _row(name: str, value: object, source: str, home: str) -> dict[str, object]:
    return {"name": name, "value": value, "source": source, "home": home}


def _home(config: Any, name: str) -> str:
    if config is None:
        return TEMPLATE_HOME
    named = {"prefix": vault_config.CONFIG_PATH, vault_config.CHECK: vault_config.SETTINGS_PATH}
    return named[name].as_posix() if name in named else VAULT_HOME


def report(
    directory: Path | str,
    *,
    start: Path,
    environ: Mapping[str, str] | None = None,
    view: Path | None = None,
) -> dict[str, object]:

    ledger = Path(directory)
    config = vault_config.load(ledger.resolve())
    held = templates.read(view or ledger)
    if config is not None:
        held = {**held, **vault_config.settings(config)}
    template = templates.parse(held, ledger / templates.TEMPLATE_FILE)
    rows = []
    for name, value in _template_values(template).items():
        home = _home(config, name)
        source = LEDGER_FILE if config is None else home
        rows.append(_row(name, value, source if name in held else DEFAULT_SOURCE, home))
    holder, source = holders.holder_and_source(start, os.environ if environ is None else environ)
    folds = _folds_on_merge(ledger)
    pinned = pin.pinned(ledger)
    root = _repository_root(ledger)
    brief = vault_config.held(root) if root is not None else {}
    rows.append(
        _row(
            vault_config.BRIEF,
            brief.get(vault_config.BRIEF) is True,
            vault_config.SETTINGS_PATH.as_posix()
            if vault_config.BRIEF in brief
            else DEFAULT_SOURCE,
            vault_config.SETTINGS_PATH.as_posix(),
        )
    )
    rows += [
        _row("holder", holder or None, source, _ELSEWHERE["holder"][0]),
        _row(
            "fold_on_merge",
            folds,
            FOLD_SOURCE if folds else DEFAULT_SOURCE,
            _ELSEWHERE["fold_on_merge"][0],
        ),
        _row("pin", pinned, LEDGER_FILE if pinned else DEFAULT_SOURCE, _ELSEWHERE["pin"][0]),
    ]
    return {"settings": sorted(rows, key=lambda row: str(row["name"]))}


def _write_beside_vault(
    config: Any, directory: Path | str, name: str, value: object
) -> dict[str, object]:
    home = _home(config, name)
    if name != vault_config.CHECK:
        raise SettingError(
            f"{name} lives in {home}, which config does not write; "
            f"run `config {directory}` to see each setting and its home"
        )
    path = config.path.parent / vault_config.SETTINGS_PATH
    templates.parse({name: value}, path)
    return _kept(path, name, value, home)


def _kept(path: Path, name: str, value: object, home: str) -> dict[str, object]:
    held = {**vault_config.held(path.parent), name: value}
    temporary = events.temporary_beside(path)
    temporary.write_text(f"{json.dumps(held, indent=2, sort_keys=True)}\n", encoding="utf-8")
    events.replace_file(temporary, path)
    return {
        "set": {"name": name, "value": value, "source": home},
        "share": f"commit {home}, so that each clone of this repository uses the setting",
    }


def _brief(directory: Path | str, raw: str) -> dict[str, object]:
    value = _json(raw)
    if not isinstance(value, bool):
        raise SettingError(f"{vault_config.BRIEF} takes true or false, not {raw!r}")
    root = _repository_root(Path(directory))
    if root is None:
        raise SettingError(
            f"{vault_config.BRIEF} lives in {vault_config.SETTINGS_PATH.as_posix()} at the "
            f"root of a git repository, and {directory} is in none; run config in a clone"
        )
    home = vault_config.SETTINGS_PATH.as_posix()
    return _kept(root / vault_config.SETTINGS_PATH, vault_config.BRIEF, value, home)


def write(directory: Path | str, name: str, raw: str) -> dict[str, object]:

    if name == vault_config.BRIEF:
        return _brief(directory, raw)
    if name in _ELSEWHERE:
        home, command = _ELSEWHERE[name]
        raise SettingError(
            f"{name} lives in {home}, which config does not write; set it with `{command(raw)}`"
        )
    decode = _IN_TEMPLATE.get(name)
    if decode is None:
        raise SettingError(f"no setting is named {name!r}; the settings are {', '.join(NAMES)}")
    value = decode(raw)
    ledger = Path(directory)
    config = vault_config.load(ledger.resolve())
    if config is not None and (name == vault_config.CHECK or not ledger.is_dir()):
        return _write_beside_vault(config, directory, name, value)
    path = ledger / templates.TEMPLATE_FILE
    with events.LedgerLock(ledger):
        updated = {**templates.read(ledger), name: value}
        templates.parse(updated, path)
        temporary = events.temporary_beside(path)
        text = json.dumps(updated, indent=2, sort_keys=True, ensure_ascii=False)
        temporary.write_text(f"{text}\n", encoding="utf-8")
        events.replace_file(temporary, path)
    return {"set": {"name": name, "value": value, "source": LEDGER_FILE}}


def create_prefix(directory: Path | str, given: str) -> str:

    config = vault_config.load(Path(directory).resolve())
    chosen = given or templates.load(directory).prefix or (config.prefix if config else "")
    if not chosen:
        ledger = Path(directory).resolve()
        name = derived_prefix((_repository_root(ledger) or ledger.parent.parent).name)
        raise SettingError(
            f"create needs an id prefix and {directory} sets none: run "
            f"`{holders.kit_cli()} config {directory} set prefix {name}`, "
            f"or pass --prefix {name}"
        )
    return chosen


FALLBACK_PREFIX = "work"
PREFIX_LENGTH = 12


def derived_prefix(name: str) -> str:
    kept = "".join(one for one in name.lower() if one.isascii() and one.isalnum())
    kept = kept.lstrip("0123456789")[:PREFIX_LENGTH]
    return kept if kept and ids.PREFIX_PATTERN.match(kept) else FALLBACK_PREFIX


def name_prefix(ledger: Path, root: Path, shown: str, runner: str, *, dry_run: bool) -> str:
    try:
        create_prefix(ledger, "")
    except SettingError:
        chosen = derived_prefix(root.name)
        if not dry_run:
            write(ledger, "prefix", chosen)
        command = runner or "basicly-tracker"
        return (
            f"tracker: the id prefix is {chosen}, from the folder name {root.name!r}; change it "
            f"with `{command} config {shown} set prefix NAME`, "
            f"or pass --prefix NAME to create\n"
        )
    return ""


def adopt_prefix(ledger: Path, found: str | None, source: str, *, dry_run: bool) -> dict[str, str]:

    if found is None:
        return {}
    held = templates.load(ledger).prefix if Path(ledger).is_dir() else None
    if held == found:
        return {}
    if held:
        return {"outcome": "kept", "ledger": held, "source": found, "from": source}
    try:
        ids.validate_prefix(found)
    except ids.IdError as exc:
        return {"outcome": "refused", "source": found, "from": source, "reason": str(exc)}
    if not dry_run:
        write(ledger, "prefix", found)
    return {"outcome": "would set" if dry_run else "set", "source": found, "from": source}


def pin_ledger(
    ledger: Path, *, dry_run: bool, stream: Any, named: tuple[Path, str, str] | None = None
) -> None:

    freeze = _load("ledger_freeze.py", "basicly_tracker_kit_ledger_freeze")
    if freeze.check(ledger) is not None:
        return
    if named is not None:
        stream.write(name_prefix(ledger, *named, dry_run=dry_run))
    pin = _load("pin.py", "basicly_tracker_kit_pin")
    if dry_run:
        stream.write(f"tracker: would pin the ledger to tracker {pin.KIT_VERSION}\n")
        return
    pin.write(ledger)
    stream.write(f"tracker: pinned the ledger to tracker {pin.KIT_VERSION}\n")
