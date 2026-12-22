from __future__ import annotations

import shlex
import sys

HOSTS = ("claude", "codex")
NEEDED = (3, 14)

if sys.version_info < NEEDED:
    sys.exit(
        "basicly-pace needs Python 3.14 or later, and this is Python "
        f"{sys.version_info[0]}.{sys.version_info[1]}. "
        f"Run: uv run --no-project --python '>=3.14' python {shlex.join(sys.argv)}"
    )
