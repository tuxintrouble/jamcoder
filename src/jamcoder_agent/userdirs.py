"""The user's music folder, as the desktop names it (stdlib only; used by
the agent for the sample pack and by the IDE for recordings).

On Linux the folder may be localised: `XDG_MUSIC_DIR` in
~/.config/user-dirs.dirs says where it is (~/Musik on a German desktop).
Elsewhere, and when that file says nothing, it is ~/Music.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_LINE = re.compile(r'^\s*XDG_MUSIC_DIR\s*=\s*"?([^"\n]*)"?\s*$', re.MULTILINE)


def music_folder(environ: dict[str, str] | None = None, home: Path | None = None) -> Path | None:
    """The music folder if it exists, else None."""
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else home
    config = Path(environ.get("XDG_CONFIG_HOME") or home / ".config")
    try:
        found = _LINE.search((config / "user-dirs.dirs").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        found = None
    candidates = []
    if found:
        candidates.append(Path(found.group(1).replace("$HOME", str(home))).expanduser())
    candidates.append(home / "Music")
    for folder in candidates:
        if folder.is_dir() and folder != home:  # XDG_MUSIC_DIR="$HOME/" means none
            return folder
    return None


def jamcoder_folder(environ: dict[str, str] | None = None, home: Path | None = None) -> Path:
    """Where JamCoder keeps recordings and samples: JamCoder in the music
    folder, else ~/JamCoder."""
    home = Path.home() if home is None else home
    music = music_folder(environ, home)
    return (music if music is not None else home) / "JamCoder"
