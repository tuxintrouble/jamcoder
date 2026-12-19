"""The mixer view (Shift+F6 from the player view): a strip per launcher
column, without a device.

Each strip: the column's name (a click focuses the player view on it),
volume fader, pan knob, S (stop / start now), R (at the bar), M (mute) and
solo. Eight strips a bank, as the devices have them; one bank at a time,
turned in the head (page_bar.py). Turning here moves only the screen; a
device's bank buttons move the device and the screen along, and the dot of
its bank has its colour. It draws the `mixer` event and hands every move
back; the app sends it to the backend.
"""

from __future__ import annotations

import math
import time
import tkinter as tk
from collections.abc import Callable

from jamcoder_agent.protocol import FADER_UNITY, fader_gain

from . import menu_guard
from .grid_view import BLINK_MS, mix
from .meter_scale import CLIP, level_of, meter_unit, unit_of_db
from .page_bar import PageBar
from .player_panel import flash
from .theme import blend
from .view_style import HALF, HEAD_FONT, PAD, SIGN_FONT, TIGHT, VALUE_FONT
from .view_tabs import view_tabs
from .widgets import FADER_H, KNOB_SIZE, Fader, Knob, Tooltip, hover_ring

BANK = 8
BUTTONS = ("S", "R", "M", "solo", "cue")
HELP = {
    "S": "stop / start",
    "R": "stop / start at bar",
    "M": "mute",
    "solo": "solo",
    "cue": "cue / main (headphones)",
}
JUMPS = (("code", "↳", "to its code"), ("view", "▤", "in Player (F7)"))  # a strip's small buttons
COLOURS = {
    "S": "ok",
    "R": "pending",
    "M": "led_on",
    "solo": "warn",
    "cue": "cue",
}  # theme keys, lit


def db_text(volume: float) -> str:
    """A strip's volume (amplify, 1 = as written) in dB, as a musician reads it."""
    if volume <= 0.001:
        return "-∞ dB"
    db = 20 * math.log10(volume)
    return "0 dB" if abs(db) < 0.05 else f"{db:+.1f} dB"


METER_W = 4  # the level bar beside the fader
METER_TOP = 10  # it runs as long as the fader's track (widgets.fader_y)
METER_FALL = 0.5  # of the bar a second, falling (30 dB/s): it does not jitter
PEAK_HOLD = 0.8  # seconds the peak line waits before it falls


YELLOW_DB, RED_DB = -12.0, -3.0  # the zones: green below, yellow, red near clipping
MIXER_FADER_H = 128  # the mixer's faders: a little longer than a controller's; the code comes first
CLIP_HOLD = 2.0  # seconds the clip lamp stays lit


def meter_colour(unit: float) -> str:
    """Theme key for a height up the bar: green, yellow from -12 dB, red from -3 dB."""
    if unit >= unit_of_db(RED_DB):
        return "meter_clip"
    return "meter_warn" if unit >= unit_of_db(YELLOW_DB) else "meter_ok"


def ballistics(shown: float, new: float, seconds: float) -> float:
    """A meter's needle: up at once, down at METER_FALL a second."""
    return max(new, shown - METER_FALL * max(0.0, seconds))


def level_text(volume: float) -> str:
    """The value as code writes it (amplify), the dB below."""
    return f"{volume:.2f}\n{db_text(volume)}"


