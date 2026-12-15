"""Where the IDE keeps its files, after the XDG base directory rules.

The folder name is in one place, so a rename moves all of them together."""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR = "jamcoder"
OLD_APP_DIR = "renardo-ide"  # the name until 2026-12-07; moved on first use
_XDG = {
    "config": ("XDG_CONFIG_HOME", (".config",)),
    "state": ("XDG_STATE_HOME", (".local", "state")),
    "cache": ("XDG_CACHE_HOME", (".cache",)),
}


def user_dir(kind: str) -> Path:
    """~/.config/jamcoder, ~/.local/state/jamcoder or ~/.cache/jamcoder.
    A folder of the old name (renardo-ide) is renamed on first use."""
    variable, default = _XDG[kind]
    base = Path(os.environ.get(variable) or str(Path.home().joinpath(*default)))
    folder, old = base / APP_DIR, base / OLD_APP_DIR
    if not folder.exists() and old.is_dir():  # settings, backups and cache move along
        try:
            old.rename(folder)
        except OSError:
            return old  # cannot move it (another disk, rights): keep using it
    return folder


def synth_dir() -> Path:
    """Synths of one's own (.scd), loaded each time the engine starts."""
    return user_dir("config") / "synths"
