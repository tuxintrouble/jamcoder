"""The mixer view (Shift+F6 from the player view): a strip per launcher
column, without a device.

Each strip: the column's name (a click focuses the player view on it),
volume fader, pan knob, S (stop / start now), R (at the bar), M (mute) and
solo. Eight strips a bank, as the devices have them; every bank side by
side, as many as fit, the rest behind a scroll bar. The bank a device (or
◀ ▶) has chosen is underlined, and scrolled into view. It draws the `mixer`
event and hands every move back; the app sends it to the backend.
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .controller_panel import FADER_H, KNOB_SIZE, Fader, Knob, Tooltip, hover_ring
from .grid_view import BLINK_MS, mix
from .player_panel import LINE_BELOW, LINE_GAP, LINE_HIGH, flash
from .theme import blend
from .view_style import GROUP, HALF, HEAD_FONT, PAD, TIGHT, VALUE_FONT
from .view_tabs import view_tabs

BANK = 8
BUTTONS = ("S", "R", "M", "solo")
HELP = {"S": "stop / start", "R": "stop / start at bar", "M": "mute", "solo": "solo"}
COLOURS = {"S": "ok", "R": "pending", "M": "led_on", "solo": "warn"}  # theme keys, lit


def db_text(volume: float) -> str:
    """A strip's volume (amplify, 1 = as written) in dB, as a musician reads it."""
    if volume <= 0.001:
        return "-∞ dB"
    db = 20 * math.log10(volume)
    return "0 dB" if abs(db) < 0.05 else f"{db:+.1f} dB"


METER_W = 4  # the level bar beside the fader
METER_TOP = 10  # it runs as long as the fader's track (controller_panel.fader_y)
METER_FLOOR = -60.0  # dB at the bar's foot
METER_FALL = 0.5  # of the bar a second, falling (30 dB/s): it does not jitter
PEAK_HOLD = 0.8  # seconds the peak line waits before it falls


# dB -> height up the bar, as DAW meters: the top spread out, where it matters
METER_SCALE = ((METER_FLOOR, 0.0), (-24.0, 0.3), (-12.0, 0.55), (0.0, 1.0))
YELLOW_DB, RED_DB = -12.0, -3.0  # the zones: green below, yellow, red near clipping
MIXER_FADER_H = 128  # the mixer's faders: a little longer than a controller's; the code comes first
CLIP_HOLD = 2.0  # seconds the clip lamp stays lit


def unit_of_db(db: float) -> float:
    for (lo_db, lo), (hi_db, hi) in zip(METER_SCALE, METER_SCALE[1:], strict=False):
        if db <= hi_db:
            return lo + (hi - lo) * (max(db, lo_db) - lo_db) / (hi_db - lo_db)
    return 1.0


def meter_unit(level: float) -> float:
    """0..1 up the bar for a level (0..1 amplitude), on the meter's dB scale."""
    if level <= 0:
        return 0.0
    return unit_of_db(20 * math.log10(level))


def meter_colour(unit: float) -> str:
    """Theme key for a height up the bar: green, yellow from -12 dB, red from -3 dB."""
    if unit >= unit_of_db(RED_DB):
        return "error"
    return "warn" if unit >= unit_of_db(YELLOW_DB) else "ok"


def ballistics(shown: float, new: float, seconds: float) -> float:
    """A meter's needle: up at once, down at METER_FALL a second."""
    return max(new, shown - METER_FALL * max(0.0, seconds))


def level_text(volume: float) -> str:
    """The value as code writes it (amplify), the dB below."""
    return f"{volume:.2f}\n{db_text(volume)}"


