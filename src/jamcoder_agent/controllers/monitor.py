"""The MIDI monitor of the settings page *devices*: while it is open, every
input says what it sends last ("cc 74 = 64", "note 36 ch 10"),
also inputs that are not used yet. That is how one finds the numbers for
a device file or for `jcmidi.cc(n)` / `jcmidi.note(n)`.

Each input is opened a second time, beside the device that reads it (ALSA
and CoreMIDI allow that; an input Windows keeps for one reader says
"in use"). The events go out as `midi_heard`, at most every 0.1 s per input.

Runs inside the Renardo process; needs mido only while it is on.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from ..protocol import own_midi_port
from . import port_key

LOOK_SECONDS = 2.0  # how often it looks for inputs plugged in or out
EVERY_SECONDS = 0.1  # the most often an input reports


def describe(msg: Any) -> str:
    """What a message says, short; "" for what nobody needs to see (clock,
    active sensing)."""
    kind = getattr(msg, "type", "")
    number = int(getattr(msg, "channel", 0)) + 1
    channel = f" ch {number}" if number != 1 else ""  # channel 1 is the usual
    if kind == "control_change":
        return f"cc {msg.control} = {msg.value}{channel}"
    if kind == "note_on" and msg.velocity > 0:
        return f"note {msg.note}{channel}"
    if kind in ("note_on", "note_off"):
        return f"note {msg.note} off{channel}"
    if kind == "pitchwheel":
        return f"pitch wheel {msg.pitch}{channel}"
    if kind == "program_change":
        return f"program {msg.program}{channel}"
    if kind in ("aftertouch", "polytouch"):
        return f"pressure{channel}"
    return ""


class Monitor:
    """Opens every input while on; `emit(event, **fields)` tells the IDE."""

    def __init__(self, emit: Any) -> None:
        self.emit = emit
        self._ports: dict[str, Any] = {}  # name -> open input
        self._last: dict[str, tuple[float, str]] = {}  # name -> (when sent, text)
        self._pending: dict[str, str] = {}  # name -> text not sent yet
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="midi-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def heard(self, name: str, msg: Any) -> None:
        """A message on input `name` (mido's thread)."""
        text = describe(msg)
        if not text:
            return
        now = time.monotonic()
        with self._lock:
            sent = self._last.get(name, (0.0, ""))[0]
            if now - sent < EVERY_SECONDS:
                self._pending[name] = text  # the loop sends it
                return
            self._last[name] = (now, text)
            self._pending.pop(name, None)
        self._send(name, text)

    def _send(self, name: str, text: str) -> None:
        try:
            self.emit("midi_heard", port=port_key(name), name=name, text=text)
        except Exception as exc:  # the monitor is a help, never in the way
            print(f"[midi monitor] {exc!r}", flush=True)

    def _run(self) -> None:
        try:
            import mido
        except ImportError:
            print("[midi monitor] no mido", flush=True)
            return
        looked = 0.0
        try:
            while not self._stop.wait(EVERY_SECONDS):
                self._flush()
                if time.monotonic() - looked >= LOOK_SECONDS:
                    looked = time.monotonic()
                    self._look(mido)
        finally:
            for port in list(self._ports.values()):
                try:
                    port.close()
                except Exception as exc:
                    print(f"[midi monitor] closing: {exc!r}", flush=True)
            self._ports.clear()

    def _flush(self) -> None:
        now = time.monotonic()
        with self._lock:
            due = {n: t for n, t in self._pending.items()}
            self._pending.clear()
            for name, text in due.items():
                self._last[name] = (now, text)
        for name, text in due.items():
            self._send(name, text)

    def _look(self, mido: Any) -> None:
        try:
            names = list(mido.get_input_names())
        except Exception as exc:
            print(f"[midi monitor] {exc!r}", flush=True)
            return
        for name in list(self._ports):
            if name not in names:
                try:
                    self._ports.pop(name).close()
                except Exception as exc:  # pulled out: nothing to close
                    print(f"[midi monitor] closing {name}: {exc!r}", flush=True)
        for name in names:
            if name in self._ports or "through" in name.lower() or own_midi_port(name):
                continue
            try:
                self._ports[name] = mido.open_input(
                    name, callback=lambda msg, name=name: self.heard(name, msg)
                )
            except Exception:  # Windows: another reader has it
                self._ports[name] = _Closed()
                self._send(name, "in use")


class _Closed:
    def close(self) -> None:
        return


_monitor: Monitor | None = None


def switch(on: bool, emit: Any) -> None:
    """The settings page opened (True) or closed."""
    global _monitor
    if on:
        if _monitor is None:
            _monitor = Monitor(emit)
        _monitor.start()
    elif _monitor is not None:
        _monitor.stop()
        _monitor = None
