"""Tools > Piano roll: a melodic player's line as notes over time
(piano_edit.py). Rows are scale degrees, named after the scale's notes;
the time runs to the right on a grid.

Mouse: a click on an empty place sets a note one grid step long, dragging
right makes it longer; a note dragged moves (in time and pitch), dragged
at its right edge it gets longer or shorter; a double or right click takes
it out. The row below sets a parameter per note (its name typed in the
field at its left). Keys: arrows move the frame, space sets or takes out
the note there, Ctrl+Enter applies, Escape closes. A roll wider than the
window scrolls (bar, Shift+wheel). ▶ plays the roll on a hidden player
from the next bar while the line's own player plays on; the cue switch
sends it to the headphones only. *apply* writes it into the line (or a
new player) and stops the preview."""

from __future__ import annotations

import copy
import math
import time
import tkinter as tk
from collections.abc import Callable
from fractions import Fraction
from tkinter import ttk

from . import piano_edit as pe
from . import theme as themes
from .history import History
from .keyboard_window import IN_SCALE_BLACK, OUT_OF_SCALE  # the keyboard's colours
from .keys import caps_safe
from .param_lanes import LANE_H, Lanes
from .theme import FONT_FAMILY, UI_FONT_SIZE, blend
from .widgets import CueSwitch, Tooltip, escape_closes

KEY_W = 64  # the rows' names
KEYS_W = 112  # the keys view: keyboard, note, degree
KEYBOARD_W = 30  # the keys drawn
BLACK = (1, 3, 6, 8, 10)  # the black keys' semitones above C
TAIL_W = 8
VBAR_W = 12  # the rows' scrollbar at the right
ROW_H = 14
TOP_H = 16
CELL_MIN, CELL_MAX = 8, 40  # a grid step, in pixels
MIN_W = 760
EDGE = 5  # pixels at a note's right end that drag its length, at least
EDGE_MAX = 14
CODE_CHARS = 80
GRIDS = ("1", "1/2", "1/3", "1/4", "1/6", "1/8", "1/12", "1/16")
STRENGTHS = ("100%", "75%", "50%", "25%")
# step input's note lengths in beats; the keys 1 to 6 pick them, whole to 1/32 note
STEP_LENGTHS = ("4", "2", "1", "1/2", "1/4", "1/8", "1/3", "1/6")
LOW, HIGH = -3, 11  # the rows in sight when a roll without notes opens, by degree
OCTAVES = 4  # rows from so many octaves under the root to so many over it (more for the notes)
ROWS_SHOWN = 22  # rows in sight at first; a taller window shows more, the wheel scrolls
ROWS_MIN = 6
TICK_MS = 40  # the playhead between notes
SHIFT, CONTROL = 0x0001, 0x0004  # in a mouse event's state
ALT = 0x0008 | 0x20000  # Mod1 on X11, Alt on Windows
ZOOM_MIN, ZOOM_MAX = 0.25, 8.0  # times the grid step that fits the loop


class PianoWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_apply: Callable[[pe.Roll], None],
        play: Callable[[pe.Roll], None],
        stop: Callable[[], None],
        on_close: Callable[[], None],
        cue: Callable[[bool], None] | None = None,
        key: Callable[[int, bool], None] | None = None,
        record: Callable[[], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """`record()`: ● rec, a keyboard take played into the roll;
        `clock()`: the beat heard now, which the playhead follows."""
        self.theme = theme
        self.clock = clock
        self.record = record
        self.rec_text = tk.StringVar(value="● rec")
        self.on_apply, self._play, self._stop = on_apply, play, stop
        self.on_close, self._cue, self._key = on_close, cue, key
        self.pressed: list[Fraction] = []  # degrees of the keys held on the keyboard now
        self._held: int | None = None  # the MIDI note a click on a key holds
        self.stepping = tk.BooleanVar(value=False)  # step input: played keys set notes
        self.roll = pe.Roll([], Fraction(4))
        self.scale: list = [0, 2, 4, 5, 7, 9, 11]
        self.root = 0.0
        self.octave = 5
        self.scale_name = ""
        self._shown_scale: tuple[list, str] = (self.scale, "")
        self.mode = tk.StringVar(value="degrees")  # rows: degrees, or keys (semitones)
        self._rows: list[Fraction] = []  # the degree of every row, top first
        self._top = 0  # the first row in sight (the wheel scrolls)
        self._shown_rows = ROWS_SHOWN
        self._center: Fraction | None = None  # a degree to bring to the middle at the next draw
        self.playing = self.cued = self.dirty = False
        self._focus = (0, Fraction(0))  # (degree, start) of the keyboard's frame
        # ("move" | "size", note, grab offset) · ("group", roll before, picked
        # indices, rows, step, row at the press) · ("rect", x, y, selected before)
        self._drag: tuple | None = None
        self.selected: list[pe.Note] = []  # click, Shift or Ctrl+click, a rectangle
        self.clipboard: list[tuple] = []  # Ctrl+C, Ctrl+X: see pe.clip
        self.drawing = tk.BooleanVar(value=False)  # draw: a click on a free place sets a note
        self.zoom = 1.0  # Ctrl+wheel: the grid step, times the one that fits
        self._dragged = False  # the mouse moved something since it went down
        self.q_what = tk.StringVar(value="quantize all")
        self._offset = 0
        self._view = (KEY_W, MIN_W, 0)
        self._layout = (0, KEY_W, TOP_H, HIGH)  # cell width, x of beat 0, y of the top, top row
        self._bar_top = 1e9
        self._span = Fraction(4)  # beats the grid shows: the loop and further
        self._head: tuple[float, float, float] | None = None  # (beat, when, beats a second)
        self._head_job: str | None = None
        self._low_edge = float(TOP_H)  # the rows' bottom on the canvas
        self._quiet_until = 0.0  # notes before this (still under way at a stop) are not shown
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Piano roll – JamCoder")
        window.minsize(MIN_W, 300)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.target = tk.StringVar(value="")
        self.length = tk.StringVar(value="4")
        self.grid = tk.StringVar(value="1/4")
        self.code = tk.StringVar(value="")

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        # the length follows the notes: the bars they fill
        ttk.Label(bar, textvariable=self.length, style="Muted.TLabel", width=8).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Label(bar, text="grid").pack(side=tk.LEFT)
        grid = ttk.Combobox(bar, textvariable=self.grid, width=4, state="readonly", values=GRIDS)
        grid.pack(side=tk.LEFT, padx=(4, 8))
        grid.bind("<<ComboboxSelected>>", lambda e: self._regrid())
        ttk.Label(bar, text="scale").pack(side=tk.LEFT)
        self.scale_var = tk.StringVar(value="")
        self.scale_box = ttk.Combobox(bar, textvariable=self.scale_var, width=9,
                                      state="readonly", values=[])  # fmt: skip
        self.scale_box.pack(side=tk.LEFT, padx=(4, 8))
        self.scale_box.bind("<<ComboboxSelected>>", lambda e: self._rescale())
        self.scales: dict[str, list] = {}  # name -> semitones, once the runtime said
        ttk.Button(bar, text="▶ play", style="Small.TButton", command=self.play).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(bar, text="■ stop", style="Small.TButton", command=self.stop).pack(side=tk.LEFT)
        if record is not None:
            self.rec_button = ttk.Button(bar, textvariable=self.rec_text, style="Small.TButton",
                                         command=self._record, width=7)  # fmt: skip
            self.rec_button.pack(side=tk.LEFT, padx=(6, 0))
            Tooltip(self.rec_button, lambda: "record the keyboard into the roll · over its notes",
                    theme, (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
        self.cue_switch = CueSwitch(bar, theme, self.toggle_cue) if cue is not None else None
        if self.cue_switch is not None:
            self.cue_switch.pack(side=tk.LEFT, padx=(8, 0))
        step = ttk.Checkbutton(bar, text="step", variable=self.stepping,
                               command=self._step_toggled)  # fmt: skip
        step.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(bar, text="quantize", style="Small.TButton",
                   command=self.toggle_quantize).pack(side=tk.LEFT, padx=(8, 0))  # fmt: skip
        drawing = ttk.Checkbutton(bar, text="draw", variable=self.drawing,
                                  command=self._draw_toggled, takefocus=False)  # fmt: skip
        drawing.pack(side=tk.LEFT, padx=(8, 0))
        Tooltip(drawing, lambda: "B · a click sets a note (off: a drag selects)", theme,
                (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
        self.mode_buttons = {}
        for mode in ("keys", "degrees"):  # from the right
            button = ttk.Radiobutton(bar, text=mode, value=mode, variable=self.mode,
                                     style="Switch.Toolbutton",
                                     command=self._mode_changed)  # fmt: skip
            button.pack(side=tk.RIGHT, padx=(1, 0))  # side by side as the views' tabs
            self.mode_buttons[mode] = button

        # quantize, a row of its own when asked for: grid, strength, lengths too
        self.q_bar = q_bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        self.q_grid = tk.StringVar(value="1/4")
        self.q_strength = tk.StringVar(value="100%")
        self.q_lengths = tk.BooleanVar(value=False)
        ttk.Label(q_bar, text="quantize to").pack(side=tk.LEFT)
        ttk.Combobox(q_bar, textvariable=self.q_grid, width=4, state="readonly",
                     values=GRIDS).pack(side=tk.LEFT, padx=(4, 8))  # fmt: skip
        ttk.Label(q_bar, text="strength").pack(side=tk.LEFT)
        ttk.Combobox(q_bar, textvariable=self.q_strength, width=5, state="readonly",
                     values=STRENGTHS).pack(side=tk.LEFT, padx=(4, 8))  # fmt: skip
        ttk.Checkbutton(q_bar, text="lengths too", variable=self.q_lengths).pack(side=tk.LEFT)
        ttk.Button(q_bar, textvariable=self.q_what, style="Small.TButton",
                   command=self.quantize).pack(side=tk.LEFT, padx=(8, 0))  # fmt: skip

        # step input, a row of its own while it is on: the length, what the keys do
        self.s_bar = s_bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        self.step_length = tk.StringVar(value="1/4")
        ttk.Label(s_bar, text="step length").pack(side=tk.LEFT)
        ttk.Combobox(s_bar, textvariable=self.step_length, width=4, state="readonly",
                     values=STEP_LENGTHS).pack(side=tk.LEFT, padx=(4, 8))  # fmt: skip
        ttk.Label(s_bar, style="Muted.TLabel",
                  text="1–6 length · → rest · - tie · ⌫ back").pack(side=tk.LEFT)  # fmt: skip
        self._steps: list[tuple[Fraction, list[pe.Note]]] = []  # what step input set, for ⌫

        self.canvas = canvas = tk.Canvas(window, bg=theme["bg"], highlightthickness=0,
                                         width=MIN_W, height=self._wanted_height(LANE_H),
                                         takefocus=True)  # fmt: skip
        canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8)
        canvas.bind("<Configure>", lambda e: self.draw())
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._motion)
        canvas.bind("<ButtonRelease-1>", lambda e: self._release())
        canvas.bind("<Double-Button-1>", self._double)
        canvas.bind("<Button-3>", self._double)
        for key, move in (("Left", (0, -1)), ("Right", (0, 1)), ("Up", (1, 0)), ("Down", (-1, 0))):
            canvas.bind(f"<{key}>", lambda e, m=move: self._move(*m))
        canvas.bind("<space>", lambda e: self._space())
        # the note under the frame by keys, as by the mouse: Shift+← → its length,
        # Alt+arrows move it (in time, a row up or down), Delete takes it out
        for key, step in (("Left", -1), ("Right", 1)):
            canvas.bind(f"<Shift-{key}>", lambda e, s=step: self._lengthen(s))
            canvas.bind(f"<Alt-{key}>", lambda e, s=step: self._shift(0, s))
        for key, rows in (("Up", 1), ("Down", -1)):
            canvas.bind(f"<Alt-{key}>", lambda e, r=rows: self._shift(r, 0))
        canvas.bind("<Delete>", lambda e: self._delete())
        canvas.bind("<Control-a>", lambda e: self.select_all())
        for key, command in (("c", self.copy_notes), ("x", self.cut_notes), ("v", self.paste_notes),
                             ("d", self.duplicate_notes), ("u", self.quantize_key)):  # fmt: skip
            canvas.bind(f"<Control-{key}>", lambda e, c=command: c())
        canvas.bind("<KeyPress-b>", lambda e: self.toggle_draw())
        canvas.bind("<Shift-Up>", lambda e: self._octave(1))
        canvas.bind("<Shift-Down>", lambda e: self._octave(-1))
        for wheel in ("<Control-MouseWheel>", "<Control-Button-4>", "<Control-Button-5>"):
            canvas.bind(wheel, self._zoom_wheel)
        self._bind_zoom(window, canvas)
        canvas.bind("<Escape>", lambda e: self._unselect())  # none selected: the window closes
        canvas.bind("<BackSpace>", lambda e: self._step_back() if self.stepping.get()
                    else self._delete())  # fmt: skip
        canvas.bind("<minus>", lambda e: self._step_tie())
        for n, length in enumerate(STEP_LENGTHS[:6], start=1):
            canvas.bind(f"<Key-{n}>", lambda e, v=length: self._step_pick(v))
        canvas.bind("<Motion>", self._hover)
        for wheel in ("<Shift-MouseWheel>", "<Shift-Button-4>", "<Shift-Button-5>"):
            canvas.bind(wheel, self._wheel)
        for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            canvas.bind(wheel, self._row_wheel)
        self.scrollbar = ttk.Scrollbar(window, orient=tk.HORIZONTAL, command=self._xview)
        # the rows' scrollbar, over the canvas's right edge beside the rows
        self.row_bar = ttk.Scrollbar(window, orient=tk.VERTICAL, command=self._yview)
        # the parameter rows under the grid: amp, and more with +
        self.lanes = Lanes(canvas, theme, pe.PARAMS, pe.NOT_PARAMS, self.draw, self._lane_removed)
        self.lanes.set(["amp"])

        # what the row under the mouse (or the frame) is: note, degree, why
        self.info = tk.StringVar(value="")
        self.info_label = ttk.Label(window, textvariable=self.info, style="Muted.TLabel",
                                    padding=(8, 2))  # fmt: skip
        self.info_label.pack(side=tk.TOP, fill=tk.X)
        foot = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
        foot.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(foot, textvariable=self.code, style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Button(foot, text="apply", style="Small.TButton", command=self.apply).pack(
            side=tk.RIGHT
        )
        ttk.Label(foot, textvariable=self.target, style="Muted.TLabel").pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        window.bind("<Control-Return>", lambda e: self.apply())
        escape_closes(window, self.close, lambda: self.dirty, self.code.set, back_to=self.canvas)
        # Ctrl+Space: hear it, again: stop (in every editor of a line)
        window.bind(
            "<Control-space>", lambda e: (self.stop() if self.playing else self.play()) or "break"
        )
        self.history: History[pe.Roll] = History(self.roll)
        for key, step in (("<Control-z>", self.undo), ("<Control-Z>", self.redo),
                          ("<Control-y>", self.redo)):  # fmt: skip
            for each in caps_safe(key):  # Caps Lock: Ctrl+Z is still undo
                window.bind(each, lambda e, step=step: step() or "break")

    # --- what it shows ---

    def show(self, roll: pe.Roll, target: str = "", scale: list | None = None,
             root: float = 0.0, octave: int = 5, scale_name: str = "") -> None:  # fmt: skip
        """`target`: the player *apply* writes into ("" for a new one);
        `scale` the semitones of its scale (the rows' names), None: unknown."""
        self.roll = roll
        self.scale, self.root = (scale if scale is not None else []), root
        self.octave, self.scale_name = octave, scale_name
        self.scale_var.set(scale_name)
        self._shown_scale = (self.scale, scale_name)  # the line's, before the roll's own
        self.history.reset(roll)
        self.zoom = 1.0  # a roll opens fitted
        degrees = [Fraction(n.degree) for n in roll.notes]  # in sight: the notes, else around 0
        self._center = ((max(degrees) + min(degrees)) / 2 if degrees
                        else Fraction(LOW + HIGH, 2))  # fmt: skip
        self.selected = []
        self.q_what.set("quantize all")
        self.lanes.set(["amp", *roll.params, *sorted(roll.locked)])  # the line's own shown
        if any(Fraction(n.degree).denominator != 1 for n in roll.notes) and self.scale:
            self.mode.set("keys")  # tones between the scale's: on the keys only
        self._mode_buttons()
        self._show_length()
        self.grid.set(pe.number(roll.grid))
        self.dirty = False
        self._offset = 0
        first = min((n.degree for n in roll.notes), default=0)
        self._focus = (first, Fraction(0))
        self.show_target(target)
        self._show_code()
        self.draw()
        self.canvas.focus_set()

    def show_target(self, target: str) -> None:
        self.target.set(f"→ {target}" if target else "→ a new player")

    def _show_code(self) -> None:
        parts = pe.texts(self.roll)
        words = [parts.pop("degrees")]
        words += [f"{k}={v}" for k, v in parts.items() if v is not None]
        code = ", ".join(words)
        self.code.set(code if len(code) <= CODE_CHARS else code[: CODE_CHARS - 1] + "…")

    def set_scale(self, scale: list | None, name: str = "") -> None:
        """The scale's semitones, once known (asked for after opening)."""
        self._keep_middle()
        self.scale, self.scale_name = (scale or []), name
        self.scale_var.set(name)
        self._mode_buttons()
        self.draw()

    def set_scales(self, scales: dict) -> None:
        """The runtime's scales (name -> semitones), for the scale field."""
        self.scales = {k: list(v) for k, v in scales.items() if v}
        self.scale_box.configure(values=sorted(self.scales))
        if not self.scale and self.scale_name in self.scales:
            self.set_scale(self.scales[self.scale_name], self.scale_name)

    def _rescale(self) -> None:
        """Another scale for the line: every note keeps its pitch, its degree
        is the new scale's (in chromatic every semitone a whole one)."""
        name = self.scale_var.get()
        new = self.scales.get(name)
        if not new or name == self.scale_name:
            return
        if self.scale:
            moved = pe.rescale(self.roll, self.scale, new)
            self.info.set(f"scale={name}" + (f" · {moved} quarter tones to a semitone"
                                              if moved else ""))  # fmt: skip
        self.roll.scale = name
        self.scale, self.scale_name = new, name
        degrees = [Fraction(n.degree) for n in self.roll.notes]  # the notes in sight again
        if degrees:
            self._center = (max(degrees) + min(degrees)) / 2
        self._mode_buttons()
        self._changed()

    def _mode_buttons(self) -> None:
        """Keys need the scale; without it the degrees only."""
        if not self.scale:
            self.mode.set("degrees")
        self.mode_buttons["keys"].state(["!disabled"] if self.scale else ["disabled"])
        fractional = any(Fraction(n.degree).denominator != 1 for n in self.roll.notes)
        if fractional and self.scale and self.mode.get() != "keys":
            self.mode.set("keys")  # a tone between the scale's has no row of degrees
            self.info.set("tones between the scale's: keys only")

    def _mode_changed(self) -> None:
        self._keep_middle()
        self._mode_buttons()
        self.draw()

    def _keep_middle(self) -> None:
        """Before the rows change (keys or degrees, another scale): the
        degree in the middle stays there."""
        if self._rows and self._center is None:
            middle = min(self._top + self._rows_in_sight() // 2, len(self._rows) - 1)
            self._center = self._rows[middle]

    @property
    def keys(self) -> bool:
        return self.mode.get() == "keys" and bool(self.scale)

    def row_values(self) -> list[Fraction]:
        """The degree of every row, top first: whole degrees around the
        notes, or (keys) every semitone, as the degree Renardo plays there."""
        degrees = [Fraction(n.degree) for n in self.roll.notes] + list(self.pressed)
        if not self.keys:
            size = len(self.scale) or 7
            top = max(OCTAVES * size, math.ceil(max(degrees, default=0)) + 2)
            bottom = min(-OCTAVES * size, math.floor(min(degrees, default=0)) - 2)
            return [Fraction(d) for d in range(top, bottom - 1, -1)]
        semis = [round(pe.semitone(d, self.scale)) for d in degrees]
        top = max(OCTAVES * 12, max(semis, default=0) + 3)
        bottom = min(-OCTAVES * 12, min(semis, default=0) - 3)
        return [pe.degree_at(s, self.scale) for s in range(top, bottom - 1, -1)]

    def rows(self) -> tuple[Fraction, Fraction]:
        """(top, bottom) degree shown."""
        values = self.row_values()
        return values[0], values[-1]

    def _row(self, degree) -> int | None:
        try:
            return self._rows.index(Fraction(degree))
        except ValueError:
            return None

    @staticmethod
    def _wanted_height(lanes: int) -> int:
        """The canvas's height at first: ROWS_SHOWN rows and the parameter rows."""
        return TOP_H + ROWS_SHOWN * ROW_H + 8 + lanes + 8

    def _rows_in_sight(self) -> int:
        """As many rows as the canvas has room for over the parameter rows."""
        height = self.canvas.winfo_height()
        if height <= 1:  # not drawn yet
            height = int(self.canvas.cget("height"))
        room = height - TOP_H - 8 - self.lanes.height() - 8
        return max(ROWS_MIN, min(len(self._rows), room // ROW_H))

    def _in_sight(self, row: int) -> bool:
        return self._top <= row < self._top + self._rows_in_sight()

    def _sighted(self) -> list[tuple[int, Fraction]]:
        """(index, degree) of the rows in sight."""
        first = self._top
        return list(enumerate(self._rows))[first : first + self._rows_in_sight()]

    def _see_row(self, degree) -> None:
        """Scroll so that the degree's row is in sight (with a row to spare)."""
        row = self._row(degree)
        if row is None:
            return
        rows = self._rows_in_sight()
        if row < self._top + 1:
            self._top = max(0, row - 1)
        elif row > self._top + rows - 2:
            self._top = row - rows + 2

    def scroll_rows(self, rows: int) -> None:
        """The rows in sight `rows` higher (negative) or lower."""
        self._top += rows
        self.draw()

    def _row_wheel(self, event) -> str:
        """The mouse wheel: the rows up or down, as in a DAW."""
        self.canvas.focus_set()
        up = getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0
        self.scroll_rows(-2 if up else 2)
        return "break"

    def _scroll_at_edge(self, y: float) -> None:
        """A drag past the rows' top or bottom: a row further."""
        if y < TOP_H and self._top > 0:
            self._top -= 1
        elif y > self._low_edge and self._top + self._rows_in_sight() < len(self._rows):
            self._top += 1
        else:
            return
        self.draw()

    def _name(self, degree: Fraction) -> str:
        name = pe.note_name(int(degree), self.scale, self.root, self.octave) if self.scale else ""
        return f"{pe.degree_text(degree):>3} {name}"

    def draw(self) -> None:
        canvas, theme, roll = self.canvas, self.theme, self.roll
        canvas.delete("all")
        width = max(canvas.winfo_width(), MIN_W)
        head = max(KEYS_W if self.keys else KEY_W, self.lanes.head_width())
        room = width - head - TAIL_W - 8 - VBAR_W
        steps = max(1, int(roll.length / roll.grid))  # the loop
        # one bar past the loop at least, to grow into; the grid to the window's end
        span = min(roll.length + pe.BAR, Fraction(pe.MAX_BEATS))
        fit = max(CELL_MIN, min(CELL_MAX, room // max(1, int(span / roll.grid))))
        cell = max(2, int(fit * self.zoom))  # Ctrl+wheel zooms
        limit = int(pe.MAX_BEATS / roll.grid)
        shown = min(limit, max(int(span / roll.grid), room // cell))
        self._span = shown * roll.grid
        full = shown * cell
        self._offset = max(0, min(self._offset, full - room))
        self._rows = values = self.row_values()
        rows = self._rows_in_sight()
        if self._center is not None:  # the middle row: this degree's (or the nearest)
            middle = min(range(len(values)), key=lambda k: abs(values[k] - self._center))
            self._top, self._center = middle - rows // 2, None
        self._top = max(0, min(self._top, len(values) - rows))
        x0, y0 = head - self._offset, TOP_H - self._top * ROW_H
        top = values[0]
        self._layout = (cell, x0, y0, top)
        self._view = (head, head + min(full, room), full)
        self._show_scrollbar(full, room)
        size = len(self.scale) or 7
        low_edge = TOP_H + rows * ROW_H
        self._low_edge = low_edge
        self._show_row_bar(width, rows)
        wanted = self._wanted_height(self.lanes.height())  # a parameter row more: taller
        if int(canvas.cget("height")) != wanted:
            canvas.configure(height=wanted)
        self._draw_rows(shown, steps, low_edge)
        for note in roll.notes:
            row = self._row(note.degree)
            if row is None or not self._in_sight(row):
                continue  # not on a row (a quarter tone): it stays as it is
            x = x0 + float(note.start / roll.grid) * cell
            w = float(note.length / roll.grid) * cell
            y = y0 + row * ROW_H
            if self.selected and self._is_selected(note):  # lighter, with a clear edge
                canvas.create_rectangle(x + 1, y + 1, x + w - 1, y + ROW_H - 1, width=2,
                                        fill=blend(theme["knob"], theme["fg"], 0.55),
                                        outline=theme["fg"])  # fmt: skip
                continue
            canvas.create_rectangle(x + 1, y + 1, x + w - 1, y + ROW_H - 1, fill=theme["knob"],
                                    outline=blend(theme["knob"], theme["fg"], 0.5))  # fmt: skip
        degree, start = self._focus
        if (row := self._row(degree)) is not None and self._in_sight(row):
            x = x0 + float(start / roll.grid) * cell
            y = y0 + row * ROW_H
            canvas.create_rectangle(x, y, x + cell, y + ROW_H, outline=theme["fg"], width=1)
        bar_top = low_edge + 8
        self._bar_top = bar_top
        lanes = self.lanes.tops(bar_top)
        for name, lane_top in lanes:
            if name not in roll.locked:
                self._draw_bars(name, lane_top)
        left, right, _ = self._view
        bottom = bar_top + self.lanes.height() + 8
        canvas.create_rectangle(0, 0, left, bottom, fill=theme["bg"], width=0)
        canvas.create_rectangle(right + 1, 0, width + 8, bottom, fill=theme["bg"], width=0)
        if self.keys:
            self._draw_keys(y0)
        else:
            for k, degree in self._sighted():
                colour = theme["fg"] if degree % size == 0 else theme["muted"]
                canvas.create_text(4, y0 + k * ROW_H + ROW_H / 2, anchor="w",
                                   text=self._name(degree), font=(FONT_FAMILY, 8),
                                   fill=colour)  # fmt: skip
        self.lanes.place(bar_top)
        for name, lane_top in lanes:
            if name in roll.locked:
                canvas.create_text(left + 4, lane_top + LANE_H / 2, anchor="w",
                                   fill=theme["muted"], font=(FONT_FAMILY, 9),
                                   text=f"{name}: code, not numbers · left alone")  # fmt: skip
        self._draw_head()

    def _draw_keys(self, y0: float) -> None:
        """A keyboard on its side, a key per row, in the keyboard window's
        colours (a key of the scale bright, one outside faded, a held one
        lit, the root marked); beside it the note and the degree Renardo
        plays there (whole: the scale's, else between two)."""
        canvas, theme = self.canvas, self.theme
        line = blend(theme["bg"], theme["fg"], 0.35)
        size = len(self.scale)
        for k, degree in self._sighted():
            y = y0 + k * ROW_H
            semis = round(self.root + pe.semitone(degree, self.scale)) % 12
            whole = degree.denominator == 1  # in the scale
            held = degree in self.pressed
            ivory, ebony = themes.keys(theme)
            faded = themes.faded_white(theme, OUT_OF_SCALE)
            if semis in BLACK:  # the white keys' ends beside it, then the black key
                canvas.create_rectangle(2, y, 2 + KEYBOARD_W, y + ROW_H, fill=faded, outline="")
                lighter = blend(ebony, ivory, IN_SCALE_BLACK)
                fill = theme["knob"] if held else (lighter if whole else ebony)
                canvas.create_rectangle(2, y + 1, 2 + KEYBOARD_W * 0.62, y + ROW_H - 1,
                                        fill=fill, outline="")  # fmt: skip
            else:
                fill = theme["knob"] if held else (ivory if whole else faded)
                canvas.create_rectangle(2, y, 2 + KEYBOARD_W, y + ROW_H, fill=fill, outline="")
            if whole and degree % size == 0:  # the root's mark, at the key's back
                canvas.create_rectangle(3, y + ROW_H / 2 - 3, 6, y + ROW_H / 2 + 3,
                                        fill=theme["knob"], outline="")  # fmt: skip
            if semis in (0, 5):  # B|C and E|F: two white keys meet
                canvas.create_line(2, y + ROW_H, 2 + KEYBOARD_W, y + ROW_H, fill=line)
            name = pe.note_name_at(pe.semitone(degree, self.scale), self.root, self.octave)
            colour = theme["fg"] if whole else theme["muted"]
            font = (FONT_FAMILY, 8, "bold") if whole and degree % size == 0 else (FONT_FAMILY, 8)
            middle = y + ROW_H / 2
            canvas.create_text(KEYBOARD_W + 8, middle, anchor="w", text=name, fill=colour,
                               font=font)  # fmt: skip
            tone = theme["knob"] if whole else theme["muted"]
            canvas.create_text(KEYS_W - 6, middle, anchor="e", text=pe.degree_text(degree),
                               fill=tone, font=font)  # fmt: skip

    def _hover(self, event) -> None:
        """The info line: what the row under the mouse is; over a note's
        end a cursor that says it can be drawn longer."""
        _, _, y0, _ = self._layout
        row = int((event.y - y0) // ROW_H)
        sizing = False
        if TOP_H <= event.y < self._low_edge and 0 <= row < len(self._rows):
            self._explain(self._rows[row])
            kind, degree, _ = self._where(event.x, event.y)
            note = self._note_at(event.x, degree) if kind == "note" else None
            sizing = note is not None and self._at_end(note, event.x)
        cursor = "sb_h_double_arrow" if sizing else ("pencil" if self.drawing.get() else "")
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def _at_end(self, note: pe.Note, x: float) -> bool:
        """`x` on the note's right end, where dragging makes it longer or
        shorter: a third of a step, its right half for a short note."""
        cell, x0, _, _ = self._layout
        end = x0 + float((note.start + note.length) / self.roll.grid) * cell
        width = float(note.length / self.roll.grid) * cell
        zone = min(max(EDGE, min(EDGE_MAX, cell / 3)), width / 2)
        return end - zone <= x <= end

    def _explain(self, degree: Fraction) -> None:
        self.info.set(pe.explain(degree, self.scale, self.scale_name, self.root, self.octave))

    def _draw_rows(self, shown: int, steps: int, low_edge: float) -> None:
        """The rows' ground (the root's lighter, the scale's in keys), the
        grid's lines and beat numbers, and the rows of the keys held now;
        past the loop's end (`steps`) all of it fainter."""
        canvas, theme, roll = self.canvas, self.theme, self.roll
        cell, x0, y0, _ = self._layout
        head, right, _ = self._view
        size = len(self.scale) or 7
        per_beat = max(1, int(1 / roll.grid)) if roll.grid < 1 else 1
        for k, degree in self._sighted():
            y = y0 + k * ROW_H
            if degree.denominator != 1:
                share = 0.0  # a tone between the scale's
            elif degree % size == 0:
                share = 0.12 if self.keys else 0.09
            else:
                share = 0.06 if self.keys else (0.03 if k % 2 else 0.0)
            fill = blend(theme["bg"], theme["fg"], share)
            canvas.create_rectangle(head, y, right, y + ROW_H, fill=fill, width=0)
        end = x0 + steps * cell  # the loop's end
        if end < right:
            canvas.create_rectangle(max(head, end), TOP_H, right, low_edge, width=0,
                                    fill=theme["bg"], stipple="gray50")  # fmt: skip
        per_bar = int(pe.BAR / roll.grid) if (pe.BAR / roll.grid).denominator == 1 else 0
        for step in range(shown + 1):
            x = x0 + step * cell
            past = step > steps
            if step % per_beat:
                colour = blend(theme["bg"], theme["fg"], 0.05 if past else 0.08)
            else:
                colour = blend(theme["bg"], theme["fg"], 0.15 if past else 0.3)
                beat = step // per_beat
                if step < shown and per_bar and step % per_bar == 0:  # bars, as the sequence
                    canvas.create_text(x + 2, TOP_H - 2, text=str(step // per_bar + 1),
                                       anchor="sw", font=(FONT_FAMILY, 9, "bold"),
                                       fill=theme["fg"])  # fmt: skip
                elif step < shown and per_bar:  # a beat: a tick
                    canvas.create_line(x, TOP_H - 4, x, TOP_H, fill=theme["muted"])
                elif step < shown:  # no whole bars on this grid: the beats
                    canvas.create_text(x + 2, TOP_H - 2, text=str(beat + 1), anchor="sw",
                                       font=(FONT_FAMILY, 8), fill=theme["muted"])  # fmt: skip
            if step == steps or (per_bar and step % per_bar == 0 and not past):
                colour = blend(theme["bg"], theme["fg"], 0.55)  # the bars and the loop's end
            canvas.create_line(x, TOP_H, x, low_edge, fill=colour)
        for degree in self.pressed:  # keys held now: their rows lit
            if (row := self._row(degree)) is not None and self._in_sight(row):
                y = y0 + row * ROW_H
                canvas.create_rectangle(head, y, right, y + ROW_H, width=0,
                                        fill=blend(theme["bg"], theme["knob"], 0.22))  # fmt: skip

    def _draw_bars(self, name: str, top: float) -> None:
        canvas, theme, roll = self.canvas, self.theme, self.roll
        cell, x0, _, _ = self._layout
        low, high, _ = pe.param_range(name)

        def height(value: float) -> float:
            return LANE_H * (max(low, min(high, value)) - low) / (high - low)

        base = top + LANE_H - height(max(low, min(high, 0.0)))
        for start in roll.starts():
            x = x0 + float(start / roll.grid) * cell
            canvas.create_rectangle(x + 1, top, x + cell - 1, top + LANE_H,
                                    fill=blend(theme["bg"], theme["fg"], 0.05),
                                    outline=blend(theme["bg"], theme["fg"], 0.2))  # fmt: skip
            y = top + LANE_H - height(roll.value(name, start))
            canvas.create_rectangle(x + 1, min(y, base), x + cell - 1, max(y, base) + 1,
                                    fill=theme["knob"], width=0)  # fmt: skip

    # --- scrolling ---

    def _show_scrollbar(self, full: int, room: int) -> None:
        if full > room:
            if not self.scrollbar.winfo_ismapped():
                self.scrollbar.pack(side=tk.TOP, fill=tk.X, padx=8, after=self.canvas)
            self.scrollbar.set(self._offset / full, (self._offset + room) / full)
        elif self.scrollbar.winfo_ismapped():
            self.scrollbar.pack_forget()

    def _show_row_bar(self, width: int, rows: int) -> None:
        """The rows' scrollbar beside the rows: how many of them are in sight."""
        total = len(self._rows) or 1
        self.row_bar.place(in_=self.canvas, x=width - VBAR_W, y=TOP_H, width=VBAR_W,
                           height=rows * ROW_H)  # fmt: skip
        self.row_bar.set(self._top / total, (self._top + rows) / total)

    def _yview(self, *args) -> None:
        """The rows' scrollbar dragged or clicked."""
        rows = self._rows_in_sight()
        if args[0] == "moveto":
            self._top = round(float(args[1]) * len(self._rows))
        elif args[0] == "scroll":
            self._top += int(args[1]) * (rows - 1 if args[2] == "pages" else 1)
        self.draw()

    def _xview(self, *args) -> None:
        left, right, full = self._view
        if args[0] == "moveto":
            self._offset = int(float(args[1]) * full)
        elif args[0] == "scroll":
            unit = (right - left) if args[2] == "pages" else self._layout[0]
            self._offset += int(args[1]) * unit
        self.draw()

    def _wheel(self, event) -> str:
        self.canvas.focus_set()
        down = getattr(event, "num", 0) == 5 or getattr(event, "delta", 0) < 0
        self._xview("scroll", 1 if down else -1, "units")
        return "break"

    def _seen(self, beat: float) -> None:
        """Scroll so that `beat` is in sight."""
        left, right, _ = self._view
        cell, x0 = self._layout[0], self._layout[1]
        x = x0 + beat / float(self.roll.grid) * cell
        if x < left or x + cell > right:
            self._offset = max(0, int(beat / float(self.roll.grid) * cell - (right - left) // 4))
            self.draw()

    # --- the mouse and the keys ---

    def _where(self, x: float, y: float) -> tuple[str, int, Fraction]:
        """("note", degree, start on the grid) · ("bar", 0, start) · ("", 0, 0)."""
        cell, x0, y0, top = self._layout
        left, right, _ = self._view
        if not left <= x <= right or not cell:
            return ("", 0, Fraction(0))
        step = int((x - x0) // cell)
        start = step * self.roll.grid
        if not 0 <= start < self._span or (y >= self._bar_top and start >= self.roll.length):
            return ("", 0, Fraction(0))
        if y >= self._bar_top:
            return ("bar", 0, start) if self.lanes.at(y) else ("", 0, Fraction(0))
        row = int((y - y0) // ROW_H)
        if not TOP_H <= y < self._low_edge or not 0 <= row < len(self._rows):
            return ("", 0, Fraction(0))
        return ("note", self._rows[row], start)

    def _note_at(self, x: float, degree: int) -> pe.Note | None:
        cell, x0, _, _ = self._layout
        beat = Fraction((x - x0) / cell).limit_denominator(1000) * self.roll.grid
        return self.roll.at(beat, degree)

    def _press(self, event) -> None:
        """As in Live or Bitwig: a click on a note selects it (Shift or Ctrl:
        in or out of the selection) and dragging moves the selection
        (Ctrl: copies, Alt: off the grid), its end the length; a drag on a
        free place draws a rectangle (Shift or Ctrl: added). With *draw* a
        click on a free place sets a note, as before. A click on a key
        sounds it and selects that row's notes."""
        self.canvas.focus_set()
        state = int(getattr(event, "state", 0) or 0)
        adding = bool(state & (SHIFT | CONTROL))
        if event.x < self._view[0] and event.y < self._bar_top:  # a key: it sounds
            _, _, y0, _ = self._layout
            row = int((event.y - y0) // ROW_H)
            if TOP_H <= event.y < self._low_edge and 0 <= row < len(self._rows):
                degree = self._rows[row]
                self._sound(degree)  # the live keyboard: step input hears it too
                if not self.stepping.get():
                    row_notes = [n for n in self.roll.notes if n.degree == degree]
                    keep = self.selected if adding else []
                    self._select([*keep, *(n for n in row_notes if not self._is_selected(n))])
            return
        kind, degree, start = self._where(event.x, event.y)
        if kind == "bar":
            self._bar(event)
            return
        if kind != "note":
            return
        self._focus = (degree, start)
        note = self._note_at(event.x, degree)
        cell, x0, y0, _ = self._layout
        self._dragged = False
        if note is None:
            if self.drawing.get() and not adding:  # draw: a note, drawn as long as dragged
                self._select([])
                note = self.roll.add(start, degree, self.roll.grid)
                self._drag = ("size", note, Fraction(0))
                self._changed()
                return
            self._drag = ("rect", event.x, event.y, list(self.selected) if adding else [])
            if not adding:
                self._select([])
            return
        was = self._is_selected(note)
        if state & SHIFT:  # in or out, nothing moves
            self._select([n for n in self.selected if n is not note] if was
                         else [*self.selected, note])  # fmt: skip
            return
        if not was:
            self._select([*self.selected, note] if state & CONTROL else [note])
        if not self.stepping.get():
            self._sound(note.degree)  # heard, as in a DAW (not in step input: it would set it)
        picked = [i for i, n in enumerate(self.roll.notes) if self._is_selected(n)]
        pressed = next(i for i, n in enumerate(self.roll.notes) if n is note)
        before = copy.deepcopy(self.roll)
        if self._at_end(note, event.x) and not state & CONTROL:
            self._drag = ("sizes", before, picked, pressed)
        else:
            row = int((event.y - y0) // ROW_H)
            step = int((event.x - x0) // cell)
            self._drag = ("group", before, picked, list(self._rows), step, row, event.x,
                          pressed, was, bool(state & CONTROL))  # fmt: skip

    def _motion(self, event) -> None:
        if self._drag is None:
            if self._where(event.x, event.y)[0] == "bar":
                self._bar(event)
            return
        kind = self._drag[0]
        if kind in ("rect", "group"):
            self._scroll_at_edge(event.y)
        if kind == "rect":
            self._rectangle(event)
            return
        if kind == "group":
            self._move_group(event)
            return
        if kind == "sizes":
            self._size_group(event)
            return
        _, note, grab = self._drag  # "size": a note just drawn
        cell, x0, _, _ = self._layout
        grid = self.roll.grid
        # to the end of the cell under the mouse (a note off the grid ends on it)
        end = (max(0, int((event.x - x0) // cell)) + 1) * grid
        first = (note.start // grid + 1) * grid  # its first grid line after the start
        length = min(max(end, first) - note.start, self._span - note.start)
        if length != note.length:
            note.length = length
            self._changed()

    def _release(self) -> None:
        if self._drag is not None:
            drag, self._drag = self._drag, None
            if drag[0] == "rect":
                self.canvas.delete("rubber")
            elif drag[0] == "group" and not self._dragged:  # a click, no drag
                _, _, picked, _, _, _, _, pressed, was, ctrl = drag
                note = self.roll.notes[pressed] if pressed < len(self.roll.notes) else None
                if note is not None and was and ctrl:  # Ctrl+click on a selected one: out
                    self._select([n for n in self.selected if n is not note])
                elif note is not None and was and len(self.selected) > 1:
                    self._select([note])  # a click on one of several: that one alone
            else:
                self.history.record(self.roll)  # the drag: one step
        if self._held is not None and self._key is not None:
            self._key(self._held, False)
        self._held = None

    def _double(self, event) -> None:
        """Double click: a note on a free place (a grid step long), out where
        there is one; right click: out. On a parameter row: its default."""
        kind, degree, start = self._where(event.x, event.y)
        if kind == "bar":
            name = self.lanes.at(event.y)[0]
            if name in self.roll.params and name not in self.roll.locked:
                self.roll.set_value(name, start, pe.param_range(name)[2])
                self._changed()
            return
        if kind != "note":
            return
        self._drag = None
        note = self._note_at(event.x, degree)
        if note is not None:
            self.roll.remove(note)
            self.selected = [n for n in self.selected if n is not note]
            self._changed()
        elif not self.drawing.get() and getattr(event, "num", 1) == 1:
            note = self.roll.add(start, degree, self.roll.grid)
            self._focus = (degree, start)
            self._select([note])
            self._changed()

    # --- the selection ---

    def _is_selected(self, note: pe.Note) -> bool:
        return any(n is note for n in self.selected)

    def _select(self, notes: list[pe.Note]) -> None:
        self.selected = notes
        count = len(notes)
        self.q_what.set(f"quantize {count} selected" if count else "quantize all")
        if count:
            self.info.set(f"{count} selected · drag moves (Ctrl: copies) · Ctrl+C/V/D · Delete")
        self.draw()

    def select_all(self) -> str:
        """Ctrl+A: every note."""
        self._select(list(self.roll.notes))
        return "break"

    def _unselect(self) -> str | None:
        """Esc: none selected (with none, Esc closes the window)."""
        if not self.selected:
            return None
        self._select([])
        return "break"

    def _box(self, note: pe.Note) -> tuple[float, float, float, float] | None:
        """The note's rectangle on the canvas (None: not on a row)."""
        row = self._row(note.degree)
        if row is None:
            return None
        cell, x0, y0, _ = self._layout
        x = x0 + float(note.start / self.roll.grid) * cell
        y = y0 + row * ROW_H
        return x, y, x + float(note.length / self.roll.grid) * cell, y + ROW_H

    def _rectangle(self, event) -> None:
        """A drag from a free place: the notes the rectangle touches are
        selected (with Shift or Ctrl added to those before)."""
        _, x, y, before = self._drag
        left, right = sorted((x, event.x))
        top, bottom = sorted((y, event.y))
        inside = []
        for note in self.roll.notes:
            box = self._box(note)
            if box and box[0] < right and box[2] > left and box[1] < bottom and box[3] > top:
                inside.append(note)
        self._select([*before, *(n for n in inside if not any(n is b for b in before))])
        self.canvas.create_rectangle(left, top, right, bottom, outline=self.theme["fg"],
                                     dash=(3, 3), tags="rubber")  # fmt: skip

    def _move_group(self, event) -> None:
        """The selection dragged, from where it was: by whole grid steps and
        rows (a note off the grid keeps its offset), with Alt to 1/48 of a
        beat off the grid; with Ctrl a copy moves and the notes stay."""
        _, before, picked, rows, step, row, x_press = self._drag[:7]
        state = int(getattr(event, "state", 0) or 0)
        cell, x0, y0, _ = self._layout
        if state & ALT:
            beats = Fraction((event.x - x_press) / cell).limit_denominator(480) * before.grid
            beats = round(beats / pe.FINEST) * pe.FINEST
        else:
            beats = (int((event.x - x0) // cell) - step) * before.grid
        lift = int((event.y - y0) // ROW_H) - row
        index = {degree: k for k, degree in enumerate(rows)}

        def degree(value: Fraction) -> Fraction | None:
            k = index.get(value)
            return rows[k + lift] if k is not None and 0 <= k + lift < len(rows) else None

        roll = copy.deepcopy(before)
        notes = [roll.notes[i] for i in picked]
        if state & CONTROL or self._drag[9]:  # a copy
            if not beats and not lift:
                moved = notes  # on themselves: nothing yet
            else:
                first = min(n.start for n in notes)
                moved = pe.paste(roll, pe.clip(roll, notes), first + beats, degree)
        else:
            moved = notes if pe.move(roll, notes, beats, lambda n: degree(n.degree)) else None
        if moved is not None and roll != self.roll:
            self.roll = roll
            self.selected = moved
            self._dragged = True
            self._changed()

    def _size_group(self, event) -> None:
        """A selected note's end dragged: every selected one longer or
        shorter by as much (at least as long as a grid step or as it was)."""
        _, before, picked, pressed = self._drag
        cell, x0, _, _ = self._layout
        grid = before.grid
        note = before.notes[pressed]
        end = (max(0, int((event.x - x0) // cell)) + 1) * grid
        first = (note.start // grid + 1) * grid
        delta = max(end, first) - note.start - note.length
        roll = copy.deepcopy(before)
        for i in picked:
            n = roll.notes[i]
            n.length = min(max(min(grid, n.length), n.length + delta), self._span - n.start)
        if roll != self.roll:
            self.roll = roll
            self.selected = [roll.notes[i] for i in picked]
            self._dragged = True
            self._changed()

    def _shift_selected(self, rows: int, steps: int) -> None:
        """Arrows (or Alt+arrows) with notes selected: all of them a step or
        a row."""
        index = {degree: k for k, degree in enumerate(self._rows)}

        def degree(note: pe.Note) -> Fraction | None:
            k = index.get(note.degree)
            return (self._rows[k - rows] if k is not None and 0 <= k - rows < len(self._rows)
                    else None)  # fmt: skip

        if pe.move(self.roll, self.selected, steps * self.roll.grid, degree):
            self._see_row(self.selected[0].degree if rows > 0 else self.selected[-1].degree)
            self._changed()

    def _octave(self, up: int) -> str:
        """Shift+↑ ↓: the selected notes (else the one under the frame) an
        octave up or down."""
        notes = self.selected or [n for n in [self._focused()] if n is not None]
        size = len(self.scale) or 7
        if notes and pe.move(self.roll, notes, Fraction(0), lambda n: n.degree + up * size):
            self._focus = (self._focus[0] + up * size, self._focus[1])
            self._rows = self.row_values()  # the range may have grown
            self._see_row(max(n.degree for n in notes) if up > 0 else min(n.degree for n in notes))
            self._changed()
        return "break"

    # --- the clipboard ---

    def copy_notes(self) -> str:
        """Ctrl+C: the selected notes (else the one under the frame)."""
        notes = self.selected or [n for n in [self._focused()] if n is not None]
        if notes:
            self.clipboard = pe.clip(self.roll, notes)
            self.info.set(f"copied: {len(notes)} note" + ("s" if len(notes) != 1 else ""))
        return "break"

    def cut_notes(self) -> str:
        """Ctrl+X: copied and taken out."""
        self.copy_notes()
        return self._delete()

    def paste_notes(self) -> str:
        """Ctrl+V: the clipboard at the frame (its row as it was), selected."""
        if not self.clipboard:
            return "break"
        new = pe.paste(self.roll, self.clipboard, self._focus[1])
        if new:
            self._select(new)
            self._changed()
        return "break"

    def duplicate_notes(self) -> str:
        """Ctrl+D: the selected notes again, right after themselves."""
        notes = self.selected or [n for n in [self._focused()] if n is not None]
        if notes:
            after = min(n.start for n in notes) + pe.span(notes, self.roll.grid)
            new = pe.paste(self.roll, pe.clip(self.roll, notes), after)
            if new:
                self._select(new)
                self._focus = (self._focus[0], after)
                self._changed()
        return "break"

    def quantize_key(self) -> str:
        """Ctrl+U: quantize as the quantize row says (the selection, else all)."""
        if not self.q_grid.get():
            self.q_grid.set(self.grid.get())
        self.quantize()
        return "break"

    def toggle_draw(self) -> str:
        """B: *draw* on or off."""
        self.drawing.set(not self.drawing.get())
        self._draw_toggled()
        return "break"

    def _draw_toggled(self) -> None:
        self.info.set("draw: a click sets a note" if self.drawing.get()
                      else "select: drag a rectangle · double click sets a note")  # fmt: skip
        self.canvas.configure(cursor="pencil" if self.drawing.get() else "")
        self.canvas.focus_set()

    # --- zoom ---

    def zoom_by(self, factor: float, x: float | None = None) -> str:
        """Ctrl+wheel, Ctrl+plus and minus: the grid wider or narrower,
        the beat under the mouse (else the left edge) staying where it is."""
        cell, x0, _, _ = self._layout
        left = self._view[0]
        x = left if x is None else x
        beat = (x - x0) / cell * float(self.roll.grid) if cell else 0.0
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * factor))
        self.draw()
        cell = self._layout[0]
        self._offset = max(0, int(beat / float(self.roll.grid) * cell - (x - left)))
        self.draw()
        self.info.set(f"zoom {round(self.zoom * 100)} %")
        return "break"

    def zoom_fit(self) -> str:
        """Ctrl+0: the loop fits the window again."""
        self.zoom, self._offset = 1.0, 0
        self.draw()
        self.info.set("zoom: the loop fits")
        return "break"

    def _bind_zoom(self, window: tk.Toplevel, canvas: tk.Canvas) -> None:
        """The zoom keys in the whole window (a combobox there may have the
        focus), on the canvas too: its <minus> would take Ctrl+-."""
        zooms = [(f"<Control-{key}>", lambda e, f=factor: self.zoom_by(f))
                 for key, factor in (("plus", 1.25), ("equal", 1.25), ("KP_Add", 1.25),
                                     ("minus", 0.8), ("KP_Subtract", 0.8))]  # fmt: skip
        fits = ("<Control-Key-0>", "<Control-KP_0>", "<Control-KP_Insert>")
        zooms += [(key, lambda e: self.zoom_fit()) for key in fits]
        for key, command in zooms:
            window.bind(key, command)
            canvas.bind(key, command)

    def _zoom_wheel(self, event) -> str:
        self.canvas.focus_set()  # the keys (Ctrl+0) go here then, not to the editor
        up = getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0
        return self.zoom_by(1.25 if up else 0.8, event.x)

    def _sound(self, degree: Fraction) -> None:
        """A click on a row's key or name: the note sounds on the live
        keyboard while the mouse is down."""
        self._explain(degree)
        if self._key is None:
            return
        steps = self.scale or [0, 2, 4, 5, 7, 9, 11]
        self._held = pe.midi_of(degree, steps, self.root, self.octave)
        self._key(self._held, True)

    # --- the live keyboard ---

    def _record(self) -> None:
        if self.record is not None:
            self.record()
        self.canvas.focus_set()

    def show_recording(self, state: str) -> None:
        """The keyboard's recording, while it goes into the roll: "" (none),
        "armed" (the count-in) or "on"."""
        self.rec_text.set({"armed": "■ 1 2 3 4", "on": "■ stop"}.get(state, "● rec"))

    def add_take(self, notes: list[dict], offset: float, length: Fraction | None = None) -> int:
        """A keyboard take laid over the notes (see `pe.merge_take`), one
        undo step; `length`: the loop's, for a roll still empty."""
        if length is not None and not self.roll.notes:
            self.roll.length = min(Fraction(pe.MAX_BEATS), length)
        steps = self.scale or list(range(12))
        added = pe.merge_take(self.roll, notes, offset, steps, self.root, self.octave)
        self.info.set(f"recorded: {added} note" + ("s" if added != 1 else ""))
        if added:
            self._changed()
        return added

    def show_pressed(self, notes: list[int]) -> None:
        """The keys held on the keyboard now (MIDI notes as they sound):
        their rows light up, the info line says what they are in Renardo."""
        steps = self.scale or list(range(12))
        pressed = sorted({pe.degree_of_midi(n, steps, self.root, self.octave) for n in notes})
        if pressed == self.pressed:
            return
        self.pressed = pressed
        if pressed:
            if len(pressed) == 1:
                self._explain(pressed[0])
            else:
                names = " ".join(pe.note_name_at(pe.semitone(d, steps), self.root, self.octave)
                                 for d in pressed)  # fmt: skip
                self.info.set(f"{names} · {pe.chord_text(pressed)}")
        self.draw()

    def _step_toggled(self) -> None:
        """Step input on: its row with the length (the grid's to begin with)."""
        self._steps = []
        if self.stepping.get():
            self.step_length.set(self.grid.get())
            self.s_bar.pack(side=tk.TOP, fill=tk.X, before=self.canvas)
            self.info.set("step: play a key or a chord (or click a key), it goes to the frame")
            self.canvas.focus_set()
        else:
            self.s_bar.pack_forget()
            self.info.set("")

    def _step(self) -> Fraction:
        try:
            return Fraction(self.step_length.get())
        except (ValueError, ZeroDivisionError):
            return self.roll.grid

    def _step_to(self, degree: Fraction, start: Fraction) -> None:
        """The frame on to `start` (round to the start past the longest roll)."""
        if start >= pe.MAX_BEATS:
            start = Fraction(0)
        self._focus = (degree, start)
        self._seen(float(start))

    def step_input(self, notes: list[int]) -> None:
        """Step input from the keyboard: the notes played (one key or a
        chord, MIDI notes as they sound)."""
        if not self.stepping.get() or not notes:
            return
        steps = self.scale or list(range(12))
        self.step_degrees([pe.degree_of_midi(n, steps, self.root, self.octave) for n in notes])

    def step_degrees(self, degrees: list[Fraction]) -> None:
        """These degrees at the frame, the step length long; the frame moves
        on by it."""
        degrees = sorted(set(degrees))
        if not self.stepping.get() or not degrees:
            return
        _, start = self._focus
        length = self._step()
        added = []
        for degree in degrees:
            if self.roll.at(start, degree) is None:
                note = pe.Note(start, degree, length)
                self.roll.notes.append(note)
                added.append(note)
        self._steps.append((start, added))
        self._step_to(degrees[0], start + length)
        self.info.set(f"step: {pe.chord_text(degrees)} at beat {pe.number(start + 1)}")
        self._changed()

    def _step_rest(self) -> str:
        """→ in step input: a rest of the step length."""
        degree, start = self._focus
        self._steps.append((start, []))
        self._step_to(degree, start + self._step())
        self.info.set(f"step: rest at beat {pe.number(start + 1)}")
        self.draw()
        return "break"

    def _step_tie(self) -> str:
        """- in step input: the last step (its notes) longer by the step length."""
        if not self.stepping.get():
            return ""
        degree, start = self._focus
        length = self._step()
        if self._steps:
            for note in self._steps[-1][1]:
                note.length += length
        self._step_to(degree, start + length)
        self.info.set(f"step: tied, on to beat {pe.number(self._focus[1] + 1)}")
        self._changed()
        return "break"

    def _step_back(self) -> str:
        """⌫ in step input: the last step out again, the frame back to it."""
        if not self._steps:
            return "break"
        start, added = self._steps.pop()
        for note in added:
            self.roll.remove(note)
        self._focus = (self._focus[0], start)
        self.info.set(f"step: back to beat {pe.number(start + 1)}")
        self._changed()
        return "break"

    def _step_pick(self, length: str) -> str:
        """1–6 in step input: whole note to 1/32."""
        if not self.stepping.get():
            return ""
        self.step_length.set(length)
        self.info.set(f"step: {length} beat{'' if Fraction(length) <= 1 else 's'} a step")
        return "break"

    def _bar(self, event) -> None:
        lane = self.lanes.at(event.y)
        _, _, start = self._where(event.x, event.y)
        if lane is None:
            return
        name, top = lane
        if name in self.roll.locked or start not in self.roll.starts():
            return
        low, high, _ = pe.param_range(name)
        part = max(0.0, min(1.0, 1 - (event.y - top) / LANE_H))
        grain = (high - low) / 20
        value = round(round((low + part * (high - low)) / grain) * grain, 4)
        self.roll.set_value(name, start, value)
        self._changed()

    def _move(self, rows: int, steps: int) -> str:
        if self.stepping.get() and (rows, steps) == (0, 1):
            return self._step_rest()
        if self.selected and not self.stepping.get():  # the selection moves, as in a DAW
            self._shift_selected(rows, steps)
            return "break"
        degree, start = self._focus
        row = self._row(degree)
        row = 0 if row is None else max(0, min(len(self._rows) - 1, row - rows))
        degree = self._rows[row] if self._rows else Fraction(0)
        self._explain(degree)
        start = (start + steps * self.roll.grid) % self._span
        self._focus = (degree, start)
        self._see_row(degree)
        self.draw()
        self._seen(float(start))
        return "break"

    def _space(self) -> str:
        degree, start = self._focus
        note = self.roll.at(start, degree)
        if note is not None:
            self.roll.remove(note)
        else:
            self.roll.add(start, degree, self.roll.grid)
        self._changed()
        return "break"

    def _focused(self) -> pe.Note | None:
        degree, start = self._focus
        return self.roll.at(start, degree)

    def _lengthen(self, steps: int) -> str:
        """Shift+← →: the note under the frame a grid step shorter or longer
        (at least one step, not past the loop's end)."""
        grid, changed = self.roll.grid, False
        for note in self.selected or [n for n in [self._focused()] if n is not None]:
            length = max(grid, min(note.length + steps * grid, self._span - note.start))
            if length != note.length:
                note.length, changed = length, True
        if changed:
            self._changed()
        return "break"

    def _shift(self, rows: int, steps: int) -> str:
        """Alt+arrows: the note under the frame a grid step in time or a row
        up or down; the frame goes with it."""
        if self.selected:
            self._shift_selected(rows, steps)
            return "break"
        note = self._focused()
        if note is None:
            return "break"
        row = self._row(note.degree)
        if rows and row is not None and 0 <= row - rows < len(self._rows):
            note.degree = self._rows[row - rows]
            self._explain(note.degree)
        grid = self.roll.grid
        note.start = max(Fraction(0), min(note.start + steps * grid, self._span - note.length))
        offset = self._focus[1] - note.start if not steps else Fraction(0)
        self._focus = (note.degree, note.start + max(Fraction(0), offset))
        self._see_row(note.degree)
        self._changed()
        self._seen(float(note.start))
        return "break"

    def _delete(self) -> str:
        """Delete or Backspace: the notes selected out, else the one under
        the frame."""
        if self.selected:
            self.roll.notes = [n for n in self.roll.notes if not self._is_selected(n)]
            self._select([])
            self._changed()
            return "break"
        note = self._focused()
        if note is not None:
            self.roll.remove(note)
            self._changed()
        return "break"

    # --- changes ---

    def _lane_removed(self, name: str) -> None:
        """✕ on a parameter row: its values back to the default (out of the line)."""
        if name in self.roll.params and name not in self.roll.locked:
            self.roll.params[name] = {}
            self._changed()

    def _show_length(self) -> None:
        beats = self.roll.length
        bars = beats / pe.BAR
        self.length.set(f"{pe.number(bars)} bar{'s' * (bars != 1)}" if bars.denominator == 1
                        else f"{pe.number(beats)} beats")  # fmt: skip

    def toggle_quantize(self) -> None:
        """The quantize row under the bar, or away again."""
        if self.q_bar.winfo_manager():
            self.q_bar.pack_forget()
            return
        self.q_grid.set(self.grid.get())
        self.q_bar.pack(side=tk.TOP, fill=tk.X, before=self.canvas)

    def quantize(self) -> None:
        """All notes towards the chosen grid: one undo step; ▶ to hear it."""
        try:
            grid = Fraction(self.q_grid.get())
            strength = float(self.q_strength.get().rstrip("%")) / 100
        except (ValueError, ZeroDivisionError):
            return
        only = self.selected or None
        moved = pe.quantize(self.roll, grid, strength, self.q_lengths.get(), only)
        self.selected = [n for n in self.selected if any(n is m for m in self.roll.notes)]
        what = "starts, lengths" if self.q_lengths.get() else "starts"
        how = f"{self.q_strength.get()} to {pe.number(grid)}"
        self.info.set(f"quantize: {moved} note{'' if moved == 1 else 's'} · {what} {how}")
        if moved:
            self._changed()

    def _regrid(self) -> None:
        """Another grid: the notes stay where they are; a note off it keeps
        its place until it is moved."""
        try:
            grid = Fraction(self.grid.get())
        except (ValueError, ZeroDivisionError):
            return
        if (self.roll.length / grid).denominator != 1:
            self.grid.set(pe.number(self.roll.grid))
            return
        self.roll.grid = grid
        self._focus = (self._focus[0], self._focus[1] // grid * grid)
        self.history.record(self.roll)
        self.draw()

    def _changed(self) -> None:
        """The length follows the notes: a note past the end adds its bar,
        bars left empty at the end go."""
        self.roll.length = pe.filled(self.roll)
        self._show_length()
        if self._drag is None:  # a drag is one step, when the button comes up
            self.history.record(self.roll)
        self._mode_buttons()
        self.dirty = True
        self._show_code()
        self.draw()
        if self.playing:
            self._play(self.roll)

    def undo(self) -> None:
        """Ctrl+Z: the roll as before the last change."""
        self._restore(self.history.undo())

    def redo(self) -> None:
        """Ctrl+Shift+Z or Ctrl+Y: the change undone, again."""
        self._restore(self.history.redo())

    def _restore(self, roll: pe.Roll | None) -> None:
        if roll is None:
            return
        self._steps = []  # ⌫ of step input knows the notes it set, not these
        self._drag = None
        self.selected = []
        self.q_what.set("quantize all")
        self.roll = roll
        if roll.scale and roll.scale in self.scales:
            self.scale, self.scale_name = self.scales[roll.scale], roll.scale
        else:
            self.scale, self.scale_name = self._shown_scale
        self.scale_var.set(self.scale_name)
        self.grid.set(pe.number(roll.grid))
        self._show_length()
        self._mode_buttons()
        for name in roll.params:  # values come back: their row too
            if roll.params[name] and name not in self.lanes.names:
                self.lanes.set([*self.lanes.names, name])
        self.dirty = True
        self._show_code()
        self.draw()
        if self.playing:
            self._play(self.roll)

    # --- the playhead ---

    def show_event(self, n: int, beats_per_second: float) -> None:
        """Event `n` of the player sounds now (Renardo's event_n): the
        playhead shows. With a clock it follows the beat heard, round the
        roll's length (Renardo counts a loop from beat 0), so it never
        jumps; without one it goes to the event's start and runs on."""
        found = pe.events(self.roll)
        if not found or time.monotonic() < self._quiet_until:
            return
        start = float(found[n % len(found)][0])
        self._head = (start, time.monotonic(), beats_per_second)
        start = (self.head_beat() or 0.0) % float(self.roll.length or 1)
        self._seen(start)
        self._draw_head()
        if self._head_job is None:
            self._head_job = self.window.after(TICK_MS, self._tick)

    def hide_head(self) -> None:
        self._head = None
        if self._head_job is not None:
            self.window.after_cancel(self._head_job)
            self._head_job = None
        self.canvas.delete("head")

    def head_beat(self) -> float | None:
        if self._head is None:
            return None
        start, when, speed = self._head
        if self.clock is not None:
            return self.clock()
        return start + (time.monotonic() - when) * speed

    def _tick(self) -> None:
        self._head_job = None
        beat = self.head_beat()
        if beat is None:
            return
        _, when, speed = self._head
        if (time.monotonic() - when) * speed > float(self.roll.length) + 1:  # a round, no note
            self.hide_head()
            return
        self._draw_head()
        self._head_job = self.window.after(TICK_MS, self._tick)

    def _draw_head(self) -> None:
        self.canvas.delete("head")
        beat = self.head_beat()
        if beat is None or not self.roll.length:
            return
        beat %= float(self.roll.length)
        cell, x0, y0, top = self._layout
        x = x0 + beat / float(self.roll.grid) * cell
        left, right, _ = self._view
        if left <= x <= right:
            self.canvas.create_line(x, TOP_H - 3, x, self._low_edge,
                                    fill=self.theme["fg"], width=1, tags="head")  # fmt: skip

    # --- buttons ---

    def play(self) -> None:
        self.playing = True
        self._play(self.roll)

    def stop(self) -> None:
        self.playing = False
        self._stop()
        self.hide_head()
        # notes come a little ahead (Renardo's latency): those under way do not start it again
        self._quiet_until = time.monotonic() + 0.6

    def toggle_cue(self) -> None:
        self.cued = not self.cued
        if self.cue_switch is not None:
            self.cue_switch.show(self.cued)
        if self._cue is not None:
            self._cue(self.cued)

    def apply(self) -> None:
        """Into the player's line; the preview stops."""
        if self.playing:
            self.stop()
        self.on_apply(self.roll)
        self.dirty = False

    def close(self) -> None:
        self.stop()
        try:
            self.window.destroy()
        finally:
            self.on_close()
