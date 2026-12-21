"""A MIDI device described by a device file (runs in the Renardo process).

device_files.mapping() turns the file into a mapping: which MIDI number is
which logical control, nothing more:

    {"device": "nanoKONTROL2", "port": "nanoKONTROL2",
     "player": {"fader": [0, …], "knob": [16, …]},
     "mixer": {"fader": […], "pan": […], "start": […], "mute": […],
               "start_at_bar": […], "solo": […]},
     "focus": {"start": 32, "mute": 48, "start_at_bar": 64},
     "nav": {"mode": 46, "track_prev": 58, "track_next": 59,
             "page_prev": 61, "page_next": 62},
     "lights": "cc"}

All numbers are control changes. The device has the modes the IDE's
settings give it (`modes_of`), its mode button goes round them in this
order: *mixer* (its controls are the shared mixer's strips, jcmix.py, in
banks as wide as the file's `columns`), *instrument* (the player view's: an
`instrument` event to the IDE, which writes into the code as the mouse
does), *fixed* (the fixed controls, `jcctl`: the same event, mode "controls")
and *launcher* (the IDE shows the launcher; the controls mix, if *mixer* is
one of its modes).
`nav` buttons switch the mode, page the players or banks and the
parameters; `focus` buttons are the focused player's, in instrument mode.
Soft takeover: after a page or a player changes, a control acts only once
it has come to the value it stands for. Never raises into Renardo.
"""

from __future__ import annotations

import math
import threading
import time
import weakref
from pathlib import Path
from typing import Any

from .. import userdirs
from . import find_port

DEVICES = Path(__file__).resolve().parent / "devices"  # device files (device_files.py)
BANK = 8  # columns of a device whose file does not say
CATCH = 0.04  # how near a control must come to its value to take it over
KEEP = 0.15  # a value this near the control (rounded to whole steps) keeps it caught
# a control moved this recently stays caught when the same page comes back:
# what comes is the IDE's echo of its own moves, late when it moves fast
ECHO_SECONDS = 0.6
LIGHTS_SECONDS = 0.1
MODES = ("mixer", "player", "controls", "launcher")  # the order a mode button goes round

_hook: Any = None  # the agent's way to the IDE: hook({"event": …, …})
_states: Any = None  # () -> {player: {"muted": …, "solo": …}}
devices: weakref.WeakSet = weakref.WeakSet()  # the ones running


def set_hook(hook: Any) -> None:
    global _hook
    _hook = hook


def pickup(mode: str, control: str, slot: int, device: str) -> None:
    """A control caught its value: the IDE lights it up (any device)."""
    if _hook is not None:
        _hook({"event": "pickup", "device": device, "mode": mode, "control": control, "slot": slot})


def modes_of(role: str) -> list[str]:
    """The modes of a role as the settings store it ("Mixer + Controls"), in MODES order."""
    parts = {part.strip() for part in str(role or "").lower().split("+")}
    return [mode for mode in MODES if mode in parts]


def emit(event: str, **fields: Any) -> None:
    """To the IDE (any device)."""
    if _hook is not None:
        _hook({"event": event, **fields})


def _keyboard_records() -> bool:
    try:
        from . import active_keyboard

        keyboard = active_keyboard()
        return keyboard is not None and getattr(keyboard, "_rec", None) is not None
    except Exception:  # no light is better than a broken device
        return False


def set_states(states: Any) -> None:
    global _states
    _states = states


def user_devices() -> Path:
    return userdirs.jamcoder_folder() / "devices"


def mapping_for(port: str, folders: list[Path] | None = None) -> dict | None:
    """The mapping of the device file whose `port` is part of the port's
    name (your own first, then ours), or None."""
    from . import device_files

    folders = [user_devices(), DEVICES] if folders is None else folders
    try:
        spec = device_files.find(port, folders, lambda text: print(f"[devices] {text}", flush=True))
    except Exception as exc:  # a device less, never in the way
        print(f"[devices] {exc!r}", flush=True)
        return None
    if spec is None or "controls" not in spec:
        return None
    return device_files.mapping(spec)  # only controls: free, jcmidi.cc(n) and learning


