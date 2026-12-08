"""The JamCoder icon: PNG files in assets/ (drawn by scripts/make_icon.py)."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
SIZES = (256, 128, 64, 48, 32, 24, 16)  # the first is the default


def files() -> list[Path]:
    return [path for size in SIZES if (path := ASSETS / f"icon_{size}.png").exists()]


def apply(root: tk.Misc) -> list[tk.PhotoImage]:
    """Give the window and every later one the icon; a missing or unreadable
    file just leaves Tk's own. Returns the images (Tk needs them kept)."""
    try:
        images = [tk.PhotoImage(master=root, file=str(path)) for path in files()]
        if images:
            root.iconphoto(True, *images)
        return images
    except tk.TclError:
        return []
