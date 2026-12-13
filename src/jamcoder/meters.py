"""The toolbar's load meters: a thin horizontal bar each, white on a grey
line, with its percentage (CPU, RAM, SC; see monitor.meters)."""

from __future__ import annotations

import tkinter as tk

BAR_WIDTH = 56
BAR_HEIGHT = 8


class Meter(tk.Frame):
    def __init__(self, parent: tk.Misc, name: str, theme: dict, font) -> None:
        super().__init__(parent, bg=theme["panel"])
        self.theme = theme
        tk.Label(self, text=name, bg=theme["panel"], fg=theme["muted"], font=font).pack(
            side="left", padx=(0, 4)
        )
        self.canvas = tk.Canvas(
            self, width=BAR_WIDTH, height=BAR_HEIGHT, bg=theme["panel"], highlightthickness=0
        )
        self.canvas.pack(side="left")
        middle = BAR_HEIGHT // 2
        self.canvas.create_line(0, middle, BAR_WIDTH, middle, fill=theme["muted"], width=1)
        self.bar = self.canvas.create_line(0, middle, 0, middle, fill=theme["fg"], width=2)
        self.label = tk.Label(
            self, text="–", width=4, anchor="e", bg=theme["panel"], fg=theme["muted"], font=font
        )
        self.label.pack(side="left")

    def show(self, percent: float | None, warn: bool = False) -> None:
        colour = self.theme["error" if warn else "fg"]
        middle = BAR_HEIGHT // 2
        if percent is None:
            self.canvas.coords(self.bar, 0, middle, 0, middle)
            self.label.configure(text="–", fg=self.theme["muted"])
            return
        width = BAR_WIDTH * max(0.0, min(100.0, float(percent))) / 100
        self.canvas.coords(self.bar, 0, middle, width, middle)
        self.canvas.itemconfigure(self.bar, fill=colour)
        self.label.configure(text=f"{percent:.0f}%", fg=self.theme["error" if warn else "muted"])
