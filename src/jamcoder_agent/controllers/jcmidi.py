"""`jcmidi`: controls learned on any device, by their CC number.

    b1 >> bass([0, 2], lpf=jcmidi.cc(21).hz(200, 8000))          # any device
    b1 >> bass([0, 2], lpf=jcmidi.cc(21, "nano").hz(200, 8000))  # only that one
    b1 >> bass([0, 2], lpf=jcmidi.cc(21, ch=2).hz(200, 8000))    # MIDI channel 2

MIDI learn (Ctrl+L, or *learn* on a control of the player view) writes this
for a device with a device file (mapped.py); it names the device when more
than one runs. `device` is part of the device's name or of its MIDI port,
as in the settings; case does not count. Without it every device that sends
the number moves the control. A learned control is held by its parameter
whatever mode or focus the device is in: learning overrides the automatic
mapping. Its readings are those of every control (`.f()`, `.hz()`, `.i()`,
`.pan()`, ...).

The name is longer than two characters: Renardo makes a player of every
two-letter name, and this one must not hide one.

Stdlib only; Renardo's TimeVar is imported when a control is first used.
"""

from __future__ import annotations

import threading
from typing import Any

Key = tuple[int, str, int]  # (CC number, device in lower case or "", channel 1-16 or 0)


def _matches(key: Key, number: int, names: tuple[str, ...], channel: int) -> bool:
    wanted, device, ch = key
    if wanted != number or (ch and ch != channel):
        return False
    return not device or any(device in name.lower() for name in names)


def code_for(number: int, device: str = "", channel: int = 0) -> str:
    """How live code names this control: jcmidi.cc(21), jcmidi.cc(21, "nano")."""
    args = [str(int(number))]
    if device:
        args.append(repr(str(device)).replace("'", '"'))
    if channel:
        args.append(f"ch={int(channel)}")
    return f"jcmidi.cc({', '.join(args)})"


class Learned:
    """The controls learned in code, by CC number, device and channel."""

    def __init__(self) -> None:
        self._controls: dict[Key, Any] = {}
        self._values: dict[tuple[int, tuple[str, ...], int], float] = {}  # last ones sent
        self._lock = threading.RLock()

    def __repr__(self) -> str:
        return f"<jcmidi: {len(self._controls)} learned controls>"

    def cc(self, number: int, device: str = "", ch: int = 0):
        """The control of CC `number`: `jcmidi.cc(21).hz(200, 8000)`; only on
        the device whose name or port contains `device`, only on MIDI
        channel `ch` (1-16) when given."""
        number, ch = int(number), int(ch or 0)
        if not 0 <= ch <= 16:
            raise ValueError(f"ch={ch}: MIDI channels are 1 to 16")
        key = (number, str(device or "").strip().lower(), ch)
        with self._lock:
            control = self._controls.get(key)
            if control is None:
                from .controls import Control

                name = code_for(number, str(device or "").strip(), ch)
                control = Control("jcmidi.cc", number, name)
                for (n, names, channel), unit in self._values.items():
                    if _matches(key, n, names, channel):
                        control._set(unit)
                self._controls[key] = control
            return control

    def _for(self, number: int, names: tuple[str, ...], channel: int) -> list[Any]:
        return [c for k, c in self._controls.items() if _matches(k, number, names, channel)]

    def claimed(self, number: int, names: tuple[str, ...] = (), channel: int = 1) -> bool:
        """Code maps this CC to a parameter now: the device leaves it to that."""
        with self._lock:
            found = self._for(number, tuple(names), channel)
        return any(control.live_mappings() for control in found)

    def feed(self, number: int, unit: float, names=(), channel: int = 1) -> bool:
        """A device (`names`: its name and port) sent CC `number` (0 … 1) on
        `channel` (1-16). True when a learned control took it, so the
        automatic mapping must not."""
        names = tuple(str(n) for n in names if n)
        with self._lock:
            self._values[(number, names, channel)] = unit
            found = self._for(number, names, channel)
        for control in found:
            try:
                control._set(unit)
            except Exception as exc:  # the sound goes on
                print(f"[caw-agent] {control.name}: {exc!r}", flush=True)
        return self.claimed(number, names, channel)


jcmidi = Learned()
