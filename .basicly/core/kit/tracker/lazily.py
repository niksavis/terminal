from __future__ import annotations

import importlib.util
import sys
import threading
import types
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_LOCK = threading.RLock()
_FILLING: set[int] = set()


class _Later(types.ModuleType):
    def __getattribute__(self, name: str) -> Any:
        with _LOCK:
            _fill(self)
        return types.ModuleType.__getattribute__(self, name)


def _fill(module: types.ModuleType) -> None:
    if type(module) is not _Later or id(module) in _FILLING:
        return
    _FILLING.add(id(module))
    try:
        spec = types.ModuleType.__getattribute__(module, "__spec__")
        spec.loader.exec_module(module)
        object.__setattr__(module, "__class__", types.ModuleType)
    finally:
        _FILLING.discard(id(module))


def later(name: str) -> Any:

    key = "basicly_tracker_kit_" + name
    cached = sys.modules.get(key)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(key, _HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError(f"tracker lacks {name}.py")
    module = importlib.util.module_from_spec(spec)
    module.__class__ = _Later
    sys.modules[key] = module
    return module
