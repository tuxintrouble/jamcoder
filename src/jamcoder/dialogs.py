"""File and colour dialogs of the desktop (kdialog on KDE, zenity elsewhere)
instead of Tk's own, which look dated on Linux and are awkward to use.

Without such a tool, or if it fails, the Tk dialog opens as before. Set
JAMCODER_DIALOGS=tk to always get the Tk ones.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import colorchooser, filedialog

Filetypes = list[tuple[str, str]]  # [("Python", "*.py"), ("All files", "*")]
POLL_S = 0.02


def tool(environ=None, which=shutil.which) -> str | None:
    """The dialog program to use, the desktop's own first."""
    environ = os.environ if environ is None else environ
    wanted = environ.get("JAMCODER_DIALOGS") or environ.get("RENARDO_IDE_DIALOGS", "")
    if wanted.lower() == "tk":
        return None
    if not (environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY")):
        return None
    kde = "kde" in environ.get("XDG_CURRENT_DESKTOP", "").lower()
    for name in ("kdialog", "zenity") if kde else ("zenity", "kdialog"):
        if which(name):
            return name
    return None


def file_command(
    program: str,
    kind: str,  # "open" or "save"
    start: str,
    filetypes: Filetypes = (),
    title: str = "",
    multiple: bool = False,
) -> list[str]:
    """The command line for a file dialog; it prints one path a line."""
    if program == "kdialog":
        argv = ["kdialog", "--getsavefilename" if kind == "save" else "--getopenfilename", start]
        if filetypes:
            argv.append("\n".join(f"{pattern}|{label} ({pattern})" for label, pattern in filetypes))
        if multiple:
            argv += ["--multiple", "--separate-output"]
        return argv + (["--title", title] if title else [])
    argv = ["zenity", "--file-selection", f"--filename={start}"]
    if kind == "save":
        argv += ["--save", "--confirm-overwrite"]
    if multiple:
        argv += ["--multiple", "--separator=\n"]
    for label, pattern in filetypes:
        argv.append(f"--file-filter={label} | {pattern}")
    return argv + ([f"--title={title}"] if title else [])


def directory_command(program: str, start: str, title: str = "") -> list[str]:
    if program == "kdialog":
        return ["kdialog", "--getexistingdirectory", start] + (["--title", title] if title else [])
    argv = ["zenity", "--file-selection", "--directory", f"--filename={start}"]
    return argv + ([f"--title={title}"] if title else [])


def colour_command(program: str, initial: str = "") -> list[str]:
    if program == "kdialog":
        return ["kdialog", "--getcolor"] + (["--default", initial] if initial else [])
    return ["zenity", "--color-selection"] + ([f"--color={initial}"] if initial else [])


def parse_colour(output: str) -> str | None:
    """'#33ff66', '#3333ffff6666' or 'rgb(51,255,102)' -> '#33ff66'."""
    output = output.strip()
    found = re.fullmatch(r"#([0-9a-fA-F]{6})", output)
    if found:
        return output.lower()
    found = re.fullmatch(r"#([0-9a-fA-F]{4})([0-9a-fA-F]{4})([0-9a-fA-F]{4})", output)
    if found:
        return "#" + "".join(part[:2] for part in found.groups()).lower()
    found = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)[^)]*\)", output)
    if found:
        return "#" + "".join(f"{min(255, int(part)):02x}" for part in found.groups())
    return None


def start_path(directory, name: str = "") -> str:
    """Where the dialog opens: a folder ends with a slash, so that the
    programs do not take its last part for a file name."""
    directory = str(directory or Path.cwd())
    return os.path.join(directory, name) if name else directory.rstrip("/") + "/"


def with_extension(path: str, extension: str) -> str:
    return path + extension if extension and not Path(path).suffix else path


_running: list[subprocess.Popen] = []  # the dialog open now: never two at once


def _keyboard(parent: tk.Misc) -> str:
    """Path name of what has the keyboard, or had it last in this window."""
    try:
        call = parent.tk.call
        return str(call("focus")) or str(call("focus", "-lastfor", str(parent)))
    except tk.TclError:
        return ""


