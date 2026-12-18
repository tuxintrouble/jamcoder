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
from .param_lanes import LANE_H, Lanes
from .theme import FONT_FAMILY, blend
from .widgets import CueSwitch

KEY_W = 64  # the rows' names
KEYS_W = 112  # the keys view: keyboard, note, degree
KEYBOARD_W = 30  # the keys drawn
BLACK = (1, 3, 6, 8, 10)  # the black keys' semitones above C
TAIL_W = 8
ROW_H = 14
TOP_H = 16
CELL_MIN, CELL_MAX = 8, 40  # a grid step, in pixels
MIN_W = 760
EDGE = 5  # pixels at a note's right end that drag its length, at least
EDGE_MAX = 14
CODE_CHARS = 80
GRIDS = ("1", "1/2", "1/3", "1/4", "1/6", "1/8")
LOW, HIGH = -3, 11  # the rows shown at least, by degree
TICK_MS = 40  # the playhead between notes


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
    ) -> None:
        self.theme = theme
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
        self.playing = self.cued = self.dirty = False
        self._focus = (0, Fraction(0))  # (degree, start) of the keyboard's frame
        self._drag: tuple | None = None  # ("move" | "size", note, grab offset)
        self._offset = 0
        self._view = (KEY_W, MIN_W, 0)
        self._layout = (0, KEY_W, TOP_H, HIGH)  # cell width, x of beat 0, y of the top, top row
        self._bar_top = 1e9
        self._span = Fraction(4)  # beats the grid shows: the loop and further
        self._head: tuple[float, float, float] | None = None  # (beat, when, beats a second)
        self._head_job: str | None = None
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
        self.cue_switch = CueSwitch(bar, theme, self.toggle_cue) if cue is not None else None
        if self.cue_switch is not None:
            self.cue_switch.pack(side=tk.LEFT, padx=(8, 0))
        step = ttk.Checkbutton(bar, text="step", variable=self.stepping,
                               command=self._step_toggled)  # fmt: skip
        step.pack(side=tk.LEFT, padx=(8, 0))
        self.mode_buttons = {}
        for mode in ("keys", "degrees"):  # from the right
            button = ttk.Radiobutton(bar, text=mode, value=mode, variable=self.mode,
                                     style="Switch.Toolbutton",
                                     command=self._mode_changed)  # fmt: skip
            button.pack(side=tk.RIGHT, padx=(1, 0))  # side by side as the views' tabs
            self.mode_buttons[mode] = button

        self.canvas = canvas = tk.Canvas(window, bg=theme["bg"], highlightthickness=0,
                                         width=MIN_W, height=TOP_H + 15 * ROW_H + LANE_H + 40,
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
        for key in ("<Delete>", "<BackSpace>"):
            canvas.bind(key, lambda e: self._delete())
        canvas.bind("<Motion>", self._hover)
        for wheel in ("<Shift-MouseWheel>", "<Shift-Button-4>", "<Shift-Button-5>"):
            canvas.bind(wheel, self._wheel)
        self.scrollbar = ttk.Scrollbar(window, orient=tk.HORIZONTAL, command=self._xview)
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
        window.bind("<Escape>", lambda e: self.close())
        self.history: History[pe.Roll] = History(self.roll)
        for key, step in (("<Control-z>", self.undo), ("<Control-Z>", self.redo),
                          ("<Control-y>", self.redo)):  # fmt: skip
            window.bind(key, lambda e, step=step: step() or "break")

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
        self._mode_buttons()
        self.draw()

    @property
    def keys(self) -> bool:
        return self.mode.get() == "keys" and bool(self.scale)

    def row_values(self) -> list[Fraction]:
        """The degree of every row, top first: whole degrees around the
        notes, or (keys) every semitone, as the degree Renardo plays there."""
        degrees = [Fraction(n.degree) for n in self.roll.notes] + list(self.pressed)
        if not self.keys:
            top = max(HIGH, math.ceil(max(degrees, default=0)) + 2)
            bottom = min(LOW, math.floor(min(degrees, default=0)) - 2)
            return [Fraction(d) for d in range(top, bottom - 1, -1)]
        semis = [round(pe.semitone(d, self.scale)) for d in degrees]
        top = max(14, max(semis, default=0) + 3)  # an octave and a bit, more for the notes
        bottom = min(-3, min(semis, default=0) - 3)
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

    def _name(self, degree: Fraction) -> str:
        name = pe.note_name(int(degree), self.scale, self.root, self.octave) if self.scale else ""
        return f"{pe.degree_text(degree):>3} {name}"

    def draw(self) -> None:
        canvas, theme, roll = self.canvas, self.theme, self.roll
        canvas.delete("all")
        width = max(canvas.winfo_width(), MIN_W)
        head = max(KEYS_W if self.keys else KEY_W, self.lanes.head_width())
        room = width - head - TAIL_W - 8
        steps = max(1, int(roll.length / roll.grid))  # the loop
        # one bar past the loop at least, to grow into; the grid to the window's end
        span = min(roll.length + pe.BAR, Fraction(pe.MAX_BEATS))
        cell = max(CELL_MIN, min(CELL_MAX, room // max(1, int(span / roll.grid))))
        limit = int(pe.MAX_BEATS / roll.grid)
        shown = min(limit, max(int(span / roll.grid), room // cell))
        self._span = shown * roll.grid
        full = shown * cell
        self._offset = max(0, min(self._offset, full - room))
        x0, y0 = head - self._offset, TOP_H
        self._rows = values = self.row_values()
        top = values[0]
        self._layout = (cell, x0, y0, top)
        self._view = (head, head + min(full, room), full)
        self._show_scrollbar(full, room)
        size = len(self.scale) or 7
        rows = len(values)
        low_edge = y0 + rows * ROW_H
        wanted = int(
            low_edge + 8 + self.lanes.height() + 8
        )  # every row and the parameters' in sight
        if int(canvas.cget("height")) != wanted:
            canvas.configure(height=wanted)
        self._draw_rows(shown, steps, low_edge)
        for note in roll.notes:
            row = self._row(note.degree)
            if row is None:
                continue  # not on a row (a quarter tone): it stays as it is
            x = x0 + float(note.start / roll.grid) * cell
            w = float(note.length / roll.grid) * cell
            y = y0 + row * ROW_H
            canvas.create_rectangle(x + 1, y + 1, x + w - 1, y + ROW_H - 1, fill=theme["knob"],
                                    outline=blend(theme["knob"], theme["fg"], 0.5))  # fmt: skip
        degree, start = self._focus
        if (row := self._row(degree)) is not None:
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
            for k, degree in enumerate(values):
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
        for k, degree in enumerate(self._rows):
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
        if event.y >= y0 and 0 <= row < len(self._rows) and event.y < self._bar_top:
            self._explain(self._rows[row])
            kind, degree, _ = self._where(event.x, event.y)
            note = self._note_at(event.x, degree) if kind == "note" else None
            sizing = note is not None and self._at_end(note, event.x)
        cursor = "sb_h_double_arrow" if sizing else ""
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
        for k, degree in enumerate(self._rows):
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
            canvas.create_rectangle(max(head, end), y0, right, low_edge, width=0,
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
                if step < shown:
                    canvas.create_text(x + 2, y0 - 2, text=str(beat + 1), anchor="sw",
                                       font=(FONT_FAMILY, 8), fill=theme["muted"])  # fmt: skip
            if step == steps or (per_bar and step % per_bar == 0 and not past):
                colour = blend(theme["bg"], theme["fg"], 0.55)  # the bars and the loop's end
            canvas.create_line(x, y0, x, low_edge, fill=colour)
        for degree in self.pressed:  # keys held now: their rows lit
            if (row := self._row(degree)) is not None:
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

    def _xview(self, *args) -> None:
        left, right, full = self._view
        if args[0] == "moveto":
            self._offset = int(float(args[1]) * full)
        elif args[0] == "scroll":
            unit = (right - left) if args[2] == "pages" else self._layout[0]
            self._offset += int(args[1]) * unit
        self.draw()

    def _wheel(self, event) -> str:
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
        if y < y0 or not 0 <= row < len(self._rows):
            return ("", 0, Fraction(0))
        return ("note", self._rows[row], start)

    def _note_at(self, x: float, degree: int) -> pe.Note | None:
        cell, x0, _, _ = self._layout
        beat = Fraction((x - x0) / cell).limit_denominator(1000) * self.roll.grid
        return self.roll.at(beat, degree)

    def _press(self, event) -> None:
        self.canvas.focus_set()
        if event.x < self._view[0] and event.y < self._bar_top:  # a key: it sounds
            _, _, y0, _ = self._layout
            row = int((event.y - y0) // ROW_H)
            if event.y >= y0 and 0 <= row < len(self._rows):
                self._sound(self._rows[row])
            return
        kind, degree, start = self._where(event.x, event.y)
        if kind == "bar":
            self._bar(event)
            return
        if kind != "note":
            return
        self._focus = (degree, start)
        note = self._note_at(event.x, degree)
        cell, x0, _, _ = self._layout
        if note is None:
            note = self.roll.add(start, degree, self.roll.grid)
            self._drag = ("size", note, Fraction(0))
            self._changed()
            return
        if self._at_end(note, event.x):
            self._drag = ("size", note, Fraction(0))
        else:
            self._drag = ("move", note, start - note.start)
        self.draw()

    def _motion(self, event) -> None:
        if self._drag is None:
            if self._where(event.x, event.y)[0] == "bar":
                self._bar(event)
            return
        kind, note, grab = self._drag
        cell, x0, y0, top = self._layout
        grid = self.roll.grid
        if kind == "size":
            # to the end of the cell under the mouse
            steps = max(1, int((event.x - x0) // cell) - int(note.start / grid) + 1)
            length = min(steps * grid, self._span - note.start)
        else:
            start = max(0, int((event.x - x0) // cell)) * grid - grab
            start = max(Fraction(0), min(start, self._span - grid))
            row = max(0, min(len(self._rows) - 1, int((event.y - y0) // ROW_H)))
            degree = self._rows[row]
            length = note.length
            if (start, degree) != (note.start, note.degree):
                note.start, note.degree = start, degree
                self._focus = (degree, start)
                self._explain(degree)
                self._changed()
            return
        if length != note.length:
            note.length = length
            self._changed()

    def _release(self) -> None:
        if self._drag is not None:
            self._drag = None
            self.history.record(self.roll)  # the drag: one step
        if self._held is not None and self._key is not None:
            self._key(self._held, False)
        self._held = None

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
        self.info.set("step: play a key or a chord, it goes to the frame" if self.stepping.get()
                      else "")  # fmt: skip

    def step_input(self, notes: list[int]) -> None:
        """Step input: the notes played (one key or a chord) go to the frame,
        a grid step long; the frame moves on a step."""
        if not self.stepping.get() or not notes:
            return
        steps = self.scale or list(range(12))
        degrees = sorted({pe.degree_of_midi(n, steps, self.root, self.octave) for n in notes})
        _, start = self._focus
        for degree in degrees:
            if self.roll.at(start, degree) is None:
                self.roll.add(start, degree, self.roll.grid)
        after = start + self.roll.grid
        if after >= pe.MAX_BEATS:
            after = Fraction(0)
        self._focus = (degrees[0], after)
        self.info.set(f"step: {pe.chord_text(degrees)} at beat {pe.number(start + 1)}")
        self._changed()
        self._seen(float(after))

    def _double(self, event) -> None:
        kind, degree, _ = self._where(event.x, event.y)
        if kind == "bar":
            start = self._where(event.x, event.y)[2]
            name = self.lanes.at(event.y)[0]
            if name in self.roll.params and name not in self.roll.locked:
                self.roll.set_value(name, start, pe.param_range(name)[2])
                self._changed()
            return
        note = self._note_at(event.x, degree) if kind == "note" else None
        if note is not None:
            self._drag = None
            self.roll.remove(note)
            self._changed()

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
        degree, start = self._focus
        row = self._row(degree)
        row = 0 if row is None else max(0, min(len(self._rows) - 1, row - rows))
        degree = self._rows[row] if self._rows else Fraction(0)
        self._explain(degree)
        start = (start + steps * self.roll.grid) % self._span
        self._focus = (degree, start)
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
        note = self._focused()
        if note is not None:
            grid = self.roll.grid
            length = max(grid, min(note.length + steps * grid, self._span - note.start))
            if length != note.length:
                note.length = length
                self._changed()
        return "break"

    def _shift(self, rows: int, steps: int) -> str:
        """Alt+arrows: the note under the frame a grid step in time or a row
        up or down; the frame goes with it."""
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
        self._changed()
        self._seen(float(note.start))
        return "break"

    def _delete(self) -> str:
        """Delete or Backspace: the note under the frame out."""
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
        self._drag = None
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
        playhead goes to its start and runs on with the clock."""
        found = pe.events(self.roll)
        if not found:
            return
        start = float(found[n % len(found)][0])
        self._head = (start, time.monotonic(), beats_per_second)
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
        return start + (time.monotonic() - when) * speed

    def _tick(self) -> None:
        self._head_job = None
        beat = self.head_beat()
        if beat is None:
            return
        if beat - self._head[0] > float(self.roll.length):  # no note for a round: it stopped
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
            self.canvas.create_line(x, y0 - 3, x, y0 + len(self._rows) * ROW_H,
                                    fill=self.theme["fg"], width=1, tags="head")  # fmt: skip

    # --- buttons ---

    def play(self) -> None:
        self.playing = True
        self._play(self.roll)

    def stop(self) -> None:
        self.playing = False
        self._stop()
        self.hide_head()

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
