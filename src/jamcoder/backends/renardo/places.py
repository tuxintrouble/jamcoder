"""Where Renardo's starter usually is, when it is not on the PATH.

Standard library only: scripts/install.py loads this file before anything is
installed. The PATH often misses it: pipx adds its folder only for shells
started after the installation, and Python from python.org leaves its
Scripts folder out unless "Add to PATH" was ticked.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def _versions(folder: Path, pattern: str) -> list[Path]:
    """Folders like Python313, newest first."""
    try:
        return sorted(folder.glob(pattern), reverse=True) if folder.is_dir() else []
    except OSError:
        return []


def renardo_places(home: Path, windows: bool, environ=None) -> list[Path]:
    environ = os.environ if environ is None else environ
    if windows:
        return _windows_places(home, environ)
    name = "renardo"
    places = []
    if environ.get("PIPX_BIN_DIR"):
        places.append(Path(environ["PIPX_BIN_DIR"]) / name)
    places.append(home / ".local" / "bin" / name)  # pipx, uv, pip --user
    if environ.get("PIPX_HOME"):
        places.append(Path(environ["PIPX_HOME"]) / "venvs" / "renardo" / "bin" / name)
    places.append(home / ".local" / "share" / "pipx" / "venvs" / "renardo" / "bin" / name)
    macos = _versions(home / "Library" / "Python", "3.*")  # pip --user on macOS
    places += [version / "bin" / name for version in macos]
    places += [Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name]
    return places


def _windows_places(home: Path, environ) -> list[Path]:
    name = "renardo.exe"
    places = []
    if environ.get("PIPX_BIN_DIR"):
        places.append(Path(environ["PIPX_BIN_DIR"]) / name)
    places.append(home / ".local" / "bin" / name)  # pipx, uv tool
    if environ.get("PIPX_HOME"):
        places.append(Path(environ["PIPX_HOME"]) / "venvs" / "renardo" / "Scripts" / name)
    local = Path(environ["LOCALAPPDATA"]) if environ.get("LOCALAPPDATA") else None
    if local:  # pipx from 1.3 on keeps its venvs here
        places.append(local / "pipx" / "pipx" / "venvs" / "renardo" / "Scripts" / name)
    places.append(home / "pipx" / "venvs" / "renardo" / "Scripts" / name)  # older pipx
    pythons = []  # folders like Python313 whose Scripts may hold it
    if environ.get("APPDATA"):  # pip install --user renardo
        pythons += _versions(Path(environ["APPDATA"]) / "Python", "Python3*")
    if local:
        # pip install renardo, into Python from python.org
        pythons += _versions(local / "Programs" / "Python", "Python3*")
        # the Python install manager (py install): Python\pythoncore-3.15-64
        pythons += _versions(local / "Python", "pythoncore-3*")
        # Python from the Microsoft Store
        for package in _versions(local / "Packages", "PythonSoftwareFoundation.Python.3*"):
            pythons += _versions(package / "LocalCache" / "local-packages", "Python3*")
    for root in (environ.get("ProgramFiles"), environ.get("SystemDrive", "C:") + "\\"):
        if root:  # Python installed for all users
            pythons += _versions(Path(root), "Python3*")
    return places + [python / "Scripts" / name for python in pythons]


def find_renardo(windows: bool | None = None, environ=None) -> str | None:
    """The PATH first, then the usual places."""
    found = shutil.which("renardo")
    if found:
        return found
    windows = os.name == "nt" if windows is None else windows
    for candidate in renardo_places(Path.home(), windows, environ):
        if candidate.is_file():
            return str(candidate)
    return None
