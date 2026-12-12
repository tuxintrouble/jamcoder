"""Show a file in the system's file manager: its folder opens, with the file
selected where the system can do that. `commands` is the choice, without
running anything."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

SECONDS = 5.0  # a file manager that does not answer by then is not there

SHOW_ITEMS = [  # the freedesktop file manager interface: Dolphin, Nautilus, Nemo, Thunar …
    "dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
    "--type=method_call", "/org/freedesktop/FileManager1",
    "org.freedesktop.FileManager1.ShowItems",
]  # fmt: skip


def target(path: str) -> tuple[Path, Path] | None:
    """(the file or folder to show, the folder to open); None if neither is there."""
    if not path:
        return None
    item = Path(path).expanduser()
    if item.is_dir():
        return item, item
    if item.parent.is_dir():
        return item, item.parent
    return None


def commands(path: str, platform: str = sys.platform, which=shutil.which) -> list[list[str]]:
    """The commands to try in order; the first that works is enough."""
    found = target(path)
    if found is None:
        return []
    item, folder = found
    if platform == "win32":
        return [["explorer", f"/select,{item}"] if item != folder else ["explorer", str(folder)]]
    if platform == "darwin":
        return [["open", "-R", str(item)] if item != folder else ["open", str(folder)]]
    out = []
    if which("dbus-send"):
        out.append([*SHOW_ITEMS, f"array:string:{item.as_uri()}", "string:"])
    openers = (["xdg-open"], ["gio", "open"])
    out.extend([*opener, str(folder)] for opener in openers if which(opener[0]))
    return out


def show(path: str, failed: Callable[[str], None] | None = None) -> bool:
    """Open the file manager at `path`, in a thread (a file manager may take
    its time). False if there is nothing to show or no way to show it."""
    tries = commands(path)
    if not tries:
        return False

    def run() -> None:
        problem = ""
        for argv in tries:
            try:
                if argv[0] in ("explorer", "open"):
                    # explorer answers 1 even when it worked: start it and trust it
                    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                done = subprocess.run(argv, capture_output=True, timeout=SECONDS)
                if done.returncode == 0:
                    return
                problem = (done.stderr or b"").decode(errors="replace").strip()
            except (OSError, subprocess.TimeoutExpired) as exc:
                problem = str(exc)
        if failed is not None:
            failed(problem.splitlines()[-1] if problem else "no file manager found")

    threading.Thread(target=run, name="reveal", daemon=True).start()
    return True


def open_commands(path: str, platform: str = sys.platform, which=shutil.which) -> list[list[str]]:
    """The commands that open a file in the program the system has for it."""
    if not path or not Path(path).expanduser().is_file():
        return []
    item = str(Path(path).expanduser())
    if platform == "win32":
        return [["cmd", "/c", "start", "", item]]
    if platform == "darwin":
        return [["open", item]]
    return [[*o, item] for o in (["xdg-open"], ["gio", "open"]) if which(o[0])]


def open_file(path: str, failed: Callable[[str], None] | None = None) -> bool:
    """Open a file in its program, in a thread. False if it cannot be opened."""
    tries = open_commands(path)
    if not tries:
        return False

    def run() -> None:
        problem = ""
        for argv in tries:
            try:
                if argv[0] in ("cmd", "open"):
                    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                done = subprocess.run(argv, capture_output=True, timeout=SECONDS)
                if done.returncode == 0:
                    return
                problem = (done.stderr or b"").decode(errors="replace").strip()
            except (OSError, subprocess.TimeoutExpired) as exc:
                problem = str(exc)
        if failed is not None:
            failed(problem.splitlines()[-1] if problem else "no program for it")

    threading.Thread(target=run, name="open-file", daemon=True).start()
    return True
