"""The player view (F7, `jcpar` in code): the parameters of the player
the cursor is in, as controls for the mouse.

Left the player's mixer strip, as in the mixer view (it always stays); right
one page of controls: two rows, the effects above, the synth's parameters
below (where a device has its faders; player_params.py says which), only
those the code names, packed without gaps. The head turns the pages
(page_bar.py) and has a "+" for a parameter the code does not name yet. On
the page a device works each control has a small mark in the device's
colour: K3 is its knob 3, F3 its fader 3. It draws what it is told and
hands every move back through callbacks; the app writes the value into the
code and to the player, the strip's moves go to the mixer.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from . import menu_guard
from . import player_params as pp
from .grid_view import BLINK_MS
from .meter_scale import level_of
from .page_bar import PageBar
from .view_style import HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs
from .widgets import Knob, Tooltip

AREA_LINE = 1  # the frame round what a device reaches
MARK_FONT_SIZE = 7  # K3 / F3 on the device's page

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
        """`on_switch(letter)`: S R M solo of the strip; `on_pan` -1 … 1;
        `on_page(step)` turns the screen's page."""
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_param, self.on_volume = on_param, on_volume
        self.on_switch, self.on_page, self.on_mode = on_switch, on_page, on_mode
        self.on_pan = on_pan or (lambda pan: None)
        self.on_learn: Callable[[str], None] | None = None  # right click, *learn*
        self.on_sort: Callable[[], None] | None = None  # the head's *sort*
        self.on_all: Callable[[], None] | None = None  # the head's *all*
        self.on_fix: Callable[[str, str], None] | None = None  # *to controls*: (name, row)
        self.on_remove: Callable[[str], None] | None = None  # *remove*: out of the line
        self.on_add: Callable[[], None] | None = None  # the head's "+"
        self.on_go: Callable[[int], None] = lambda page: None  # a dot, or → n
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.params: dict[int, pp.Param | None] = {}  # cell -> what it controls now
        self.locked: dict[str, tuple] = {}  # a var's or pattern's name -> (cell, Param, kind)
        self.cells: list[dict] = []  # the page's: effects row, then synth row
        self.page = 0
        self.device_page: int | None = None  # the page a device works, None: none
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
            bg=self.theme["bg"],
            fg=self.theme["fg"],
            cursor="hand2",
            padx=4,  # as the page bar's "+ page"
        )
        button.bind("<Button-1>", lambda e: command())
        return button

    def _build(self) -> None:
        from .mixer_panel import MIXER_FADER_H, Strip

        theme = self.theme
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.head = head  # stays when the view is folded away (app: fold_views)
        name = self._label(head, "Player", font=self.bold, fg=theme["fg"])
        name.pack(side="left", padx=(0, 12))  # as the other views: its name first
        self.title = self._label(head, "no player", font=self.bold, fg=theme["fg"])
        self.title.pack(side="left")
        self.devices = tk.Frame(head, bg=theme["panel"])  # which device works it
        self.devices.pack(side="left", padx=(16, 0))
        if self.on_mode is not None:  # mixer and launcher, in the same place
            self.tabs = view_tabs(head, theme, self.font, "player", self.on_mode)
        # grow: every page side by side, wider than the view; the bar scrolls
        self._grow, self._grow_count, self._scroll_page = False, 1, 0
        self.pages = PageBar(head, theme, self.font, self._turn, self._go)
        self.pages.pack(side="right", padx=(0, PAD))
        add = self._button(head, "+ parameter", lambda: self.on_add and self.on_add())
        add.pack(side="right", padx=(0, PAD))
        Tooltip(add, lambda: "a parameter the code does not name yet", theme, self.font)
        self.add_button = add
        sort = self._button(head, "as in code", lambda: self.on_sort and self.on_sort())
        sort.pack(side="right", padx=(0, PAD))
        Tooltip(sort, lambda: "the controls in the code's order again", theme, self.font)
        every = self._button(head, "all", lambda: self.on_all and self.on_all())
        every.pack(side="left", padx=(PAD, 0))  # beside the title: the middle is the fold arrow's
        Tooltip(every, lambda: "every parameter of the synth, also what the line does not name "
                               "(dimmed); moving one writes it", theme, self.font)  # fmt: skip
        self.all_button = every

        body = tk.Frame(self, bg=theme["panel"])
        body.pack(fill="both", expand=True, pady=(HALF, 0))
        left = tk.Frame(body, bg=theme["panel"])
        left.pack(side="left", anchor="n")
        holder = tk.Frame(left, bg=theme["panel"])
        holder.grid(row=0, column=0, sticky="n", pady=(HALF, 0))  # level with the master
        self.strip_holder = holder  # away while no player is at the cursor
        self.on_code: Callable[[], None] | None = None  # the strip's ↳: the player's code
        self.strip = Strip(
            holder,
            theme,
            "",
            self.on_pan,
            self.on_volume,
            self.on_switch,
            fader_height=MIXER_FADER_H,  # the mixer's strip, as high as there, its name
            # on top as there too: its fader level with the master's
            on_jump=lambda _key: self.on_code() if self.on_code is not None else None,
            jumps=("code",),
        )
        # no names at the rows: the controls say what they are; a gap to the strip
        tk.Frame(left, bg=theme["panel"], width=PAD + HALF).grid(row=0, column=1)

        self.master_holder = tk.Frame(body, bg=theme["panel"])  # the app puts the master there
        self.master_holder.pack(side="right", fill="y")
        self.master_strip = None
        self.canvas = tk.Canvas(body, bg=theme["panel"], highlightthickness=0, height=1, width=1)
        self.canvas.pack(side="left", anchor="n")
        # room above and below the cells for the device's frame, HALF off them
        self.grid_frame = tk.Frame(self.canvas, bg=theme["panel"], pady=HALF + AREA_LINE)
        self.canvas.create_window(0, 0, window=self.grid_frame, anchor="nw")
        self.empty = self._label(body, "", justify="left", anchor="nw")
        self.empty.pack(side="left", anchor="n", padx=PAD)
        self.width = pp.SLOTS  # columns of cells: a page's, or every page's (grow)
        self.first_page = 0  # the page of the first column
        self.window: tuple[int, int, str] | None = None  # (first column, width, colour)
        self._lines: list[tk.Frame] = []
        for widget in (self, body, self.grid_frame, self.canvas):
            self.pages.wheel(widget)
        self._build_cells()

    def _build_cells(self, width: int | None = None) -> None:
        self._slots = pp.SLOTS  # the width they were built for
        self.width = width or pp.SLOTS
        for cell in self.cells:
            cell["frame"].destroy()
        self.cells, self.params = [], {}
        for row in range(2):
            for column in range(self.width):
                self.cells.append(self._cell(self.grid_frame, row, column))

    def _cell(self, parent: tk.Misc, row: int, column: int) -> dict:
        frame = tk.Frame(parent, bg=self.theme["panel"], highlightthickness=1)
        gap = HALF + (2 * PAD if column and column % pp.SLOTS == 0 else 0)  # pages apart
        frame.grid(row=row, column=column, padx=(gap, HALF))  # 8 between cells
        index = len(self.cells)
        knob = Knob(frame, lambda unit: self._moved(index, unit), self.theme)
        knob.canvas.pack()
        knob.canvas.bind("<Button-3>", lambda event: self._menu(event, index))
        name = self._label(frame, "", fg=self.theme["fg"], width=NAME_CHARS)
        name.pack()
        value = self._label(frame, "", width=VALUE_CHARS)
        value.pack()
        mark = tk.Label(frame, text="", bg=self.theme["panel"],
                        font=(self.font[0], MARK_FONT_SIZE, "bold"))  # fmt: skip
        letter = "K" if row == 0 else "F"
        cell = {"knob": knob, "name": name, "value": value, "frame": frame, "param": "",
                "mark": mark, "letter": letter, "column": column,
                "mark_text": f"{letter}{column % pp.SLOTS + 2}"}  # fmt: skip
        Tooltip(frame, lambda: self._help(index), self.theme, self.font)
        self.pages.wheel(knob.canvas)
        return cell

    def _menu(self, event, index: int) -> None:
        """Right click on a control: *learn* a device's knob or fader for it,
        put it on the controls, or take it out of the line."""
        name = self.cells[index]["param"]
        if not name or self.on_learn is None:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.theme["panel"], fg=self.theme["fg"])
        menu.add_command(label=f"learn {name}", command=lambda: self.learn(name))
        if self.on_fix is not None:
            row = "knobs" if index < self.width else "faders"  # effects above
            menu.add_command(label=f"{name} to controls", command=lambda: self.on_fix(name, row))
        if self.on_remove is not None:
            menu.add_command(label=f"remove {name}", command=lambda: self.on_remove(name))
        menu_guard.popup(menu, event.x_root, event.y_root)

    def learn(self, name: str) -> None:
        if self.on_learn is not None:
            self.on_learn(name)

    def _help(self, index: int) -> str:
        param = self.params.get(index)
        if param is None:
            return ""
        text = f"{param.name}: {pp.text(param.lo)} … {pp.text(param.hi)}"
        return f"{text} · {param.doc}" if param.doc else text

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
        entries: list,
        column: dict | None = None,
        player: dict | None = None,
        colour: str = "",
        device: tuple[int | None, str] = (None, ""),
        first_page: int = 0,
        window: tuple[int, int, str] | None = None,
        grow: bool = False,
    ) -> None:
        """`entries`: the shown page's places (effects row, then synth row) of
        (Param, value, movable, kind) or None for an empty place; `page`
        (shown, count). `column`: the player's strip in the mixer (the
        `mixer` event's) or None; `player` its state. `kind`: what a value
        that is no number is; `colour` the track's (#rrggbb), for the name;
        `device`: (the page a device works or None, its colour). Grow:
        `entries` has every page's columns side by side, from `first_page`;
        `window` (first column, width, colour): what the device reaches."""
        self.locked = {}
        self.colour = colour
        self.title.configure(text=title, fg=colour or self.theme["fg"])
        number, count = page
        self.page = number
        self.device_page, device_colour = device
        self._grow, self._grow_count = grow, count
        if grow:  # every page is there, side by side: the bar scrolls to one
            self._scroll_page = min(self._scroll_page, count - 1)
            self.pages.show(self._scroll_page, count, self.device_page, device_colour)
        else:
            self.pages.show(number, count, self.device_page, device_colour)
        width = max(pp.SLOTS, len(entries) // 2)
        if self._slots != pp.SLOTS or width != self.width:
            self._build_cells(width)
        self.first_page, self.window = first_page, window
        for index, cell in enumerate(self.cells):
            self._show_cell(index, cell, entries[index] if index < len(entries) else None)
        self._marks(device_colour if self.device_page == number else "")
        self._fit_canvas(grow)
        self.after_idle(self._frame_window)
        if grow and count > 1:
            self.after_idle(lambda: self._scroll(self._scroll_page))
        if column is None:  # no strip, no parameters: where they come from
            hint = "cursor on a player's line · its strip and parameters"
        else:
            hint = "" if any(entries) else "no parameters yet · + adds one"
        self.empty.configure(text=hint)
        self.show_strip(column, player)
        self.set_focus(self.focus)

    def _turn(self, step: int) -> None:
        """◀ ▶ and the wheel: grown, the view scrolls a page; else the app turns it."""
        if self._grow and self._grow_count > 1:
            self._scroll(self._scroll_page + step)
        else:
            self.on_page(step)

    def _go(self, page: int) -> None:
        if self._grow and self._grow_count > 1:
            self._scroll(page)
        else:
            self.on_go(page)

    def _scroll(self, page: int) -> None:
        """Grown: the view to the page's first column (the pages lie side by side)."""
        page = max(0, min(self._grow_count - 1, page))
        self._scroll_page = page
        self.pages.show(page, self._grow_count, self.device_page, self.pages.colour)
        column = page * pp.SLOTS - self.first_page * pp.SLOTS
        frames = [c["frame"] for c in self.cells
                  if c["column"] >= column and c["frame"].winfo_ismapped()]  # fmt: skip
        total = self.grid_frame.winfo_reqwidth()
        if not frames or total <= 1:
            return
        x = max(0, min(f.winfo_x() for f in frames) - HALF)
        self.canvas.xview_moveto(0.0 if page == 0 else x / total)

    def _fit_canvas(self, grow: bool) -> None:
        self.grid_frame.update_idletasks()
        wide, high = self.grid_frame.winfo_reqwidth(), self.grid_frame.winfo_reqheight()
        self.canvas.configure(height=high, scrollregion=(0, 0, wide, high))
        if grow:
            self.empty.pack_forget()
            self.canvas.pack_configure(fill="x", expand=True)
        else:
            self.canvas.configure(width=wide)
            self.canvas.pack_configure(fill="none", expand=False)
            if not self.empty.winfo_ismapped():
                self.empty.pack(side="left", anchor="n", padx=PAD)

    def _in_window(self, cell: dict) -> int | None:
        """The device's slot (2 …) of a cell in the window, else None."""
        if self.window is None:
            return None
        column = self.first_page * pp.SLOTS + cell["column"] - self.window[0]
        return column + 2 if 0 <= column < self.window[1] else None

    def _frame_window(self) -> None:
        """The frame round the device's columns, and them in sight."""
        for line in self._lines:
            line.destroy()
        self._lines = []
        if not self.winfo_exists() or self.window is None:
            return
        self.grid_frame.update_idletasks()
        left = self.grid_frame.winfo_rootx()
        shown = [
            c["frame"]
            for c in self.cells
            if self._in_window(c) is not None and c["frame"].winfo_ismapped()
        ]
        if not shown:  # empty places take no room: no frame to draw
            return
        x = min(f.winfo_rootx() for f in shown) - left - HALF
        w = max(f.winfo_rootx() + f.winfo_width() for f in shown) - left + HALF - x
        y, h = 0, self.grid_frame.winfo_height()
        colour = self.window[2]
        for box in ((x, y, w, AREA_LINE), (x, y + h - AREA_LINE, w, AREA_LINE),
                    (x, y, AREA_LINE, h), (x + w - AREA_LINE, y, AREA_LINE, h)):  # fmt: skip
            line = tk.Frame(self.grid_frame, bg=colour)
            line.place(x=box[0], y=box[1], width=box[2], height=box[3], bordermode="outside")
            self._lines.append(line)
        total, seen = self.grid_frame.winfo_reqwidth(), self.canvas.winfo_width()
        if total > seen > 1:
            start, end = self.canvas.xview()
            if x < start * total or x + w > end * total:
                self.canvas.xview_moveto(max(0.0, min(x, total - seen)) / total)

    def _marks(self, colour: str) -> None:
        """K3 / F3 on each control a device works (`colour` "": none)."""
        for cell in self.cells:
            slot = self._in_window(cell)
            if slot is not None and cell["param"]:
                text = f"{cell['letter']}{slot}"
                cell["mark"].configure(text=text, fg=self.window[2])
                cell["mark"].place(relx=1.0, x=0, y=0, anchor="ne")
            elif self.window is None and colour and cell["param"]:
                cell["mark"].configure(text=cell["mark_text"], fg=colour)
                cell["mark"].place(relx=1.0, x=0, y=0, anchor="ne")
            else:
                cell["mark"].place_forget()

    def show_levels(self, levels: dict[str, list[float]]) -> None:
        """{player: [peak, rms]}: the strip's bar, a group's players together."""
        column = getattr(self, "_column", None) or {}
        names = column.get("players") or [column.get("name")]
        self.strip.show_level(*level_of(levels, names))

    def show_strip(self, column: dict | None, player: dict | None) -> None:
        self._column, self._player = column, player
        if column is None:  # no player: no strip that looks as if it worked
            self.strip.update({"name": "", "players": [""]}, None, False, True)
            self.strip.fader.show(None, untouched=True)
            self.strip.value.configure(text="")
            self.strip_holder.grid_remove()
            return
        self.strip_holder.grid()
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

    def set_all(self, on: bool) -> None:
        """*all* lit while the synth's other parameters are shown too."""
        theme = self.theme
        self.all_button.configure(
            bg=theme["fg"] if on else theme["bg"], fg=theme["bg"] if on else theme["fg"]
        )

    def _show_cell(self, index: int, cell: dict, entry) -> None:
        cell["param"] = entry[0].name if entry is not None else ""
        if entry is None:  # an empty place takes no room: the controls sit together
            self.params[index] = None
            cell["frame"].grid_remove()
            return
        cell["frame"].grid()
        param, value, movable, kind = entry
        self.params[index] = param if movable else None
        if not movable:
            self.locked[param.name] = (index, param, kind)
        cell["name"].configure(text=param.name[:NAME_CHARS])
        cell["value"].configure(text=pp.text(value) if movable else kind)
        cell["knob"].show(None if value is None else param.unit(value),
                          untouched=not movable or kind == pp.UNSET)  # fmt: skip

    def pickup(self, control: str, slot: int) -> None:
        """A device's control (fader or knob, slot 1-8) took its value over."""
        if slot == 1:
            flash(self.strip.fader if control == "fader" else self.strip.knob, self.theme)
            return
        if self.window is not None:
            column = self.window[0] + slot - 2 - self.first_page * pp.SLOTS
        elif self.device_page in (None, self.page):
            column = slot - 2
        else:  # the device works a page not shown
            return
        if not 0 <= column < self.width:
            return
        index = column + (self.width if control == "fader" else 0)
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
