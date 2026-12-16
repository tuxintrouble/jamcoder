"""The fixed controls (Shift+F7, `jcctl` in code): pages of knobs, each one
a parameter of some player, whatever line the cursor is on.

Two rows of eight, knobs above, faders below, as the code's page has them
(fixed.py). Each place shows its player (in the track's colour), the
parameter and the value; an empty one a "+". One page at a time, turned in
the head (page_bar.py), whose "+" makes a new page. On the page a device
works each place has a mark in the device's colour: K3 its knob 3, F3 its
fader 3, whatever player lies there. It draws what it is told and hands
every move back; the app writes the value into that player's line.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from . import fixed, menu_guard
from . import player_params as pp
from .page_bar import PageBar
from .player_panel import MARK_FONT_SIZE, NAME_CHARS, VALUE_CHARS, flash
from .view_style import HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs
from .widgets import KNOB_SIZE, Knob, Tooltip

# a place's entry: (player, Param, value, movable, kind, colour, there) or None;
# `there` False: no line of that player in the text


AREA_LINE = 1  # the frame round what a device reaches (grow)
FRAME_GAP = HALF  # between that frame and the controls in it


# no names at the rows: the controls say what they are (Sebastian, 2026-12-16)
DEVICE_ROWS = ("", "")
NO_DEVICE_ROWS = ("", "")


class FixedPanel(tk.Frame):
    """Pages as blocks of two rows: one block (pages), or every page side by
    side (grow), a frame round the columns a device reaches."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_move: Callable[..., None],
        on_page: Callable[[int], None],
        on_mode: Callable[[str], None] | None = None,
    ) -> None:
        """`on_move(place, value, page)`: place 0-15 (knobs 0-7, faders 8-15)
        of page `page` (0-based); `on_page(step)` turns the screen's page.
        The other callbacks get (place, page) too."""
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_move, self.on_page, self.on_mode = on_move, on_page, on_mode
        self.on_learn: Callable[[int, int], None] | None = None  # right click, *learn*
        self.on_remove: Callable[[int, int], None] | None = None  # right click, *remove*
        # (place, other place, page): dragged by the name, or the menu's moves
        self.on_swap: Callable[[int, int, int], None] | None = None
        self._dragged: tuple[int, int] | None = None  # (block, place) held by its name
        self.on_fill: Callable[[int, int], None] | None = None  # the "+" of an empty place
        self.on_go: Callable[[int], None] = lambda page: None  # a dot, or → n
        self.on_new: Callable[[], None] = lambda: None  # the page bar's "+"
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.blocks: list[dict] = []  # {"number": page, "entries": [16], "cells": [16]}
        self.entries: list = [None] * (2 * fixed.ROW)  # the first block's
        self.cells: list[dict] = []
        self.page = 0
        self.device_page: int | None = None
        self.window: tuple[int, int, str] | None = None  # (first column, width, colour)
        self.master_strip = None
        self._lines: list[tk.Frame] = []
        self._build()

    def _label(self, parent: tk.Misc, text: str = "", **options) -> tk.Label:
        options.setdefault("font", self.font)
        options.setdefault("fg", self.theme["muted"])
        return tk.Label(parent, text=text, bg=self.theme["panel"], **options)

    def _build(self) -> None:
        theme = self.theme
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.head = head  # stays when the view is folded away (app: fold_views)
        self.title = self._label(head, "Controls", font=self.bold, fg=theme["fg"])
        self.title.pack(side="left")
        self.devices = tk.Frame(head, bg=theme["panel"])  # which device works it
        self.devices.pack(side="left", padx=(16, 0))
        if self.on_mode is not None:
            self.tabs = view_tabs(head, theme, self.font, "controls", self.on_mode)
        self.pages = PageBar(
            head, theme, self.font, self.on_page, lambda n: self.on_go(n), lambda: self.on_new()
        )
        self.pages.pack(side="right", padx=(0, PAD))

        body = tk.Frame(self, bg=theme["panel"])
        body.pack(fill="both", expand=True, pady=(HALF, 0))
        self.master_holder = tk.Frame(body, bg=theme["panel"])  # the app puts the master there
        self.master_holder.pack(side="right", fill="y")
        names = tk.Frame(body, bg=theme["panel"])
        names.pack(side="left", anchor="n")
        self.hint = self._label(body, "", justify="left", anchor="nw")
        self.canvas = tk.Canvas(body, bg=theme["panel"], highlightthickness=0, height=1, width=1)
        self.canvas.pack(side="left", anchor="n", fill="x", expand=True)
        # room above and below the cells for the device's frame (FRAME_GAP off them)
        self.inner = tk.Frame(self.canvas, bg=theme["panel"], pady=FRAME_GAP + AREA_LINE)
        self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self._add_block()
        self.inner.update_idletasks()
        cell = self.cells[0]["frame"]
        self.row_labels = []
        for row, heading in enumerate(NO_DEVICE_ROWS):  # as high as a row of cells
            names.grid_rowconfigure(row, minsize=cell.winfo_reqheight())
            label = self._label(names, heading)
            label.grid(row=row, column=0, sticky="e", padx=(0, HALF))
            self.row_labels.append(label)
        self._fit_canvas()
        for widget in (self, body, names, self.canvas, self.inner):
            self.pages.wheel(widget)

    def _fit_canvas(self) -> None:
        self.inner.update_idletasks()
        self.canvas.configure(
            height=self.inner.winfo_reqheight(),
            scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()),
        )
        if len(self.blocks) == 1:  # one page: as wide as it, the hint beside it
            self.canvas.configure(width=self.inner.winfo_reqwidth())
            self.canvas.pack_configure(fill="none", expand=False)
            self.hint.pack(side="left", anchor="n", padx=PAD)
        else:
            self.hint.pack_forget()
            self.canvas.pack_configure(fill="x", expand=True)

    def _add_block(self) -> None:
        block = len(self.blocks)
        frame = tk.Frame(self.inner, bg=self.theme["panel"])
        frame.grid(row=0, column=block, padx=(0 if block == 0 else 2 * PAD, 0), sticky="n")
        self.pages.wheel(frame)
        cells = []
        for row in range(len(fixed.ROWS)):
            for column in range(fixed.ROW):
                cells.append(self._cell(frame, row, column + 1, block, len(cells)))
        self.blocks.append({"number": 0, "entries": [None] * len(cells), "cells": cells,
                            "frame": frame})  # fmt: skip
        if block == 0:
            self.cells = cells

    def _cell(self, parent: tk.Misc, row: int, column: int, block: int, index: int) -> dict:
        frame = tk.Frame(parent, bg=self.theme["panel"])
        frame.grid(row=row, column=column, padx=HALF)
        knob = Knob(frame, lambda unit: self._moved(block, index, unit), self.theme)
        knob.canvas.pack()
        player = self._label(frame, "", width=NAME_CHARS)
        player.pack()
        name = self._label(frame, "", fg=self.theme["fg"], width=NAME_CHARS)
        name.pack()
        value = self._label(frame, "", width=VALUE_CHARS)
        value.pack()
        for widget in (knob.canvas, frame, player, name, value):
            widget.bind("<Button-3>", lambda event: self._menu(event, block, index))
            self.pages.wheel(widget)
        for widget in (frame, player, name, value):  # not the knob: it turns
            widget.bind("<ButtonPress-1>", lambda e: self._grab(block, index), add="+")
            widget.bind("<ButtonRelease-1>", self._drop, add="+")
            widget.configure(cursor="fleur")
        plus = tk.Label(frame, text="+", font=self.bold, bg=self.theme["panel"],
                        fg=self.theme["muted"], cursor="hand2")  # fmt: skip
        plus.bind("<Button-1>", lambda e: self.on_fill and self.on_fill(index, self._number(block)))
        self.pages.wheel(plus)
        mark = tk.Label(frame, text="", bg=self.theme["panel"],
                        font=(self.font[0], MARK_FONT_SIZE, "bold"))  # fmt: skip
        Tooltip(frame, lambda: self._help(block, index), self.theme, self.font)
        return {"knob": knob, "player": player, "name": name, "value": value, "plus": plus,
                "mark": mark, "frame": frame, "letter": "K" if row == 0 else "F"}  # fmt: skip

    def _grab(self, block: int, index: int) -> None:
        entry = self.blocks[block]["entries"][index]
        self._dragged = (block, index) if entry is not None else None

    def _drop(self, event) -> None:
        """Let go over another place of the same page: the two change over."""
        held, self._dragged = self._dragged, None
        if held is None or self.on_swap is None:
            return
        under = self.winfo_containing(event.x_root, event.y_root)
        block, index = held
        for other, cell in enumerate(self.blocks[block]["cells"]):
            widget = under
            while widget is not None and widget is not cell["frame"]:
                widget = widget.master
            if widget is not None and other != index:
                self.on_swap(index, other, self._number(block))
                return

    def _number(self, block: int) -> int:
        return self.blocks[block]["number"] if block < len(self.blocks) else 0

    def _menu(self, event, block: int, index: int) -> None:
        entry = self.blocks[block]["entries"][index]
        if entry is None:
            return
        label, number = f"{entry[0]}.{entry[1].name}", self._number(block)
        menu = tk.Menu(self, tearoff=0, bg=self.theme["panel"], fg=self.theme["fg"])
        if entry[6] and self.on_learn is not None:
            menu.add_command(label=f"learn {label}", command=lambda: self.on_learn(index, number))
        if self.on_swap is not None:
            column, row = index % fixed.ROW, index // fixed.ROW
            swap = self.on_swap
            if column > 0:
                menu.add_command(
                    label="← move left", command=lambda: swap(index, index - 1, number)
                )
            if column < fixed.ROW - 1:
                menu.add_command(
                    label="move right →", command=lambda: swap(index, index + 1, number)
                )
            other = index + fixed.ROW if row == 0 else index - fixed.ROW
            menu.add_command(label="↕ to the other row", command=lambda: swap(index, other, number))
        if self.on_remove is not None:
            menu.add_command(label=f"remove {label}", command=lambda: self.on_remove(index, number))
        menu_guard.popup(menu, event.x_root, event.y_root)

    def _help(self, block: int, index: int) -> str:
        entry = self.blocks[block]["entries"][index]
        if entry is None:
            return "free: + chooses a player's parameter"
        player, param, *_rest, there = entry
        if not there:
            return f"{player}: no line of this player"
        return f"{player}.{param.name}: {pp.text(param.lo)} … {pp.text(param.hi)}"

    def show(
        self,
        page: tuple[int, int],
        entries: list,
        device: tuple[int | None, str] = (None, ""),
        more: list[tuple[int, list]] | None = None,
        window: tuple[int, int, str] | None = None,
    ) -> None:
        """`entries`: 16 places (knobs, then faders) of page `page` (shown,
        count); `device` (the page a device works or None, its colour).
        Grow: `more` the other pages [(number, entries)] beside it and
        `window` (first column, width, colour) what the device reaches."""
        number, count = page
        self.page = number
        # on screen both rows are knobs: named as the device has them, if one works the page
        rows = DEVICE_ROWS if device[1] else NO_DEVICE_ROWS
        for label, text in zip(self.row_labels, rows, strict=False):
            label.configure(text=text)
        self.device_page, colour = device
        shown = [(number, entries), *(more or [])]
        while len(self.blocks) < len(shown):
            self._add_block()
        while len(self.blocks) > len(shown):
            self.blocks.pop()["frame"].destroy()
        if more is None:
            self.pages.show(number, count, self.device_page, colour)
        else:  # every page is there: the bar only makes new ones
            self.pages.show(0, 1)
        self.window = window
        if window is None and colour and self.device_page is not None:
            window = (self.device_page * fixed.ROW, fixed.ROW, colour)
        for block, (page_number, page_entries) in zip(self.blocks, shown, strict=True):
            block["number"] = page_number
            block["entries"] = list(page_entries) + [None] * (2 * fixed.ROW - len(page_entries))
            for index, cell in enumerate(block["cells"]):
                self._show_cell(index, cell, block["entries"][index])
                column = page_number * fixed.ROW + index % fixed.ROW
                if window is not None and window[0] <= column < window[0] + window[1]:
                    slot = column - window[0] + 1
                    cell["mark"].configure(text=f"{cell['letter']}{slot}", fg=window[2])
                    cell["mark"].place(relx=1.0, x=0, y=0, anchor="ne")
                else:
                    cell["mark"].place_forget()
        self.entries, self.cells = self.blocks[0]["entries"], self.blocks[0]["cells"]
        anything = any(e for _n, page_entries in shown for e in page_entries)
        self.hint.configure(text="" if anything else "no parameters yet · + adds one")
        self._fit_canvas()
        self.after_idle(self._frame_window)

    def _frame_window(self) -> None:
        """Grow: the frame round the device's columns, and them in sight."""
        for line in self._lines:
            line.destroy()
        self._lines = []
        if not self.winfo_exists() or self.window is None:
            return
        first, width, colour = self.window
        found = [
            block["cells"][index]["frame"]
            for block in self.blocks
            for index in range(2 * fixed.ROW)
            if first <= block["number"] * fixed.ROW + index % fixed.ROW < first + width
        ]
        if not found:
            return
        self.inner.update_idletasks()
        left, top = self.inner.winfo_rootx(), self.inner.winfo_rooty()
        x = min(f.winfo_rootx() for f in found) - left - HALF
        y = min(f.winfo_rooty() for f in found) - top - FRAME_GAP - AREA_LINE
        w = max(f.winfo_rootx() + f.winfo_width() for f in found) - left + HALF - x
        h = max(f.winfo_rooty() + f.winfo_height() for f in found) - top + FRAME_GAP + AREA_LINE - y
        for box in ((x, y, w, AREA_LINE), (x, y + h - AREA_LINE, w, AREA_LINE),
                    (x, y, AREA_LINE, h), (x + w - AREA_LINE, y, AREA_LINE, h)):  # fmt: skip
            line = tk.Frame(self.inner, bg=colour)
            line.place(x=box[0], y=box[1], width=box[2], height=box[3], bordermode="outside")
            self._lines.append(line)
        total, seen = self.inner.winfo_reqwidth(), self.canvas.winfo_width()
        if total > seen > 1:  # the window in sight
            start, end = self.canvas.xview()
            if x < start * total or x + w > end * total:
                self.canvas.xview_moveto(max(0.0, min(x, total - seen)) / total)

    def _show_cell(self, index: int, cell: dict, entry) -> None:
        theme = self.theme
        if entry is None:
            cell["player"].configure(text="")
            cell["name"].configure(text="")
            cell["value"].configure(text="")
            cell["knob"].show(None)
            cell["plus"].place(relx=0.5, y=0, anchor="n", width=KNOB_SIZE, height=KNOB_SIZE)
            return
        cell["plus"].place_forget()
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
        """A device's control (row `control`, place `slot` 1-…) took its value over."""
        if self.window is not None:
            column = self.window[0] + slot - 1
        elif self.device_page in (None, self.page):
            column = self.page * fixed.ROW + slot - 1
        else:
            return
        for block in self.blocks:
            if block["number"] == column // fixed.ROW:
                index = column % fixed.ROW + (fixed.ROW if control == "fader" else 0)
                flash(block["cells"][index]["knob"], self.theme)

    def _moved(self, block: int, index: int, unit: float) -> None:
        entry = self.blocks[block]["entries"][index]
        if entry is None or not entry[3] or not entry[6]:
            return
        value = entry[1].value(unit)
        self.blocks[block]["cells"][index]["value"].configure(text=pp.text(value))
        self.on_move(index, value, self._number(block))
