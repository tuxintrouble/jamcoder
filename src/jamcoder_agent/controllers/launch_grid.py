"""Grid controllers for JamCoder's launcher, any make (runs in the Renardo process).

A grid of pads launches the clips of the IDE's launcher grid (a column per
player, its blocks as rows, see jamcoder/launcher.py). Buttons along one
edge stop a column's player ("track" buttons), buttons along the other
launch a row ("scene" buttons), a shift button does the other thing (stop
instead of run again, mute instead of stop). Faders set the volume of the
column's player, a last "master" fader that of all of them.

A device is a subclass that says only what is its own: its size, which
MIDI message each pad, button and fader sends, and how a pad is lit. What a
message means is worked out from that, the rest (finding the port, plugging
in and out, shift, faders, sending only the lights that changed, the copy on
screen in the IDE) is here:

    from launch_grid import GridController

    class LaunchpadMini(GridController):
        device = "Launchpad Mini MK3"
        port = "MIDIIN2 (LPMiniMK3"      # part of the port's name
        tracks, scenes = 8, 8            # buttons: above the pads, at the right
        tracks_at = "top"

        def pad(self, column, row):      # row 1 at the top
            return ("note", (9 - row) * 10 + column)

        def track(self, column):
            return ("cc", 90 + column)

        def scene(self, row):
            return ("cc", (9 - row) * 10 + 9)

        def start_device(self):          # programmer mode
            self.sysex(0x00, 0x20, 0x29, 0x02, 0x0D, 0x0E, 0x01)

    lp = LaunchpadMini()

Without the device everything works the same: the IDE shows its copy in the
controller panel (F6), worked with the mouse. Never raises into Renardo:
errors are logged.
"""

from __future__ import annotations

import threading
from typing import Any

from ..protocol import FADER_UNITY
from . import devices, find_port, hide, mixer, name_of, show
from .mixer import MixerStrip

_mixers = mixer  # the module, where a parameter `mixer` hides its name

START_VOLUME = FADER_UNITY  # the fader's place of 0 dB

# The lights of the launcher's states, in the palette both Akai's APC mini
# mk2 and Novation's Launchpads use: (velocity = colour, channel = how it
# shines: 0-6 brightness, 7-15 blinking or pulsing)
LIGHTS = {
    "off": (0, 0),
    "playing": (21, 6),  # green, full
    "partly": (21, 4),  # green, 75 %: only some of its players play
    "starting": (21, 14),  # green, blinking with the clock
    "stopping": (5, 14),  # red, blinking
    "error": (5, 6),  # red
    "clip": (21, 1),  # 25 %, in the darker shade (DARKER): there, not playing
}
COLOURS = {  # the launcher's colour names in that palette
    "red": 5,
    "orange": 9,
    "yellow": 13,
    "lime": 17,
    "green": 21,
    "mint": 29,
    "cyan": 33,
    "sky": 41,
    "blue": 45,
    "purple": 49,
    "magenta": 53,
    "pink": 57,
    "white": 3,
}
COLOURED = ("playing", "partly", "starting", "clip")  # these show the clip's own colour
# a clip that only sits there: the palette's darker shade of its colour (the
# next velocity; white: grey), at the "clip" light's brightness
DARKER = {**{v: v + 1 for v in COLOURS.values()}, COLOURS["white"]: 2}
# how bright a waiting clip is (the IDE's setting): (its darker shade?, channel)
IDLE = {"dark": (True, 0), "dim": (True, 1), "medium": (False, 0), "bright": (False, 1)}

_launch_hook: Any = None


def set_launch_hook(hook: Any) -> None:
    """The IDE agent's way to hear a press: hook(dict) with `pad: [column,
    row]`, `track: column` or `scene: row` (1-based, row 1 at the top), and
    `other` (shift held)."""
    global _launch_hook
    _launch_hook = hook


class Strip:
    """A column of the controller, as `ctrl[3]`: what it is bound to."""

    def __init__(self, controller: GridController, number: int):
        self.controller, self.number = controller, number

    def bind(self, target):
        """This column is `target`, a player or a group, whatever the text says."""
        self.controller._bind_strip(self.number, target)
        return self

    def unbind(self):
        self.controller._bind_strip(self.number, None)
        return self