def meanings(mapping: dict) -> dict[str, dict[int, tuple[str, int]]]:
    """Per mode ("player", "mixer") and for both ("nav"): {cc: (what,
    index)}; index is 1-based in a group, 0 for a single button."""
    out: dict[str, dict[int, tuple[str, int]]] = {"player": {}, "mixer": {}, "nav": {}}
    for mode in ("player", "mixer"):
        for what, numbers in (mapping.get(mode) or {}).items():
            for index, number in enumerate(numbers or [], start=1):
                out[mode][int(number)] = (str(what), index)
    for what, number in (mapping.get("focus") or {}).items():
        out["player"].setdefault(int(number), ("focus_" + str(what), 0))
    for what, number in (mapping.get("nav") or {}).items():
        out["nav"][int(number)] = (str(what), 0)
    return out


class Takeover:
    """Soft takeover for one control: it acts once it has reached (or crossed)
    the value it stands for; with no such value, at once."""

    def __init__(self) -> None:
        self.target: float | None = None
        self.caught = True
        self.just_caught = False  # the last move took the value over
        self.last: float | None = None  # where the control was last
        self.moved_at = -math.inf  # time.monotonic() of its last move

    def aim(self, target: float | None, fresh: bool = True) -> None:
        """The value this control stands for now (another page or player).
        Near where the control is (a value rounded to its steps), it keeps it.
        Not `fresh` (the same page again): a control moved just now keeps
        it, too (the value is the echo of its own moves)."""
        if not fresh and self.caught and time.monotonic() - self.moved_at < ECHO_SECONDS:
            return
        self.caught = target is None or (self.caught and not self._jumps(target))
        self.target = target

    def _jumps(self, target: float) -> bool:
        """Far from the old value and from where the control stands."""
        moved = self.target is None or abs(target - self.target) > CATCH
        return moved and (self.last is None or abs(target - self.last) > KEEP)

    def move(self, unit: float) -> bool:
        """The control moved to `unit`: does it act?"""
        last, self.last = self.last, unit
        self.moved_at = time.monotonic()
        self.just_caught = False
        if not self.caught and self.target is not None:
            near = abs(unit - self.target) <= CATCH
            crossed = last is not None and (last - self.target) * (unit - self.target) <= 0
            self.caught = self.just_caught = near or crossed
        if self.caught:
            self.target = unit
        return self.caught


