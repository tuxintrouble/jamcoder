"""JamCoder in the start menu, for the Python it runs in (no Tk):
`jamcoder --install-starter`, `jamcoder --remove-starter`.

- Linux: jamcoder.desktop in ~/.local/share/applications (KDE is told to
  read its menu again, it keeps old entries in a cache otherwise);
- Windows: a shortcut in the start menu, to pythonw (no console window);
- macOS: ~/Applications/JamCoder.command.

The install scripts call it after the installation, from a checkout
(scripts/install.py) as from uv (install.sh, install.ps1).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
DESKTOP = "jamcoder.desktop"


def system() -> str:
    if os.name == "nt":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def quoted(path: Path | str) -> str:
    """A path as one argument of a .desktop Exec line."""
    text = str(path)
    for char in ("\\", '"', "`", "$"):
        text = text.replace(char, "\\" + char)
    return f'"{text}"'


def desktop_entry(python: Path | str, icon: Path | str = ASSETS / "icon_256.png") -> str:
    """StartupWMClass ties the window to the entry: the task bar shows its icon."""
    return "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=JamCoder",
            "GenericName=Coding audio workstation",
            "Comment=Live coding audio workstation",
            f"Exec={quoted(python)} -m jamcoder %F",
            f"Icon={icon}",
            "Terminal=false",
            "Categories=AudioVideo;Audio;Music;",
            "MimeType=text/x-python;",
            "StartupWMClass=JamCoder",
            "",
        ]
    )


def ps_quoted(path: Path | str) -> str:
    """A path in single quotes for PowerShell."""
    return "'" + str(path).replace("'", "''") + "'"


def windows_shortcut(link: Path, pythonw: Path | str, icon: Path | str, folder: Path | str) -> str:
    """The PowerShell lines that make the shortcut (the start menu shows nothing else)."""
    return (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
        f"{ps_quoted(link)}); $s.TargetPath = {ps_quoted(pythonw)}; "
        f"$s.Arguments = '-m jamcoder'; $s.WorkingDirectory = {ps_quoted(folder)}; "
        f"$s.IconLocation = {ps_quoted(icon)}; $s.Description = 'JamCoder'; $s.Save()"
    )


def mac_command(python: Path | str) -> str:
    return f'#!/bin/sh\nexec "{python}" -m jamcoder "$@"\n'


def where(kind: str, home: Path, environ: dict) -> Path:
    """The starter's file for this system."""
    if kind == "windows":
        roaming = Path(environ["APPDATA"]) if environ.get("APPDATA") else home / "AppData/Roaming"
        return roaming / "Microsoft/Windows/Start Menu/Programs/JamCoder.lnk"
    if kind == "macos":
        return home / "Applications" / "JamCoder.command"
    data = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return data / "applications" / DESKTOP


def windowed(python: Path) -> Path:
    """pythonw beside python on Windows: no console window."""
    candidate = python.with_name("pythonw.exe")
    return candidate if candidate.is_file() else python


def refresh_menu() -> None:
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        if shutil.which(tool):
            env = {"XDG_MENU_PREFIX": "plasma-", **os.environ}
            subprocess.run([tool], env=env, capture_output=True, check=False)
            return


def install(
    python: Path | None = None, kind: str | None = None, home: Path | None = None, environ=None
) -> str:
    """Write the starter; returns what was done (or why not)."""
    python = Path(python or sys.executable)
    kind = kind or system()
    home = home or Path.home()
    environ = os.environ if environ is None else environ
    path = where(kind, home, environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "windows":
        script = windows_shortcut(path, windowed(python), ASSETS / "icon.ico", home)
        done = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            check=False,
        )
        if done.returncode != 0:
            return "no start menu entry: the shortcut could not be made"
        return f"wrote {path}"
    if kind == "macos":
        path.write_text(mac_command(python), encoding="utf-8")
        path.chmod(0o755)
        return f"wrote {path}"
    path.write_text(desktop_entry(python), encoding="utf-8")
    refresh_menu()
    return f"wrote {path}"


def remove(kind: str | None = None, home: Path | None = None, environ=None) -> str:
    kind = kind or system()
    path = where(kind, home or Path.home(), os.environ if environ is None else environ)
    path.unlink(missing_ok=True)
    if kind == "linux":
        refresh_menu()
    return f"removed {path}"
