"""The launcher view (F6, with the player view and the mixer): the launch
tab's whole grid without a device, as many columns and rows as there are,
behind scroll bars.

A head per column (its player), a pad per clip as a grid controller lights
it (blinking while it waits for the bar), a scene button per row, a stop
button under each column (at the bar, Shift: mute) and one under the
scenes for all. Shift+click does the other thing, as the device's shift
button. It draws what the app's
`launch_view` gives and hands every press back.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont
from tkinter import ttk

from .grid_view import BLINK_MS, PAD_CHARS, mix, pad_look
from .view_style import HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs
from .widgets import Tooltip, hover_ring

MIN_ROWS = 4  # an empty grid still shows a few rows to fill
WIDEST = 18  # characters a pad grows to when the view has the room


def shortened(text: str, chars: int) -> str:
    """`text` in `chars` characters, an ellipsis where it was cut."""
    return text if len(text) <= chars else text[: max(1, chars - 1)] + "…"


def pad_texts(cells: dict, width: int, rows: int) -> dict[tuple[int, int], str]:
    """The label each pad shows: a block over several columns side by side
    (the same state, colour and label) says it once, in its first pad."""
    texts = {}
    for (column, row), (state, colour, label) in cells.items():
        before = cells.get((column - 1, row))
        texts[(column, row)] = "" if label and before == (state, colour, label) else label
    return texts


AREA_LINE = 1  # the frame round what a device's pads show


def _only_when_needed(bar: ttk.Scrollbar, **place) -> Callable[[str, str], None]:
    """A scroll command that shows `bar` (packed with `place`) only while
    not everything is in sight."""

    def scroll(first: str, last: str) -> None:
        bar.set(first, last)
        needed = float(first) > 0.0 or float(last) < 1.0
        if needed and not bar.winfo_manager():
            bar.pack(**place)
        elif not needed and bar.winfo_manager():
            bar.pack_forget()

    return scroll


SCENE_CHARS = 10  # the scene button with a name: ▶ and 8 letters


class LauncherPanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_launch: Callable[[dict], None],
        on_view: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_launch = on_launch
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.columns: list[str] = []
        self.head_colours: dict[str, str] = {}
        self.cells: dict[tuple[int, int], tuple[str, str, str]] = {}
        self.pads: dict[tuple[int, int], tk.Label] = {}
        self.heads: list[tk.Label] = []
        self.scenes: list[tk.Label] = []
        self.stops: list[tk.Label] = []  # under each column; the last stops them all
        self._shape: tuple = ()
        self._shown: dict = {}
        self.phase = True
        self._blink_job: str | None = None
        self.chars = PAD_CHARS  # a pad's width in characters, as the room allows
        self.scene_names: dict[int, str] = {}  # row -> its `# [scene name]`
        self.scene_colours: dict[int, str] = {}  # row -> #rrggbb of its heading
        self.on_resize: Callable[[], None] | None = None  # more or fewer rows: its height
        # what a device's pads reach: [(first column, first row, columns, rows, colour)]
        self.areas: list[tuple[int, int, int, int, str]] = []
        self._area_lines: list[tk.Frame] = []
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.head = head  # stays when the view is folded away (app: fold_views)
        tk.Label(head, text="Launcher", font=self.bold, fg=theme["fg"], bg=theme["panel"]).pack(
            side="left"
        )
        if on_view is not None:
            self.tabs = view_tabs(head, theme, self.font, "launcher", on_view)
        area = tk.Frame(self, bg=theme["panel"])
        area.pack(fill="both", expand=True, pady=(HALF, 0))
        self.canvas = tk.Canvas(area, bg=theme["panel"], highlightthickness=0, height=1)
        self.yscroll = down = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        across = ttk.Scrollbar(area, orient="horizontal", command=self.canvas.xview)
        self.master_holder = tk.Frame(area, bg=theme["panel"])  # the app puts the master there
        self.master_holder.pack(side="right", fill="y")
        self.master_strip = None
        self.canvas.pack(side="left", fill="both", expand=True)
        # the bars only while there is something to scroll to
        self.canvas.configure(
            xscrollcommand=_only_when_needed(
                across, side="bottom", fill="x", before=self.master_holder
            ),
            yscrollcommand=_only_when_needed(down, side="right", fill="y", before=self.canvas),
        )
        self.body = tk.Frame(self.canvas, bg=theme["panel"])
        self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self._fit(), add=True)
        self.empty = tk.Label(
            self.body,
            text="no players in the text yet",
            font=self.font,
            fg=theme["muted"],
            bg=theme["panel"],
        )

    # --- showing ------------------------------------------------------------------------

    def show_grid(self, columns: list[str], lights: list, colours: dict | None = None) -> None:
        """[column, row, state, colour, label] per pad (1-based), as for a device;
        `colours`: {column name: #rrggbb} for the heads (the tracks' colours)."""
        self.columns = list(columns)
        self.head_colours = dict(colours or {})
        self.cells = {
            (int(c), int(r)): (str(s), str(k or ""), str(label or ""))
            for c, r, s, k, label in lights
        }
        rows = max([MIN_ROWS, *(r for _c, r in self.cells)])
        width = (
            max(len(self.columns), *(c for c, _r in self.cells), 0)
            if self.cells
            else len(self.columns)
        )
        shape = (width, rows)
        if shape != self._shape:
            grown = shape[1:] != self._shape[1:]
            self._shape = shape
            self._build(width, rows)
            if grown and self.on_resize is not None:
                self.after_idle(self.on_resize)
        for number, head in enumerate(self.heads, start=1):
            name = self.columns[number - 1] if number <= len(self.columns) else ""
            head.configure(
                text="" if name == "-" else shortened(name or "code", self.chars),
                fg=self.head_colours.get(name) or self.theme["fg"],
            )
        self._paint()
        self._paint_scenes()  # a row that got or lost its clips
        self.after_idle(self._frame_areas)
        blinking = any(s in ("starting", "stopping") for s, _k, _l in self.cells.values())
        if blinking and self._blink_job is None:
            self._blink_job = self.after(BLINK_MS, self._blink)

    def set_areas(self, areas: list[tuple[int, int, int, int, str]]) -> None:
        """The part of the grid each device's pads show, framed in its colour."""
        if list(areas) != self.areas:
            self.areas = list(areas)
            self.after_idle(self._frame_areas)

    def _frame_areas(self) -> None:
        for line in self._area_lines:
            line.destroy()
        self._area_lines = []
        if not self.winfo_exists() or not self._shape or not self.pads:
            return
        width, rows = self._shape
        self.body.update_idletasks()
        for left, top, columns, high, colour in self.areas:
            right, bottom = min(width, left + columns - 1), min(rows, top + high - 1)
            if left > right or top > bottom:
                continue
            first, last = self.pads[(left, top)], self.pads[(right, bottom)]
            x, y = first.winfo_x() - 1, first.winfo_y() - 1
            w = last.winfo_x() + last.winfo_width() + 1 - x
            h = last.winfo_y() + last.winfo_height() + 1 - y
            for box in ((x, y, w, AREA_LINE), (x, y + h - AREA_LINE, w, AREA_LINE),
                        (x, y, AREA_LINE, h), (x + w - AREA_LINE, y, AREA_LINE, h)):  # fmt: skip
                line = tk.Frame(self.body, bg=colour or self.theme["fg"])
                line.place(x=box[0], y=box[1], width=box[2], height=box[3])
                self._area_lines.append(line)

    def _fit(self) -> None:
        """The pads share the view's width, from PAD_CHARS up to WIDEST characters."""
        width = self._shape[0] if self._shape else 0
        if not width or not self.pads:
            return
        char = max(1, tkfont.Font(font=self.font).measure("0"))
        # a column is as wide as its widest cell (the bold head), border and ring included
        cells = [next(iter(self.pads.values())), *self.heads[:1]]
        column = max(cell.winfo_reqwidth() for cell in cells)
        side = (self.scenes[0].winfo_reqwidth() if self.scenes else 4 * char) + 4 * char
        room = self.canvas.winfo_width() - side  # the scene buttons and a margin
        chars = max(PAD_CHARS, min(WIDEST, int(self.chars * room / (width * column))))
        if chars != self.chars:
            self.chars = chars
            for label in (*self.pads.values(), *self.heads, *self.stops[:width]):
                label.configure(width=chars)
            self._shown = {}
            self.show_grid(self.columns, self._lights(), self.head_colours)
        self.after_idle(self._frame_areas)

    def _lights(self) -> list:
        return [[c, r, s, k, label] for (c, r), (s, k, label) in self.cells.items()]

    def _build(self, width: int, rows: int) -> None:
        for child in self.body.winfo_children():
            if child is not self.empty:
                child.destroy()
        self.pads, self.heads, self.scenes, self.stops, self._shown = {}, [], [], [], {}
        if not width:  # nothing to launch or stop: no buttons either
            self.empty.grid(row=0, column=0)
            return
        self.empty.grid_remove()
        for column in range(1, width + 1):
            head = self._cell(0, column, "", self.theme["fg"], bold=True)
            head.configure(bg=self.theme["panel"], cursor="")
            self.heads.append(head)
            for row in range(1, rows + 1):
                pad = self._cell(row, column, "", self.theme["fg"])
                pad.bind("<Button-1>", lambda e, c=column, r=row: self._press(e, pad=[c, r]))
                Tooltip(pad, lambda p=(column, row): self.cells.get(p, ("", "", ""))[2],
                        self.theme, self.font)  # fmt: skip
                self.pads[(column, row)] = pad
        for column in range(1, width + 2):  # a stop per column, the last for all
            stop = self._cell(rows + 1, column, "■", self.theme["fg"])
            stop.configure(bg=self.theme["bg"], width=self.chars if column <= width else 2)
            stop.grid_configure(pady=(PAD, 1))  # a gap: stops are not pads
            if column <= width:
                stop.bind("<Button-1>", lambda e, c=column: self._press(e, track=c))
            else:  # all: apart and in the colours of panic, so nobody hits it by chance
                stop.configure(fg=self.theme["error"], bg=self.theme["error_bg"])
                stop.grid_configure(padx=(PAD, 1))
                stop.bind("<Button-1>", lambda e: self._press(e, stop_all=True))
            Tooltip(
                stop,
                lambda c=column: "stop at bar" if c <= width else "stop all",
                self.theme,
                self.font,
            )
            self.stops.append(stop)
        for row in range(1, rows + 1):
            scene = self._cell(row, width + 1, "▶", self.theme["fg"])
            scene.configure(width=2, bg=self.theme["bg"])
            scene.bind("<Button-1>", lambda e, r=row: self._press(e, scene=r))
            Tooltip(scene, lambda r=row: f"scene {r} {self.scene_names.get(r, '')}".rstrip(),
                    self.theme, self.font)  # fmt: skip
            self.scenes.append(scene)
        self._paint_scenes()
        self.body.update_idletasks()
        self.canvas.configure(
            scrollregion=(0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight())
        )
        self.after_idle(self._fit)

    def set_scenes(self, names: dict[int, str], colours: dict[int, str]) -> None:
        """The scene buttons' names (`# [scene name]`) and colours, by row."""
        if (names, colours) != (self.scene_names, self.scene_colours):
            self.scene_names, self.scene_colours = dict(names), dict(colours)
            self._paint_scenes()

    def _paint_scenes(self) -> None:
        """▶ and the scene's name, in its colour, readable from the stage; a
        row with nothing to launch has no button."""
        named = bool(self.scene_names)
        rows_used = {r for _c, r in self.cells}
        for row, button in enumerate(self.scenes, start=1):
            name = self.scene_names.get(row, "")
            used = row in rows_used or name
            text = f"▶ {shortened(name, SCENE_CHARS - 2)}" if name else "▶"
            button.configure(
                text=text if used else "",
                width=SCENE_CHARS if named else 2,
                anchor="w" if named else "center",
                fg=self.scene_colours.get(row) or self.theme["fg"],
                cursor="hand2" if used else "",
            )

    def _cell(self, row: int, column: int, text: str, fg: str, bold: bool = False) -> tk.Label:
        label = tk.Label(
            self.body,
            text=text,
            width=self.chars,
            font=self.bold if bold else self.font,
            fg=fg,
            bg=self.theme["led_off"],
            cursor="hand2",
            pady=3,
        )
        label.grid(row=row, column=column, padx=0, pady=0, sticky="nsew")
        hover_ring(label, self.theme)  # the ring stands for the old gap of 1 px
        return label

    def _blink(self) -> None:
        self._blink_job = None
        if not self.winfo_exists():
            return
        self.phase = not self.phase
        self._paint()
        if any(s in ("starting", "stopping") for s, _k, _l in self.cells.values()):
            self._blink_job = self.after(BLINK_MS, self._blink)
        else:
            self.phase = True

    def _paint(self) -> None:
        theme = self.theme
        texts = pad_texts(self.cells, *self._shape) if self._shape else {}
        empty = mix(theme["led_off"], theme["panel"], 0.35)  # no clip: barely there
        for place, pad in self.pads.items():
            state, colour, label = self.cells.get(place, ("off", "", ""))
            bg, fg = pad_look(state, colour, theme["led_off"], theme["meter_clip"], self.phase)
            if place not in self.cells:
                bg = empty
            options = {"bg": bg, "fg": fg, "text": shortened(texts.get(place, ""), self.chars)}
            if self._shown.get(place) != options:
                self._shown[place] = options
                pad.configure(**options)

    # --- input ---------------------------------------------------------------------------

    def _press(self, event, **what) -> None:
        """A pad, head or scene; Shift does the other thing."""
        other = bool(getattr(event, "state", 0) & 0x1)
        self.on_launch({**what, "other": other})
