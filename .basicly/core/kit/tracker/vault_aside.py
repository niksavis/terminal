from __future__ import annotations

import errno
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

UNWRITABLE = frozenset({
    errno.EACCES,
    errno.EDQUOT,
    errno.ENOSPC,
    errno.EPERM,
    errno.EROFS,
})
LINE = (
    "tracker: cannot store the record list ({why}); this answer is read from the log and takes "
    "longer; free some disk space or make the state folder writable"
)
_LOCK = threading.Lock()
_FOLDERS: dict[Path, tempfile.TemporaryDirectory[str]] = {}


def covers(error: OSError) -> bool:
    return error.errno in UNWRITABLE


def present(instead_of: Path, error: OSError, fill: Callable[[Path], None]) -> Path:
    with _LOCK:
        if instead_of not in _FOLDERS:
            _FOLDERS[instead_of] = tempfile.TemporaryDirectory(
                prefix="basicly-tracker-", ignore_cleanup_errors=True
            )
        folder = Path(_FOLDERS[instead_of].name)
        fill(folder)
    if sys.stderr is not None:
        print(LINE.format(why=error.strerror), file=sys.stderr, flush=True)
    return folder
