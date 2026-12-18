"""Help > About: name, version, author and licence."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import __author__, __license__, __version__, icon
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE

YEAR = 2026
LICENCE_NAME = "GNU General Public License, version 3 or later"
NOTICE = (
    "Free software: you may use, share and change it under the terms of the "
    "GNU General Public License, version 3 or (at your option) any later version. "
    "It comes without any warranty."
)
URL = "https://www.gnu.org/licenses/gpl-3.0.html"
HOME = "https://github.com/tuxintrouble/jamcoder"  # source, releases, questions
MANUAL = "docs/pdf/JamCoder-Manual.pdf"  # in the project folder and on GitHub


def manual(root: Path = Path(__file__).parents[2]) -> Path | None:
    """The manual beside the source; None where only the package is installed."""
    path = root / MANUAL
    return path if path.is_file() else None


# What JamCoder runs or uses without containing it. Programs it starts:
PROGRAMS = (
    ("Renardo", "CC BY-SA 4.0"),
    ("SuperCollider", "GPL-3.0-or-later"),
    ("ffmpeg", "LGPL-2.1-or-later"),  # recordings, light copies of videos; optional
)
# Python libraries, by their name on PyPI (pyproject.toml lists them, a test
# keeps both in step): shown name, licence
LIBRARIES = {
    "psutil": ("psutil", "BSD-3-Clause"),
    "pycrdt": ("pycrdt", "MIT"),
    "pycrdt-websocket": ("pycrdt-websocket", "MIT"),
    "pillow": ("Pillow", "MIT-CMU"),
    "opencv-python-headless": ("OpenCV", "Apache-2.0"),
    "pyfiglet": ("pyfiglet", "MIT"),
}
TITLE_FONT = "DejaVu Sans"


def copyright_line() -> str:
    return f"© {YEAR} {__author__}"


def facts() -> list[tuple[str, str]]:
    """The rows of the dialog, label and value."""
    return [
        ("version", __version__),
        ("author", __author__),
        ("licence", __license__),
        ("home", HOME.removeprefix("https://")),
        ("runs", ", ".join(f"{name} ({licence})" for name, licence in PROGRAMS)),
        ("uses", ", ".join(f"{name} ({licence})" for name, licence in LIBRARIES.values())),
    ]


def licence_text(root: Path | None = None) -> str:
    """The full licence from the LICENSE file; without it, where to read it."""
    root = Path(__file__).parents[2] if root is None else root
    try:
        return (root / "LICENSE").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return f"{LICENCE_NAME}\n\n{NOTICE}\n\nFull text: {URL}\n"


class AboutDialog:
    def __init__(self, parent: tk.Misc, theme: dict) -> None:
        self.theme = theme
        self.window = window = tk.Toplevel(parent, bg=theme["panel"], padx=22, pady=18)
        window.title("About JamCoder")
        window.transient(parent)
        window.resizable(False, False)
        panel, fg, muted = theme["panel"], theme["fg"], theme["muted"]
        self._mark = None
        try:
            mark = tk.PhotoImage(master=window, file=str(icon.ASSETS / "icon_128.png"))
            self._mark = mark
            tk.Label(window, image=mark, bg=panel, bd=0).grid(
                row=0, column=0, rowspan=2, padx=(0, 18), sticky="n"
            )
        except tk.TclError:
            pass
        tk.Label(
            window, text="JamCoder", bg=panel, fg=fg, font=(TITLE_FONT, -32, "bold"), anchor="w"
        ).grid(row=0, column=1, columnspan=2, sticky="w")
        tk.Label(
            window,
            text=f"live coding audio workstation\n{copyright_line()}",
            bg=panel,
            fg=muted,
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
            justify="left",
            anchor="w",
        ).grid(row=1, column=1, columnspan=2, sticky="nw", pady=(0, 12))
        row = 2
        for label, value in facts():
            ttk.Label(window, text=label, style="Heading.TLabel").grid(
                row=row, column=1, sticky="nw", padx=(0, 14), pady=2
            )
            ttk.Label(window, text=value, wraplength=330, justify="left").grid(
                row=row, column=2, sticky="w", pady=2
            )
            row += 1
        tk.Label(
            window,
            text=NOTICE,
            bg=panel,
            fg=muted,
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
            wraplength=430,
            justify="left",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(12, 0))
        self.text: tk.Text | None = None
        self._text_row = row + 1
        buttons = ttk.Frame(window, style="Panel.TFrame")
        buttons.grid(row=row + 2, column=0, columnspan=3, sticky="e", pady=(16, 0))
        self.licence_button = ttk.Button(buttons, text="licence text", command=self.toggle_text)
        self.licence_button.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(buttons, text="close", style="Accent.TButton", command=self.close).pack(
            side=tk.LEFT
        )
        window.bind("<Escape>", lambda e: self.close())

    def toggle_text(self) -> None:
        """Show or hide the full licence under the summary."""
        if self.text is not None:
            self._holder.destroy()
            self.text = None
            return
        theme = self.theme
        self._holder = holder = ttk.Frame(self.window, style="Panel.TFrame")
        holder.grid(row=self._text_row, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.text = text = tk.Text(
            holder,
            width=76,
            height=16,
            wrap="word",
            bg=theme["bg"],
            fg=theme["fg"],
            insertbackground=theme["fg"],
            font=(FONT_FAMILY, UI_FONT_SIZE - 1),
            bd=0,
            highlightthickness=0,
            padx=8,
            pady=6,
        )
        bar = ttk.Scrollbar(holder, command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        text.insert("1.0", licence_text())
        text.configure(state="disabled")

    def close(self) -> None:
        self._mark = None
        self.window.destroy()