class GridController:
    """Override the class attributes and the methods `pad`, `track`,
    `scene`, `fader`, `shift_button`, `light`, `start_device` as the device
    needs; the defaults are those of the APC mini mk2 (see apc_mini.py)."""

    device = "pad grid"  # its name in the IDE
    port = ""  # part of its MIDI port's name
    columns = 8
    rows = 8
    tracks = 8  # stop buttons, one per column from the left (0: none)
    tracks_at = "bottom"  # "bottom" or "top" of the pads
    scenes = 8  # scene buttons, one per row from the top (0: none)
    faders = 0  # faders, from the left
    master = False  # the last fader is the volume of all columns
    free_name = "fader"  # what its faders are called without a mixer: apf[1] …
    lights = LIGHTS
    colours = COLOURS
    pages = 4  # pages of columns and of rows
    channel: int | None = None  # 0-15: only messages on it count; None: any
    dim = "dim"  # a waiting clip's light (IDLE)
    # stop buttons that, with shift, turn the page: {button: "up", "down",
    # "left" or "right"} (their other shift meaning, mute, goes)
    page_buttons: dict[int, str] = {}
    # stop buttons that, with shift, choose the faders' mode: {button: "mixer",
    # "player", "controls" or "launcher"} (one of the device's modes)
    mode_buttons: dict[int, str] = {}
    # scene buttons that, with shift, say what the stop buttons do (as the
    # APC's soft keys): {button: "stop", "solo", "mute", "arm" or "select"}
    soft_keys: dict[int, str] = {}
    stop_all = 0  # the scene button that, with shift, stops every column (0: none)
    device_keys: tuple = ()  # scene buttons the device itself uses with shift (APC: drum, note)
    button_lights = False  # the stop and scene buttons have a light each (note-on 0 / 1 / 2)
    # the sysex a device sends when it changes its own mode (without F0, the
    # mode byte that follows it): the APC's 0x62; 0 is its clip mode
    mode_sysex: tuple = ()
    own_modes: dict[int, str] = {}  # its modes' names, by that byte
    leave_modes: tuple = ()  # those of them JamCoder asks the device out of

    # --- what the device sends: ("note", n) or ("cc", n), None for nothing ----------

    def pad(self, column: int, row: int) -> tuple | None:
        """The message of a pad, row 1 at the top."""
        return ("note", (self.rows - row) * self.columns + column - 1)

    def track(self, column: int) -> tuple | None:
        return None

    def scene(self, row: int) -> tuple | None:
        return None

    def fader(self, number: int) -> tuple | None:
        return None

    def shift_button(self) -> tuple | None:
        return None

    def light(self, state: str, colour: str = "") -> tuple[int, int]:
        """(velocity, channel 0-15) of a pad: the clip's colour, full while it
        plays, blinking while it waits, half bright while it only sits there."""
        velocity, channel = self.lights.get(state, self.lights["off"])
        if colour in self.colours and state in COLOURED:
            velocity = self.colours[colour]
        if state == "clip":
            darker, channel = IDLE.get(self.dim, (True, channel))
            if darker:
                velocity = DARKER.get(velocity, velocity)
        return velocity, channel

    def set_dim(self, level: str) -> None:
        """How bright a waiting clip is: "dark", "dim", "medium" or "bright"."""
        if level in IDLE and level != self.dim:
            self.dim = level
            self._relight()

    def set_step(self, step: str) -> None:
        """The arrows move a page ("page") or a column / row ("column")."""
        self.step = "column" if step == "column" else "page"

    def start_device(self) -> None:
        """Once it is connected, before the lights: e.g. a sysex for a mode."""

    # --- set up ------------------------------------------------------------------------

    def __init__(
        self,
        port_name: str | None = None,
        auto_start: bool = True,
        var=None,
        dock=None,
        mixer: bool | None = None,
        mix: Any = None,
        modes: list[str] | None = None,
    ):
        """`port_name`: part of the MIDI port's name (default: the class's `port`).
        `dock`: the IDE shows it docked (True) or in a window (False); None
        leaves it to the IDE. The columns not bound in code
        (`ctrl[3].bind(d1)`, `ctrl.strips(...)`) follow the text. `var`:
        makes a volume TimeVar (for tests). `modes`: what the device is
        there for, as the IDE's settings say (mapped.MODES; default the
        launcher and the mixer): the pads launch always, the faders follow
        the mode, and mix only if "mixer" is one. `mixer=False`: the faders
        mix nothing, they are free as `apf[1]` … (`free`, MIDI learn).
        `mix`: the mixer its faders move (default: the one the IDE's mixer
        view and every device share, jcmix.py)."""
        from . import mapped

        self.dock = dock
        chosen = set(modes) if modes is not None else {"launcher", "mixer"}
        if mixer is not None:
            chosen = (chosen | {"mixer"}) if mixer else (chosen - {"mixer"})
        self.modes = [m for m in mapped.MODES if m in chosen] or ["launcher"]
        self.mode = "launcher" if "launcher" in self.modes else self.modes[0]
        self.mixer = "mixer" in self.modes
        self._control_takeover: dict[tuple[str, int], Any] = {}  # (mode, fader)
        self._pages_shown: dict[str, tuple] = {}  # mode -> (player, page) its faders are
        if var is None:
            from .controls import StateVar as var
        self._var, self._mix_given = var, mix
        self._takeover: dict[int, Any] = {}  # column -> mapped.Takeover of its fader
        self.wanted = port_name or self.port
        self.port_open = ""
        self.connected = False
        self.held_shift = False
        self.soft = "stop"  # what the stop buttons do now (soft_keys)
        self.pan = False  # the faders pan the strips (the mode button "pan")
        self._pan_takeover: dict[int, Any] = {}  # column -> its pan's takeover
        self.buttons: dict = {}  # from the IDE: {"tracks": {column: [flags]}, "scenes": [rows]}
        self.lit_buttons: dict[tuple, int] = {}  # on the device
        self.offset = [0, 0]  # the first column and row the device shows (0-based)
        self.step = "page"  # its arrows move a page ("page") or a column / row ("column")
        self.master_level = FADER_UNITY
        # a strip per column of every page, for what is bound to it and for
        # starting and stopping; the volume is the shared mixer's (jcmix.py),
        # so the faders, the IDE's mixer view and other devices move the same
        self.width = self.columns * self.pages
        self.mix = [MixerStrip(i, START_VOLUME, var=var, controls=()) for i in range(self.width)]
        for strip in self.mix:
            strip.tag, strip.code = f"[{self.device}] column", "ctrl"
        self._free_at: list[float | None] = [None] * self.faders  # free faders' positions
        self._free: list | None = None  # their Controls, made on first use (apf[1] …)
        self._learn = None
        self.names: list[str] = [""] * self.width
        self.cells: dict[tuple[int, int], tuple[str, str]] = {}  # the whole grid's lights
        self.lit: dict[tuple[int, int], tuple[int, int]] = {}  # on the device
        self._out = None
        self._ending = False  # quitting: only darkness is sent
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._meaning = self._messages()
        cls = type(self)
        previous = cls.__dict__.get("_active")
        if previous is not None and previous is not self:
            previous.close()  # the line ran again: one reader per device
        cls._active = self
        show(self)
        _mixers.register(self)
        mapped.devices.add(self)  # it hears the pages of the player view and fixed controls
        if auto_start:
            self.start()

    def _messages(self) -> dict[tuple, tuple]:
        """{message: what it is}, from what the methods above say."""
        meaning: dict[tuple, tuple] = {}

        def add(message, what):
            if message is not None:
                meaning[(str(message[0]), int(message[1]))] = what

        for row in range(1, self.rows + 1):
            for column in range(1, self.columns + 1):
                add(self.pad(column, row), ("pad", column, row))
        for column in range(1, self.tracks + 1):
            add(self.track(column), ("track", column))
        for row in range(1, self.scenes + 1):
            add(self.scene(row), ("scene", row))
        for number in range(1, self.faders + 1):
            add(self.fader(number), ("fader", number))
        add(self.shift_button(), ("shift",))
        return meaning

    def __repr__(self):
        state = f"connected: {self.port_open}" if self.connected else "virtual (no device)"
        return f"<{type(self).__name__} {state}>"

    # --- what is where: the same on every controller ------------------------------------

    def __getitem__(self, number: int) -> Strip:
        if not 1 <= int(number) <= self.width:
            raise IndexError(f"{self.device} has columns 1-{self.width}")
        return Strip(self, int(number))

    def strips(self, *targets):
        """Columns 1, 2, … are these players or groups (None: leave one free);
        past the device's width they go on on the next page."""
        for number, target in enumerate(targets[: self.width], start=1):
            self._bind_strip(number, target)
        return self

    @property
    def levels(self) -> list[float]:
        """The faders as they stand for the page shown (the master last)."""
        if not self.mixer:
            return [float(v or 0.0) for v in self._free_at]
        strips = self.faders - (1 if self.master else 0)
        first = self.offset[0]
        shown = [float(s.vol.value) for s in self.shared.strips[first : first + strips]]
        return shown + ([self.master_level] if self.master else [])

    @property
    def shared(self) -> Any:
        """The mixer the faders move."""
        if self._mix_given is None:
            from .jcmix import shared

            self._mix_given = shared(self._var)
        return self._mix_given

    @property
    def free(self) -> Any:
        """The faders as free controls (without a mixer): `apf = apc.free`,
        `apf[2].hz(200, 5000)`, read like every control."""
        if self._free is None:
            from .controls import Control  # loads Renardo's TimeVar

            controls = [Control(self.free_name, i + 1) for i in range(self.faders)]
            for control, at in zip(controls, self._free_at, strict=True):
                if at is not None:
                    control._set(at)
            self._free = controls
        return _bank(self._free, self.free_name)

    @property
    def amps(self) -> list:
        """The columns' volumes (amplify), as TimeVars."""
        return [strip.amp for strip in self.shared.strips[: self.width]]

    @property
    def bound(self) -> dict[int, Any]:
        """{column: player or group} bound in code."""
        return {s.number: s.player for s in self.mix if s.by_code and s.player is not None}

    def mixer_strips(self) -> list:
        return self.mix

    def _bind_strip(self, number: int, target) -> None:
        strip = self.mix[number - 1]
        with self._lock:
            if target is None:
                strip.by_code = False
            else:
                strip.bind(target)
            self._feed_mix()

    def _feed_mix(self) -> None:
        """The shared mixer's strips are this device's columns, those bound
        in code included (the IDE sends the same with mixer_columns)."""
        if not self.mixer:
            return
        names = [n or name_of(s.player) for n, s in zip(self.names, self.mix, strict=True)]
        self.shared.set_columns(names, [s.player for s in self.mix])

    def decode(self, kind: str, number: int, value: int) -> tuple | None:
        """A MIDI message as ("pad", column, row, pressed), ("track", column,
        pressed), ("scene", row, pressed), ("shift", pressed) or ("fader", n,
        0..1); None for anything else. `kind`: "note_on", "note_off" or
        "control_change"; a note-on with velocity 0 is a release."""
        if kind == "control_change":
            what = self._meaning.get(("cc", number))
        elif kind in ("note_on", "note_off"):
            what = self._meaning.get(("note", number))
        else:
            return None
        if what is None:
            return None
        value = max(0, min(127, value))
        if what[0] == "fader":
            return (*what, value / 127)
        return (*what, kind != "note_off" and value > 0)

    # --- what the IDE sees and does ----------------------------------------------------

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "kind": "grid",
                "dock": self.dock,
                "device": self.device,
                "connected": self.connected,
                "port": self.port_open,
                "faders": [round(v, 3) for v in self.levels],
                "shift": self.held_shift,
                "columns": list(self.names),
                "offset": list(self.offset),
                "mixer": self.mixer,
                "mode": self.mode,
                "bound": {str(n): name_of(t) for n, t in sorted(self.bound.items())},
                "layout": {
                    "columns": self.columns,
                    "rows": self.rows,
                    "tracks": self.tracks,
                    "tracks_at": self.tracks_at,
                    "scenes": self.scenes,
                    "shift": self.shift_button() is not None,
                    "faders": self.faders,
                    "master": self.master,
                },
            }

    def press(self, name: str, pressed: bool = True) -> None:
        """A button by name, from the IDE's panel: "pad 3 2" (column, row),
        "track 3", "scene 2", "shift"."""
        parts = str(name).split()
        if parts[:1] == ["shift"]:
            self._handle(("shift", pressed))
        elif parts[:1] == ["pad"] and len(parts) == 3:
            self._handle(("pad", int(parts[1]), int(parts[2]), pressed))
        elif parts[:1] in (["track"], ["scene"]) and len(parts) == 2:
            self._handle((parts[0], int(parts[1]), pressed))

    def learn(self, func) -> None:
        """Calls `func(kind, number, code)` for the next free fader that is
        moved (only without a mixer: the others mix). None cancels."""
        with self._lock:
            self._learn = func if not self.mixer else None

    def set_control(self, kind: str, strip: int, norm: float) -> None:
        """A fader from the IDE's panel, 0..1."""
        if kind == "fader":
            self._handle(("fader", int(strip), float(norm)))

    def set_columns(self, names: list[str], players: list[Any] | None = None) -> None:
        """The launcher's columns (player names, "" for none) and, where the
        player exists, the player: its volume follows the column's fader."""
        width = self.width
        with self._lock:
            self.names = (list(names) + [""] * width)[:width]
            found = (list(players or []) + [None] * width)[:width]
            for strip, player in zip(self.mix, found, strict=True):
                if strip.by_code:
                    continue
                if player is None:
                    strip.player, strip.group = None, []
                elif strip.player is not player:
                    strip.bind(player, by_code=False)
            self._feed_mix()

    def set_lights(self, cells: dict) -> None:
        """{(column, row): (state, colour)} from the IDE; off for the rest.
        Sends only what changed to the device."""
        with self._lock:
            self.cells = {(int(c), int(r)): (str(s), str(k)) for (c, r), (s, k) in cells.items()}
        self._relight()

    def _relight(self) -> None:
        """The lights of the page shown; sends only what changed."""
        left, top = self.offset
        with self._lock:
            wanted = {
                (c - left, r - top): self.light(state, colour)
                for (c, r), (state, colour) in self.cells.items()
                if 0 < c - left <= self.columns and 0 < r - top <= self.rows
            }
        with self._lock:
            off = self.light("off")
            changed = {
                place: value
                for place in set(wanted) | set(self.lit)
                if (value := wanted.get(place, off)) != self.lit.get(place, off)
            }
            self.lit = wanted
        for (column, row), (velocity, channel) in changed.items():
            self._light_pad(column, row, velocity, channel)

    # --- inside ------------------------------------------------------------------------

    def _name(self) -> str:
        """Its name among the controllers (controllers.devices)."""
        return next((n for n, d in devices().items() if d is self), "")

    def _log(self, text: str) -> None:
        print(f"[{self.device}] {text}", flush=True)

    def _handle(self, event: tuple) -> None:
        try:
            kind = event[0]
            if kind == "shift":
                self.held_shift = bool(event[1])
                if not event[1]:  # shift + a button may have switched the device's own
                    self._resend()  # mode (the APC's note mode): back, its pads are dark
                    self.lit_buttons = {}
                    self._resend_later()  # the device may clear them a moment after
                self._light_buttons()  # with shift held: the modes chosen
            elif kind == "fader":
                self._fader(event[1], event[2])
            elif event[-1]:  # a press; releases do nothing
                if kind == "track" and self.held_shift and event[1] in self.page_buttons:
                    self.turn(self.page_buttons[event[1]])
                    return
                if kind == "track" and self.held_shift and event[1] in self.mode_buttons:
                    self.choose_mode(self.mode_buttons[event[1]])
                    return
                if kind == "scene" and self.held_shift and self._shift_scene(event[1]):
                    return
                left, top = self.offset
                if kind == "pad":
                    what = [event[1] + left, event[2] + top]
                else:
                    what = event[1] + (left if kind == "track" else top)
                press = {kind: what, "other": self.held_shift, "device": self._name()}
                if kind == "track" and not self.held_shift and self.soft_keys:
                    press["action"] = self.soft
                if _launch_hook is not None:
                    _launch_hook(press)
        except Exception as exc:  # the sound comes first
            self._log(f"{event}: {exc!r}")

    def _shift_scene(self, row: int) -> bool:
        """Shift and scene button `row`: a soft key, stop all, or the
        device's own (nothing here). False: the scene's own shift meaning."""
        if row in self.soft_keys:
            self.soft = self.soft_keys[row]
            self._log(f"stop buttons: {self.soft}")
            self._light_buttons()
            return True
        if row == self.stop_all:
            if _launch_hook is not None:
                _launch_hook({"stop_all": True, "device": self._name()})
            return True
        return row in self.device_keys

    def set_buttons(self, buttons: dict) -> None:
        """From the IDE: {"tracks": {column: ["playing", "muted", "solo",
        "focus", "armed"]}, "scenes": [rows that play]}, columns and rows of the whole grid."""
        with self._lock:
            self.buttons = dict(buttons or {})
        self._light_buttons()

    def _button_states(self) -> dict[tuple, int]:
        """{("track", n) or ("scene", n): 0 off, 1 on} as they should be now:
        with shift held the modes chosen, else what the soft key shows."""
        out: dict[tuple, int] = {}
        if self.held_shift:
            mode = "pan" if self.pan else self.mode
            if mode == "launcher" and mode not in self.mode_buttons.values():
                mode = "mixer"  # the launcher's faders mix
            for column in range(1, self.tracks + 1):
                out[("track", column)] = int(self.mode_buttons.get(column) == mode)
            for row in range(1, self.scenes + 1):
                out[("scene", row)] = int(self.soft_keys.get(row) == self.soft)
            return out
        flag = {"stop": "playing", "solo": "solo", "mute": "muted", "select": "focus",
                "arm": "armed"}  # fmt: skip
        tracks = {int(c): set(f) for c, f in (self.buttons.get("tracks") or {}).items()}
        left, top = self.offset
        for column in range(1, self.tracks + 1):
            out[("track", column)] = int(flag.get(self.soft, "") in tracks.get(left + column, ()))
        rows = {int(r) for r in self.buttons.get("scenes") or ()}
        for row in range(1, self.scenes + 1):
            out[("scene", row)] = int(top + row in rows)
        return out

    def _light_buttons(self) -> None:
        if not self.button_lights:
            return
        with self._lock:
            wanted = self._button_states()
            changed = {k: v for k, v in wanted.items() if self.lit_buttons.get(k) != v}
            self.lit_buttons.update(changed)
        for (kind, number), value in changed.items():
            message = self.track(number) if kind == "track" else self.scene(number)
            if message is not None and message[0] == "note":
                self._send("note_on", 0, int(message[1]), value)

    # --- modes: what the faders do -------------------------------------------------

    def choose_mode(self, mode: str) -> None:
        """A mode button: the faders' mode, and the IDE shows its view.
        "pan": the mixer's, its faders on the strips' pan."""
        from . import mapped

        pan = mode == "pan"
        if pan:
            mode = "mixer"
        if mode not in self.modes:
            self._log(f"{mode}: not one of its modes ({' + '.join(self.modes)})")
            return
        with self._lock:
            self.mode, self.pan = mode, pan
        self._log("pan" if pan else mode)
        mapped.emit("nav", device=self._name(), action="mode", mode=mode, column="")
        self._light_buttons()

    def tell_mode(self) -> None:
        """The IDE learns the device's mode ("" when it is not connected)."""
        from . import mapped

        mode = self.mode if self.connected else ""
        mapped.emit("nav", device=self._name(), action="device", mode=mode, column="")

    def set_mode(self, mode: str) -> None:
        """Into `mode`, if it is one of the device's (not from the IDE's views)."""
        if mode in self.modes:
            with self._lock:
                self.mode = mode

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        """Where the faders stand in the player view or the fixed controls,
        for soft takeover: {"fader": [units or None], …}, slot 1 first."""
        from .mapped import Takeover

        with self._lock:
            fresh = self._pages_shown.get(mode) != (player, page)  # another player or page
            self._pages_shown[mode] = (player, page)
            for slot, unit in enumerate((values.get("fader") or [])[: self.columns], start=1):
                control = self._control_takeover.setdefault((mode, slot), Takeover())
                control.aim(None if unit is None else float(unit), fresh)

    def _control_fader(self, mode: str, number: int, value: float) -> None:
        """A fader in the mode *instrument* or *fixed*: as the fader row of
        that view, the IDE writes it into the code."""
        from . import mapped
        from .mapped import Takeover

        control = self._control_takeover.setdefault((mode, number), Takeover())
        if not control.move(value):
            return
        if control.just_caught:
            mapped.pickup(mode, "fader", number, self._name())
        mapped.emit(
            "instrument", device=self._name(), mode=mode, control="fader", slot=number, value=value
        )

    def _fader(self, number: int, value: float) -> None:
        if not 1 <= number <= self.faders:
            return
        value = max(0.0, min(1.0, value))
        last = self.master and number == self.faders
        if self.mode in ("player", "controls") and not last and number <= self.columns:
            with self._lock:
                self._control_fader(self.mode, number, value)
            return
        with self._lock:
            if not self.mixer:  # a free fader: learn it, or drive what it maps
                func, self._learn = self._learn, None
                if func is not None:
                    try:
                        func("fader", number, f"{self.free_name}[{number}]")
                    except Exception as exc:
                        print(f"[{self.device}] error in learn: {exc!r}", flush=True)
                    return
                self._free_at[number - 1] = value
                if self._free is not None:
                    self._free[number - 1]._set(value)
                return
            strips = self.faders - (1 if self.master else 0)
            if self.master and number == self.faders and self.pan:  # the master's pan
                if self._master_pan_caught(value):
                    self.shared.pan_master(value * 2 - 1)
            elif self.master and number == self.faders:  # all columns, every page
                self.master_level = value
                self.shared.master(value)
            elif number <= strips and self.pan:
                column = self.offset[0] + number - 1
                if self._pan_caught(column, value):
                    self.shared.set(column, "pan", value * 2 - 1)
            elif number <= strips:
                column = self.offset[0] + number - 1
                strips = self.shared.strips
                if column < len(strips) and strips[column].player is None:
                    strips[column].vol.value = value  # no player yet: just its place
                elif self._caught(column, value):
                    self.shared.set(column, "vol", value)

    def _caught(self, column: int, value: float) -> bool:
        """Soft takeover against the strip's volume now (the mixer view or
        another device may have moved it); a catch lights up on screen."""
        from .mapped import Takeover, pickup

        control = self._takeover.setdefault(column, Takeover())
        strips = self.shared.strips
        # a strip nobody has moved yet: the fader's place is the truth, at once
        live = column < len(strips) and getattr(strips[column], "live", True)
        control.aim(float(strips[column].vol.value) if live else None)
        if not control.move(value):
            return False
        if control.just_caught:
            pickup("mixer", "fader", column + 1, self._name())
        return True

    def _master_pan_caught(self, value: float) -> bool:
        """Soft takeover against the master's pan (-1 … 1 as 0 … 1)."""
        from .mapped import Takeover

        control = self.__dict__.setdefault("_master_pan_takeover", Takeover())
        control.aim((float(getattr(self.shared, "master_pan", 0.0)) + 1) / 2)
        return control.move(value)

    def _pan_caught(self, column: int, value: float) -> bool:
        """Soft takeover against the strip's pan (-1 … 1 as 0 … 1)."""
        from .mapped import Takeover, pickup

        control = self._pan_takeover.setdefault(column, Takeover())
        strips = self.shared.strips
        if column >= len(strips) or strips[column].player is None:
            return False
        control.aim((float(strips[column].pan.value) + 1) / 2)
        if not control.move(value):
            return False
        if control.just_caught:
            pickup("mixer", "pan", column + 1, self._name())
        return True

    def turn(self, direction: str) -> None:
        """Another page: "left", "right" (8 columns), "up", "down" (8 rows),
        as far as the grid has something there."""
        with self._lock:
            used = [i + 1 for i, name in enumerate(self.names) if name]
            used += [c for c, _r in self.cells]
            rows = [r for _c, r in self.cells]
            last = (
                min(self.pages, -(-max(used, default=1) // self.columns)) - 1,
                min(self.pages, -(-max(rows, default=1) // self.rows)) - 1,
            )
            axis, step = {"left": (0, -1), "right": (0, 1), "up": (1, -1), "down": (1, 1)}[
                direction
            ]
            size = (self.columns, self.rows)[axis]
            if self.step == "column":  # one column or row, until the last is on the device
                most = (max(used, default=1), max(rows, default=1))[axis] - size
                at = max(0, min(most, self.offset[axis] + step))
            else:
                at = max(0, min(last[axis], self.offset[axis] // size + step)) * size
            if at == self.offset[axis]:
                return
            self.offset[axis] = at
        self._relight()
        self._light_buttons()
        what = "columns" if axis == 0 else "rows"
        self._log(f"{what} {at + 1}-{at + size}")

    # --- the device ----------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(stop,), daemon=True)
        self._thread.start()

    def _run(self, stop: threading.Event) -> None:
        """Find the port, read it until it is gone, repeat. Never ends on an error."""
        try:
            import mido
        except ImportError:
            self._log("no mido: virtual only")
            return
        reported = False
        while not stop.is_set():
            try:
                port = find_port(mido.get_input_names(), self.wanted)
            except Exception:
                port = None
            if not port:
                if not reported:
                    self._log("no device: virtual (F6 shows it)")
                    reported = True
                stop.wait(2.0)
                continue
            reported = False
            try:
                out_name = find_port(mido.get_output_names(), self.wanted)
                with mido.open_input(port, callback=self._message):
                    self._out = mido.open_output(out_name) if out_name else None
                    self.connected, self.port_open = True, port
                    self.start_device()
                    self._blank()
                    self._resend()
                    self._light_buttons()
                    self._log(f"connected: {port}")
                    self.tell_mode()
                    while not stop.wait(2.0):
                        if port not in mido.get_input_names():
                            self._log("disconnected")
                            break
            except Exception as exc:
                self._log(f"MIDI port error: {exc}")
                stop.wait(2.0)
            finally:
                was, self.connected, self.port_open = self.connected, False, ""
                if was:
                    self.tell_mode()
                out, self._out = self._out, None
                try:
                    if out is not None:
                        out.close()
                except Exception as exc:  # a device pulled out: go on looking for it
                    self._log(f"closing its output: {exc!r}")

    def _message(self, msg) -> None:
        try:
            if msg.type == "sysex":
                self._sysex(tuple(msg.data))
                return
            if self.channel is not None and getattr(msg, "channel", self.channel) != self.channel:
                return  # e.g. the APC's own drum mode (channel 10): no clips
            if msg.type == "control_change":
                number, value = msg.control, msg.value
            else:
                number, value = getattr(msg, "note", -1), getattr(msg, "velocity", 0)
            event = self.decode(msg.type, number, value)
            if event is not None:
                self._handle(event)
        except Exception as exc:
            self._log(f"{msg}: {exc!r}")

    def _sysex(self, data: tuple) -> None:
        """The device's own mode changed (drum, note …): out of its clip mode
        it shows none of our lights; back in it, all of them again. Trying to
        send it back to clip mode at once, with the same message."""
        prefix = tuple(self.mode_sysex)
        if not prefix or data[: len(prefix)] != prefix or len(data) <= len(prefix):
            self._log(f"sysex {' '.join(f'{b:02X}' for b in data)}")
            return
        mode = data[-1]
        name = self.own_modes.get(mode, str(mode))
        if mode == 0:
            self._log(f"{name}: lights again")
            self._resend()
            with self._lock:
                self.lit_buttons = {}
            self._light_buttons()
            return
        if mode in self.leave_modes:
            self._log(f"its own {name} mode: back")
            self._send_sysex((*data[:-1], 0))
        else:
            self._log(f"its own {name} mode: shift and the same key go back")

    def _send_sysex(self, data: tuple) -> None:
        out = self._out
        if out is None:
            return
        try:
            import mido

            out.send(mido.Message("sysex", data=list(data)))
        except Exception as exc:
            self._log(f"sysex: {exc!r}")

    def _light_pad(self, column: int, row: int, velocity: int, channel: int) -> None:
        message = self.pad(column, row)
        if message is None:
            return
        kind = "control_change" if message[0] == "cc" else "note_on"
        self._send(kind, channel, int(message[1]), velocity)

    def _send(self, kind: str, channel: int, number: int, value: int) -> None:
        """A note-on or control change to the device, if it is there."""
        out = self._out
        if out is None or (self._ending and value):
            return
        try:
            import mido

            if kind == "control_change":
                message = mido.Message(kind, channel=channel, control=number, value=value)
            else:
                message = mido.Message(kind, channel=channel, note=number, velocity=value)
            out.send(message)
        except Exception as exc:
            self._log(f"lights: {exc!r}")

    def sysex(self, *data: int) -> None:
        """A system exclusive message (without F0 and F7), e.g. for a mode."""
        out = self._out
        if out is None:
            return
        try:
            import mido

            out.send(mido.Message("sysex", data=list(data)))
        except Exception as exc:
            self._log(f"sysex: {exc!r}")

    def _blank(self) -> None:
        """Every pad and button dark: what an earlier session left lit goes
        (the device keeps its lights while the program is gone)."""
        for row in range(1, self.rows + 1):
            for column in range(1, self.columns + 1):
                self._light_pad(column, row, 0, 0)
        buttons = [self.track(n) for n in range(1, self.tracks + 1)]
        buttons += [self.scene(n) for n in range(1, self.scenes + 1)]
        for message in buttons:
            if message is not None:
                kind = "control_change" if message[0] == "cc" else "note_on"
                self._send(kind, 0, int(message[1]), 0)
        with self._lock:
            self.lit_buttons = {}

    def lights_out(self) -> None:
        """JamCoder quits: every light off, and none goes on again."""
        self._ending = True
        self._blank()

    def _resend(self) -> None:
        """All lights again, to a device that was just plugged in."""
        for (column, row), (velocity, channel) in dict(self.lit).items():
            self._light_pad(column, row, velocity, channel)

    RESEND_AFTER = 0.5  # seconds: the APC clears its pads as it leaves drum or note mode

    def _resend_later(self) -> None:
        """Pads and buttons once more, a moment after shift is let go."""

        def again() -> None:
            try:
                if self.held_shift:
                    return
                self._resend()
                with self._lock:
                    self.lit_buttons = {}
                self._light_buttons()
            except Exception as exc:  # the lights only
                print(f"[{self.device}] lights: {exc!r}", flush=True)

        timer = threading.Timer(self.RESEND_AFTER, again)
        timer.daemon = True
        timer.start()

    def close(self) -> None:
        from . import mapped

        mapped.devices.discard(self)
        mixer._mixers.discard(self)
        hide(self)
        if type(self).__dict__.get("_active") is self:
            type(self)._active = None
        self._stop.set()

    stop = close


def _bank(items: list, name: str) -> Any:
    from .controls import _Bank

    return _Bank(items, name)
