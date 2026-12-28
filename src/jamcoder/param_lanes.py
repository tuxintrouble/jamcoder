"""The parameter rows under the grid of the piano roll and the beat editor:
one row per parameter (amp, pan, room …), several at once. At the left of
each row its name, to type or pick, and ✕; below the last, + adds a row.

The window draws the bars of each row itself; this keeps the rows' names,
their fields and where each row is on the canvas."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from tkinter import ttk

from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE
from .widgets import Tooltip

LANE_H = 30  # a row's bars
LANE_GAP = 6
PLUS_H = 22  # the + under the rows


class Lanes:
    def __init__(
        self,
        canvas: tk.Canvas,
        theme: dict,
        suggestions: Iterable[str],
        not_params: Iterable[str],
        on_change: Callable[[], None],
        on_remove: Callable[[str], None],
        width: int = 5,
    ) -> None:
        """`on_change()`: the rows changed (draw again); `on_remove(name)`:
        ✕ took a row out, its values go back to the default."""
        self.canvas, self.theme = canvas, theme
        self.suggestions, self.not_params = list(suggestions), set(not_params)
        self.on_change, self.on_remove, self.width = on_change, on_remove, width
        self.names: list[str] = []
        self._rows: list[tuple[tk.StringVar, ttk.Combobox, tk.Label]] = []
        self._tops: list[float] = []
        font = (FONT_FAMILY, 9)
        self.plus = tk.Label(canvas, text="+ parameter", bg=theme["bg"], fg=theme["fg"],
                             cursor="hand2", font=(UI_FONT_FAMILY, UI_FONT_SIZE),
                             padx=4)  # fmt: skip
        self.plus.bind("<Button-1>", lambda e: self.add())
        Tooltip(self.plus, "another parameter row", theme, font)

    # --- the rows ---

    def set(self, names: Iterable[str]) -> None:
        """These rows, in this order (the ones before go)."""
        for _, box, gone in self._rows:
            box.destroy()
            gone.destroy()
        self._rows, self.names = [], []
        for name in names:
            if name not in self.names:
                self._make(name)

    def _make(self, name: str) -> ttk.Combobox:
        var = tk.StringVar(value=name)
        box = ttk.Combobox(self.canvas, textvariable=var, width=self.width,
                           values=self.suggestions, font=(FONT_FAMILY, 9))  # fmt: skip
        gone = tk.Label(self.canvas, text="✕", bg=self.theme["bg"], fg=self.theme["muted"],
                        cursor="hand2", font=(FONT_FAMILY, 9))  # fmt: skip
        row = (var, box, gone)
        for event in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            box.bind(event, lambda e, r=row: self._typed(r))
        gone.bind("<Button-1>", lambda e, r=row: self.remove(self._rows.index(r)))
        Tooltip(gone, "this row out: its values back to the default", self.theme,
                (FONT_FAMILY, 9))  # fmt: skip
        self._rows.append(row)
        self.names.append(name)
        return box

    def add(self, name: str | None = None) -> str:
        """+: a row for the first suggestion not shown yet; its field ready to type."""
        if name is None:
            name = next((s for s in self.suggestions if s not in self.names), "")
            name = name or next(f"p{n}" for n in range(1, 99) if f"p{n}" not in self.names)
        if name in self.names:
            return name
        box = self._make(name)
        self.on_change()
        box.focus_set()
        box.select_range(0, tk.END)
        return name

    def remove(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            return
        _, box, gone = self._rows.pop(index)
        name = self.names.pop(index)
        box.destroy()
        gone.destroy()
        self.on_remove(name)
        self.on_change()

    def _typed(self, row) -> None:
        """Another name in a row: a name that is none, or another row's, goes back."""
        if row not in self._rows:
            return
        index = self._rows.index(row)
        var, _, _ = row
        name, old = var.get().strip(), self.names[index]
        if (
            not name.isidentifier()
            or name in self.not_params
            or name in self.names[:index] + self.names[index + 1 :]
        ):
            var.set(old)
            return
        if name != old:
            self.names[index] = name
            var.set(name)
            self.on_change()

    # --- on the canvas ---

    def head_width(self) -> int:
        """What the names at the left need."""
        if not self._rows:
            return self.plus.winfo_reqwidth() + 6
        _, box, gone = self._rows[0]
        return max(box.winfo_reqwidth() + gone.winfo_reqwidth() + 8, self.plus.winfo_reqwidth() + 6)

    def height(self) -> float:
        return len(self._rows) * (LANE_H + LANE_GAP) + PLUS_H

    def tops(self, top: float) -> list[tuple[str, float]]:
        """(name, top) of every row from `top` down."""
        self._tops = [top + k * (LANE_H + LANE_GAP) for k in range(len(self._rows))]
        return list(zip(self.names, self._tops, strict=True))

    def place(self, top: float) -> None:
        """The fields at the left of their rows, + below the last; call after
        the bars, so that the fields are on top."""
        for (_, box, gone), y in zip(self._rows, self.tops(top), strict=True):
            middle = y[1] + LANE_H / 2
            self.canvas.create_window(0, middle, anchor="w", window=box)
            self.canvas.create_window(box.winfo_reqwidth() + 3, middle, anchor="w", window=gone)
        below = top + len(self._rows) * (LANE_H + LANE_GAP) + PLUS_H / 2
        self.canvas.create_window(0, below, anchor="w", window=self.plus)

    def at(self, y: float) -> tuple[str, float] | None:
        """(name, top) of the row at height `y`, or None."""
        for name, top in zip(self.names, self._tops, strict=False):
            if top <= y < top + LANE_H:
                return name, top
        return None
