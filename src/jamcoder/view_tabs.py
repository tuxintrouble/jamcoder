"""The four views under the editor share one place: mixer (F6), player
view (F7), fixed controls (Shift+F7) and launcher (F8). Each has the same tabs at the right of its
head, in the order of their keys."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .controller_panel import Tooltip
from .view_style import PAD

VIEWS = ("mixer", "player", "fixed", "launcher")
KEYS = {"mixer": "F6", "player": "F7", "fixed": "Shift+F7", "launcher": "F8"}


def view_tabs(
    head: tk.Misc, theme: dict, font, current: str, on_view: Callable[[str], None]
) -> None:
    """Packs the tabs at the right of `head`; the one shown is lit."""
    for name in reversed(VIEWS):
        lit = name == current
        tab = tk.Label(
            head,
            text=name,
            font=font,
            padx=PAD,
            bg=theme["fg"] if lit else theme["bg"],
            fg=theme["bg"] if lit else theme["fg"],
            cursor="" if lit else "hand2",
        )
        tab.pack(side="right", padx=(1, 0))
        Tooltip(tab, lambda n=name: f"{n} {KEYS[n]}", theme, font)
        if not lit:
            tab.bind("<Button-1>", lambda e, n=name: on_view(n))
    tk.Frame(head, bg=theme["panel"], width=PAD).pack(side="right")
