"""Which state of its own code the agent runs (standard library only).

The agent stays in Renardo while the IDE restarts; a change to its files
reaches it only when Renardo starts again. `LOADED` is the stamp of the
files as they were when the agent came up; the IDE compares it with the
files as they are now and says when Renardo should be restarted.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def code_stamp(root: Path | None = None) -> str:
    """A short hash over every .py file of the package, their names too."""
    root = Path(root or ROOT)
    digest = hashlib.sha1()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(data)
    return digest.hexdigest()[:12]


LOADED = code_stamp()
