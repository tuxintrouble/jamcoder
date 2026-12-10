"""Where helper programs such as ffmpeg usually are, when the PATH misses them.

Standard library only: scripts/install.py loads this file before anything is
installed. The PATH often misses them: winget, scoop and Chocolatey add their
folders only for programs started after the installation, and a program
started from the macOS Finder does not see Homebrew's folder.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def _glob(folder: Path, pattern: str) -> list[Path]:
    try:
        return sorted(folder.glob(pattern), reverse=True) if folder.is_dir() else []
    except OSError:
        return []


def ffmpeg_places(home: Path, kind: str, environ=None) -> list[Path]:
    """`kind`: "windows", "macos" or "linux"."""
    environ = os.environ if environ is None else environ
    if kind == "windows":
        name = "ffmpeg.exe"
        places = []
        if environ.get("LOCALAPPDATA"):
            winget = Path(environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet"
            places.append(winget / "Links" / name)
            places += _glob(winget / "Packages", f"*FFmpeg*/*/bin/{name}")
        places.append(home / "scoop" / "shims" / name)
        if environ.get("ProgramData"):
            places.append(Path(environ["ProgramData"]) / "chocolatey" / "bin" / name)
        if environ.get("ProgramFiles"):
            places.append(Path(environ["ProgramFiles"]) / "ffmpeg" / "bin" / name)
        places.append(Path(environ.get("SystemDrive", "C:") + "\\") / "ffmpeg" / "bin" / name)
        return places
    folders = [home / ".local" / "bin"]
    if kind == "macos":  # Homebrew on Apple and on Intel, MacPorts
        folders += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/opt/local/bin")]
    else:
        folders += [Path("/usr/local/bin"), Path("/snap/bin")]
    return [folder / "ffmpeg" for folder in folders]


def system() -> str:
    if os.name == "nt":
        return "windows"
    import sys

    return "macos" if sys.platform == "darwin" else "linux"


def find_ffmpeg(kind: str | None = None, environ=None) -> str | None:
    """The PATH first, then the usual places."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in ffmpeg_places(Path.home(), kind or system(), environ):
        if candidate.is_file():
            return str(candidate)
    return None


def beside(program: str, name: str) -> str:
    """ffprobe next to ffmpeg, with the same ending (.exe on Windows)."""
    path = Path(program)
    return str(path.with_name(name + path.suffix))
