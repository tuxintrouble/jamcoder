"""Tools > Beat editor: the play string of a `play("…")` line as a step
sequencer, a row per sample (track), a column per step (beat_edit.py).

At the left of each track its character (`x`, `-`, `%`, `=` …), at its
right the number of the sample in its folder (`|x2|`), both typed, and
`✕`, which takes the track out; `…` beside the character picks the
sample in the browser instead (Enter there). *+ track* adds one.
Mouse: a click on a cell sets or clears it, dragging paints the same.
A grid wider than the window scrolls (bar, Shift+wheel) between the
fields, which stay; it follows the playhead and the keys' frame.
The row below the grid sets a parameter per step: its name typed in the
field at its left (amp, pan, rate, echo suggested), its bars dragged (a
double click: back to the default). Keys: arrows move the frame, space sets the cell, Ctrl+Enter
applies, Escape closes. ▶ plays the grid on a hidden player from the
next bar, with the set, and follows every change, while the line's own
player plays on; the cue switch sends it to the headphones only. *apply*
writes it into the line (or a new player) and stops the preview."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import beat_edit as be
from .history import History
from .keys import caps_safe
from .param_lanes import LANE_H, Lanes
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE, blend
from .widgets import CueSwitch, Tooltip, escape_closes

HEAD_W = 58  # the character and … (a sample from the browser)
TAIL_W = 64  # the sample's number and ✕
ROW_H = 30  # room for the fields beside the grid
TOP_H = 16  # the step numbers
CELL_MIN, CELL_MAX = 10, 26
GAP = 2  # between two cells, each side
MIN_W = 760
CODE_CHARS = 72  # the code shown below the grid, cut with …
NEW_CHARS = "x-o*=+~#sXOT"  # what + track takes first, if not used yet
MAX_SAMPLE = 99


class BeatWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_apply: Callable[[be.Beat, float], None],
        play: Callable[[be.Beat, float], None],
        stop: Callable[[], None],
        on_close: Callable[[], None],
        cue: Callable[[bool], None] | None = None,
        pick: Callable[[Callable[[str, int], None]], None] | None = None,
    ) -> None:
        self.theme, self.on_apply, self._play, self._stop = theme, on_apply, play, stop
        self.on_close, self._cue, self._pick = on_close, cue, pick
        self.beat = be.Beat(8)
        self.playing = False
        self.cued = False  # ▶ to the headphones (the window keeps it: a stop un-cues)
        self.dirty = False
        self._paint: bool | None = None  # dragging sets (True) or clears (False)
        self._painted: set[tuple[int, int]] = set()
        self._focus = (0, 0)  # (row, cell) of the keyboard's frame
        self._offset = 0  # pixels of the grid scrolled out at the left
        self._view = (HEAD_W, MIN_W, 0)  # the grid's x from, to, and its whole width
        # the playhead: the step that sounds, moved on between notes (rests send none)
        self.step: int | None = None
        self._step_job: str | None = None
        self._step_left = 0
        self._layout: tuple[int, int, int] = (0, 0, 0)  # cell width, grid x, grid y
        # per track: the frame left of the grid, the one right of it, their fields
        self._heads: list[tuple[tk.Frame, tk.Frame, tk.StringVar, tk.StringVar]] = []
        self._quiet = False  # the fields are being filled, not typed in
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Beat editor – JamCoder")
        window.minsize(MIN_W, 300)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.target = tk.StringVar(value="")
        self.steps = tk.StringVar(value="8")
        self.sub = tk.StringVar(value="1")
        self.dur = tk.StringVar(value=be.number(be.DEFAULT_DUR))
        self.code = tk.StringVar(value="")

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="steps").pack(side=tk.LEFT)
        steps = ttk.Combobox(bar, textvariable=self.steps, width=4,
                             values=[str(n) for n in be.STEPS])  # fmt: skip
        steps.pack(side=tk.LEFT, padx=(4, 12))
        steps.bind("<<ComboboxSelected>>", lambda e: self._resize())
        steps.bind("<Return>", lambda e: self._resize())
        ttk.Label(bar, text="split").pack(side=tk.LEFT)
        sub = ttk.Combobox(bar, textvariable=self.sub, width=3, state="readonly",
                           values=[str(n) for n in be.SUBS])  # fmt: skip
        sub.pack(side=tk.LEFT, padx=(4, 12))
        sub.bind("<<ComboboxSelected>>", lambda e: self._resize())
        ttk.Label(bar, text="dur").pack(side=tk.LEFT)
        dur = ttk.Entry(bar, textvariable=self.dur, width=5)
        dur.pack(side=tk.LEFT, padx=(4, 12))
        dur.bind("<Return>", lambda e: self._changed())
        dur.bind("<FocusOut>", lambda e: self._changed())
        ttk.Button(bar, text="▶ play", style="Small.TButton", command=self.play).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(bar, text="■ stop", style="Small.TButton", command=self.stop).pack(side=tk.LEFT)
        self.cue_switch = CueSwitch(bar, theme, self.toggle_cue) if cue is not None else None
        if self.cue_switch is not None:
            self.cue_switch.pack(side=tk.LEFT, padx=(12, 0))
        add = tk.Label(
            bar,
            text="+ track",
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
            bg=theme["bg"],
            fg=theme["fg"],
            cursor="hand2",
            padx=4,
        )  # as "+ page", "+ parameter"
        add.pack(side=tk.RIGHT)
        add.bind("<Button-1>", lambda e: self.new_track())

        self.canvas = canvas = tk.Canvas(window, bg=theme["bg"], highlightthickness=0,
                                         width=MIN_W, height=TOP_H + 4 * ROW_H + LANE_H + 40,
                                         takefocus=True)  # fmt: skip
        canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8)
        canvas.bind("<Configure>", lambda e: self.draw())
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._motion)
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Double-Button-1>", self._double)
        for key, move in (("Left", (0, -1)), ("Right", (0, 1)), ("Up", (-1, 0)), ("Down", (1, 0))):
            canvas.bind(f"<{key}>", lambda e, m=move: self._move(*m))
        canvas.bind("<space>", lambda e: self._space())
        self.scrollbar = ttk.Scrollbar(window, orient=tk.HORIZONTAL, command=self._xview)
        for wheel in ("<Shift-MouseWheel>", "<Shift-Button-4>", "<Shift-Button-5>"):
            canvas.bind(wheel, self._wheel)
        # the parameter rows under the grid: amp, and more with +
        self.lanes = Lanes(canvas, theme, be.PARAMS, be.NOT_PARAMS, self.draw,
                           self._lane_removed, width=4)  # fmt: skip
        self.lanes.set(["amp"])

        foot = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
        foot.pack(side=tk.BOTTOM, fill=tk.X, before=canvas)  # a low window cuts the grid, not it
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
        self.history: History[be.Beat] = History(self.beat)
        self._pressing = False  # a drag is one step, recorded when the button comes up
        for key, step in (("<Control-z>", self.undo), ("<Control-Z>", self.redo),
                          ("<Control-y>", self.redo)):  # fmt: skip
            for each in caps_safe(key):  # Caps Lock: Ctrl+Z is still undo
                window.bind(each, lambda e, step=step: step() or "break")

    # --- what it shows ---

    def show(self, beat: be.Beat, dur: float, target: str = "") -> None:
        """`target`: the player *apply* writes into ("" for a new one)."""
        self.beat = beat
        self.history.reset(beat)
        self.lanes.set(["amp", *beat.params, *sorted(beat.locked)])  # the line's own shown
        self.steps.set(str(beat.steps))
        self.sub.set(str(beat.sub))
        self.dur.set(be.number(dur))
        self.dirty = False
        self._focus = (0, 0)
        self._offset = 0
        self.show_target(target)
        self._build_heads()
        self._show_code()
        self.draw()
        self.canvas.focus_set()

    def show_target(self, target: str) -> None:
        self.target.set(f"→ {target}" if target else "→ a new player")

    def step_dur(self) -> float:
        try:
            value = float(eval(self.dur.get(), {"__builtins__": {}}))  # noqa: S307 - "1/4"
        except Exception:
            return be.DEFAULT_DUR
        return value if value > 0 else be.DEFAULT_DUR

    def _show_code(self) -> None:
        words = [be.literal(be.to_string(self.beat)), *be.params_text(self.beat)]
        code = f"play({', '.join(words)})"
        self.code.set(code if len(code) <= CODE_CHARS else code[: CODE_CHARS - 1] + "…")

    # --- the tracks' fields ---

    def _build_heads(self) -> None:
        """For every track: its character at the left of the grid, the
        sample's number and ✕ at its right."""
        for left, right, _, _ in self._heads:
            left.destroy()
            right.destroy()
        self._heads = []
        theme = self.theme
        for row, track in enumerate(self.beat.tracks):
            left = tk.Frame(self.canvas, bg=theme["bg"])
            right = tk.Frame(self.canvas, bg=theme["bg"])
            char = tk.StringVar(value=track.char)
            number = tk.StringVar(value=str(track.sample))
            entry = ttk.Entry(left, textvariable=char, width=2, justify="center",
                              style="Compact.TEntry", font=(FONT_FAMILY, 10))  # fmt: skip
            entry.pack(side=tk.LEFT)
            if self._pick is not None:
                more = tk.Label(left, text="…", bg=theme["bg"], fg=theme["muted"],
                                cursor="hand2", font=(FONT_FAMILY, 10))  # fmt: skip
                more.pack(side=tk.LEFT, padx=(3, 0))
                more.bind("<Button-1>", lambda e, t=track: self.pick_for(t))
                Tooltip(more, lambda: "a sample from the browser", theme,
                        (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            field = ttk.Entry(right, textvariable=number, width=3, justify="center",
                              style="Compact.TEntry", font=(FONT_FAMILY, 9))  # fmt: skip
            field.pack(side=tk.LEFT, padx=(0, 4))
            tip = (FONT_FAMILY, UI_FONT_SIZE)
            Tooltip(field, lambda: "sample number in its folder · |x2|", theme, tip)
            gone = tk.Label(right, text="✕", bg=theme["bg"], fg=theme["muted"], cursor="hand2",
                            font=(FONT_FAMILY, 9))  # fmt: skip
            gone.pack(side=tk.LEFT)
            Tooltip(gone, lambda: "remove track", theme, tip)
            gone.bind("<Button-1>", lambda e, r=row: self.remove_track(r))
            char.trace_add("write", lambda *a, r=row: self._char_typed(r))
            number.trace_add("write", lambda *a, r=row: self._number_typed(r))
            for widget in (entry, field):
                widget.bind("<FocusIn>", lambda e, w=widget: w.select_range(0, tk.END))
            self._heads.append((left, right, char, number))

    def head_entry(self, row: int) -> ttk.Entry:
        return self._heads[row][0].winfo_children()[0]

    def _char_typed(self, row: int) -> None:
        """The character field: the last character typed, if it can be a
        sample (else what it was)."""
        if self._quiet or row >= len(self.beat.tracks):
            return
        _, _, var, _ = self._heads[row]
        text = var.get()
        if not text:
            return  # being retyped
        char = text[-1]
        if char in be.NOT_SAMPLES + be.RESTS + "\"'":
            char = self.beat.tracks[row].char
        if text != char:
            self._quiet = True
            var.set(char)
            self._quiet = False
        self._fields_changed(row)

    def _number_typed(self, row: int) -> None:
        if not self._quiet and row < len(self.beat.tracks):
            self._fields_changed(row)

    def _fields_changed(self, row: int) -> None:
        """Both fields of a track count together, once Tk is idle (the other
        may be changing in the same moment)."""
        self.window.after_idle(self._fields_apply, id(self.beat.tracks[row]))

    def _fields_apply(self, track_id: int) -> None:
        """Once Tk is idle: the track (if still there) takes its fields."""
        row = next((r for r, t in enumerate(self.beat.tracks) if id(t) == track_id), None)
        if row is None or row >= len(self._heads):
            return
        _, _, var_char, var_number = self._heads[row]
        track = self.beat.tracks[row]
        char = var_char.get() or track.char
        try:
            number = max(0, min(MAX_SAMPLE, int(var_number.get())))
        except ValueError:
            number = track.sample
        if (char, number) != (track.char, track.sample):
            self.change_track(row, char, number)

    def draw(self) -> None:
        canvas, theme, beat = self.canvas, self.theme, self.beat
        canvas.delete("all")
        width = max(canvas.winfo_width(), MIN_W)
        head = max(HEAD_W, self.lanes.head_width())  # the parameters' names fit
        room = width - head - TAIL_W - 8  # the grid's place between the fields
        cell = max(CELL_MIN, min(CELL_MAX, room // max(1, beat.cells)))
        full = beat.cells * cell
        # longer than its place: it scrolls, the fields at both sides stay
        self._offset = max(0, min(self._offset, full - room))
        x0, y0 = head - self._offset, TOP_H
        self._layout = (cell, x0, y0)
        self._view = (head, head + min(full, room), full)
        self._show_scrollbar(full, room)
        dur = self.step_dur()
        per_beat = max(1, round(1 / dur)) if dur < 1 else 1
        small = (FONT_FAMILY, 8)
        for step in range(beat.steps):
            x = x0 + step * beat.sub * cell
            shade = (step // per_beat) % 2
            fill = blend(theme["bg"], theme["panel"], 0.6 if shade else 0.0)
            bottom = y0 + len(beat.tracks) * ROW_H
            canvas.create_rectangle(x, y0, x + beat.sub * cell, bottom, fill=fill, width=0)
            if step % per_beat == 0:  # a beat starts: its number and a thin line
                canvas.create_text(x + 2, y0 - 2, text=str(step + 1), anchor="sw", font=small,
                                   fill=theme["muted"])  # fmt: skip
                if step:
                    canvas.create_line(x, y0, x, bottom, fill=blend(theme["bg"], theme["fg"], 0.3))
        for row, track in enumerate(beat.tracks):
            y = y0 + row * ROW_H
            for k, on in enumerate(track.cells):
                x = x0 + k * cell
                share = 0.8 if on else (0.05 if k % beat.sub else 0.1)
                colour = blend(theme["bg"], theme["fg"], share)
                edge = blend(theme["bg"], theme["fg"], 0.9 if on else 0.28)
                canvas.create_rectangle(x + GAP, y + GAP + 1, x + cell - GAP, y + ROW_H - GAP - 1,
                                        fill=colour, outline=edge, width=1)  # fmt: skip
        if beat.tracks:
            row, k = self._focus
            x, y = x0 + k * cell, y0 + row * ROW_H
            canvas.create_rectangle(x, y + 1, x + cell, y + ROW_H - 1,
                                    outline=theme["fg"], width=1)  # fmt: skip
        # the parameter rows: a name each, a bar per step (from 0, or the bottom)
        top = y0 + max(1, len(beat.tracks)) * ROW_H + 8
        self._amp_top = top
        lanes = self.lanes.tops(top)
        for name, lane_top in lanes:
            if name not in beat.locked:
                self._draw_bars(name, lane_top)
        wanted = int(top + self.lanes.height() + 8)
        if int(canvas.cget("height")) < wanted:
            canvas.configure(height=wanted)
        # what scrolled out at both sides goes under the fields' ground
        left, right, _ = self._view
        bottom = top + self.lanes.height() + 8
        canvas.create_rectangle(0, 0, left, bottom, fill=theme["bg"], width=0)
        canvas.create_rectangle(right + 1, 0, width + 8, bottom, fill=theme["bg"], width=0)
        for row in range(min(len(beat.tracks), len(self._heads))):
            y = y0 + row * ROW_H + ROW_H / 2
            fields = self._heads[row][:2]
            canvas.create_window(0, y, anchor="w", window=fields[0])
            canvas.create_window(right + 8, y, anchor="w", window=fields[1])
        self.lanes.place(top)
        if beat.tracks:  # the column's heading, small as the beat numbers
            canvas.create_text(right + 10, y0 - 2, text="sample", anchor="sw",
                               font=(FONT_FAMILY, 8), fill=theme["muted"])  # fmt: skip
        if not beat.tracks:
            canvas.create_text(8, y0 + ROW_H / 2, anchor="w", fill=theme["muted"],
                               text="no tracks yet · + track adds one")  # fmt: skip
        for name, lane_top in lanes:
            if name in beat.locked:
                canvas.create_text(left + 4, lane_top + LANE_H / 2, anchor="w",
                                   fill=theme["muted"], font=(FONT_FAMILY, 9),
                                   text=f"{name}: code, not numbers · left alone")  # fmt: skip
        self._draw_head()

    def _draw_bars(self, name: str, top: float) -> None:
        canvas, theme, beat = self.canvas, self.theme, self.beat
        cell, x0, _ = self._layout
        low, high, _ = be.param_range(name)

        def height(value: float) -> float:  # from the row's bottom
            return LANE_H * (max(low, min(high, value)) - low) / (high - low)

        base = top + LANE_H - height(max(low, min(high, 0.0)))
        empty = blend(theme["bg"], theme["fg"], 0.05)
        edge = blend(theme["bg"], theme["fg"], 0.2)
        for step, value in enumerate(beat.values(name)):
            x = x0 + step * beat.sub * cell
            w = beat.sub * cell
            canvas.create_rectangle(x + GAP, top, x + w - GAP, top + LANE_H, fill=empty,
                                    outline=edge)  # fmt: skip
            y = top + LANE_H - height(value)
            canvas.create_rectangle(x + GAP, min(y, base), x + w - GAP, max(y, base) + 1,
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
        """The scrollbar's command: ("moveto", part) or ("scroll", n, "units" | "pages")."""
        left, right, full = self._view
        cell = self._layout[0] * self.beat.sub  # a unit: one step
        if args[0] == "moveto":
            self._offset = int(float(args[1]) * full)
        elif args[0] == "scroll":
            unit = (right - left) if args[2] == "pages" else cell
            self._offset += int(args[1]) * unit
        self.draw()

    def _wheel(self, event) -> str:
        down = getattr(event, "num", 0) == 5 or getattr(event, "delta", 0) < 0
        self._xview("scroll", 1 if down else -1, "units")
        return "break"

    def _seen(self, cell: int) -> None:
        """Scroll so that grid cell `cell` is in sight (a page at a time)."""
        left, right, _ = self._view
        width, x0 = self._layout[0], self._layout[1]
        x = x0 + cell * width
        if x < left or x + width > right:
            self._offset = max(0, cell * width - (right - left) // 4)
            self.draw()

    # --- the mouse and the keys ---

    def _where(self, x: float, y: float) -> tuple[str, int, int]:
        """("cell", row, cell) · ("amp", step, 0) · ("", 0, 0)."""
        cell, x0, y0 = self._layout
        beat = self.beat
        left, right, _ = self._view
        if not left <= x <= right:
            return ("", 0, 0)  # the fields at the sides, or scrolled out
        if y >= getattr(self, "_amp_top", 1e9) and x >= x0 and self.lanes.at(y):
            step = int((x - x0) // (cell * beat.sub))
            return ("amp", step, 0) if 0 <= step < beat.steps else ("", 0, 0)
        row = int((y - y0) // ROW_H)
        if not 0 <= row < len(beat.tracks) or y < y0 or x < x0:
            return ("", 0, 0)
        k = int((x - x0) // cell)
        return ("cell", row, k) if 0 <= k < beat.cells else ("", 0, 0)

    def _press(self, event) -> None:
        self.canvas.focus_set()
        self._pressing = True
        kind, a, b = self._where(event.x, event.y)
        if kind == "cell":
            self._paint = not self.beat.tracks[a].cells[b]
            self._painted = set()
            self._focus = (a, b)
            self._set(a, b)
        elif kind == "amp":
            self._amp(event)

    def _motion(self, event) -> None:
        kind, a, b = self._where(event.x, event.y)
        if kind == "cell" and self._paint is not None:
            self._set(a, b)
        elif kind == "amp" and self._paint is None:
            self._amp(event)

    def _release(self, event) -> None:
        self._paint = None
        self._pressing = False
        self.history.record(self.beat)

    def _set(self, row: int, cell: int) -> None:
        if (row, cell) in self._painted:
            return
        self._painted.add((row, cell))
        if self.beat.tracks[row].cells[cell] != self._paint:
            self.beat.toggle(row, cell)
            self._changed()

    def _amp(self, event) -> None:
        kind, step, _ = self._where(event.x, event.y)
        if kind != "amp":
            return
        name, top = self.lanes.at(event.y)
        if name in self.beat.locked:
            return
        low, high, _ = be.param_range(name)
        part = max(0.0, min(1.0, 1 - (event.y - top) / LANE_H))
        grain = (high - low) / 20  # amp 0.05, pan 0.1, rate 0.2
        value = round(round((low + part * (high - low)) / grain) * grain, 4)
        self.beat.set_value(name, step, value)
        self._changed()

    def _double(self, event) -> None:
        kind, step, _ = self._where(event.x, event.y)
        name = self.lanes.at(event.y)[0] if kind == "amp" else ""
        if kind == "amp" and name in self.beat.params and name not in self.beat.locked:
            self.beat.set_value(name, step, be.param_range(name)[2])
            self._changed()

    def _move(self, rows: int, cells: int) -> str:
        if self.beat.tracks:
            row, k = self._focus
            row = (row + rows) % len(self.beat.tracks)
            k = (k + cells) % self.beat.cells
            self._focus = (row, k)
            self.draw()
            self._seen(k)
        return "break"

    def _space(self) -> str:
        if self.beat.tracks:
            self.beat.toggle(*self._focus)
            self._changed()
        return "break"

    # --- changes ---

    def _lane_removed(self, name: str) -> None:
        """✕ on a parameter row: its values back to the default (out of the line)."""
        if name in self.beat.params and name not in self.beat.locked:
            self.beat.params[name] = [be.param_range(name)[2]] * self.beat.steps
            self._changed()

    def pick_for(self, track: be.Track) -> None:
        """`…` of a track: the browser; the sample chosen there replaces the track's."""

        def take(char: str, number: int) -> None:
            row = next((r for r, t in enumerate(self.beat.tracks) if t is track), None)
            if row is not None:
                self.change_track(row, char, number)

        if self._pick is not None:
            self._pick(take)

    def new_track(self) -> None:
        """+ track: a character not used yet, its field ready to type another."""
        used = {t.char for t in self.beat.tracks}
        char = next((c for c in NEW_CHARS if c not in used), "x")
        self.add_track(char)
        self.head_entry(len(self.beat.tracks) - 1).focus_set()

    def add_track(self, char: str, sample: int = 0) -> None:
        self.beat.track(char, sample)
        self._focus = (len(self.beat.tracks) - 1, self._focus[1])
        self._build_heads()
        self._changed()

    def change_track(self, row: int, char: str, sample: int) -> None:
        """Another sample for a track; the same as another track's: one track of both."""
        if row >= len(self.beat.tracks):
            return
        track = self.beat.tracks[row]
        twin = next((t for t in self.beat.tracks if (t.char, t.sample) == (char, sample)), None)
        if twin is not None and twin is not track:
            twin.cells = [a or b for a, b in zip(twin.cells, track.cells, strict=True)]
            self.beat.tracks.remove(track)
            self._build_heads()
        else:
            track.char, track.sample = char, sample
            self._quiet = True
            _, _, var_char, var_number = self._heads[row]
            if var_char.get() != char:
                var_char.set(char)
            if var_number.get() != str(sample):
                var_number.set(str(sample))
            self._quiet = False
        self._changed()

    def remove_track(self, row: int) -> None:
        del self.beat.tracks[row]
        self._focus = (max(0, min(self._focus[0], len(self.beat.tracks) - 1)), self._focus[1])
        self._build_heads()
        self._changed()

    def _resize(self) -> None:
        try:
            steps = max(1, min(be.MAX_STEPS, int(self.steps.get())))
            sub = int(self.sub.get())
        except ValueError:
            return
        if (steps, sub) != (self.beat.steps, self.beat.sub):
            self.beat = self.beat.resized(steps, sub)
            self._focus = (self._focus[0], min(self._focus[1], self.beat.cells - 1))
        self.steps.set(str(self.beat.steps))
        self._changed()

    def _changed(self) -> None:
        if not self._pressing:
            self.history.record(self.beat)
        self.dirty = True
        self._show_code()
        self.draw()
        if self.playing:
            self._play(self.beat, self.step_dur())

    def undo(self) -> None:
        """Ctrl+Z: the beat as before the last change."""
        self._restore(self.history.undo())

    def redo(self) -> None:
        """Ctrl+Shift+Z or Ctrl+Y: the change undone, again."""
        self._restore(self.history.redo())

    def _restore(self, beat: be.Beat | None) -> None:
        if beat is None:
            return
        self._paint, self._pressing = None, False
        self.beat = beat
        self.steps.set(str(beat.steps))
        self.sub.set(str(beat.sub))
        row, k = self._focus
        self._focus = (max(0, min(row, len(beat.tracks) - 1)), min(k, beat.cells - 1))
        self._build_heads()
        for name, values in beat.params.items():  # values come back: their row too
            default = be.param_range(name)[2]
            if any(v != default for v in values) and name not in self.lanes.names:
                self.lanes.set([*self.lanes.names, name])
        self.dirty = True
        self._show_code()
        self.draw()
        if self.playing:
            self._play(self.beat, self.step_dur())

    # --- buttons ---

    def play(self) -> None:
        self.playing = True
        self._play(self.beat, self.step_dur())

    def stop(self) -> None:
        self.playing = False
        self._stop()
        self.show_step(None)

    def show_step(self, n: int | None, beat_seconds: float = 0.5) -> None:
        """The playhead on event `n` of the pattern (Renardo's event_n: the
        step is n modulo the steps); None hides it. Without a note it moves on
        by itself, one `dur` a step, for a round at most (then it stopped)."""
        if self._step_job is not None:
            self.window.after_cancel(self._step_job)
            self._step_job = None
        if n is None:
            self.step = None
            self.canvas.delete("head")
            return
        self.step = n % max(1, self.beat.steps)
        self._step_left = self.beat.steps
        self._follow()
        self._schedule_step(max(0.02, self.step_dur() * beat_seconds))

    def _schedule_step(self, seconds: float) -> None:
        def moved() -> None:
            self._step_job = None
            self._step_left -= 1
            if self.step is None or self._step_left <= 0:
                self.show_step(None)
                return
            self.step = (self.step + 1) % max(1, self.beat.steps)
            self._follow()
            self._schedule_step(seconds)

        self._step_job = self.window.after(int(seconds * 1000), moved)

    def _follow(self) -> None:
        """The playhead, in sight: the grid scrolls along with it."""
        if self.step is not None and self._view[2] > self._view[1] - self._view[0]:
            before = self._offset
            self._seen(self.step * self.beat.sub)
            if self._offset != before:
                return  # drawn anew, the playhead with it
        self._draw_head()

    def _draw_head(self) -> None:
        canvas = self.canvas
        canvas.delete("head")
        if self.step is None or not self._layout[0]:
            return
        cell, x0, y0 = self._layout
        x = x0 + self.step * self.beat.sub * cell
        bottom = y0 + len(self.beat.tracks) * ROW_H
        left, right, _ = self._view
        if x < left or x + self.beat.sub * cell > right + 1:
            return  # scrolled out
        canvas.create_rectangle(x, y0 - 3, x + self.beat.sub * cell, bottom + 1,
                                outline=self.theme["knob"], width=1, tags="head")  # fmt: skip
        canvas.create_rectangle(x + 1, y0 - 3, x + self.beat.sub * cell - 1, y0 - 1,
                                fill=self.theme["knob"], width=0, tags="head")  # fmt: skip

    def toggle_cue(self) -> None:
        """The cue switch: ▶ in the headphones only, or in the hall."""
        self.cued = not self.cued
        if self.cue_switch is not None:
            self.cue_switch.show(self.cued)
        if self._cue is not None:
            self._cue(self.cued)

    def apply(self) -> None:
        """Into the player's line; the preview (on the helper player) stops."""
        if self.playing:
            self.stop()
        self.on_apply(self.beat, self.step_dur())
        self.dirty = False

    def close(self) -> None:
        self.stop()
        try:
            self.window.destroy()
        finally:
            self.on_close()
