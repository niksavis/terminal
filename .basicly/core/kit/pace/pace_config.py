from __future__ import annotations

import json
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, fields
from pathlib import Path

from pace_settings import Settings

FILE_ENV = "BASICLY_PACE_CONFIG"
NAME = "pace.toml"


class ConfigError(Exception):
    pass


def place(
    environ: Mapping[str, str], platform: str = sys.platform, home: Path | None = None
) -> Path:
    named = environ.get(FILE_ENV, "").strip()
    if named:
        return Path(named)
    root = home if home is not None else Path.home()
    if platform == "win32":
        roaming = environ.get("APPDATA", "").strip()
        base = Path(roaming) if roaming else root / "AppData" / "Roaming"
    else:
        given = environ.get("XDG_CONFIG_HOME", "").strip()
        base = Path(given) if given and Path(given).is_absolute() else root / ".config"
    return base / "basicly" / NAME


def load(target: Path, *, named: bool) -> Settings:
    try:
        found = tomllib.loads(target.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if named:
            raise ConfigError(f"{FILE_ENV} names {target}, and no file is there") from None
        return Settings()
    except OSError as error:
        raise ConfigError(f"cannot read {target}: {error.strerror}") from None
    except (ValueError, RecursionError) as error:
        raise ConfigError(f"{target} is not valid TOML: {error}") from None
    known = [field.name for field in fields(Settings)]
    wrong = [name for name in found if name not in known]
    if wrong:
        raise ConfigError(f"{target}: unknown setting {wrong[0]}; known: {', '.join(known)}")
    try:
        return Settings(**found)
    except ValueError as error:
        raise ConfigError(f"{target}: {error}") from None


def read(environ: Mapping[str, str]) -> Settings:
    return load(place(environ), named=bool(environ.get(FILE_ENV, "").strip()))


def text(settings: Settings, target: Path) -> str:
    state = "read from" if target.is_file() else "defaults; no file at"
    lines = [f"{name} = {json.dumps(value)}" for name, value in asdict(settings).items()]
    return "\n".join([f"# {state} {target}", *lines]) + "\n"