def _give_back(parent: tk.Misc, name: str) -> None:
    """The keyboard to the widget `name`, or to the window if that is gone.
    Forced: Tk took it for the shield, and a plain `focus` would not bring
    it back from the desktop's dialog."""
    for target in (name, str(parent)):
        try:
            if target:
                parent.tk.call("focus", "-force", target)
                return
        except tk.TclError:
            pass  # gone meanwhile


def run(parent: tk.Misc, argv: list[str]) -> str | None:
    """Run a dialog program and return what it printed; "" if cancelled,
    None if it could not run. The window keeps drawing meanwhile but takes
    no input, as with a modal dialog. A dialog that hangs before it shows
    (KDE's waits for every place in its side bar, a network folder that
    does not answer too): Escape gives it up, and Tk's own comes instead.
    While one is open, a second one is not started ("")."""
    if _running:
        return ""
    try:
        process = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
    except OSError:
        return None
    _running.append(process)
    shield = None
    before = _keyboard(parent)
    given_up = []
    try:
        try:  # a tiny window that holds all input until the dialog is gone
            top = parent.winfo_toplevel()
            shield = tk.Toplevel(top)
            shield.overrideredirect(True)
            shield.geometry(f"1x1+{top.winfo_rootx()}+{top.winfo_rooty()}")
            shield.update_idletasks()
            shield.grab_set()
            shield.bind("<Escape>", lambda e: given_up.append(True) or process.kill())
            shield.focus_force()
        except tk.TclError:
            pass
        while process.poll() is None:
            parent.update()
            time.sleep(POLL_S)
    except tk.TclError:  # the window was closed under the dialog
        process.kill()
        return ""
    finally:
        _running.remove(process)
        if shield is not None:
            _give_back(parent, before)  # while the shield is there: gone, it leaves it to nobody
            try:
                shield.destroy()
            except tk.TclError:
                pass
    if given_up:
        return None
    output = process.stdout.read() if process.stdout else ""
    if process.returncode == 0:
        return output
    return "" if process.returncode == 1 else None  # 1 is cancel in both programs


def open_files(
    parent: tk.Misc, directory=None, filetypes: Filetypes = (), title: str = "Open"
) -> list[str]:
    program = tool()
    if program:
        argv = file_command(program, "open", start_path(directory), filetypes, title, True)
        output = run(parent, argv)
        if output is not None:
            return [line for line in output.splitlines() if line.strip()]
    return list(
        filedialog.askopenfilenames(
            parent=parent, initialdir=directory, filetypes=list(filetypes), title=title
        )
    )


def open_file(
    parent: tk.Misc, directory=None, filetypes: Filetypes = (), title: str = "Open"
) -> str:
    program = tool()
    if program:
        output = run(parent, file_command(program, "open", start_path(directory), filetypes, title))
        if output is not None:
            return output.strip()
    return (
        filedialog.askopenfilename(
            parent=parent, initialdir=directory, filetypes=list(filetypes), title=title
        )
        or ""
    )


def open_directory(parent: tk.Misc, directory=None, title: str = "Folder") -> str:
    program = tool()
    if program:
        output = run(parent, directory_command(program, start_path(directory), title))
        if output is not None:
            return output.strip()
    return filedialog.askdirectory(parent=parent, initialdir=directory, title=title) or ""


def save_file(
    parent: tk.Misc,
    directory=None,
    name: str = "",
    filetypes: Filetypes = (),
    extension: str = "",
    title: str = "Save as",
    confirm: Callable[[str], bool] | None = None,
) -> str:
    """The chosen path, "" if cancelled. `confirm(path)` is asked when adding
    the extension made a name that exists: the desktop's dialog only checked
    the name as typed."""
    program = tool()
    if program:
        argv = file_command(program, "save", start_path(directory, name), filetypes, title)
        output = run(parent, argv)
        if output is not None:
            path = output.strip()
            full = with_extension(path, extension) if path else ""
            if full != path and os.path.exists(full) and confirm and not confirm(full):
                return ""
            return full
    return (
        filedialog.asksaveasfilename(
            parent=parent,
            initialdir=directory,
            initialfile=name,
            defaultextension=extension,
            filetypes=list(filetypes),
            title=title,
        )
        or ""
    )


def colour(parent: tk.Misc, initial: str = "") -> str | None:
    program = tool()
    if program:
        output = run(parent, colour_command(program, initial))
        if output is not None:
            return parse_colour(output)
    return colorchooser.askcolor(initial or None, parent=parent)[1]