AREA_LINE = 1  # the frame round what a device reaches
FRAME_GAP = PAD  # between that frame and the strips, on every side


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
        "cue": bool(player.get("cued")),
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
        on_jump: Callable[[str], None] | None = None,
        jumps: tuple[str, ...] = ("code", "view"),
    ) -> None:
        """`named` False: no name on top (the player view says it in its head);
        `fader_height`: the mixer's faders are longer than the player view's;
        `on_jump`: small buttons above S R M, "code" (to the block the
        player plays) and "view" (the player view, as the name)."""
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
            self.fader.set(FADER_UNITY)
            self.show_value(FADER_UNITY)
            on_volume(FADER_UNITY)

        self.fader.canvas.bind("<Double-Button-1>", as_written, add=True)
        self.bar = LevelBar(body, theme, fader_height)
        self.meter = self.bar.canvas
        self.meter.grid(row=1, column=0, padx=(0, TIGHT))
        buttons = tk.Frame(body, bg=back)
        buttons.grid(row=0, column=2, rowspan=2, sticky="s", padx=(PAD, 0))
        self.buttons: dict[str, tk.Label] = {}
        self.jumps: dict[str, tk.Label] = {}
        if on_jump is not None:
            row = tk.Frame(buttons, bg=back)
            row.pack(pady=(0, 1), fill="x")
            for key, sign, help_text in JUMPS:
                if key not in jumps:
                    continue
                jump = tk.Label(row, text=sign, font=SIGN_FONT, bg=theme["bg"], fg=theme["fg"],
                                cursor="hand2", padx=0, pady=1)  # fmt: skip
                jump.pack(side="left", expand=True, fill="x", padx=(0, 1))
                jump.bind("<Button-1>", lambda e, k=key: on_jump(k))
                hover_ring(jump, theme, back)
                Tooltip(jump, help_text, theme, font)
                self.jumps[key] = jump
        for letter in BUTTONS:
            button = tk.Label(
                buttons,
                text={"solo": "◎", "R": "B"}.get(
                    letter, letter
                ),  # B: at the bar (R reads as record)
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
        # as wide as its longest text ("-60.0 dB"): the strip keeps its width
        self.value = tk.Label(
            self.frame, text="", font=font, fg=theme["muted"], bg=back, height=2, width=8
        )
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
        place = float(column.get("vol", FADER_UNITY))  # the fader's; its volume:
        self.fader.show(place)
        device = str(column.get("device") or "").strip("[").split("]")[0]
        volume = fader_gain(place)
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
        """`unit`: the fader's place; shown is the volume it gives."""
        self.value.configure(text=level_text(fader_gain(unit)))


class LevelBar:
    """The level (meters.py in the agent): the peak as a bar, the highest held
    as a line; as long as the fader's track, up at once, down slowly."""

    def __init__(self, parent: tk.Misc, theme: dict, height: int = FADER_H) -> None:
        self.theme, self.height = theme, height
        self.canvas = tk.Canvas(
            parent, width=METER_W, height=height, bg=theme["panel"], highlightthickness=0
        )
        # the zones, faint while silent: green, yellow, red
        foot, track = height - METER_TOP, height - 2 * METER_TOP
        bounds = (0.0, unit_of_db(YELLOW_DB), unit_of_db(RED_DB), 1.0)
        for (lo, hi), key in zip(
            zip(bounds, bounds[1:], strict=False),
            ("meter_ok", "meter_warn", "meter_clip"),
            strict=True,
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
        self._bar = self._peak = 0.0  # the bar and the held peak, 0..1 up the track
        self._at = self._peak_at = 0.0

    def show(self, peak: float, rms: float) -> None:
        now = time.monotonic()
        since, self._at = now - self._at, now
        top = meter_unit(peak)
        # the bar is the peak, falling slowly, as a desk's meter: the average
        # (rms) of music stays below -12 dB and would never reach yellow or red
        self._bar = ballistics(self._bar, top, since)
        if top >= self._peak:
            self._peak, self._peak_at = top, now
        elif now - self._peak_at > PEAK_HOLD:
            self._peak = ballistics(self._peak, top, since)
        if peak >= CLIP:
            self._clip_at = now
        clipped = now - self._clip_at < CLIP_HOLD
        track = self.height - 2 * METER_TOP
        shown = (round(self._peak * track), round(self._bar * track), clipped)
        if shown == self._level:
            return
        self._level = shown
        canvas, theme, foot = self.canvas, self.theme, self.height - METER_TOP
        canvas.itemconfigure(self.lamp, fill=theme["meter_clip"] if clipped else theme["bg"])
        canvas.delete("level")
        high, body, _clipped = shown
        start = 0  # the bar in its zones' colours, bottom up
        for top_db, key in ((YELLOW_DB, "meter_ok"), (RED_DB, "meter_warn"), (1.0, "meter_clip")):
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
    on_pan: Callable[[float], None] | None = None,
) -> MasterStrip:
    """The master at the right edge of a view (mixer, player view, launcher),
    behind a thin divider; the same in all three, so it never moves."""
    tk.Frame(holder, bg=mix(theme["panel"], theme["fg"], 0.15), width=1).pack(
        side="left", fill="y", padx=PAD, pady=(HALF, 0)
    )
    strip = MasterStrip(holder, theme, on_volume, on_learn, on_pan)
    strip.frame.pack(side="left", anchor="n", pady=(HALF, 0))
    return strip


class PhaseBar:
    """How alike left and right are: the mark at the right, the same; in the
    middle, unrelated; left of it, red, opposite: gone where it is heard in mono."""

    WIDTH, HEIGHT = 44, 6

    def __init__(self, parent: tk.Misc, theme: dict, font) -> None:
        self.theme, self.value = theme, None
        self.canvas = tk.Canvas(parent, width=self.WIDTH, height=self.HEIGHT,
                                bg=theme["panel"], highlightthickness=0)  # fmt: skip
        groove = self.HEIGHT // 2
        self.canvas.create_rectangle(0, groove - 1, self.WIDTH, groove + 1, width=0,
                                     fill=mix(theme["panel"], theme["fg"], 0.15))  # fmt: skip
        self.canvas.create_rectangle(self.WIDTH // 2, 0, self.WIDTH // 2 + 1, self.HEIGHT, width=0,
                                     fill=mix(theme["panel"], theme["fg"], 0.3))  # fmt: skip
        self.mark = self.canvas.create_rectangle(0, 0, 4, self.HEIGHT, width=0, state="hidden")
        Tooltip(self.canvas, self._help, theme, font)

    def _help(self) -> str:
        now = "" if self.value is None else f" {self.value:+.1f}"
        return f"left and right alike{now} · +1 the same, below 0 thin in mono"

    def show(self, value: float | None) -> None:
        if value == self.value:
            return
        self.value = value
        if value is None:
            self.canvas.itemconfigure(self.mark, state="hidden")
            return
        x = round((max(-1.0, min(1.0, value)) + 1) / 2 * (self.WIDTH - 4))
        colour = self.theme["meter_clip" if value < -0.05 else "meter_ok"]
        self.canvas.coords(self.mark, x, 0, x + 4, self.HEIGHT)
        self.canvas.itemconfigure(self.mark, state="normal", fill=colour)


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
        on_pan: Callable[[float], None] | None = None,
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
        self.level, self.pan = FADER_UNITY, 0.0
        self.knob = None
        if on_pan is None:
            tk.Frame(body, bg=back, width=KNOB_SIZE, height=KNOB_SIZE).grid(row=0, column=1)
        else:  # the output's balance, as a strip's pan; a double click: the middle

            def panned(unit: float) -> None:
                self.pan = unit * 2 - 1
                on_pan(self.pan)

            self.knob = Knob(body, panned, theme)
            self.knob.canvas.grid(row=0, column=1)
            self.knob.show(0.5)

            def middle(_event) -> None:
                self.knob.dragging = False
                self.knob.show(0.5)
                panned(0.5)

            self.knob.canvas.bind("<Double-Button-1>", middle, add=True)
            Tooltip(self.knob.canvas, lambda: f"pan {self.pan:+.2f}", theme, font)

        def moved(unit: float) -> None:
            self.level = unit
            self.show_value()
            on_volume(unit)

        self.fader = Fader(body, moved, theme, MIXER_FADER_H)
        self.fader.canvas.grid(row=1, column=1)

        def as_written(_event) -> None:  # a double click: back to 0 dB
            self.fader.dragging = False
            self.fader.set(FADER_UNITY)
            moved(FADER_UNITY)

        self.fader.canvas.bind("<Double-Button-1>", as_written, add=True)
        self.bar = LevelBar(body, theme, MIXER_FADER_H)
        self.bar.canvas.grid(row=1, column=0, padx=(0, TIGHT))
        self.phase = PhaseBar(self.frame, theme, font)
        self.phase.canvas.pack(pady=(TIGHT, 0))
        # as wide as its longest text ("-60.0 dB"): the strip keeps its width
        self.value = tk.Label(
            self.frame, text="", font=font, fg=theme["muted"], bg=back, height=2, width=8
        )
        self.value.pack()
        for widget in (self.title, self.fader.canvas, self.value):
            widget.bind("<Button-3>", self._menu, add=True)
        Tooltip(self.title, self._help, theme, font)
        self.fader.show(FADER_UNITY)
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
        menu_guard.popup(menu, event.x_root, event.y_root)

    def show(self, level: float, source: str = "", pan: float = 0.0) -> None:
        """The agent's master: its level, pan and the control bound to it."""
        self.source = str(source or "")
        if self.knob is not None and not self.knob.dragging:
            self.pan = max(-1.0, min(1.0, float(pan)))
            self.knob.show((self.pan + 1) / 2)
        if not self.fader.dragging:
            self.level = max(0.0, min(1.0, float(level)))
            self.fader.show(self.level)
        self.show_value()

    def show_level(self, values: list[float] | None) -> None:
        """[peak, rms], and how alike left and right are; None: silence."""
        self.bar.show(*(values or [0.0, 0.0])[:2])
        self.phase.show(values[2] if values and len(values) > 2 else None)

    def show_value(self) -> None:
        gain = fader_gain(self.level)  # self.level: the fader's place
        first = f"{gain:.2f} · {self.source[:8]}" if self.source else f"{gain:.2f}"
        self.value.configure(text=f"{first}\n{db_text(gain)}")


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
        own_master: bool = True,
    ) -> None:
        """`own_master` False: the app puts its one master into master_holder."""
        super().__init__(parent, bg=theme["panel"], padx=PAD, pady=HALF)
        self.theme = theme
        self.on_input, self.on_player, self.on_focus = on_input, on_player, on_focus
        self.on_code: Callable[[str], None] | None = None  # a strip's ↳: its code
        self.on_resize = on_resize  # the strips came or went: another height
        self.font, self.bold = VALUE_FONT, HEAD_FONT
        self.bank = 0  # the device's bank (where its first strip lies)
        self.first = 0  # the first strip the device reaches (0-based)
        self.shown_bank = 0  # the bank on screen
        self.grow = False  # every strip side by side, a frame round the device's
        self.device_colour = ""  # "": no device in the mode mixer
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
        self.head = head  # stays when the view is folded away (app: fold_views)
        self._label(head, "Mixer", font=self.bold, fg=theme["fg"]).pack(side="left")
        if on_mode is not None:  # player view and launcher, in the same place
            self.tabs = view_tabs(head, theme, self.font, "mixer", on_mode)
        self.pages = PageBar(head, theme, self.font, self.turn, self.go)
        self.pages.pack(side="right", padx=(0, PAD))
        # the master at the right, always; the strips scroll left of it
        row = tk.Frame(self, bg=theme["panel"])
        row.pack(fill="both", expand=True, pady=(HALF, 0))  # as the other views: one master
        self.master_holder = tk.Frame(row, bg=theme["panel"])
        self.master_holder.pack(side="right", fill="y")
        self.master_strip: MasterStrip | None = None
        if own_master:
            self.master_strip = master_column(
                self.master_holder,
                theme,
                lambda unit: on_input(0, "master", unit),
                on_learn_master,
                lambda pan: on_input(0, "master_pan", pan),
            )
        area = tk.Frame(row, bg=theme["panel"])
        area.pack(side="left", fill="both", expand=True, anchor="n")
        self.canvas = tk.Canvas(area, bg=theme["panel"], highlightthickness=0, height=1, width=1)
        self.canvas.pack(side="left", anchor="n")
        # room round the strips for the device's frame, FRAME_GAP off them
        self.body = tk.Frame(
            self.canvas,
            bg=theme["panel"],
            padx=FRAME_GAP + AREA_LINE,
            pady=FRAME_GAP + AREA_LINE,
        )
        self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self._lines: list[tk.Frame] = []
        self.empty = self._label(self.body, "no players in the text yet")
        self.bank_frame: tk.Frame | None = None
        for widget in (self, row, self.body):
            self.pages.wheel(widget)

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
        """◀ ▶ or the wheel: only the screen turns, the device keeps its bank."""
        self.go(self.shown_bank + step)

    def go(self, bank: int) -> None:
        """A dot or `→ n`: that bank on screen."""
        count = bank_count(self.columns, self.width)
        self.shown_bank = max(0, min(count - 1, int(bank)))
        self._draw()

    def set_bank(self, first: int, width: int | None = None, colour: str | None = None) -> None:
        """The strips a device reaches, from `first` (0-based) on: its bank on
        screen too; `width`: its strips a bank, as its device file says (8 if
        not); `colour` the device's."""
        if width is not None and int(width) > 0 and int(width) != self.width:
            self.width, self._shape = int(width), ()  # banks of another size
        if colour is not None:
            self.device_colour = colour
        self.first = max(0, int(first))
        count = bank_count(self.columns, self.width)
        self.bank = self.shown_bank = self.first // self.width % count
        self._draw()

    def set_grow(self, grow: bool) -> None:
        """Every strip side by side (a frame round the device's), or a bank."""
        if grow != self.grow:
            self.grow, self._shape = grow, ()
            self._draw()

    def set_focus(self, player: str) -> None:
        """The strip of `player` gets a frame, its bank comes on screen."""
        if player == self.focus:
            return
        self.focus = player
        at = next((n for n, c in enumerate(self.columns) if player in c["players"]), None)
        if at is not None and not self.grow:
            self.shown_bank = at // self.width
        self._draw()

    def pickup(self, control: str, number: int) -> None:
        """A device's fader or pan knob of strip `number` took its value over."""
        for strip, column in zip(self.strips, self._shown(), strict=False):
            if column["strip"] == number:
                flash(strip["fader"] if control == "fader" else strip["knob"], self.theme)

    def show(self, columns: list[dict], players: dict[str, dict]) -> None:
        self.columns, self.players = list(columns), dict(players)
        count = bank_count(self.columns, self.width)
        self.bank %= count
        self.shown_bank = min(self.shown_bank, count - 1)
        self._draw()

    def _shown(self) -> list[dict]:
        """The strips of the bank on screen, or all of them (grow)."""
        if self.grow:
            return list(self.columns)
        first = self.shown_bank * self.width
        return self.columns[first : first + self.width]

    def _draw(self) -> None:
        shown = self._shown()
        count = bank_count(self.columns, self.width)
        colour = self.device_colour
        if self.grow:  # every strip is there
            self.pages.show(0, 1)
        else:
            self.pages.show(self.shown_bank, count, self.bank if colour else None, colour)
        shape = tuple(c["strip"] for c in shown)
        if shape != self._shape:
            self._shape = shape
            self._build(shown)
        self._waiting = False
        for strip, column in zip(self.strips, shown, strict=True):
            self._update(strip, column)
        self._blink_on()
        self._fit_canvas()
        self.after_idle(self._frame_window)

    def _fit_canvas(self) -> None:
        self.body.update_idletasks()
        wide, high = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        self.canvas.configure(height=high, scrollregion=(0, 0, wide, high))
        if self.grow:
            self.canvas.pack_configure(fill="x", expand=True)
        else:
            self.canvas.configure(width=wide)
            self.canvas.pack_configure(fill="none", expand=False)

    def _frame_window(self) -> None:
        """A frame round the strips the device reaches (side by side, or when
        they are not a whole bank), and them in sight."""
        for line in self._lines:
            line.destroy()
        self._lines = []
        colour = self.device_colour
        if not self.winfo_exists() or not colour:
            return
        if not self.grow and self.first % self.width == 0:  # a whole bank: its dot says it
            return
        reach = range(self.first + 1, self.first + self.width + 1)  # strip numbers
        found = [
            strip.frame
            for strip, column in zip(self.strips, self._shown(), strict=False)
            if column["strip"] in reach and strip.frame.winfo_ismapped()
        ]
        if not found:
            return
        self.body.update_idletasks()
        left = self.body.winfo_rootx()
        top = self.body.winfo_rooty()
        gap = FRAME_GAP + AREA_LINE  # the same on every side, off the cursor's frame
        x = max(0, min(f.winfo_rootx() for f in found) - left - gap)
        y = max(0, min(f.winfo_rooty() for f in found) - top - gap)
        w = max(f.winfo_rootx() + f.winfo_width() for f in found) - left + gap - x
        h = max(f.winfo_rooty() + f.winfo_height() for f in found) - top + gap - y
        for box in ((x, y, w, AREA_LINE), (x, y + h - AREA_LINE, w, AREA_LINE),
                    (x, y, AREA_LINE, h), (x + w - AREA_LINE, y, AREA_LINE, h)):  # fmt: skip
            line = tk.Frame(self.body, bg=colour)
            line.place(x=box[0], y=box[1], width=box[2], height=box[3], bordermode="outside")
            self._lines.append(line)
        total, seen = self.body.winfo_reqwidth(), self.canvas.winfo_width()
        if total > seen > 1:
            start, end = self.canvas.xview()
            if x < start * total or x + w > end * total:
                self.canvas.xview_moveto(max(0.0, min(x, total - seen)) / total)

    def _build(self, shown: list[dict]) -> None:
        had = bool(self.strips)
        if self.bank_frame is not None:
            self.bank_frame.destroy()
        self.strips = []
        if not shown:
            self.empty.pack(side="left", anchor="n")
        else:
            self.empty.pack_forget()
        self.bank_frame = tk.Frame(self.body, bg=self.theme["panel"])
        self.bank_frame.pack(side="left", anchor="n")
        self.pages.wheel(self.bank_frame)
        for column in shown:
            self.strips.append(self._strip(self.bank_frame, column))
        if self.on_resize is not None and had != bool(shown):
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
            on_jump=lambda key: self._jump(column["players"][0], key),
        )

    def _jump(self, player: str, key: str) -> None:
        if key == "view":
            self.on_focus(player)
        elif self.on_code is not None:
            self.on_code(player)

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
        """{player: [peak, rms]}: a group's strip shows its players together;
        "@master" the master's."""
        if self.master_strip is not None:
            self.master_strip.show_level(levels.get("@master"))
        for strip, column in zip(self.strips, self._shown(), strict=False):
            names = column.get("players") or [column.get("name")]
            strip.show_level(*level_of(levels, names))

    def sums(self) -> frozenset[str]:
        """The groups on screen, as the agent names what it adds up: "d1+d2"."""
        names = [column.get("players") or () for column in self._shown()]
        return frozenset("+".join(players) for players in names if len(players) > 1)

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
        elif button == "cue":  # cue / main: a group's players all
            for player in column["players"]:
                self.on_player(player, "cue")
        else:  # one player soloed: a group by its first
            self.on_player(column["players"][0], "solo")
