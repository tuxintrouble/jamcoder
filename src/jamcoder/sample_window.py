"""Tools > Sample editor (Shift+F8): the waveform of the file a `loop(…)`
line plays (or of one opened), its beats, and the cut: drag the start and
the end, cut it into slices, play them in another order or leave some out.
*apply* (Ctrl+Enter) writes the cut into the line, or a new player's;
the file stays as it is (sample_edit.py). While a sound plays, a line
shows where in the file it is.

In the cut the waveform shows what plays at each step, the file itself
as a shadow behind it. Mouse: drag a marker (Shift: off the grid; on it
the cut stays a whole number of grid steps long, so it keeps to the beat);
a click in the cut plays the step there. The row of steps below: a click
chooses the slice of a step or plays it backwards, a right click leaves it
out (or brings it back); the *order* field takes them typed ("1 3r 3 -").
*reverse* turns the whole cut round."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import menu_guard
from . import sample_edit as se
from .audio_file import Sound
from .history import History
from .keys import caps_safe
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE, blend
from .widgets import FIELD_CLASSES, Tooltip, escape_closes

WAVE_H = 140  # the waveform, in pixels
STEPS_H = 22  # the row of steps
MIN_W = 1000  # the bar and the foot fit
GRAB_PX = 8  # how near a marker a press takes it


class SampleWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_apply: Callable[[se.Cut], None],
        play: Callable[..., None],  # (from beat, beats, shown at, backwards=False)
        play_cut: Callable[[se.Cut], None],
        stop: Callable[[], None],
        on_open: Callable[[], None],
        on_close: Callable[[], None],
        on_save: Callable[[se.Cut], None] = lambda cut: None,
    ) -> None:
        self.theme, self.on_apply, self.play, self._stop = theme, on_apply, play, stop
        self._play_cut = play_cut
        self.on_open, self.on_close, self.on_save = on_open, on_close, on_save
        self.dirty = False  # changed since it was applied
        self._head: tuple[list, float, float] | None = None  # parts, seconds a beat, t0
        self._head_next: tuple[list, float, float] | None = None  # comes at its t0
        self._head_job: str | None = None
        self.sound: Sound | None = None
        self._name = ""  # the file, as the code names it
        self.cut: se.Cut | None = None
        self._drag: str | None = None  # "start" or "end"
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Sample editor – JamCoder")
        window.minsize(MIN_W, WAVE_H + STEPS_H + 80)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.title = tk.StringVar(value="")
        self.tempo = tk.StringVar(value="")
        self.slices = tk.StringVar(value="1")
        self.snap = tk.StringVar(value="1/4")
        self.code = tk.StringVar(value="")
        self.target = tk.StringVar(value="")
        self.stretch = tk.BooleanVar(value=False)
        self.order = tk.StringVar(value="")

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        # the right side first: it keeps its room when the window is narrow
        ttk.Button(bar, text="save…", style="Small.TButton", command=self.save).pack(
            side=tk.RIGHT, padx=(6, 0)
        )
        ttk.Button(bar, text="save trimmed…", style="Small.TButton",
                   command=self.save_trimmed).pack(side=tk.RIGHT, padx=(6, 0))  # fmt: skip
        ttk.Checkbutton(bar, text="stretch", variable=self.stretch,
                        command=self._stretch_chosen).pack(side=tk.RIGHT, padx=(12, 6))  # fmt: skip
        ttk.Button(bar, text="open…", style="Small.TButton", command=on_open).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Label(bar, textvariable=self.title).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(bar, text="tempo").pack(side=tk.LEFT)
        tempo = ttk.Entry(bar, textvariable=self.tempo, width=5)
        tempo.pack(side=tk.LEFT, padx=(4, 12))
        tempo.bind("<Return>", lambda e: self._tempo_given())
        tempo.bind("<FocusOut>", lambda e: self._tempo_given())
        ttk.Label(bar, text="slices").pack(side=tk.LEFT)
        slices = ttk.Combobox(bar, textvariable=self.slices, width=3, state="readonly",
                              values=[str(n) for n in se.SLICES])  # fmt: skip
        slices.pack(side=tk.LEFT, padx=(4, 12))
        slices.bind("<<ComboboxSelected>>", lambda e: self._slices_chosen())
        ttk.Label(bar, text="grid").pack(side=tk.LEFT)
        snap = ttk.Combobox(bar, textvariable=self.snap, width=4, state="readonly",
                            values=list(se.SNAPS))  # fmt: skip
        snap.pack(side=tk.LEFT, padx=(4, 12))
        play = ttk.Button(bar, text="▶ play", style="Small.TButton", command=self.play_cut)
        play.pack(side=tk.LEFT, padx=(0, 6))
        Tooltip(
            play, "the cut, round and round · Ctrl+Space", theme, (UI_FONT_FAMILY, UI_FONT_SIZE)
        )
        ttk.Button(bar, text="■ stop", style="Small.TButton", command=self.stop).pack(side=tk.LEFT)

        self.canvas = canvas = tk.Canvas(
            window, height=WAVE_H + STEPS_H, width=MIN_W, bg=theme["bg"],
            highlightthickness=0, cursor="crosshair",
        )  # fmt: skip
        canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8)
        canvas.bind("<Configure>", lambda e: self.draw())
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._motion)
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Button-3>", self._right)
        foot = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
        foot.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(foot, text="order").pack(side=tk.LEFT)
        self.order_entry = order = ttk.Entry(foot, textvariable=self.order, width=16)
        order.pack(side=tk.LEFT, padx=(4, 6))
        order.bind("<Return>", lambda e: self._order_typed())
        order.bind("<FocusOut>", lambda e: self._order_typed())
        ttk.Button(foot, text="in order", style="Small.TButton", command=self._in_order).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(foot, text="reverse", style="Small.TButton", command=self._turn).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        self.apply_button = ttk.Button(foot, text="apply", style="Small.TButton",
                                       command=self.apply)  # fmt: skip
        self.apply_button.pack(side=tk.RIGHT)
        Tooltip(self.apply_button, "Ctrl+Enter · ●: changed since the last apply", theme,
                (UI_FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
        ttk.Label(foot, textvariable=self.target, style="Muted.TLabel").pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        ttk.Label(foot, textvariable=self.code, style="Muted.TLabel").pack(side=tk.LEFT)
        window.bind("<Control-Return>", lambda e: self.apply())
        window.bind("<space>", lambda e: self._space(e))
        window.bind("<Control-space>", lambda e: self._play_or_stop() or "break")  # as elsewhere
        escape_closes(window, self.close, lambda: self.dirty, self.code.set, back_to=canvas)
        self.history: History[se.Cut | None] = History(None)
        for key, step in (("<Control-z>", self.undo), ("<Control-Z>", self.redo),
                          ("<Control-y>", self.redo)):  # fmt: skip
            for each in caps_safe(key):
                window.bind(each, lambda e, step=step: self._step(e, step))

    # --- what it shows ---

    def show(self, name: str, sound: Sound, cut: se.Cut, target: str = "",
             dirty: bool = False, stretch: bool = False) -> None:  # fmt: skip
        """`target`: the player *apply* writes into ("" for a new one);
        `dirty`: it differs from that player's line (a file saved)."""
        self.sound, self.cut = sound, cut
        self.history.reset(cut)
        self._name = name
        self.tempo.set(se.number(cut.tempo))
        self.slices.set(str(cut.slices))
        self.show_target(target)
        self.stretch.set(stretch and se.whole(cut))
        self.dirty = dirty
        self._said()
        self.draw()

    def _stretch_chosen(self) -> None:
        """stretch: the whole file over the length, its pitch kept (Renardo's
        `stretch`); a part of it: save… it first."""
        if self.cut is None:
            return
        if self.stretch.get() and not se.whole(self.cut):
            self.stretch.set(False)
            self.code.set("stretch plays a whole file: save… the cut first")
            return
        self._changed()

    def save(self) -> None:
        """save…: the cut as it plays, as a sound file of its own."""
        if self.cut is not None:
            self.on_save(self.cut)

    def save_trimmed(self) -> None:
        """save trimmed…: only the ends cut off, the slices as in the file."""
        if self.cut is not None:
            self.on_save(self.cut.trimmed())

    def show_target(self, target: str) -> None:
        self.target.set(f"→ {target}" if target else "→ a new player")

    def apply(self) -> None:
        if self.cut is not None:
            self.dirty = False
            self._said()
            self.on_apply(self.cut)

    def _space(self, event) -> None:
        if event.widget.winfo_class() not in FIELD_CLASSES:  # in a field a space is a space
            self.play_cut()

    def _order_typed(self) -> None:
        """The order field: "1 3 3 -", a step for each slice."""
        if self.cut is None:
            return
        typed = se.parse_order(self.order.get(), self.cut.slices)
        if typed is None:
            self.order.set(se.order_text(self.cut.order, self.cut.back))
            if self.cut.slices > 1:
                self.code.set(f"order: {self.cut.slices} steps, each 1-{self.cut.slices}"
                              " (r: backwards) or -")  # fmt: skip
            return
        order, back = typed
        if (order, back) != (self.cut.order, self.cut.back):
            self.cut = se.Cut(**{**self.cut.__dict__, "order": order, "back": back})
            self._changed()

    def _turn(self) -> None:
        """reverse: the whole cut backwards (or forwards again)."""
        if self.cut is not None:
            self.cut = self.cut.turned()
            self._changed()

    def _said(self) -> None:
        if self.cut is not None:
            self.order.set(se.order_text(self.cut.order, self.cut.back))
            words = se.args_of(self.cut)
            beats = f"{se.number(self.cut.beats)} beats"
            self.title.set(f"{self._name} · {beats}")
            mark = " ●" if self.dirty else ""
            synth = "stretch · " if self.stretch.get() else ""
            text = ", ".join(f"{k}={v}" for k, v in words.items() if k != "tempo")  # in the bar
            self.code.set(f"{synth}{text}{mark}")
            self.apply_button.configure(text="apply ●" if self.dirty else "apply")

    def _x(self, beat: float) -> float:
        width = max(1, self.canvas.winfo_width())
        return beat / self.cut.beats * width if self.cut and self.cut.beats else 0.0

    def _beat(self, x: float) -> float:
        width = max(1, self.canvas.winfo_width())
        return x / width * self.cut.beats if self.cut else 0.0

    def draw(self) -> None:
        canvas, theme = self.canvas, self.theme
        canvas.delete("all")
        sound, cut = self.sound, self.cut
        if sound is None or cut is None:
            return
        width = max(1, canvas.winfo_width())
        middle = WAVE_H / 2
        x0, x1 = self._x(cut.start), self._x(cut.start + cut.length)
        canvas.create_rectangle(x0, 0, x1, WAVE_H, fill=blend(theme["bg"], theme["select"], 0.6),
                                width=0)  # fmt: skip
        beat = 0
        while beat <= cut.beats + 1e-9:  # beats and bars
            x = self._x(beat)
            bar = beat % 4 == 0
            canvas.create_line(x, 0, x, WAVE_H, fill=theme["scroll"] if bar else theme["gutter"])
            if bar:
                canvas.create_text(x + 3, 2, text=str(int(beat // 4) + 1), anchor="nw",
                                   fill=theme["muted"], font=(FONT_FAMILY, 8))  # fmt: skip
            beat += 1
        # the file as it is: dim outside the cut, a shadow under it
        outside, shadow = blend(theme["fg"], theme["bg"], 0.6), blend(theme["fg"], theme["bg"], 0.8)
        for column, (low, high) in enumerate(sound.peaks(0.0, 1.0, width)):
            colour = shadow if x0 <= column <= x1 else outside
            canvas.create_line(column, middle - high * middle, column,
                               middle - low * middle + 1, fill=colour)  # fmt: skip
        self._draw_played(middle)
        step = cut.slice_beats
        for k in range(1, cut.slices):  # the slices
            x = self._x(cut.start + k * step)
            canvas.create_line(x, 0, x, WAVE_H, fill=theme["note"], dash=(2, 3))
        for x in (x0, x1):  # the markers
            canvas.create_line(x, 0, x, WAVE_H + STEPS_H, fill=theme["note"], width=2)
            canvas.create_rectangle(x - 4, 0, x + 4, 8, fill=theme["note"], width=0)
        self._draw_steps()
        self._draw_head()

    def _draw_played(self, middle: float) -> None:
        """The cut as it plays: at each step the slice that plays there (a
        step left out stays empty), over the file's shadow."""
        cut, sound, canvas = self.cut, self.sound, self.canvas
        step = cut.slice_beats
        if cut.beats <= 0 or step <= 0:
            return
        cells = len(cut.order)
        left, right = self._x(cut.start), self._x(cut.start + cut.length)
        cell = (right - left) / max(1, cells)
        for k, (slice_, back) in enumerate(zip(cut.order, cut.backs, strict=True)):
            if slice_ is None:
                continue
            a, b = round(left + k * cell), round(left + (k + 1) * cell)
            first = (cut.start + slice_ * step) / cut.beats
            last = (cut.start + (slice_ + 1) * step) / cut.beats
            peaks = sound.peaks(first, last, max(1, b - a))
            for offset, (low, high) in enumerate(peaks[::-1] if back else peaks):
                canvas.create_line(a + offset, middle - high * middle, a + offset,
                                   middle - low * middle + 1, fill=self.theme["fg"])  # fmt: skip

    # --- the playhead ---

    def show_playhead(self, parts: list[tuple[float, float]], beat_seconds: float,
                      delay: float = 0.0) -> None:  # fmt: skip
        """What plays from `delay` seconds on: (beat, beats) one after another,
        the beat where it shows (in the cut: where it plays there, not where
        it is in the file; None: nowhere); `beat_seconds` a beat long."""
        now = time.monotonic()
        head = (parts, beat_seconds, now + delay)
        if delay > 0 and self.head_at(now) is not None:
            self._head_next = head  # the one playing runs on until this is heard
        else:
            self._head, self._head_next = head, None
        if self._head_job is None:
            self._tick()

    def head_at(self, now: float | None = None) -> float | None:
        """Where the playhead is (beats on the waveform), None when nothing plays."""
        now = time.monotonic() if now is None else now
        if self._head_next is not None and now >= self._head_next[2]:
            self._head, self._head_next = self._head_next, None
        if self._head is None:
            return None
        parts, beat_seconds, t0 = self._head
        passed = (now - t0) / beat_seconds
        if passed < 0:
            return None
        for beat, beats in parts:
            if passed < beats:
                return None if beat is None else beat + passed
            passed -= beats
        self._head = None
        return None

    def _tick(self) -> None:
        self._head_job = None
        self._draw_head()
        if self._head is not None or self._head_next is not None:
            self._head_job = self.window.after(30, self._tick)

    def _draw_head(self) -> None:
        self.canvas.delete("head")
        beat = self.head_at() if self.cut is not None else None
        if beat is not None:
            x = self._x(beat)
            self.canvas.create_line(x, 0, x, WAVE_H, fill=self.theme["fg"], width=2, tags="head")

    def stop(self) -> None:
        self._head = self._head_next = None
        self._draw_head()
        self._stop()

    def _steps(self) -> tuple[float, float]:
        """Where the row of steps begins and how wide a step is: under the
        cut, a step under each slice (it says which slice plays there)."""
        cut = self.cut
        left, right = self._x(cut.start), self._x(cut.start + cut.length)
        return left, (right - left) / max(1, len(cut.order))

    def _draw_steps(self) -> None:
        canvas, theme, cut = self.canvas, self.theme, self.cut
        first, cell = self._steps()
        for k, (slice_, back) in enumerate(zip(cut.order, cut.backs, strict=True)):
            left = first + k * cell
            off = slice_ is None
            canvas.create_rectangle(
                left + 1, WAVE_H + 3, left + cell - 1, WAVE_H + STEPS_H - 1,
                fill=theme["panel"] if off else blend(theme["panel"], theme["note"], 0.35),
                outline=theme["scroll"], tags=("step", f"step:{k}"),
            )  # fmt: skip
            canvas.create_text(
                left + cell / 2, WAVE_H + 3 + (STEPS_H - 4) / 2,
                text="–" if off else ("←" if back else "") + str(slice_ + 1),
                fill=theme["muted"] if off else theme["fg"],
                font=(FONT_FAMILY, 9), tags=("step", f"step:{k}"),
            )  # fmt: skip

    # --- the mouse ---

    def _grid(self) -> float:
        return se.SNAPS.get(self.snap.get(), 1.0)

    def _press(self, event) -> None:
        if self.cut is None:
            return
        if event.y > WAVE_H:
            self._step_menu(event)
            return
        x0, x1 = self._x(self.cut.start), self._x(self.cut.start + self.cut.length)
        if abs(event.x - x0) <= GRAB_PX:
            self._drag = "start"
        elif abs(event.x - x1) <= GRAB_PX:
            self._drag = "end"
        else:
            self._drag = None
            self._play_slice_at(event.x)

    def _motion(self, event) -> None:
        if self._drag is None or self.cut is None:
            return
        grid = 0.0 if event.state & 0x1 else self._grid()  # Shift: off the grid
        self.cut = self.cut.dragged(self._drag, self._beat(event.x), grid)
        self.dirty = True
        self._said()
        self.draw()

    def _release(self, event) -> None:
        if self._drag is not None:
            self._drag = None
            self._changed()

    def _right(self, event) -> None:
        if self.cut is not None and event.y > WAVE_H:
            self._step_click(event.x, right=True)

    def _step_at(self, x: float) -> int | None:
        first, cell = self._steps()
        if cell <= 0 or not first <= x < first + cell * len(self.cut.order):
            return None
        return min(len(self.cut.order) - 1, int((x - first) / cell))

    def _step_menu(self, event) -> None:
        """A step clicked: which slice plays there, or none."""
        k = self._step_at(event.x)
        if k is None:
            return
        menu = tk.Menu(self.window, tearoff=False)
        for slice_ in range(self.cut.slices):
            menu.add_radiobutton(
                label=str(slice_ + 1), command=lambda s=slice_: self.set_step(k, s)
            )
        menu.add_separator()
        back = tk.BooleanVar(value=self.cut.backs[k])
        menu.add_checkbutton(label="backwards", variable=back, command=lambda: self.flip_step(k))
        menu.add_command(label="– left out", command=lambda: self.set_step(k, None))
        menu_guard.popup(menu, event.x_root, event.y_root)

    def _step_click(self, x: float, right: bool) -> None:
        """Right click on a step: left out, or back."""
        k = self._step_at(x)
        if k is None:
            return
        now = self.cut.order[k]
        self.set_step(k, k % self.cut.slices if now is None else None)

    def set_step(self, k: int, slice_: int | None) -> None:
        """Step `k` plays slice `slice_` (None: nothing); heard at once."""
        cut = self.cut
        order = list(cut.order)
        order[k] = slice_
        self.cut = se.Cut(**{**cut.__dict__, "order": tuple(order)})
        if slice_ is not None:
            self._play_step(k)
        self._changed()

    def flip_step(self, k: int) -> None:
        """Step `k` backwards (or forwards again); heard at once."""
        self.cut = self.cut.flipped(k)
        if self.cut.order[k] is not None:
            self._play_step(k)
        self._changed()

    def _play_step(self, k: int) -> None:
        cut, step = self.cut, self.cut.slice_beats
        self.play(cut.start + cut.order[k] * step, step, cut.start + k * step, cut.backs[k])

    def _play_slice_at(self, x: float) -> None:
        cut = self.cut
        beat = self._beat(x)
        step = cut.slice_beats
        if cut.start <= beat < cut.start + cut.length and step > 0:  # the step shown there
            k = min(len(cut.order) - 1, int((beat - cut.start) // step))
            if cut.order[k] is not None:
                self._play_step(k)
        else:
            at = se.snapped(beat, self._grid() or 1.0)
            self.play(at, step or 1.0, at)

    # --- the bar ---

    def _play_or_stop(self) -> None:
        """Ctrl+Space: play the cut, again: stop."""
        if self._head is not None:
            self.stop()
        else:
            self.play_cut()

    def play_cut(self) -> None:
        """▶: the cut as it will play, slices in their order, round and round until ■."""
        if self.cut is not None:
            self._play_cut(self.cut)

    def _tempo_given(self) -> None:
        if self.cut is None or self.sound is None:
            return
        try:
            tempo = float(self.tempo.get().replace(",", "."))
        except ValueError:
            tempo = 0.0
        if not 20 <= tempo <= 400 or tempo == self.cut.tempo:
            self.tempo.set(se.number(self.cut.tempo))
            return
        ratio = tempo / self.cut.tempo  # the marks stay where they are in the sound
        cut = self.cut
        self.cut = se.Cut(
            self.sound.seconds * tempo / 60.0, tempo, cut.start * ratio, cut.length * ratio,
            cut.slices, cut.order, cut.back,
        ).moved()  # fmt: skip
        self._changed()

    def _slices_chosen(self) -> None:
        if self.cut is not None:
            self.cut = self.cut.sliced(int(self.slices.get() or 1))
            self._changed()

    def _in_order(self) -> None:
        if self.cut is not None:
            self.cut = self.cut.sliced(self.cut.slices)
            self._changed()

    def _changed(self) -> None:
        if self.stretch.get() and not se.whole(self.cut):
            self.stretch.set(False)  # a part of the file: loop plays it
        self.history.record(self.cut)
        self.dirty = True
        self._said()
        self.draw()

    def _step(self, event, step) -> str | None:
        """Ctrl+Z / Ctrl+Y on the window; in a field being typed into they
        are the field's (it has none), not the cut's."""
        if event.widget.winfo_class() in FIELD_CLASSES:
            return None
        step()
        return "break"

    def undo(self) -> None:
        """Ctrl+Z: the cut as before the last change."""
        self._restore(self.history.undo())

    def redo(self) -> None:
        self._restore(self.history.redo())

    def _restore(self, cut: se.Cut | None) -> None:
        if cut is None:
            return
        self.cut = cut
        self.slices.set(str(cut.slices))
        self.tempo.set(se.number(cut.tempo))  # or leaving the field gives it again
        if self.stretch.get() and not se.whole(cut):
            self.stretch.set(False)
        self.dirty = True
        self._said()
        self.draw()

    def close(self) -> None:
        self.stop()
        if self._head_job is not None:
            self.window.after_cancel(self._head_job)
        self.window.destroy()
        self.on_close()
