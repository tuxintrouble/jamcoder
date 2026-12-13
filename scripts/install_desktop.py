"""Put JamCoder into the start menu: writes jamcoder.desktop for this checkout,
links the command `jamcoder` into ~/.local/bin and tells KDE to read its menu
again (it keeps an old entry in a cache otherwise).

    .venv/bin/python scripts/install_desktop.py            # install
    .venv/bin/python scripts/install_desktop.py --remove   # take it out again

The entry starts the IDE from this folder with its venv and uses the icon in
src/jamcoder/assets/. StartupWMClass ties the running window to the entry,
so the task bar shows the icon (KDE on Wayland takes it from there).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
NAME = "jamcoder.desktop"


def target_dir() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "applications"


def command_link() -> Path:
    return Path.home() / ".local" / "bin" / "jamcoder"


def link_command(project: Path, link: Path) -> str:
    """~/.local/bin/jamcoder -> the venv's jamcoder; something else of that
    name is left alone."""
    target = project / ".venv" / "bin" / "jamcoder"
    if link.is_symlink() or not link.exists():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        return f"linked {link} -> {target}"
    return f"left {link} alone (not a link)"


def refresh_menu() -> None:
    """KDE reads .desktop files through a cache; build it again (quietly)."""
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        if shutil.which(tool):
            env = {"XDG_MENU_PREFIX": "plasma-", **os.environ}
            subprocess.run([tool], env=env, capture_output=True, check=False)
            return


def quoted(path: Path) -> str:
    """A path as one argument of an Exec line."""
    text = str(path)
    for char in ("\\", '"', "`", "$"):
        text = text.replace(char, "\\" + char)
    return f'"{text}"'


def entry(project: Path) -> str:
    python = project / ".venv" / "bin" / "python"
    icon = project / "src" / "jamcoder" / "assets" / "icon_256.png"
    return "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=JamCoder",
            "GenericName=Coding audio workstation",
            "Comment=Live coding audio workstation",
            f"Exec={quoted(python)} -m jamcoder %F",
            f"Path={project}",
            f"Icon={icon}",
            "Terminal=false",
            "Categories=AudioVideo;Audio;Music;",
            "MimeType=text/x-python;",
            "StartupWMClass=JamCoder",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--remove", action="store_true", help="delete the entry")
    args = parser.parse_args()
    path = target_dir() / NAME
    link = command_link()
    if args.remove:
        path.unlink(missing_ok=True)
        if link.is_symlink():
            link.unlink()
        refresh_menu()
        print(f"removed {path}")
        return
    if not (PROJECT / ".venv" / "bin" / "python").exists():
        sys.exit("no .venv here: create it first (see README)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(entry(PROJECT), encoding="utf-8")
    print(f"wrote {path}")
    print(link_command(PROJECT, link))
    refresh_menu()


if __name__ == "__main__":
    main()
