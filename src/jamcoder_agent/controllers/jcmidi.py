"""`jcmidi`: controls of any device, by their CC or note number.

    b1 >> bass([0, 2], lpf=jcmidi.cc(21).hz(200, 8000))          # any device
    b1 >> bass([0, 2], lpf=jcmidi.cc(21, "nano").hz(200, 8000))  # only that one
    b1 >> bass([0, 2], lpf=jcmidi.cc(21, ch=2).hz(200, 8000))    # MIDI channel 2
    jcmidi.note(36).press(lambda: d1.stop())                       # a pad
    jcmidi.cc(42).mute(d2)                                         # a button

MIDI learn (Ctrl+L, or *learn* on a control of the player view) writes this
for a device set to *device* or *MIDI* in the settings (mapped.py); it names
the device when more than one runs. `device` is part of the device's name
or of its MIDI port, as in the settings; case does not count. Without it
every device that sends the number moves the control. A learned control is
held by its parameter whatever mode or focus the device is in: learning
overrides the automatic mapping. Its readings are those of every control
(`.f()`, `.hz()`, `.i()`, `.pan()`, ...), and a button or pad does
something when pressed (`.press`, `.release`, `.toggle`, `.mute`, `.solo`,
`.start`, `.stop`, see controls.Control).

A note is 1 while its key or pad is down, 0 when it is let go; a CC counts
as pressed from the middle of its range.

`jcmidi.learn()` names in the log whatever is moved for a while: CC or
note, channel and device.

The name is longer than two characters: Renardo makes a player of every
two-letter name, and this one must not hide one.

Stdlib only; Renardo's TimeVar is imported when a control is first used.
"""

from __future__ import annotations

import threading
import time
from typing import Any

KINDS = ("cc", "note")
LEARN_SECONDS = 30.0
# (kind, number, device in lower case or "", channel 1-16 or 0)
Key = tuple[str, int, str, int]


def _matches(key: Key, kind: str, number: int, names: tuple[str, ...], channel: int) -> bool:
    wanted_kind, wanted, device, ch = key
    if wanted_kind != kind or wanted != number or (ch and ch != channel):
        return False
    return not device or any(device in name.lower() for name in names)


def code_for(number: int, device: str = "", channel: int = 0, kind: str = "cc") -> str:
    """How live code names this control: jcmidi.cc(21), jcmidi.note(36, "nano")."""
    args = [str(int(number))]
    if device:
        args.append(repr(str(device)).replace("'", '"'))
    if channel:
        args.append(f"ch={int(channel)}")
    return f"jcmidi.{kind}({', '.join(args)})"


class Learned:
    """The controls named in code, by kind, number, device and channel."""

    def __init__(self) -> None:
        self._controls: dict[Key, Any] = {}
        # the last value each (kind, number, names, channel) sent
        self._values: dict[tuple[str, int, tuple[str, ...], int], float] = {}
        self._lock = threading.RLock()
        self._listen_until = 0.0  # jcmidi.learn(): the log names what comes

    def __repr__(self) -> str:
        return f"<jcmidi: {len(self._controls)} controls>"

    def cc(self, number: int, device: str = "", ch: int = 0):
        """The control of CC `number`: `jcmidi.cc(21).hz(200, 8000)`; only on
        the device whose name or port contains `device`, only on MIDI
        channel `ch` (1-16) when given."""
        return self._control("cc", number, device, ch)

    def note(self, number: int, device: str = "", ch: int = 0):
        """The pad or key of note `number`: 1 while it is down. Mostly for
        what it does: `jcmidi.note(36).press(lambda: d1.stop())`."""
        return self._control("note", number, device, ch)

    def _control(self, kind: str, number: int, device: str, ch: int):
        number, ch = int(number), int(ch or 0)
        if not 0 <= ch <= 16:
            raise ValueError(f"ch={ch}: MIDI channels are 1 to 16")
        if not 0 <= number <= 127:
            raise ValueError(f"{kind} {number}: MIDI numbers are 0 to 127")
        key = (kind, number, str(device or "").strip().lower(), ch)
        with self._lock:
            control = self._controls.get(key)
            if control is None:
                from .controls import Control

                name = code_for(number, str(device or "").strip(), ch, kind)
                control = Control(f"jcmidi.{kind}", number, name)
                for (k, n, names, channel), unit in self._values.items():
                    if _matches(key, k, n, names, channel):
                        control._set(unit)
                self._controls[key] = control
            return control

    def learn(self, seconds: float = LEARN_SECONDS) -> None:
        """For `seconds`, the log names each control moved on a device set
        to *device* or *MIDI*: "cc 74 (channel 1, MiniLab)", and the code
        that reads it."""
        self._listen_until = time.monotonic() + float(seconds)
        print(f"[jcmidi] move what you want to know ({seconds:g} s)", flush=True)

    def _for(self, kind: str, number: int, names: tuple[str, ...], channel: int) -> list[Any]:
        return [c for k, c in self._controls.items() if _matches(k, kind, number, names, channel)]

    def claimed(self, number: int, names: tuple[str, ...] = (), channel: int = 1) -> bool:
        """Code maps this CC to a parameter now, or gives it something to
        do: the device leaves it to that."""
        with self._lock:
            found = self._for("cc", number, tuple(names), channel)
        return any(control.live_mappings() or control.acts() for control in found)

    def feed(self, number: int, unit: float, names=(), channel: int = 1) -> bool:
        """A device (`names`: its name and port) sent CC `number` (0 … 1) on
        `channel` (1-16). True when a control named in code took it, so the
        automatic mapping must not."""
        self._feed("cc", number, unit, names, channel)
        return self.claimed(number, names, channel)

    def feed_note(self, number: int, down: bool, names=(), channel: int = 1) -> None:
        """A device sent note `number` on (`down`) or off."""
        self._feed("note", number, 1.0 if down else 0.0, names, channel)

    def _feed(self, kind: str, number: int, unit: float, names, channel: int) -> None:
        names = tuple(str(n) for n in names if n)
        with self._lock:
            self._values[(kind, number, names, channel)] = unit
            found = self._for(kind, number, names, channel)
        if time.monotonic() < self._listen_until and (kind == "cc" or unit):
            device = names[0] if names else "?"
            print(
                f"[jcmidi] {kind} {number} (channel {channel}, {device}): "
                f"{code_for(number, '', 0 if channel == 1 else channel, kind)}",
                flush=True,
            )
        for control in found:
            try:
                control._set(unit)
            except Exception as exc:  # the sound goes on
                print(f"[caw-agent] {control.name}: {exc!r}", flush=True)


jcmidi = Learned()
