"""The toolbar's icons, drawn as lines on a canvas: sharp at any size, in the
theme's colours, the same on every system (no font has to have a sign).

Each icon is drawn in a box of 16 × 16 units; `draw` scales it to the
canvas. `fg` is the line colour, `accent` the one sign that is not
(the red of recording). The toolbar draws them muted at rest and in the
text colour, with the red, under the mouse."""

from __future__ import annotations

import math
import tkinter as tk

UNITS = 16


class _Pen:
    def __init__(self, canvas: tk.Canvas, size: int, fg: str, accent: str) -> None:
        self.canvas, self.fg, self.accent = canvas, fg, accent
        self.s = size / UNITS
        self.width = max(1.0, round(self.s * 1.3, 1))

    def p(self, *xy: float) -> list[float]:
        return [v * self.s for v in xy]

    def line(self, *xy: float, width: float | None = None, **kw) -> None:
        kw.setdefault("fill", self.fg)
        kw.setdefault("capstyle", tk.ROUND)
        kw.setdefault("joinstyle", tk.ROUND)
        self.canvas.create_line(*self.p(*xy), width=width or self.width, **kw)

    def poly(self, *xy: float, fill: str | None = None) -> None:
        fill = fill or self.fg
        self.canvas.create_polygon(*self.p(*xy), fill=fill, outline=fill, width=1)

    def rect(
        self, x0, y0, x1, y1, fill: str | None = None, outline: bool = True, thin: bool = False
    ) -> None:
        width = max(1.0, round(self.s * 0.7)) if thin else self.width
        self.canvas.create_rectangle(
            *self.p(x0, y0, x1, y1),
            fill=fill or "",
            outline=(fill or self.fg) if outline else "",
            width=width if outline else 0,
        )

    def oval(self, cx, cy, r, fill: str | None = None, outline: bool = True) -> None:
        self.canvas.create_oval(
            *self.p(cx - r, cy - r, cx + r, cy + r),
            fill=fill or "",
            outline=(fill or self.fg) if outline else "",
            width=self.width if outline and not fill else 1,
        )

    def arc(self, cx, cy, r, start, extent) -> None:
        self.canvas.create_arc(
            *self.p(cx - r, cy - r, cx + r, cy + r),
            start=start,
            extent=extent,
            style=tk.ARC,
            outline=self.fg,
            width=self.width,
        )

    def arrow_on_arc(self, cx, cy, r, angle) -> None:
        """A small head at `angle` (degrees, Tk's: counterclockwise from 3
        o'clock) of a circle, pointing on clockwise."""
        a = math.radians(angle)
        x, y = cx + r * math.cos(a), cy - r * math.sin(a)
        tx, ty = math.sin(a), math.cos(a)  # clockwise tangent, y down
        nx, ny = math.cos(a), -math.sin(a)  # outwards
        size = 2.6
        self.poly(
            x + tx * size, y + ty * size,
            x + nx * size * 0.9, y + ny * size * 0.9,
            x - nx * size * 0.9, y - ny * size * 0.9,
        )  # fmt: skip


def _browser(p: _Pen) -> None:
    p.oval(6.5, 6.5, 4.3)
    p.line(9.7, 9.7, 14, 14, width=p.width * 1.6)


def _inspect(p: _Pen) -> None:
    p.line(1.5, 8, 4.5, 4.5, 8, 3.3, 11.5, 4.5, 14.5, 8, 11.5, 11.5, 8, 12.7, 4.5, 11.5, 1.5, 8,
           smooth=True)  # fmt: skip
    p.oval(8, 8, 2.1, fill=p.fg)


def _visuals(p: _Pen) -> None:
    """Notes at their heights, and the line that runs over them."""
    for x, y in ((1.5, 11.5), (4.6, 7.5), (11.4, 4.5)):
        p.line(x, y, x + 3, y, width=p.width * 1.6)
    p.line(9.6, 1.5, 9.6, 14.5)