def bank_count(columns: list, width: int = BANK) -> int:
    return max(1, (len(columns) + width - 1) // width)


def lights(column: dict, player: dict | None) -> dict[str, bool]:
    """Which buttons of a strip are lit: S plays, R waits for the bar or
    stops there, M muted, solo; `player` is its state from the `players` event."""
    player = player or {}
    return {
        "S": bool(column.get("playing")),
        "R": bool(column.get("pending") or column.get("stopping")),
        "M": bool(player.get("muted")),
        "M_dim": bool(player.get("stopped")),  # muted, but it does not play
        "solo": bool(player.get("solo")),
        "wait": bool(column.get("pending") or column.get("stopping")),  # S blinks
    }


class Strip:
    """A mixer strip: name (a click: `on_name`), pan knob, volume fader, S R M ◎
    and its volume as text. The mixer view has one per column, the player
    view one for its player. Indexing (`strip["fader"]`) gives its parts."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        name: str,
        on_pan: Callable[[float], None],
        on_volume: Callable[[float], None],
        on_press: Callable[[str], None],
        on_name: Callable[[], None] | None = None,
        named: bool = True,
        fader_height: int = FADER_H,
    ) -> None:
        """`named` False: no name on top (the player view says it in its head);
        `fader_height`: the mixer's faders are longer than the player view's."""
        self.theme = theme
        font, bold = VALUE_FONT, HEAD_FONT
        back = theme["panel"]
        self.frame = tk.Frame(parent, bg=back, padx=PAD, pady=HALF, highlightthickness=1)
        self.frame.pack(side="left", anchor="n")
        self.title = tk.Label(
            self.frame, text=name[:9], font=bold, fg=theme["fg"], bg=back, cursor="hand2"
        )
        if named:
            self.title.pack()
        if on_name is not None:
            self.title.bind("<Button-1>", lambda e: on_name())
        # knob over fader in the middle, the level left of the fader, the buttons right
        body = tk.Frame(self.frame, bg=back)
        body.pack()
        self.knob = Knob(body, lambda unit: on_pan(unit * 2 - 1), theme)
        self.knob.canvas.grid(row=0, column=1)
        self.fader = Fader(body, on_volume, theme, fader_height)
        self.fader.canvas.grid(row=1, column=1)

        def as_written(_event) -> None:  # a double click: back to 0 dB
            self.fader.dragging = False
            self.fader.set(1.0)
            self.show_value(1.0)
            on_volume(1.0)

        self.fader.canvas.bind("<Double-Button-1>", as_written, add=True)
        self.bar = LevelBar(body, theme, fader_height)
        self.meter = self.bar.canvas
        self.meter.grid(row=1, column=0, padx=(0, TIGHT))
        buttons = tk.Frame(body, bg=back)
        buttons.grid(row=0, column=2, rowspan=2, sticky="s", padx=(PAD, 0))
        self.buttons: dict[str, tk.Label] = {}
        for letter in BUTTONS:
            button = tk.Label(
                buttons,
                text=letter if letter != "solo" else "◎",
                font=HEAD_FONT,
                width=3,
                bg=theme["bg"],
                fg=theme["muted"],
                cursor="hand2",
                padx=2,
                pady=3,  # some 24 px: to be hit in the dark
            )
            button.bind("<Button-1>", lambda e, b=letter: on_press(b))
            hover_ring(button, theme, back)
            button.pack(pady=(0, 1))
            Tooltip(button, lambda b=letter: HELP[b], theme, font)
            self.buttons[letter] = button
        # two lines from the start: the view measures its height when built
        self.value = tk.Label(self.frame, text="", font=font, fg=theme["muted"], bg=back, height=2)
        self.value.pack()

    def __getitem__(self, part: str):
        return getattr(self, part)

    def update(
        self, column: dict, player: dict | None, focused: bool, phase: bool, colour: str = ""
    ) -> bool:
        """Shows `column` (the `mixer` event's) and its player's state, its
        name in the track's `colour` (#rrggbb); True while it waits for the
        bar (its S blinks with `phase`)."""
        theme = self.theme
        frame = theme["fg"] if focused else theme["panel"]
        self.frame.configure(highlightbackground=frame, highlightcolor=frame)
        on = lights(column, player)
        name = colour or theme["fg"]
        if on["wait"]:  # the name tells the state from afar: it blinks while waiting,
            name = name if phase else mix(name, theme["panel"], 0.45)
        elif not on["S"] or on["M"]:  # dimmed when it does not sound, full while it plays
            name = mix(name, theme["panel"], 0.45)
        self.title.configure(text=str(column.get("name", ""))[:9], fg=name)
        self.knob.show((float(column.get("pan", 0)) + 1) / 2)
        self.fader.show(float(column.get("vol", 1)))
        device = str(column.get("device") or "").strip("[").split("]")[0]
        volume = float(column.get("vol", 1))
        first = f"{volume:.2f} · {device[:8]}" if device else f"{volume:.2f}"
        self.value.configure(text=f"{first}\n{db_text(volume)}")
        if on["wait"]:  # started or stopped, not yet at the bar: S blinks, as a pad
            on["S"] = phase
        for letter, button in self.buttons.items():
            lit = theme[COLOURS[letter]]
            if letter == "M" and on["M_dim"]:
                lit = mix(lit, theme["bg"], 0.45)
            # only the letter lights: a lit face would glare on a dark stage
            button.configure(fg=lit if on[letter] else theme["muted"])
        return on["wait"]

    def show_level(self, peak: float, rms: float) -> None:
        """The player's level now (0..1 amplitudes); 0, 0: silence."""
        self.bar.show(peak, rms)

    def show_value(self, unit: float) -> None:
        self.value.configure(text=level_text(unit))


class LevelBar:
    """The level: RMS as a bar, the peak as a line (meters.py in the agent),
    as long as the fader's track; up at once, down slowly, the peak held."""

    def __init__(self, parent: tk.Misc, theme: dict, height: int = FADER_H) -> None:
        self.theme, self.height = theme, height
        self.canvas = tk.Canvas(
            parent, width=METER_W, height=height, bg=theme["panel"], highlightthickness=0
        )
        # the zones, faint while silent: green, yellow, red
        foot, track = height - METER_TOP, height - 2 * METER_TOP
        bounds = (0.0, unit_of_db(YELLOW_DB), unit_of_db(RED_DB), 1.0)
        for (lo, hi), key in zip(
            zip(bounds, bounds[1:], strict=False), ("ok", "warn", "error"), strict=True
        ):
            self.canvas.create_rectangle(
                0, foot - hi * track, METER_W, foot - lo * track,
                fill=blend(theme["bg"], theme[key], 0.12), width=0,
            )  # fmt: skip
        self.lamp = self.canvas.create_rectangle(
            0, 2, METER_W, METER_TOP - 3, fill=theme["bg"], width=0
        )  # lit red when the peak reaches 0 dB
        self._clip_at = -CLIP_HOLD
        self._level: tuple = ()
        self._rms = self._peak = 0.0  # what the bar shows, 0..1 up the track
        self._at = self._peak_at = 0.0

    def show(self, peak: float, rms: float) -> None:
        now = time.monotonic()
        since, self._at = now - self._at, now
        self._rms = ballistics(self._rms, meter_unit(rms), since)
        top = meter_unit(peak)
        if top >= self._peak:
            self._peak, self._peak_at = top, now
        elif now - self._peak_at > PEAK_HOLD:
            self._peak = ballistics(self._peak, top, since)
        if peak >= 0.999:
            self._clip_at = now
        clipped = now - self._clip_at < CLIP_HOLD
        track = self.height - 2 * METER_TOP
        shown = (round(self._peak * track), round(self._rms * track), clipped)
        if shown == self._level:
            return
        self._level = shown
        canvas, theme, foot = self.canvas, self.theme, self.height - METER_TOP
        canvas.itemconfigure(self.lamp, fill=theme["error"] if clipped else theme["bg"])
        canvas.delete("level")
        high, body, _clipped = shown
        start = 0  # the bar in its zones' colours, bottom up
        for top_db, key in ((YELLOW_DB, "ok"), (RED_DB, "warn"), (1.0, "error")):
            end = min(body, round(unit_of_db(min(top_db, 0.0)) * track) if top_db < 1 else body)
            if end > start:
                canvas.create_rectangle(
                    0, foot - end, METER_W, foot - start, fill=theme[key], width=0, tags="level"
                )
                start = end
        if high > 1:
            canvas.create_rectangle(
                0, foot - high, METER_W, foot - high + 2,
                fill=theme[meter_colour(self._peak)], width=0, tags="level",
            )  # fmt: skip


def master_column(
    holder: tk.Misc,
    theme: dict,
    on_volume: Callable[[float], None],
    on_learn: Callable[[bool], None] | None = None,
) -> MasterStrip:
    """The master at the right edge of a view (mixer, player view, launcher),
    behind a thin divider; the same in all three, so it never moves."""
    tk.Frame(holder, bg=mix(theme["panel"], theme["fg"], 0.15), width=1).pack(
        side="left", fill="y", padx=PAD, pady=(HALF, 0)
    )
    strip = MasterStrip(holder, theme, on_volume, on_learn)
    strip.frame.pack(side="left", anchor="n", pady=(HALF, 0))
    return strip


class MasterStrip:
    """The master at the right of the mixer, always there: the whole output
    (the agent's master synth after every player), its level with clipping,
    a right click to bind a device's control to it."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_volume: Callable[[float], None],
        on_learn: Callable[[bool], None] | None = None,
    ) -> None:
        self.theme, self.on_learn = theme, on_learn
        self.source = ""  # the control that moves it, as code names it
        font, bold = VALUE_FONT, HEAD_FONT
        back = theme["panel"]
        self.frame = tk.Frame(parent, bg=back, padx=PAD, pady=HALF, highlightthickness=1)
        self.frame.configure(highlightbackground=back, highlightcolor=back)
        self.title = tk.Label(self.frame, text="master", font=bold, fg=theme["fg"], bg=back)
        self.title.pack()
        body = tk.Frame(self.frame, bg=back)
        body.pack()
        tk.Frame(body, bg=back, width=KNOB_SIZE, height=KNOB_SIZE).grid(row=0, column=1)
        self.level = 1.0

        def moved(unit: float) -> None:
            self.level = unit
            self.show_value()
            on_volume(unit)

        self.fader = Fader(body, moved, theme, MIXER_FADER_H)
        self.fader.canvas.grid(row=1, column=1)

        def as_written(_event) -> None:  # a double click: back to 0 dB
            self.fader.dragging = False
            self.fader.set(1.0)
            moved(1.0)

        self.fader.canvas.bind("<Double-Button-1>", as_written, add=True)
        self.bar = LevelBar(body, theme, MIXER_FADER_H)
        self.bar.canvas.grid(row=1, column=0, padx=(0, TIGHT))
        self.value = tk.Label(self.frame, text="", font=font, fg=theme["muted"], bg=back, height=2)
        self.value.pack()
        for widget in (self.title, self.fader.canvas, self.value):
            widget.bind("<Button-3>", self._menu, add=True)
        Tooltip(self.title, self._help, theme, font)
        self.fader.show(1.0)
        self.show_value()

    def _help(self) -> str:
        bound = f" · moved by {self.source}" if self.source else ""
        return f"the whole output{bound} · right click: a control for it"

    def _menu(self, event) -> None:
        if self.on_learn is None:
            return
        menu = tk.Menu(self.frame, tearoff=0, bg=self.theme["panel"], fg=self.theme["fg"])
        menu.add_command(label="learn a control", command=lambda: self.on_learn(True))
        if self.source:
            menu.add_command(label=f"forget {self.source}", command=lambda: self.on_learn(False))
        menu.tk_popup(event.x_root, event.y_root)

    def show(self, level: float, source: str = "") -> None:
        """The agent's master: its level and the control bound to it."""
        self.source = str(source or "")
        if not self.fader.dragging:
            self.level = max(0.0, min(1.0, float(level)))
            self.fader.show(self.level)
        self.show_value()

    def show_value(self) -> None:
        first = f"{self.level:.2f} · {self.source[:8]}" if self.source else f"{self.level:.2f}"
        self.value.configure(text=f"{first}\n{db_text(self.level)}")


class MixerPanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_input: Callable[[int, str, float | None], None],
        on_player: Callable[[str, str], None],
        on_focus: Callable[[str], None],
        on_resize: Callable[[], None] | None = None,
        on_mode: Callable[[str], None] | None = None,
        on_learn_master: Callable[[bool], None] | None = None,
    ) -> None:
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_input, self.on_player, self.on_focus = on_input, on_player, on_focus
        self.on_resize = on_resize  # the strips came or went: another height
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.bank = 0
        self.width = BANK  # strips a bank: the device's (its file's columns)
        self.focus = ""  # the player at the cursor: its strip has a frame
        self.phase = True  # the blink's half
        self._waiting = False
        self._blink_job: str | None = None
        self.columns: list[dict] = []
        self.players: dict[str, dict] = {}
        self.colours: dict[str, str] = {}  # {strip name: #rrggbb}, the tracks' colours
        self.strips: list[Strip] = []
        self._shape: tuple = ()
        head = tk.Frame(self, bg=theme["panel"])
        head.pack(fill="x")
        self._label(head, "Mixer", font=self.bold, fg=theme["fg"]).pack(side="left")
        if on_mode is not None:  # player view and launcher, in the same place
            view_tabs(head, theme, self.font, "mixer", on_mode)
        self._button(head, "▶", lambda: self.turn(1)).pack(side="right")
        self.bank_label = self._label(head, "")
        self.bank_label.pack(side="right", padx=HALF)
        self._button(head, "◀", lambda: self.turn(-1)).pack(side="right")
        # the master at the right, always; the strips scroll left of it
        row = tk.Frame(self, bg=theme["panel"])
        row.pack(fill="both", expand=True)
        self.master_holder = tk.Frame(row, bg=theme["panel"])
        self.master_holder.pack(side="right", fill="y")
        self.master_strip = master_column(
            self.master_holder, theme, lambda unit: on_input(0, "master", unit), on_learn_master
        )
        area = tk.Frame(row, bg=theme["panel"])
        area.pack(side="left", fill="both", expand=True, anchor="n")
        # the scrollbar at the view's foot, as in the player view
        self.scroll = ttk.Scrollbar(area, orient="horizontal", command=self.canvas_xview)
        self.scroll.pack(side="bottom", fill="x")
        self.canvas = tk.Canvas(area, bg=theme["panel"], highlightthickness=0, height=1)
        self.canvas.pack(side="top", fill="x", anchor="n", pady=(HALF, 0))
        self.canvas.configure(xscrollcommand=self.scroll.set)
        self.body = tk.Frame(self.canvas, bg=theme["panel"])
        self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.empty = self._label(self.body, "no players")
        self.groups: list[dict] = []  # a bank each: its frame and the line below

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
            padx=1,
        )
        button.bind("<Button-1>", lambda e: command())
        hover_ring(button, self.theme)
        return button

    # --- showing ------------------------------------------------------------------------

    def turn(self, step: int) -> None:
        self.set_bank(self.bank + step)

    def set_bank(self, bank: int, width: int | None = None) -> None:
        """The bank a device has chosen: underlined, and in view; `width`:
        its strips a bank, as its device file says (8 if not)."""
        if width is not None and int(width) > 0 and int(width) != self.width:
            self.width, self._shape = int(width), ()  # groups of another size
        self.bank = int(bank) % bank_count(self.columns, self.width)
        self._draw()
        self.after_idle(self._see_bank)

    def set_focus(self, player: str) -> None:
        """The strip of `player` gets a frame."""
        if player == self.focus:
            return
        self.focus = player
        self._draw()

    def pickup(self, control: str, number: int) -> None:
        """A device's fader or pan knob of strip `number` took its value over."""
        for strip, column in zip(self.strips, self._shown(), strict=False):
            if column["strip"] == number:
                flash(strip["fader"] if control == "fader" else strip["knob"], self.theme)

    def show(self, columns: list[dict], players: dict[str, dict]) -> None:
        self.columns, self.players = list(columns), dict(players)
        self.bank %= bank_count(self.columns, self.width)
        self._draw()

    def _shown(self) -> list[dict]:
        return self.columns

    def _draw(self) -> None:
        shown = self._shown()
        count = bank_count(self.columns, self.width)
        self.bank_label.configure(text=f"{self.bank + 1}/{count}" if count > 1 else "")
        shape = tuple(c["strip"] for c in shown)
        if shape != self._shape:
            self._shape = shape
            self._build(shown)
        self._waiting = False
        for strip, column in zip(self.strips, shown, strict=True):
            self._update(strip, column)
        for number, group in enumerate(self.groups):
            chosen = number == self.bank and len(self.groups) > 1
            group["line"].configure(bg=self.theme["fg"] if chosen else self.theme["panel"])
        self._blink_on()

    def _see_bank(self) -> None:
        """Scrolls as little as needed to show the chosen bank whole."""
        if not self.groups or not self.winfo_exists():
            return
        group = self.groups[min(self.bank, len(self.groups) - 1)]["frame"]
        width = max(1, self.body.winfo_reqwidth())
        left, right = (x * width for x in self.canvas.xview())
        start, end = group.winfo_x(), group.winfo_x() + group.winfo_reqwidth()
        if start < left:
            self.canvas.xview_moveto(start / width)
        elif end > right:
            self.canvas.xview_moveto(max(0, end - (right - left)) / width)

    def _build(self, shown: list[dict]) -> None:
        for group in self.groups:
            group["frame"].destroy()
        self.strips, self.groups = [], []
        if not shown:
            self.empty.pack(side="left")
        else:
            self.empty.pack_forget()
        for first in range(0, len(shown), self.width):
            frame = tk.Frame(self.body, bg=self.theme["panel"])
            frame.pack(side="left", anchor="n", padx=(0, GROUP))
            row = tk.Frame(frame, bg=self.theme["panel"])
            row.pack()
            line = tk.Frame(frame, bg=self.theme["panel"], height=LINE_HIGH)
            line.pack(fill="x", pady=(LINE_GAP, LINE_BELOW))
            self.groups.append({"frame": frame, "line": line})
            for column in shown[first : first + self.width]:
                self.strips.append(self._strip(row, column))
        self.body.update_idletasks()
        self.canvas.configure(
            height=self.body.winfo_reqheight(),
            scrollregion=(0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight()),
        )
        self.after_idle(self._see_bank)
        if self.on_resize is not None:
            self.after_idle(self.on_resize)

    def _strip(self, parent: tk.Misc, column: dict) -> Strip:
        number = column["strip"]
        return Strip(
            parent,
            self.theme,
            column["name"],
            lambda pan: self.on_input(number, "pan", pan),
            lambda unit: self._volume(number, unit),
            lambda letter: self._press(number, letter),
            lambda: self.on_focus(column["players"][0]),
            fader_height=MIXER_FADER_H,
        )

    def _update(self, strip: Strip, column: dict) -> None:
        player = self.players.get(column["players"][0])
        colour = self.colours.get(column["name"], "")
        if strip.update(column, player, self.focus in column["players"], self.phase, colour):
            self._waiting = True

    def _blink(self) -> None:
        self._blink_job = None
        if not self.winfo_exists():
            return
        self.phase = not self.phase
        self._draw()

    def _blink_on(self) -> None:
        """While a strip waits for the bar, its S blinks (BLINK_MS)."""
        if self._waiting and self._blink_job is None:
            self._blink_job = self.after(BLINK_MS, self._blink)
        elif not self._waiting:
            self.phase = True

    # --- input ---------------------------------------------------------------------------

    def show_levels(self, levels: dict[str, list[float]]) -> None:
        """{player: [peak, rms]}: a strip shows the loudest of its players;
        "@master" the master's."""
        self.master_strip.bar.show(*(levels.get("@master") or [0.0, 0.0])[:2])
        for strip, column in zip(self.strips, self._shown(), strict=False):
            names = column.get("players") or [column.get("name")]
            found = [levels[n] for n in names if n in levels]
            peak = max((p for p, _r in found), default=0.0)
            rms = max((r for _p, r in found), default=0.0)
            strip.show_level(peak, rms)

    def _volume(self, number: int, unit: float) -> None:
        self.on_input(number, "vol", unit)
        for strip, column in zip(self.strips, self._shown(), strict=False):
            if column["strip"] == number:
                strip.show_value(unit)

    def _press(self, number: int, button: str) -> None:
        column = next((c for c in self.columns if c["strip"] == number), None)
        if column is None:
            return
        if button in ("S", "R"):
            self.on_input(number, button, None)
        elif button == "M":  # mute and solo are the editor's, per player
            for player in column["players"]:
                self.on_player(player, "mute")
        else:  # one player soloed: a group by its first
            self.on_player(column["players"][0], "solo")

    def canvas_xview(self, *args):
        """The scrollbar moves the canvas (made after it, to keep its place)."""
        return self.canvas.xview(*args)
