"""What the audience hears, as numbers for the projection (stdlib only).

A small analysis synth runs on scsynth at the tail of the root group, after
everything else (also after the StageLimiter): it reads the hardware outputs
1/2 and writes to control buses the level of both channels, a peak, 16 band
levels (band-pass filters from 40 Hz up) and 64 points of the waveform of the
last ~10 ms. The agent asks for these buses with `/c_getn` about 25 times a
second and sends them on as an `audio` event. The audio itself never leaves
scsynth; the synth runs only while the IDE wants it (`n_free` otherwise).

The SynthDef is a SuperCollider text; sclang compiles it when Renardo asks it
to load a file (`Server.loadSynthDef`, the `/foxdot` OSCFunc in Renardo.sc).
"""

from __future__ import annotations

import socket
import struct
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

NAME = "jamcoder_analysis"
NODE = 1_999_999  # far above the node ids Renardo uses
BUS = 16200  # control buses BUS .. BUS + COUNT - 1 (scsynth has 16384)
BANDS = 16
TAPS = 64
HEAD = 4  # level left, level right, peak, (spare)
COUNT = HEAD + BANDS + TAPS
CHECK_SECONDS = 2.0  # how often the synth is looked for
LOAD_WAIT_SECONDS = 1.0  # sclang compiles, then the server has the def
RELOAD_SECONDS = 10.0  # a def the server does not know is loaded again after this
START_SECONDS = 0.25  # how soon a synth just asked for is looked for
_LOADED: set[tuple[str, int]] = set()  # servers this process gave the def to

SCD = f"""(
SynthDef(\\{NAME}, {{ |out = {BUS}|
    var left = In.ar(0), right = In.ar(1);
    var sig = (left + right) * 0.5;
    var bands = Array.geom({BANDS}, 40, 1.52).collect {{ |freq|
        Amplitude.kr(BPF.ar(sig, freq, 0.6), 0.01, 0.2)
    }};
    var buf = LocalBuf(1024);
    var phase = Phasor.ar(0, 1, 0, 1024);
    var now = A2K.kr(phase);
    var taps = Array.fill({TAPS}, {{ |i|
        BufRd.kr(1, buf, (now - 512 + (i * 8)).wrap(0, 1024), 1, 1)
    }});
    BufWr.ar(sig, buf, phase);
    Out.kr(out, [
        Amplitude.kr(left, 0.01, 0.25),
        Amplitude.kr(right, 0.01, 0.25),
        A2K.kr(PeakFollower.ar(sig, 0.9995)),
        0
    ] ++ bands ++ taps);
}}).add;
)
"""


def _pad(data: bytes) -> bytes:
    return data + b"\0" * (4 - len(data) % 4)


def message(address: str, *args: Any) -> bytes:
    """An OSC message with int, float, string and blob (bytes) arguments."""
    tags, data = ",", b""
    for arg in args:
        if isinstance(arg, bool) or not isinstance(arg, (int, float, str, bytes)):
            raise TypeError(f"no OSC type for {arg!r}")
        if isinstance(arg, bytes):
            size = struct.pack(">i", len(arg))
            tags, data = tags + "b", data + size + arg + b"\0" * (-len(arg) % 4)
        elif isinstance(arg, int):
            tags, data = tags + "i", data + struct.pack(">i", arg)
        elif isinstance(arg, float):
            tags, data = tags + "f", data + struct.pack(">f", arg)
        else:
            tags, data = tags + "s", data + _pad(arg.encode())
    return _pad(address.encode()) + _pad(tags.encode()) + data


def parse(data: bytes) -> tuple[str, list[Any]] | None:
    """Address and arguments of an OSC message (i, f, s), or None."""
    try:
        end = data.index(b"\0")
        address = data[:end].decode("ascii")
        pos = end + 4 - end % 4
        end = data.index(b"\0", pos)
        tags = data[pos:end].decode("ascii")
        pos = end + 4 - (end - pos) % 4
        args: list[Any] = []
        for tag in tags[1:]:
            if tag in "if":
                args.append(struct.unpack_from(">i" if tag == "i" else ">f", data, pos)[0])
                pos += 4
            elif tag == "s":
                end = data.index(b"\0", pos)
                args.append(data[pos:end].decode("utf-8", "replace"))
                pos = end + 4 - (end - pos) % 4
            else:
                return None
    except (ValueError, struct.error, UnicodeDecodeError):
        return None
    return address, args