def _keyboard(p: _Pen) -> None:
    p.rect(1.5, 3, 14.5, 13)
    for x in (5.8, 10.2):
        p.line(x, 9, x, 13)
        p.rect(x - 1.3, 3, x + 1.3, 9, fill=p.fg, outline=False)


def _piano(p: _Pen) -> None:
    p.line(1.5, 2, 1.5, 14)
    for x0, x1, y in ((4, 8, 3.5), (8.5, 14.5, 8), (4, 10, 12.5)):
        p.line(x0, y, x1, y, width=p.width * 1.8, capstyle=tk.BUTT)


def _beat(p: _Pen) -> None:
    for row, y in enumerate((3, 9.5)):
        for col in range(4):
            x = 1 + col * 3.75
            hit = col in (0, 2) if row else col in (0, 3)
            p.rect(x, y, x + 2.8, y + 3.5, fill=p.fg if hit else None, thin=True)


def _looper(p: _Pen) -> None:
    p.arc(8, 8, 6, 120, 300)
    p.arrow_on_arc(8, 8, 6, 120)
    p.oval(8, 8, 2.2, fill=p.accent)


def _sample(p: _Pen) -> None:
    for i, h in enumerate((1.5, 4, 6.5, 5, 2.5, 5.5, 3, 1.2)):
        x = 1.8 + i * 1.77
        p.line(x, 8 - h, x, 8 + h)


def _recording(p: _Pen) -> None:
    p.oval(8, 8, 6.2)
    p.oval(8, 8, 3.6, fill=p.accent)


def _mixer(p: _Pen) -> None:
    for x, knob in ((3.5, 10), (8, 5), (12.5, 8)):
        p.line(x, 2, x, 14)
        p.rect(x - 1.8, knob - 1, x + 1.8, knob + 1, fill=p.fg, outline=False)


def _player(p: _Pen) -> None:
    for y in (3.5, 8, 12.5):
        p.rect(1.5, y - 1.3, 4.1, y + 1.3, fill=p.fg, outline=False)
        p.line(6.5, y, 14.5, y)


def _controls(p: _Pen) -> None:
    p.arc(8, 8.5, 6, -60, 300)
    p.oval(8, 8.5, 3.2)
    a = math.radians(55)
    p.line(8, 8.5, 8 + 3.2 * math.cos(a), 8.5 - 3.2 * math.sin(a))


def _launcher(p: _Pen) -> None:
    for row in range(3):
        for col in range(3):
            x, y = 1.5 + col * 4.75, 1.5 + row * 4.75
            on = (row, col) in ((0, 0), (1, 1), (2, 1))
            p.rect(x, y, x + 3.5, y + 3.5, fill=p.fg if on else None, thin=True)


def _console(p: _Pen) -> None:
    p.line(2, 4, 6.5, 8, 2, 12)
    p.line(8.5, 12.5, 14, 12.5)


def _projection(p: _Pen) -> None:
    p.rect(1.5, 2, 14.5, 11)
    p.line(8, 11, 8, 14)
    p.line(5, 14.3, 11, 14.3)


def _commands(p: _Pen) -> None:
    p.rect(1.5, 2.5, 14.5, 13.5)
    p.line(4, 6, 6, 8, 4, 10)
    p.line(7.5, 10, 12, 10)


def _settings(p: _Pen) -> None:
    p.oval(8, 8, 3.4)
    for i in range(8):
        a = math.radians(i * 45 + 22.5)
        c, s = math.cos(a), math.sin(a)
        p.line(8 + 4.6 * c, 8 - 4.6 * s, 8 + 6.4 * c, 8 - 6.4 * s, width=p.width * 1.7)


def _run(p: _Pen) -> None:
    p.poly(4, 2.5, 13.5, 8, 4, 13.5)


def _bar(p: _Pen) -> None:
    p.line(2, 2, 2, 14)
    p.poly(6, 3, 14, 8, 6, 13)


def _headphones(p: _Pen) -> None:
    p.arc(8, 9, 6, 0, 180)
    p.rect(1.3, 8.8, 4.3, 14.2, fill=p.fg, outline=False)
    p.rect(11.7, 8.8, 14.7, 14.2, fill=p.fg, outline=False)


