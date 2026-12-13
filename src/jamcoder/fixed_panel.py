"""The fixed controls (Shift+F7, `jcfix` in code): pages of knobs, each one
a parameter of some player, whatever line the cursor is on.

Two rows of eight, knobs above, faders below, as the code's page has them
(fixed.py). Each place shows its player (in the track's colour), the
parameter and the value. It draws what it is told and hands every move
back; the app writes the value into that player's line.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from . import fixed
from . import player_params as pp
from .controller_panel import Knob, Tooltip
from .player_panel import NAME_CHARS, VALUE_CHARS, flash
from .view_style import HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs

# a place's entry: (player, Param, value, movable, kind, colour, there) or None;
# `there` False: no line of that player in the text


class FixedPanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_move: Callable[[int, float], None],
        on_page: Callable[[int], None],
        on_mode: Callable[[str], None] | None = None,
    ) -> None:
        """`on_move(place, value)`: place 0-15, knobs 0-7, faders 8-15."""
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_move, self.on_page, self.on_mode = on_move, on_page, on_mode
        self.on_learn: Callable[[int], None] | None = None  # right click, *learn*
        self.on_remove: Callable[[int], None] | None = None  # right click, *remove*
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.entries: list = [None] * (2 * fixed.ROW)
        self.cells: list[dict] = []
        self.page = 0
        self.master_strip = None
        self._build()

    def _label(self, parent: tk.Misc, text: str = "", **options) -> tk.Label:
        options.setdefault("font", self.font)
        options.setdefault("fg", self.theme["muted"])
        return tk.Label(parent, text=text, bg=self.theme["panel"], **options)

    def _button(self, parent: tk.Misc, text: str, command: Callable[[], None]) -> tk.Label:
        button = tk.Label(
            parent,
            text=text,
            font=self.font,
            width=3,
            bg=self.theme["bg"],
            fg=self.theme["fg"],
            cursor="hand2",
            padx=2,
        )
        button.bind("<Button-1>", lambda e: command())
        return button

    def _build(self) -> None:
        theme = self.theme
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.title = self._label(head, "fixed controls", font=self.bold, fg=theme["fg"])
        self.title.pack(side="left")
        if self.on_mode is not None:
            view_tabs(head, theme, self.font, "fixed", self.on_mode)
        self.page_label = self._label(head, "")
        self._button(head, "▶", lambda: self.on_page(1)).pack(side="right")
        self.page_label.pack(side="right", padx=HALF)
        self._button(head, "◀", lambda: self.on_page(-1)).pack(side="right")

        body = tk.Frame(self, bg=theme["panel"])
        body.pack(fill="both", expand=True, pady=(HALF, 0))
        self.master_holder = tk.Frame(body, bg=theme["panel"])  # the app puts the master there
        self.master_holder.pack(side="right", fill="y")
        grid = tk.Frame(body, bg=theme["panel"])
        grid.pack(side="left", anchor="n")
        for row, heading in enumerate(fixed.ROWS):
            self._label(grid, heading).grid(row=row, column=0, sticky="e", padx=(0, HALF))
            for column in range(fixed.ROW):
                self.cells.append(self._cell(grid, row, column + 1))
        self.hint = self._label(body, "", justify="left", anchor="nw")
        self.hint.pack(side="left", anchor="n", padx=PAD)

    def _cell(self, parent: tk.Misc, row: int, column: int) -> dict:
        frame = tk.Frame(parent, bg=self.theme["panel"])
        frame.grid(row=row, column=column, padx=HALF)
        index = len(self.cells)
        knob = Knob(frame, lambda unit: self._moved(index, unit), self.theme)
        knob.canvas.pack()
        player = self._label(frame, "", width=NAME_CHARS)
        player.pack()
        name = self._label(frame, "", fg=self.theme["fg"], width=NAME_CHARS)
        name.pack()
        value = self._label(frame, "", width=VALUE_CHARS)
        value.pack()
        for widget in (knob.canvas, frame, player, name, value):
            widget.bind("<Button-3>", lambda event: self._menu(event, index))
        Tooltip(frame, lambda: self._help(index), self.theme, self.font)
        return {"knob": knob, "player": player, "name": name, "value": value}

    def _menu(self, event, index: int) -> None:
        entry = self.entries[index]
        if entry is None:
            return
        label = f"{entry[0]}.{entry[1].name}"
        menu = tk.Menu(self, tearoff=0, bg=self.theme["panel"], fg=self.theme["fg"])
        if entry[6] and self.on_learn is not None:
            menu.add_command(label=f"learn {label}", command=lambda: self.on_learn(index))
        if self.on_remove is not None:
            menu.add_command(label=f"remove {label}", command=lambda: self.on_remove(index))
        menu.tk_popup(event.x_root, event.y_root)

    def _help(self, index: int) -> str:
        entry = self.entries[index]
        if entry is None:
            return "free: right click a control in the player view, *to fixed*"
        player, param, *_rest, there = entry
        if not there:
            return f"{player}: no line of this player"
        return f"{player}.{param.name}: {pp.text(param.lo)} … {pp.text(param.hi)}"

    def show(self, page: tuple[int, int], entries: list) -> None:
        """`entries`: 16 places (knobs, then faders); `page` (chosen, count)."""
        number, count = page
        self.page = number
        self.page_label.configure(text=f"page {number + 1}/{count}")
        self.entries = list(entries) + [None] * (2 * fixed.ROW - len(entries))
        for index, cell in enumerate(self.cells):
            self._show_cell(index, cell, self.entries[index])
        self.hint.configure(
            text=""
            if any(self.entries)
            else "right click a control\nin the player view (F7):\nto fixed"
        )

    def _show_cell(self, index: int, cell: dict, entry) -> None:
        theme = self.theme
        if entry is None:
            cell["player"].configure(text="")
            cell["name"].configure(text="")
            cell["value"].configure(text="")
            cell["knob"].show(None)
            return
        player, param, value, movable, kind, colour, there = entry
        cell["player"].configure(text=player[:NAME_CHARS], fg=colour or theme["fg"])
        cell["name"].configure(
            text=param.name[:NAME_CHARS], fg=theme["fg"] if there else theme["muted"]
        )
        if not there:
            cell["value"].configure(text="no line")
            cell["knob"].show(None, untouched=True)
            return
        cell["value"].configure(text=pp.text(value) if movable else kind)
        cell["knob"].show(None if value is None else param.unit(value), untouched=not movable)

    def pickup(self, control: str, slot: int) -> None:
        """A device's control (row `control`, place `slot` 1-8) took its value over."""
        index = slot - 1 + (fixed.ROW if control == "fader" else 0)
        if 0 <= index < len(self.cells):
            flash(self.cells[index]["knob"], self.theme)

    def _moved(self, index: int, unit: float) -> None:
        entry = self.entries[index]
        if entry is None or not entry[3] or not entry[6]:
            return
        value = entry[1].value(unit)
        self.cells[index]["value"].configure(text=pp.text(value))
        self.on_move(index, value)