class MappedDevice:
    """A device for its modes: the role "Mixer + Player + Controls" or any part of it."""

    def __init__(
        self,
        port_name: str,
        mapping: dict,
        role: str = "Mixer + Player",
        mix: Any = None,
        auto_start: bool = True,
    ) -> None:
        self.name = str(mapping.get("device") or port_name)
        self.wanted = port_name
        self.mapping = mapping
        self.columns = max(1, int(mapping.get("columns") or BANK))  # a bank, a page
        self.meaning = meanings(mapping)
        # no modes: a device set to *MIDI*, its controls only for jcmidi
        self.modes = modes_of(role)
        self.mode = "player" if "player" in self.modes else (self.modes or [""])[0]
        self.first = 0  # the first strip its mixer controls reach (0-based)
        self.mixer_step = "page"  # its bank buttons move a bank ("page") or a strip ("column")
        self.mix = mix  # jcmix.Mix (the runtime's), for the mixer mode
        self.focus = ""  # the player the IDE shows, from instrument_page
        self.takeover: dict[tuple[str, str, int], Takeover] = {}
        self._pages: dict[str, tuple] = {}  # mode -> (player, page) its controls stand for
        self.lit: dict[int, bool] = {}
        self.connected = False
        self.port = ""  # the MIDI port it reads, once found
        self._out = None
        self._ending = False  # quitting: only darkness is sent
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._learn: Any = None  # MIDI learn: answers the next control moved
        self._channels: dict[int, set[int]] = {}  # CC number -> the channels it came on
        devices.add(self)
        if auto_start:
            self.start()

    def _log(self, text: str) -> None:
        print(f"[{self.name}] {text}", flush=True)

    def emit(self, event: str, **fields: Any) -> None:
        if _hook is not None:
            _hook({"event": event, "device": self.name, **fields})

    def _control(self, mode: str, what: str, index: int) -> Takeover:
        return self.takeover.setdefault((mode, what, index), Takeover())

    # --- from the IDE --------------------------------------------------------------------

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        """What the controls of `mode` ("player", "controls") stand for now:
        {"fader": [8 units or None], "knob": [...]}, slot 1 first; `player`
        the one the player view shows."""
        with self._lock:
            if mode == "player":
                self.focus = str(player or "")
            fresh = self._pages.get(mode) != (player, page)  # another player or page
            self._pages[mode] = (player, page)
            for what in ("fader", "knob"):
                for index, unit in enumerate((values.get(what) or [])[: self.columns], start=1):
                    self._control(mode, what, index).aim(
                        None if unit is None else float(unit), fresh
                    )

    @property
    def bank(self) -> int:
        """The bank its first strip lies in (0-based)."""
        return self.first // self.columns

    def set_steps(self, steps: dict) -> None:
        """What its bank buttons move in the mixer: a bank or a strip."""
        self.mixer_step = "column" if steps.get("mixer") == "column" else "page"

    def acts(self) -> str | None:
        """What the controls do in the mode now: "mixer", "player",
        "controls", or None (the launcher without the mixer)."""
        if self.mode == "launcher":
            return "mixer" if "mixer" in self.modes else None
        return self.mode or None

    def set_mode(self, mode: str) -> None:
        """Into `mode`, if it is one of the device's, as its mode button would
        go, but without a word to the IDE. The IDE's views never call it: the
        screen does not move the device (only the device the screen)."""
        if mode not in self.modes:
            return
        with self._lock:
            changed = mode != self.mode
            if changed:
                self._take(mode)
        self._tell_width()
        if changed:
            self._relight()

    def _take(self, mode: str) -> None:
        self.mode = mode
        self._log(mode)
        if self.acts() == "mixer":
            self._aim_mixer()

    def _tell_width(self) -> None:
        if self.acts() == "mixer":
            self.emit_bank()  # the IDE learns how wide this device's banks are
        else:
            self.emit_width()  # … and its pages in the player view

    # --- input ---------------------------------------------------------------------------

    def handle(self, number: int, value: int, channel: int = 1) -> None:
        """A control change from the device (`channel` 1-16)."""
        unit = max(0.0, min(1.0, value / 127.0))
        with self._lock:
            nav = self.meaning["nav"].get(number)
            if nav is not None:
                if value > 0:
                    self._nav(nav[0])
                return
            if self._learned(number, unit, channel):
                return
            acts = self.acts()
            if acts is None:
                return
            found = self.meaning["mixer" if acts == "mixer" else "player"].get(number)
            if found is None:
                return
            what, index = found
            if acts == "mixer":
                self._mixer(what, index, unit, value > 0)
            elif acts == "controls":
                self._fixed(what, index, unit)
            else:
                self._instrument(what, index, unit, value > 0)

    def _nav(self, what: str) -> None:
        if what == "mode":
            if len(self.modes) > 1:
                at = self.modes.index(self.mode) if self.mode in self.modes else -1
                self._take(self.modes[(at + 1) % len(self.modes)])
            self.emit("nav", action="mode", mode=self.mode, column="")
            self._tell_width()
        elif self.acts() == "mixer" and what in ("track_prev", "track_next"):
            self._turn_bank(-1 if what == "track_prev" else 1)
        else:
            self.emit("nav", action=what, mode=self.mode, column="")

    def _turn_bank(self, step: int) -> None:
        strips = len(getattr(self.mix, "strips", ())) or self.columns
        if self.mixer_step == "column":  # a strip, until the last is on the device
            self.first = max(0, min(strips - self.columns, self.first + step))
        else:
            banks = max(1, strips // self.columns)
            self.first = (self.first // self.columns + step) % banks * self.columns
        for key, control in self.takeover.items():
            if key[0] == "mixer":
                control.aim(None)  # forget the last bank's values …
        self._aim_mixer()  # … and catch this bank's first
        self.emit_bank()
        self._log(f"strips {self.first + 1}-{self.first + self.columns}")

    def tell_mode(self) -> None:
        """The IDE learns the device's mode ("" when it is not connected)."""
        mode = self.mode if self.connected else ""
        self.emit("nav", action="device", mode=mode, column="")

    def emit_width(self) -> None:
        """The player view makes its pages `width` columns wide (place 1 the strip)."""
        self.emit("nav", action="width", mode=self.mode, column="", width=self.columns)

    def emit_bank(self) -> None:
        """The IDE frames the strips the device reaches: from `column` (0-based), `width` wide."""
        self.emit("nav", action="bank", mode=self.mode, column=str(self.first), width=self.columns)

    def _aim_mixer(self) -> None:
        """The mixer controls stand for the strips of the bank."""
        if self.mix is None:
            return
        for column in self.mix.snapshot():
            index = column["strip"] - self.first
            if 1 <= index <= self.columns:
                self._control("mixer", "fader", index).aim(float(column["vol"]))
                self._control("mixer", "pan", index).aim((float(column["pan"]) + 1) / 2)

    def _instrument(self, what: str, index: int, unit: float, pressed: bool) -> None:
        if what.startswith("focus_"):
            if pressed and self.focus:
                self.emit("nav", action=what[len("focus_") :], mode=self.mode, column=self.focus)
            return
        control = self._control("player", what, index)
        if what in ("fader", "knob") and control.move(unit):
            if control.just_caught:  # the screen lets the control light up
                self.emit("pickup", mode="player", control=what, slot=index)
            self.emit("instrument", mode="player", control=what, slot=index, value=unit)

    def _fixed(self, what: str, index: int, unit: float) -> None:
        """A knob or fader of the fixed controls: the IDE writes it into its
        player's line; the focus buttons do nothing here."""
        control = self._control("controls", what, index)
        if what in ("fader", "knob") and control.move(unit):
            if control.just_caught:
                self.emit("pickup", mode="controls", control=what, slot=index)
            self.emit("instrument", mode="controls", control=what, slot=index, value=unit)

    def _mixer(self, what: str, index: int, unit: float, pressed: bool) -> None:
        if self.mix is None:
            return
        strip = self.first + index - 1
        if what in ("fader", "pan"):
            control = self._control("mixer", what, index)
            if not control.move(unit):
                return
            if control.just_caught:
                self.emit("pickup", mode="mixer", control=what, slot=strip + 1)
            if what == "fader":
                self.mix.set(strip, "vol", unit)
            else:
                self.mix.set(strip, "pan", unit * 2 - 1)
        elif pressed and what in ("start", "start_at_bar"):
            self.mix.press(strip, "S" if what == "start" else "R")
        elif pressed and what in ("mute", "solo"):
            names = self.mix.names
            if 0 <= strip < len(names) and names[strip]:
                self.emit("nav", action=what, mode=self.mode, column=names[strip])

    # --- lights ----------------------------------------------------------------------------

    def wanted_lights(self) -> dict[int, bool]:
        """{cc: on} for the buttons that can light: the mode button in
        instrument mode; start, mute (and solo) of the strips or the focus."""
        on: dict[int, bool] = {}
        states = _states() if _states is not None else {}
        nav = self.mapping.get("nav") or {}
        if "mode" in nav:  # lit away from the mixer
            on[int(nav["mode"])] = self.acts() in ("player", "controls")
        if "record" in nav:  # lit while the keyboard records (or counts in)
            on[int(nav["record"])] = _keyboard_records()
        if self.acts() == "mixer" and self.mix is not None:
            group = self.mapping.get("mixer") or {}
            columns = {c["strip"]: c for c in self.mix.snapshot()}
            for index in range(1, self.columns + 1):
                column = columns.get(self.first + index) or {}
                player = states.get((column.get("players") or [""])[0], {})
                light = {
                    "start": bool(column.get("playing")),
                    "start_at_bar": bool(column.get("pending") or column.get("stopping")),
                    "mute": bool(player.get("muted")),
                    "solo": bool(player.get("solo")),
                }
                for what, lit in light.items():
                    numbers = group.get(what) or []
                    if index <= len(numbers):
                        on[int(numbers[index - 1])] = lit
        elif self.mode == "player":
            focus = self.mapping.get("focus") or {}
            player = states.get(self.focus)
            light = {
                "start": player is not None,
                "start_at_bar": bool(player and player.get("stopping")),
                "mute": bool(player and player.get("muted")),
            }
            for what, number in focus.items():
                on[int(number)] = light.get(what, False)
        return on

    def tick(self) -> None:
        """Every LIGHTS_SECONDS: the mixer controls follow what the strips are
        now (moved in the view or by another device: catch them again), and
        the lights."""
        with self._lock:
            if self.acts() == "mixer":
                self._aim_mixer()
        self._relight()

    def _relight(self) -> None:
        if self.mapping.get("lights") != "cc" or self._out is None:
            return
        try:
            wanted = self.wanted_lights()
        except Exception as exc:  # the lights must not stop the device
            self._log(f"lights: {exc!r}")
            return
        for number, on in wanted.items():
            if self.lit.get(number) != on:
                self.lit[number] = on
                self._send(number, 127 if on else 0)

    def lights_out(self) -> None:
        """JamCoder quits: every light off, and none goes on again."""
        self._ending = True
        for number in list(self.lit):
            self._send(number, 0)

    def _send(self, number: int, value: int) -> None:
        out = self._out
        if out is None or (self._ending and value):
            return
        try:
            import mido

            out.send(mido.Message("control_change", control=number, value=value))
        except Exception as exc:
            self._log(f"lights: {exc!r}")

    # --- the device ------------------------------------------------------------------------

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
            self._log("no mido")
            return
        while not stop.is_set():
            try:
                port = find_port(mido.get_input_names(), self.wanted)
            except Exception:
                port = None
            if not port:
                stop.wait(2.0)
                continue
            try:
                out_name = find_port(mido.get_output_names(), self.wanted)
                with mido.open_input(port, callback=self._message):
                    self._out = mido.open_output(out_name) if out_name else None
                    self.connected, self.lit, self.port = True, {}, port
                    self._log(f"connected: {port} ({' + '.join(self.modes)})")
                    self.tell_mode()
                    while not stop.wait(LIGHTS_SECONDS):
                        self.tick()
                        if port not in mido.get_input_names():
                            self._log("disconnected")
                            break
            except Exception as exc:
                self._log(f"MIDI port error: {exc}")
                stop.wait(2.0)
            finally:
                was, self.connected = self.connected, False
                if was:
                    self.tell_mode()
                out, self._out = self._out, None
                try:
                    if out is not None:
                        out.close()
                except Exception as exc:  # a device pulled out: go on looking for it
                    self._log(f"closing its output: {exc!r}")

    def learn(self, func) -> None:
        """Calls `func(kind, number, code)` for the next control moved that
        is no navigation button ("cc", 21, "jcmidi.cc(21)"): as plain as it
        can be and still name this control alone. The device's name when
        another device runs too; the channel when it is not 1 or this
        number came on several. None cancels."""
        self._learn = func

    def _learned(self, number: int, unit: float, channel: int = 1) -> bool:
        """Learning, or a control learned in code: the automatic mapping
        leaves it alone (True)."""
        from .jcmidi import code_for, jcmidi

        seen = self._channels.setdefault(number, set())
        seen.add(channel)
        func, self._learn = self._learn, None
        if func is not None:  # learning must not change the sound
            others = [d for d in list(devices) if d is not self]
            ch = channel if channel != 1 or len(seen) > 1 else 0
            try:
                func("cc", number, code_for(number, self.name if others else "", ch))
            except Exception as exc:
                self._log(f"learn: {exc!r}")
            return True
        return jcmidi.feed(number, unit, (self.name, self.wanted, self.port), channel)

    def _message(self, msg) -> None:
        try:
            channel = int(getattr(msg, "channel", 0)) + 1
            if msg.type == "control_change":
                self.handle(msg.control, msg.value, channel)
            elif msg.type in ("note_on", "note_off"):
                down = msg.type == "note_on" and msg.velocity > 0
                self.handle_note(msg.note, down, channel)
        except Exception as exc:
            self._log(f"{msg}: {exc!r}")

    def handle_note(self, number: int, down: bool, channel: int = 1) -> None:
        """A note from the device: for MIDI learn and `jcmidi.note(n)`
        (the device file's rows read CCs)."""
        from .jcmidi import code_for, jcmidi

        if down and self._learn is not None:
            func, self._learn = self._learn, None
            others = [d for d in list(devices) if d is not self]
            try:
                func("note", number, code_for(number, self.name if others else "",
                                              0 if channel == 1 else channel, "note"))  # fmt: skip
            except Exception as exc:
                self._log(f"learn: {exc!r}")
            return
        jcmidi.feed_note(number, down, (self.name, self.wanted, self.port), channel)

    def close(self) -> None:
        devices.discard(self)
        self._stop.set()

    stop = close