def _cue(p: _Pen) -> None:
    _headphones(p)
    p.poly(6.6, 8.6, 10.4, 11.2, 6.6, 13.8)


def _stop_cue(p: _Pen) -> None:
    _headphones(p)
    p.rect(6.4, 9.2, 9.6, 12.4, fill=p.fg, outline=False)


def _speaker(p: _Pen) -> None:
    p.poly(1.5, 6, 4.5, 6, 8.5, 2.5, 8.5, 13.5, 4.5, 10, 1.5, 10)


def _mute(p: _Pen) -> None:
    _speaker(p)
    p.line(10.5, 5.8, 14.5, 10.2)
    p.line(14.5, 5.8, 10.5, 10.2)


def _solo(p: _Pen) -> None:
    _speaker(p)
    p.arc(8.5, 8, 3.2, -45, 90)
    p.arc(8.5, 8, 6, -45, 90)


def _start_stop(p: _Pen) -> None:
    p.poly(1.5, 3.5, 7.5, 8, 1.5, 12.5)
    p.rect(9.5, 4, 14.5, 12, fill=p.fg, outline=False)


def _stop(p: _Pen) -> None:
    p.rect(3, 3, 13, 13, fill=p.fg, outline=False)


def _replay(p: _Pen) -> None:
    p.arc(8, 8, 5.8, 120, 300)
    p.arrow_on_arc(8, 8, 5.8, 120)


def _metronome(p: _Pen) -> None:
    p.poly(5, 14, 11, 14, 9.5, 2.5, 6.5, 2.5)  # the body, a narrow pyramid
    p.line(8, 12, 12.5, 4, fill=p.accent)  # the pendulum, swung out
    p.line(4, 14, 12, 14)


def _sequence(p: _Pen) -> None:
    """Lanes of clips one after the other, and the line where the music is."""
    for x0, x1, y in ((1.5, 7, 3.5), (5, 13, 8), (9, 14.5, 12.5)):
        p.line(x0, y, x1, y, width=p.width * 1.8, capstyle=tk.BUTT)
    p.line(10.5, 1.5, 10.5, 14.5)


def _sounds(p: _Pen) -> None:
    """A wave, and up and down: other sounds, one after the other."""
    p.line(1.5, 8, 3.2, 4, 5, 8, 6.8, 12, 8.6, 8, smooth=True)
    p.poly(10.5, 6.5, 12.5, 3, 14.5, 6.5)
    p.poly(10.5, 9.5, 12.5, 13, 14.5, 9.5)


def _fifths(p: _Pen) -> None:
    """The circle with its twelve keys, one of them chosen."""
    for i in range(12):
        a = math.radians(90 - i * 30)
        x, y = 8 + 6 * math.cos(a), 8 - 6 * math.sin(a)
        p.oval(x, y, 1.7 if i == 0 else 0.8, fill=p.fg, outline=False)


ICONS = {
    "browser": _browser,
    "inspect": _inspect,
    "visuals": _visuals,
    "keyboard": _keyboard,
    "piano": _piano,
    "beat": _beat,
    "looper": _looper,
    "sample": _sample,
    "recording": _recording,
    "mixer": _mixer,
    "player": _player,
    "controls": _controls,
    "launcher": _launcher,
    "console": _console,
    "projection": _projection,
    "commands": _commands,
    "settings": _settings,
    "run": _run,
    "bar": _bar,
    "cue": _cue,
    "stop_cue": _stop_cue,
    "start_stop": _start_stop,
    "mute": _mute,
    "solo": _solo,
    "stop": _stop,
    "replay": _replay,
    "metronome": _metronome,
    "sequence": _sequence,
    "sounds": _sounds,
    "fifths": _fifths,
}


def draw(canvas: tk.Canvas, name: str, size: int, fg: str, accent: str) -> None:
    """The icon `name` on `canvas`, `size` pixels square from its top left."""
    canvas.delete("all")
    ICONS[name](_Pen(canvas, size, fg, accent))