def frame(values: list[float]) -> dict[str, Any]:
    """The buses as an `audio` event."""

    def r(v: float) -> float:
        return round(float(v), 4)

    return {
        "level": [r(values[0]), r(values[1])],
        "peak": r(values[2]),
        "bands": [r(v) for v in values[HEAD : HEAD + BANDS]],
        "wave": [r(v) for v in values[HEAD + BANDS : COUNT]],
    }


class AudioTap:
    """Keeps the analysis synth on the server and reads its buses.

    `load_def(path)` asks sclang to load a .scd file. `poll()` is called
    about 25 times a second from one thread; it returns a frame or None."""

    def __init__(
        self,
        host: str,
        port: int,
        load_def: Callable[[str], None],
        folder: Path,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.load_def, self.folder, self.clock = load_def, folder, clock
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect((host, int(port)))
        self.sock.setblocking(False)
        self.server = (str(host), int(port))
        self.alive: bool | None = None  # the synth runs (None: asked, no answer yet)
        self.running = False  # the last answer said so: only then the buses are ours
        self.asked = False  # /s_new went out at least once
        self.def_missing = False
        # a tap before this one loaded the def: the synth can start at once
        self.loaded_at: float | None = float("-inf") if self.server in _LOADED else None
        self.next_check = 0.0
        self.values: list[float] | None = None

    def _send(self, data: bytes) -> None:
        try:
            self.sock.send(data)
        except OSError:  # no server (yet): asked again later
            pass

    def _read(self, wait: float = 0.0) -> None:
        """Take in what the server answered; wait a moment for the first."""
        if wait:
            self.sock.settimeout(wait)
        try:
            while True:
                try:
                    data = self.sock.recv(65536)
                except OSError:  # nothing more (or no server)
                    return
                self.sock.setblocking(False)  # waited for the first only
                self._take(parse(data))
        finally:
            self.sock.setblocking(False)

    def _take(self, parsed: tuple[str, list[Any]] | None) -> None:
        if parsed is None:
            return
        address, args = parsed
        if address == "/c_setn" and len(args) >= 2 + COUNT and args[0] == BUS:
            self.values = [float(v) for v in args[2 : 2 + COUNT]]
        elif address == "/n_info" and args and args[0] == NODE:
            self.alive = self.running = True
        elif address == "/fail" and args:
            text = " ".join(str(a) for a in args)
            if args[0] == "/n_query" and str(NODE) in text:
                self.alive = self.running = False
            elif args[0] == "/s_new" and "not found" in text.lower():
                self.def_missing = True

    def _check(self, now: float) -> None:
        """Every few seconds: is the synth there? If not, start it (and load
        its def first, if the server does not know it)."""
        if self.alive is not True:
            first = self.loaded_at is None
            if first or (self.def_missing and now - self.loaded_at >= RELOAD_SECONDS):
                path = self.folder / f"{NAME}.scd"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(SCD, encoding="utf-8")
                self.load_def(str(path))
                self.loaded_at, self.def_missing = now, False
                _LOADED.add(self.server)
                self.next_check = now + LOAD_WAIT_SECONDS
                return
            # not while an answer is still on its way: one start, not a row of them
            if now - self.loaded_at >= LOAD_WAIT_SECONDS and (
                self.alive is False or not self.asked
            ):
                # at the tail of the root group: after all notes and the limiter
                self._send(message("/s_new", NAME, NODE, 1, 0, "out", BUS))
                self.asked = True
        self.alive = None  # the answer to /n_query says it again
        self._send(message("/n_query", NODE))
        soon = not self.running and not self.def_missing  # just started: look again soon
        self.next_check = now + (START_SECONDS if soon else CHECK_SECONDS)

    def poll(self) -> dict[str, Any] | None:
        now = self.clock()
        self._read()
        if now >= self.next_check:
            self._check(now)
        self.values = None
        self._send(message("/c_getn", BUS, COUNT))
        self._read(wait=0.03)
        # without the synth the buses keep what it wrote last: that is not a frame
        return frame(self.values) if self.values is not None and self.running else None

    def close(self) -> None:
        self._send(message("/n_free", NODE))
        self._send(message("/c_fill", BUS, COUNT, 0.0))  # and nothing old stays behind
        try:
            self.sock.close()
        except OSError:
            pass
