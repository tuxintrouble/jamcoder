"""The five views under the editor share one place: mixer (F6), player
view (F7), controls (Shift+F7), launcher (F8) and sequence (Ctrl+F8). Each
has the same tabs at the right of its head, in the order of their keys. A
tab whose mode a device is in has a dot in the device's colour (two
devices, two dots); Player and Controls also name the device in their head
(`device_badges`)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .theme import FONT_FAMILY, UI_FONT_FAMILY
from .view_style import PAD
from .widgets import Tooltip

VIEWS = ("mixer", "player", "controls", "launcher", "sequence")
KEYS = {"mixer": "F6", "player": "F7", "controls": "Shift+F7", "launcher": "F8",
        "sequence": "Ctrl+F8"}  # fmt: skip


DOT_FONT_SIZE = 6


def view_tabs(
    head: tk.Misc, theme: dict, font, current: str, on_view: Callable[[str], None]
) -> dict[str, tk.Label]:
    """Packs the tabs at the right of `head`; the one shown is lit. {view: its tab}."""
    tabs: dict[str, tk.Label] = {}
    if isinstance(font, tuple):  # words, not values: the UI font at that size
        font = (UI_FONT_FAMILY, *font[1:])
    for name in reversed(VIEWS):
        lit = name == current
        tab = tk.Label(
            head,
            text=name,
            font=font,
            padx=PAD,
            bg=theme["fg"] if lit else theme["bg"],
            fg=theme["bg"] if lit else theme["fg"],
            cursor="hand2",
        )
        tab.pack(side="right", padx=(1, 0))
        Tooltip(tab, lambda n=name: f"{n} {KEYS[n]}", theme, font)
        # the lit one too: with the views folded it opens them again
        tab.bind("<Button-1>", lambda e, n=name: on_view(n))
        tabs[name] = tab
    tk.Frame(head, bg=theme["panel"], width=PAD).pack(side="right")
    return tabs


def device_badges(frame: tk.Frame, theme: dict, font, view: str, devices: list) -> None:
    """In the head of Player and Controls: which device works this view and
    which is in the other one. `devices`: [(name, colour, its mode)].
    Here: the name on the device's colour; there: dimmed, with where it is."""
    for child in frame.winfo_children():
        child.destroy()
    for name, colour, mode in devices:
        here = mode == view
        badge = tk.Label(
            frame,
            text=f"● {name}" if here else f"{name} → {mode}",  # as the tab: lower case
            font=font,
            padx=PAD,
            bg=colour if here else theme["panel"],
            fg=theme["bg"] if here else theme["muted"],
            highlightthickness=1,
            highlightbackground=colour,
        )
        badge.pack(side="left", padx=(0, PAD))
        Tooltip(
            badge,
            f"{name} works this view"
            if here
            else f"{name} works {mode.capitalize()}, not this view",
            theme,
            font,
        )


def mark_tabs(tabs: dict[str, tk.Label], marks: dict[str, list[str]]) -> None:
    """{view: [device colours]}: a dot each at the tab's upper right."""
    for name, tab in tabs.items():
        for child in tab.winfo_children():
            child.destroy()
        for number, colour in enumerate(marks.get(name, ())):
            dot = tk.Label(tab, text="●", fg=colour, bg=tab.cget("bg"), bd=0, padx=0, pady=0,
                           font=(FONT_FAMILY, DOT_FONT_SIZE))  # fmt: skip
            dot.place(relx=1.0, x=-1 - 7 * number, y=0, anchor="ne")
