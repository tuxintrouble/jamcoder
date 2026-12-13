"""The player view (F6, `jcpar` later in code): the parameters of the player
the cursor is in, as controls for the mouse.

Left the player's mixer strip, as in the mixer view (it always stays); right
its pages side by side, as many as fit, the rest behind a scroll bar: two
rows of seven knobs each, the effects above, the synth's parameters below
(where a device has its faders; player_params.py says which). A white line
runs under the strip and under the page a device (or ◀ ▶) has chosen; on
the first page it is one line. It draws what it is told and hands every
move back through callbacks; the app writes the value into the code and to
the player, the strip's moves go to the mixer.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import player_params as pp
from .controller_panel import Knob, Tooltip
from .grid_view import BLINK_MS
from .theme import blend
from .view_style import GROUP, HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs

LINE_HIGH, LINE_GAP, LINE_BELOW = 3, 6, 4  # a bank's line: thick, apart, above the scroll

FLASH_MS = 180  # a control lights up this long when a device has taken its value over
NAME_CHARS = 9  # a parameter's name under its knob, at most
VALUE_CHARS = 12  # its value, "linvar 0.35"


def flash(control, theme: dict) -> None:
    """A knob or fader lights up briefly: a device's control has caught its value."""
    canvas = control.canvas
    try:
        canvas.configure(bg=theme["flash"])
        canvas.after(
            FLASH_MS, lambda: canvas.winfo_exists() and canvas.configure(bg=theme["panel"])
        )
    except tk.TclError:
        pass


class PlayerPanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_param: Callable[[str, float], None],
        on_volume: Callable[[float], None],
        on_switch: Callable[[str], None],
        on_page: Callable[[int], None],
        on_mode: Callable[[str], None] | None = None,
        on_pan: Callable[[float], None] | None = None,
    ) -> None:
        """`on_switch(letter)`: S R M solo of the strip; `on_pan` -1 … 1."""
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_param, self.on_volume = on_param, on_volume
        self.on_switch, self.on_page, self.on_mode = on_switch, on_page, on_mode
        self.on_pan = on_pan or (lambda pan: None)
        self.on_learn: Callable[[str], None] | None = None  # right click, *learn*
        self.on_sort: Callable[[], None] | None = None  # the head's *sort*
        self.on_fix: Callable[[str, str], None] | None = None  # *to fixed*: (name, row)
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.params: dict[int, pp.Param | None] = {}  # cell -> what it controls now
        self.locked: dict[str, tuple] = {}  # a var's or pattern's name -> (cell, Param, kind)
        self.cells: list[dict] = []  # every page's, 14 a page: effects, then synth
        self.groups: list[dict] = []  # a page each: its frame and the line below
        self.page = 0
        self.phase = True
        self._blink_job: str | None = None
        self._column: dict | None = None
        self._player: dict | None = None
        self._build()

    # --- building -----------------------------------------------------------------------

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
        from .mixer_panel import MIXER_FADER_H, Strip

        theme = self.theme
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.title = self._label(head, "no player", font=self.bold, fg=theme["fg"])
        self.title.pack(side="left")
        if self.on_mode is not None:  # mixer and launcher, in the same place
            view_tabs(head, theme, self.font, "player", self.on_mode)
        self.page_label = self._label(head, "")
        self._button(head, "▶", lambda: self.on_page(1)).pack(side="right")
        self.page_label.pack(side="right", padx=HALF)
        self._button(head, "◀", lambda: self.on_page(-1)).pack(side="right")
        sort = self._button(head, "sort", lambda: self.on_sort and self.on_sort())
        sort.configure(width=5)
        sort.pack(side="right", padx=(0, PAD))
        Tooltip(sort, lambda: "sort the controls as in the code", theme, self.font)

        body = tk.Frame(self, bg=theme["panel"])
        body.pack(fill="both", expand=True, pady=(HALF, 0))
        left = tk.Frame(body, bg=theme["panel"])
        left.pack(side="left", anchor="n")
        holder = tk.Frame(left, bg=theme["panel"])
        holder.grid(row=0, column=0, sticky="n")
        self.strip = Strip(
            holder,
            theme,
            "",
            self.on_pan,
            self.on_volume,
            self.on_switch,
            named=False,
            fader_height=MIXER_FADER_H,  # the mixer's strip, as high as there
        )
        heads = tk.Frame(left, bg=theme["panel"])
        heads.grid(row=0, column=1, sticky="n")
        self._label(heads, "").pack(side="top")  # level with the pages' headings
        self.row_labels = [self._label(heads, heading) for heading in ("effects", "synth")]
        for label in self.row_labels:  # synth below, on the faders
            label.pack(side="top", anchor="e", padx=(PAD, HALF), pady=(18, 30))
        # the strip's line, always; with the first page chosen it runs on to it
        self.strip_line = tk.Frame(left, bg=theme["fg"], height=LINE_HIGH)
        self.strip_line.grid(row=1, column=0, sticky="ew", pady=(LINE_GAP, LINE_BELOW))
        self.gap_line = tk.Frame(left, bg=theme["panel"], height=LINE_HIGH)
        self.gap_line.grid(row=1, column=1, sticky="ew", pady=(LINE_GAP, LINE_BELOW))
        self._left_high = holder

        self.master_holder = tk.Frame(body, bg=theme["panel"])  # the app puts the master there
        self.master_holder.pack(side="right", fill="y")
        self.master_strip = None
        right = tk.Frame(body, bg=theme["panel"])
        right.pack(side="left", fill="both", expand=True, anchor="n")
        # the scrollbar at the view's foot, where the mixer has it (switching keeps it still)
        self.scroll = ttk.Scrollbar(right, orient="horizontal", command=self.canvas_xview)
        self.scroll.pack(side="bottom", fill="x")
        self.canvas = tk.Canvas(right, bg=theme["panel"], highlightthickness=0, height=1)
        self.canvas.pack(side="top", fill="x", anchor="n")
        self.canvas.configure(xscrollcommand=self._scrolled)
        self.inner = tk.Frame(self.canvas, bg=theme["panel"])
        self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self._build_pages(1)

    def _scrolled(self, first, last) -> None:
        self.scroll.set(first, last)
        self._lines()

    def _build_pages(self, count: int) -> None:
        self._slots = pp.SLOTS  # the width they were built for
        for group in self.groups:
            group["frame"].destroy()
        self.cells, self.groups, self.params = [], [], {}
        for _page in range(max(1, count)):
            frame = tk.Frame(self.inner, bg=self.theme["panel"])
            frame.pack(side="left", anchor="n", padx=(0, GROUP))
            grid = tk.Frame(frame, bg=self.theme["panel"])
            grid.pack()
            heading = self._label(grid, "", anchor="w")
            heading.grid(row=0, column=0, columnspan=pp.SLOTS, sticky="w", padx=HALF)
            for row in range(1, 3):
                for column in range(pp.SLOTS):
                    self.cells.append(self._cell(grid, row, column))
            line = tk.Frame(frame, bg=self.theme["panel"], height=LINE_HIGH)
            line.pack(fill="x", pady=(LINE_GAP, LINE_BELOW))
            self.groups.append({"frame": frame, "line": line, "heading": heading})
        self.inner.update_idletasks()
        high = self._left_high.winfo_reqheight()  # the lines level with the strip's
        for group in self.groups:
            grid = group["frame"].winfo_children()[0]
            gap = max(LINE_GAP, high - grid.winfo_reqheight() + LINE_GAP)
            group["line"].pack_configure(pady=(gap, LINE_BELOW))
        self.inner.update_idletasks()
        self.canvas.configure(
            height=self.inner.winfo_reqheight(),
            scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()),
        )

    def _cell(self, parent: tk.Misc, row: int, column: int) -> dict:
        frame = tk.Frame(parent, bg=self.theme["panel"], highlightthickness=1)
        frame.grid(row=row, column=column, padx=HALF)  # 8 between cells
        index = len(self.cells)
        knob = Knob(frame, lambda unit: self._moved(index, unit), self.theme)
        knob.canvas.pack()
        knob.canvas.bind("<Button-3>", lambda event: self._menu(event, index))
        name = self._label(frame, "", fg=self.theme["fg"], width=NAME_CHARS)
        name.pack()
        value = self._label(frame, "", width=VALUE_CHARS)
        value.pack()
        cell = {"knob": knob, "name": name, "value": value, "frame": frame, "param": ""}
        Tooltip(frame, lambda: self._help(index), self.theme, self.font)
        return cell

    def _menu(self, event, index: int) -> None:
        """Right click on a control: *learn* a device's knob or fader for it."""
        name = self.cells[index]["param"]
        if not name or self.on_learn is None:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.theme["panel"], fg=self.theme["fg"])
        menu.add_command(label=f"learn {name}", command=lambda: self.learn(name))
        if self.on_fix is not None:
            row = "knobs" if index % (2 * pp.SLOTS) < pp.SLOTS else "faders"  # effects above
            menu.add_command(label=f"{name} to fixed", command=lambda: self.on_fix(name, row))
        menu.tk_popup(event.x_root, event.y_root)

    def learn(self, name: str) -> None:
        if self.on_learn is not None:
            self.on_learn(name)

    def _help(self, index: int) -> str:
        param = self.params.get(index)
        if param is None:
            return ""
        return f"{param.name}: {pp.text(param.lo)} … {pp.text(param.hi)}"

    # --- showing ------------------------------------------------------------------------

    focus = ""  # the parameter the cursor is in: its control has a frame

    def set_focus(self, name: str) -> None:
        """A frame round the control of parameter `name` ("" for none)."""
        self.focus = name
        for cell in self.cells:
            colour = self.theme["fg"] if name and cell["param"] == name else self.theme["panel"]
            cell["frame"].configure(highlightbackground=colour, highlightcolor=colour)

    def show(
        self,
        title: str,
        page: tuple[int, int],
        pages: list[list],
        column: dict | None = None,
        player: dict | None = None,
        colour: str = "",
        outside_from: int | None = None,
    ) -> None:
        """`pages`: per page 14 entries (effects row, then synth row) of
        (Param, value, movable, kind) or None for an empty place; `page`
        (chosen, count). `column`: the player's strip in the mixer (the
        `mixer` event's) or None; `player` its state. `kind`: what a value
        that is no number is; `colour` the track's (#rrggbb), for the name;
        `outside_from` the first page of parameters the code does not name
        (their line is grey)."""
        self.locked = {}
        self.outside_from = outside_from
        self.colour = colour
        self.title.configure(text=title, fg=colour or self.theme["fg"])
        number, count = page
        self.page = number
        self.page_label.configure(text=f"{number + 1}/{count}" if count > 1 else "")
        if len(self.groups) != max(1, len(pages)) or self._slots != pp.SLOTS:
            self._build_pages(len(pages))
        flat = [entry for entries in pages for entry in entries]
        for index, cell in enumerate(self.cells):
            self._show_cell(index, cell, flat[index] if index < len(flat) else None)
        self.show_strip(column, player)
        self.set_focus(self.focus)
        self._lines()
        self.after_idle(self._see_page)

    def set_mixed(self, mixed: bool) -> None:
        """Mixed in the code's order: the rows are knobs and faders, nothing more."""
        for label, text in zip(
            self.row_labels, ("knobs", "faders") if mixed else ("effects", "synth"), strict=True
        ):
            label.configure(text=text)

    def show_levels(self, levels: dict[str, list[float]]) -> None:
        """{player: [peak, rms]}: the strip's bar, the loudest of its players."""
        column = getattr(self, "_column", None) or {}
        names = column.get("players") or [column.get("name")]
        found = [levels[n] for n in names if n in levels]
        self.strip.show_level(
            max((p for p, _r in found), default=0.0), max((r for _p, r in found), default=0.0)
        )

    def show_strip(self, column: dict | None, player: dict | None) -> None:
        self._column, self._player = column, player
        if column is None:
            self.strip.update({"name": "no strip", "players": [""]}, None, False, True)
            self.strip.fader.show(None, untouched=True)
            self.strip.value.configure(text="")
            return
        colour = getattr(self, "colour", "")
        if self.strip.update(column, player, False, self.phase, colour) and self._blink_job is None:
            self._blink_job = self.after(BLINK_MS, self._blink)

    def _blink(self) -> None:
        self._blink_job = None
        if not self.winfo_exists():
            return
        self.phase = not self.phase
        self.show_strip(self._column, self._player)
        if self._blink_job is None:
            self.phase = True

    def _lines(self) -> None:
        """The chosen page underlined; on the first, at the left, one line
        with the strip's."""
        theme = self.theme
        start = getattr(self, "outside_from", None)
        dim = blend(theme["panel"], theme["fg"], 0.2)  # a page in the code, not chosen
        for number, group in enumerate(self.groups):
            if number == self.page:  # the chosen one: white, wherever it is
                colour = theme["fg"]
            elif start is not None and number >= start:  # not in the code: fainter
                colour = blend(theme["panel"], theme["gutter"], 0.35)
            else:
                colour = dim
            group["line"].configure(bg=colour)
        for number, group in enumerate(self.groups):  # where each kind begins
            text = ""
            if number == 0 and start != 0:
                text = "in code"
            elif number == start:
                text = "more" if start else "not in code"
            group["heading"].configure(text=text)
        joined = self.page == 0 and self.canvas.xview()[0] <= 0.0
        self.strip_line.configure(bg=theme["fg"] if self.page == 0 else dim)
        self.gap_line.configure(bg=theme["fg"] if joined else theme["panel"])
        if len(self.groups) <= 1:  # one page: the line goes under it all the same
            self.groups[0]["line"].configure(bg=theme["fg"])
            self.gap_line.configure(bg=theme["fg"])

    def _see_page(self) -> None:
        """Scrolls as little as needed to show the chosen page whole."""
        if not self.groups or not self.winfo_exists():
            return
        group = self.groups[min(self.page, len(self.groups) - 1)]["frame"]
        width = max(1, self.inner.winfo_reqwidth())
        left, right = (x * width for x in self.canvas.xview())
        start, end = group.winfo_x(), group.winfo_x() + group.winfo_reqwidth()
        if start < left:
            self.canvas.xview_moveto(start / width)
        elif end > right:
            self.canvas.xview_moveto(max(0, end - (right - left)) / width)
        self._lines()

    def _show_cell(self, index: int, cell: dict, entry) -> None:
        cell["param"] = entry[0].name if entry is not None else ""
        if entry is None:
            self.params[index] = None
            cell["name"].configure(text="")
            cell["value"].configure(text="")
            cell["knob"].show(None)
            return
        param, value, movable, kind = entry
        self.params[index] = param if movable else None
        if not movable:
            self.locked[param.name] = (index, param, kind)
        cell["name"].configure(text=param.name[:NAME_CHARS])
        cell["value"].configure(text=pp.text(value) if movable else kind)
        cell["knob"].show(None if value is None else param.unit(value), untouched=not movable)

    def pickup(self, control: str, slot: int) -> None:
        """A device's control (fader or knob, slot 1-8) took its value over."""
        if slot == 1:
            flash(self.strip.fader if control == "fader" else self.strip.knob, self.theme)
            return
        index = self.page * 2 * pp.SLOTS + slot - 2 + (pp.SLOTS if control == "fader" else 0)
        if 0 <= index < len(self.cells):
            flash(self.cells[index]["knob"], self.theme)

    def follow(self, values: dict) -> None:
        """The values the player's vars and patterns have now: their knobs
        move along, locked (a move would write over the var)."""
        for name, number in values.items():
            found = self.locked.get(name)
            if found is None or number is None:
                continue
            index, param, kind = found
            cell = self.cells[index]
            cell["knob"].show(param.unit(number), untouched=True)
            cell["value"].configure(text=f"{kind} {pp.text(round(number, 2))}")

    def _moved(self, index: int, unit: float) -> None:
        param = self.params.get(index)
        if param is None:
            return
        value = param.value(unit)
        self.cells[index]["value"].configure(text=pp.text(value))
        self.on_param(param.name, value)

    def canvas_xview(self, *args):
        """The scrollbar moves the canvas (made after it, to keep its place)."""
        return self.canvas.xview(*args)
