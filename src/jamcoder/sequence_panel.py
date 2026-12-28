"""The sequence view (Ctrl+F8, with mixer, player, controls and launcher):
the plan of the current text's `after`s, the launcher turned on its side.

A lane per column, time to the right from the first scene with an `after`;
a block per clip for as long as the chain lets it play, in its colour and
with its label; on top the steps' names ("↻ intro" where the chain comes
back, "■" a stop) and the bar numbers. A step without `after` plays on,
drawn fading. While an
`after` runs, a line shows where the music is; else there is none.

It only draws what `sequence.plan` gives. A click on a clip goes to its
block in the editor (to the `after` line, if the block holds the step's
`after`), a click on a step's name to its `after`. The wheel scrolls;
− and + in the head (or Ctrl+wheel, about the mouse) zoom, "fit" shows
the whole plan; while the music plays the view keeps its line in sight.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont
from tkinter import ttk

from . import sequence
from .grid_view import COLOURS, DEFAULT_COLOUR, mix
from .view_style import HALF, HEAD_FONT, PAD, VALUE_FONT
from .view_tabs import view_tabs
from .widgets import Tooltip

LANE = 20  # px per column
ROW = 14  # px of a line on top: the steps, then the bar numbers
BAND = 2 * ROW + 2
ZOOMS = (0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0, 48.0)  # px per beat
START_ZOOM = 6  # 6 px a beat: a bar of 4/4 is 24 px
EMPTY = "no after(…) in this text · snippet after adds one"


class SequencePanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_view: Callable[[str], None] | None = None,
        on_jump: Callable[[int], None] | None = None,
        on_play: Callable[[], None] | None = None,
        on_seek: Callable[[float], None] | None = None,
    ) -> None:
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.master_strip = None  # no master here: the room goes to the time
        self.on_jump = on_jump  # a click: the line in the editor
        self.on_seek = on_seek  # a click on the bar numbers: play from there
        self.on_resize: Callable[[], None] | None = None
        self.zoom = START_ZOOM  # index into ZOOMS
        self.fitting = True  # the whole plan in sight, till the zoom is changed by hand
        self.on_zoom: Callable[[int | None], None] | None = None  # by hand; None: fit
        self.offset = 0.0  # beats scrolled from the plan's start
        self._last: tuple = ()
        self._lanes = -1
        self._data: dict = {}
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self.head = head
        tk.Label(head, text="Sequence", font=self.bold, fg=theme["fg"], bg=theme["panel"]).pack(
            side="left"
        )
        self.play_button = tk.Label(head, text="▶ play", font=self.font, padx=PAD // 2,
                                    cursor="hand2", bg=theme["bg"], fg=theme["fg"])  # fmt: skip
        self.play_button.pack(side="left", padx=(PAD, 0))
        self.play_button.bind("<Button-1>", lambda e: on_play() if on_play else None)
        Tooltip(self.play_button, lambda: "pause: all stop · Ctrl+Shift+F8"
                if self.playing else "play the arrangement · Ctrl+Shift+F8",
                theme, self.font)  # fmt: skip
        self.playing = False
        self.summary = tk.Label(head, text="", font=self.font, fg=theme["muted"],
                                bg=theme["panel"])  # fmt: skip
        self.summary.pack(side="left", padx=(PAD, 0))
        if on_view is not None:
            self.tabs = view_tabs(head, theme, self.font, "sequence", on_view)
        self.zoom_buttons = {}
        buttons = (
            ("fit", "the whole plan", self.fit),
            ("+", "zoom in · Ctrl+wheel", lambda: self.zoom_by(1)),
            ("−", "zoom out · Ctrl+wheel", lambda: self.zoom_by(-1)),
        )
        for text, tip, action in buttons:
            button = tk.Label(head, text=text, font=self.font, padx=PAD // 2, cursor="hand2",
                              bg=theme["bg"], fg=theme["fg"])  # fmt: skip
            button.pack(side="right", padx=(1, 0))
            button.bind("<Button-1>", lambda e, a=action: a())
            Tooltip(button, tip, theme, self.font)
            self.zoom_buttons[text] = button
        tk.Frame(head, bg=theme["panel"], width=PAD).pack(side="right")
        self.canvas = tk.Canvas(self, bg=theme["panel"], highlightthickness=0, height=BAND + LANE)
        self.canvas.pack(fill="both", expand=True, pady=(HALF, 0))
        self.across = ttk.Scrollbar(self, orient="horizontal", command=self._scrolled)
        self.measure = tkfont.Font(font=self.font)
        self._widths: dict[str, int] = {}
        self.names_width = self.measure.measure("m" * 8) + PAD
        for event, step in (("<Button-4>", -1), ("<Button-5>", 1)):  # X11's wheel
            self.canvas.bind(event, lambda e, s=step: self._wheel(e, s))
        self.canvas.bind("<MouseWheel>", lambda e: self._wheel(e, -1 if e.delta > 0 else 1))
        self.canvas.bind("<Configure>", lambda e: self._resized(), add=True)
        self.canvas.bind("<Button-1>", self._clicked)
        self.canvas.configure(cursor="hand2")

    # --- input ---------------------------------------------------------------------------

    def zoom_by(self, step: int, at: float | None = None) -> None:
        """One zoom step in (1) or out (-1); the beat under `at` (px), else
        the middle, stays where it is."""
        new = max(0, min(len(ZOOMS) - 1, self.zoom + step))
        self.fitting = False
        if self.on_zoom is not None:
            self.on_zoom(new)
        if new == self.zoom:
            return
        px = at if at is not None else self.names_width + self._visible() * ZOOMS[self.zoom] / 2
        beat = self.offset + (px - self.names_width) / ZOOMS[self.zoom]
        self.zoom = new
        self._scroll_to(beat - (px - self.names_width) / ZOOMS[new])
        self._redraw()

    def fit(self) -> None:
        """The whole plan in the width: the largest zoom it fits at; so it
        stays, as the plan changes, till the zoom is changed by hand."""
        self.fitting = True
        if self.on_zoom is not None:
            self.on_zoom(None)
        self._fit()
        self._redraw()

    def _fit(self) -> None:
        if self.canvas.winfo_width() <= self.names_width + 1:
            return  # no width yet: again on <Configure>
        width = max(1, self.canvas.winfo_width() - self.names_width)
        total = self._total()
        fitting = [n for n, z in enumerate(ZOOMS) if total * z <= width]
        self.zoom = fitting[-1] if fitting else 0
        self.offset = 0.0

    def _resized(self) -> None:
        if self.fitting:
            self._fit()
        self._follow_now()
        self._redraw()

    def _wheel(self, event, step: int) -> None:
        if getattr(event, "state", 0) & 0x4:  # Ctrl: zoom, about the mouse
            self.zoom_by(-step, at=event.x)
            return
        self._scroll_to(self.offset + step * 40 / ZOOMS[self.zoom])
        self._redraw()

    def line_at(self, px: float, py: float) -> int:
        """The editor line a click at (px, py) goes to, 0 for none."""
        plan = self._data.get("plan")
        if plan is None or plan.empty or px < self.names_width:
            return 0
        beat = self.offset + (px - self.names_width) / ZOOMS[self.zoom]
        if py < ROW:  # the step whose name is there
            marks = [m for m in plan.marks if m.line and m.beat <= beat]
            return marks[-1].line if marks else 0
        lane = int((py - BAND) // LANE)
        columns = self._data["columns"]
        if not 0 <= lane < len(columns):
            return 0
        found = [s for s in plan.segments
                 if s.column == columns[lane] and s.start <= beat < s.end]  # fmt: skip
        return found[0].line if found else 0

    def beat_at(self, px: float, py: float) -> float | None:
        """The beat a click on the bar numbers (the time) plays from; None
        elsewhere."""
        plan = self._data.get("plan")
        if plan is None or plan.empty or px < self.names_width or not ROW <= py < BAND:
            return None
        beat = self.offset + (px - self.names_width) / ZOOMS[self.zoom]
        return beat if beat < plan.end else None

    def _clicked(self, event) -> None:
        beat = self.beat_at(event.x, event.y)
        if beat is not None:
            if self.on_seek is not None:
                self.on_seek(beat)
            return
        line = self.line_at(event.x, event.y)
        if line and self.on_jump is not None:
            self.on_jump(line)

    def _scrolled(self, *args) -> None:
        total = self._total()
        if args[0] == "moveto":
            self._scroll_to(float(args[1]) * total)
        elif args[0] == "scroll":
            unit = self._visible() * (0.9 if args[2] == "pages" else 0.1)
            self._scroll_to(self.offset + int(args[1]) * unit)
        self._redraw()

    def _scroll_to(self, beat: float) -> None:
        self.offset = max(0.0, min(beat, max(0.0, self._total() - self._visible())))

    def _total(self) -> float:
        plan = self._data.get("plan")
        return (plan.end if plan is not None else 0.0) + self._data.get("bar", 4.0)

    def set_playing(self, on: bool) -> None:
        """The button: ▶ play while by hand, ‖ pause (lit) while it plays."""
        if on == self.playing and self.play_button.cget("text") != "":
            return
        self.playing = on
        theme = self.theme
        self.play_button.configure(text="‖ pause" if on else "▶ play",
                                   bg=theme["ok"] if on else theme["bg"],  # green: it plays
                                   fg=theme["bg"] if on else theme["fg"])  # fmt: skip

    def _follow_now(self) -> None:
        """Keep the music's line in sight, once the canvas has its width (a
        view made anew, after a switch, has none yet)."""
        now = self._data.get("now") if self._data else None
        if now is None or self.canvas.winfo_width() <= self.names_width + 1:
            return
        visible = self._visible()
        if not self.offset + visible * 0.05 <= now <= self.offset + visible * 0.85:
            self._scroll_to(now - visible * 0.25)

    def _visible(self) -> float:
        width = max(1, self.canvas.winfo_width() - self.names_width)
        return width / ZOOMS[self.zoom]

    # --- showing ------------------------------------------------------------------------

    def show(self, columns: list[str], colours: dict, plan: sequence.Plan, now: float | None,
             bar: float) -> None:  # fmt: skip
        """`columns` top to bottom, `colours` {column: #rrggbb} for the names;
        `now`: where the music is on the plan, or None."""
        key = (tuple(columns), tuple(sorted(colours.items())), id(plan), bar, self.playing)
        if key == self._last:
            if now == self._data.get("now"):
                return
            self._data["now"] = now  # only the line moves: no drawing anew
            offset = self.offset
            self._follow_now()
            if self.offset == offset:
                self._draw_now()
                return
            self._redraw()
            return
        self._last = key
        self._data = {"columns": columns, "colours": colours, "plan": plan, "now": now,
                      "bar": bar or 4.0}  # fmt: skip
        if self.fitting:
            self._fit()
        self._follow_now()
        lanes = len(columns)
        if lanes != self._lanes:
            self._lanes = lanes
            self.canvas.configure(height=BAND + LANE * max(1, lanes))
            if self.on_resize is not None:
                self.after_idle(self.on_resize)
        steps = plan.steps
        total = plan.end / (bar or 4.0)
        self.summary.configure(text=f"{len(steps)} parts · {total:.0f} bars" if steps else "")
        self._redraw()

    def _redraw(self) -> None:  # noqa: C901 - one drawing, in order
        canvas, theme, data = self.canvas, self.theme, self._data
        canvas.delete("all")
        if not data:
            return
        plan, columns, bar = data["plan"], data["columns"], data["bar"]
        ppb = ZOOMS[self.zoom]
        left_px = self.names_width
        start = self.offset
        right = start + self._visible()
        height = BAND + LANE * max(1, len(columns))

        def x(beat: float) -> float:
            return left_px + (beat - start) * ppb

        if plan.empty:
            canvas.create_text(0, ROW, anchor="w", font=self.font, text=EMPTY,
                               fill=theme["muted"])  # fmt: skip
            self.across.pack_forget()
            return
        grid_line = mix(theme["muted"], theme["panel"], 0.25)
        every = 1
        while every * bar * ppb < self._width("000") + PAD:
            every *= 2
        for beat, number in sequence.bar_lines(start, min(right, plan.end), bar):
            strong = (number - 1) % (4 * every) == 0
            canvas.create_line(x(beat), ROW + 2, x(beat), height,
                               fill=theme["muted"] if strong else grid_line)  # fmt: skip
            if (number - 1) % every == 0:
                canvas.create_text(x(beat) + 3, ROW + 1, text=str(number), anchor="nw",
                                   font=self.font, fill=theme["muted"])  # fmt: skip
        lane = {name: n for n, name in enumerate(columns)}
        for segment in plan.segments:
            n = lane.get(segment.column)
            x0, x1 = max(left_px, x(segment.start)), x(segment.end)
            if n is None or x1 <= left_px or x0 >= x(right):
                continue
            top, bottom = BAND + n * LANE + 1, BAND + (n + 1) * LANE - 1
            tint = COLOURS.get(segment.colour) or COLOURS[DEFAULT_COLOUR]
            if segment.open:  # plays on: fading out to the right
                self._fade(x0, x1, top, bottom, tint)
            else:
                canvas.create_rectangle(x0, top, x1, bottom, fill=tint, outline=theme["panel"])
            text = self._fit_text(segment.label, int(x1 - x0) - 4)
            if text:
                canvas.create_text(x0 + 3, (top + bottom) / 2, text=text, anchor="w",
                                   font=self.font, fill="#000000")  # fmt: skip
        marks = plan.marks
        for i, mark in enumerate(marks):
            mx = x(mark.beat)
            if mx < left_px - 1 or mx > x(right):
                continue
            # a scene's start: neutral (orange is for values), a loop or guess dimmed
            colour = theme["muted"] if mark.name[:1] in ("↻", "?") else theme["fg"]
            canvas.create_line(mx, 0, mx, height, fill=colour)
            following = [m.beat for m in marks[i + 1 :] if m.beat > mark.beat]
            room = int((x(min(following)) if following else x(right)) - mx) - 6
            canvas.create_text(mx + 3, 0, text=self._fit_text(mark.name, room), anchor="nw",
                               font=self.font, fill=colour)  # fmt: skip
        self._draw_now()
        canvas.create_rectangle(0, 0, left_px - 2, height, fill=theme["panel"], outline="")
        for name, n in lane.items():
            canvas.create_text(0, BAND + n * LANE + LANE / 2, text=self._fit_text(name, left_px),
                               anchor="w", font=self.font,
                               fill=data["colours"].get(name) or theme["fg"])  # fmt: skip
        self._scroll_bar(start, right)

    def _draw_now(self) -> None:
        """The line where the music is (dashed: paused, where ▶ goes on)."""
        canvas, data = self.canvas, self._data
        canvas.delete("now")
        now, plan = data.get("now"), data.get("plan")
        if now is None or plan is None or plan.empty:
            return
        px = self.names_width + (now - self.offset) * ZOOMS[self.zoom]
        if not self.names_width <= px <= canvas.winfo_width():
            return
        height = BAND + LANE * max(1, len(data["columns"]))
        canvas.create_line(px, 0, px, height, fill=self.theme["fg"], width=2, tags="now",
                           dash=() if self.playing else (4, 3))  # fmt: skip

    def _fade(self, x0: float, x1: float, top: float, bottom: float, tint: str) -> None:
        """What plays on: the clip's colour fading out to the right."""
        for k in range(4):
            a, b = x0 + (x1 - x0) * k / 4, x0 + (x1 - x0) * (k + 1) / 4
            shade = mix(tint, self.theme["panel"], 0.8 - 0.18 * k)
            self.canvas.create_rectangle(a, top, b, bottom, fill=shade, outline="")

    def _scroll_bar(self, start: float, right: float) -> None:
        total = self._total()
        low, high = max(0.0, start / total), min(1.0, right / total)
        if low <= 0.0 and high >= 1.0:
            self.across.pack_forget()
        else:
            if not self.across.winfo_ismapped():
                self.across.pack(fill="x", after=self.canvas)
            self.across.set(low, high)

    def _width(self, text: str) -> int:
        """`text`'s width in the view's font; measured once (Tk is slow at it)."""
        width = self._widths.get(text)
        if width is None:
            if len(self._widths) > 4000:
                self._widths.clear()
            width = self._widths[text] = self.measure.measure(text)
        return width

    def _fit_text(self, text: str, room: int) -> str:
        if room <= self._width("m"):
            return ""
        if self._width(text) <= room:
            return text
        low, high = 0, len(text)  # the longest start that fits with "…"
        while low < high:
            mid = (low + high + 1) // 2
            if self._width(text[:mid] + "…") <= room:
                low = mid
            else:
                high = mid - 1
        return text[:low] + "…" if low else ""
