"""Live looping: the audio input, recorded in step, played back at once
(stdlib only).

`start(bars=4)` records the looper's input (meters.py: the sound card's
input times its gain, on a bus of its own) for that many bars into a buffer
of exactly that length, from the first bar on which a loop of that length
begins (Renardo counts a player's events from beat 0: so
`loop("rec/take3", dur=16)` plays the take on the beats it was played on).
`start(bars=0)` records from the next bar until `stop()`. Before the start,
the count-in clicks.

`stop()` ends a take at the next bar: a buffer of exactly the length up to
there takes the rest of the take at once (a second recording synth with an
offset) and gets what was recorded before copied in (`/b_gen copy`).

Seamless: the take is played from the first beat after the recording, not
from the file, which is written only afterwards. At the start a silent file
of that name is put there, and Renardo's buffer list gets the recording's
buffer under its name: `loop("rec/take3")` finds the file, and Renardo the
buffer it thinks it loaded from it. In the last bar the IDE runs the code.

Events (`loop_record`): armed, recording, last_bar (run the code now: the
loop begins at `end`), done, failed, cancelled.
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import bounce
from .oscmsg import message

MONO = "jamcoder_loop_mono"
STEREO = "jamcoder_loop_stereo"
RING = "jamcoder_loop_ring"
GRAB_MONO = "jamcoder_loop_grab_mono"
GRAB_STEREO = "jamcoder_loop_grab_stereo"
# asked about: a probe of the others would record. Its number goes up with
# the defs, so a server that has older ones loads these.
PROBE = "jamcoder_loop_probe2"
RECORD_NODE = 1_999_994  # next to bounce's own
REST_NODE = 1_999_993  # the rest of a stopped take, into its own buffer
RING_NODE = 1_999_992  # the input, all the time, round and round
GRAB_NODE = 1_999_991  # what was played before rec, out of the ring into the take
RING_PHASE_BUS = 16_000  # a control bus (scsynth has 16384): where the ring writes now
RING_SECONDS = 12.0
RING_SPARE = 0.5  # seconds of the ring not taken (it is being written over)
INPUT_NODE = 1_999_950  # meters.INPUT_NODE: the recording comes after it
FOLDER = "rec"  # below the JamCoder sample pack
MAX_BARS = 64
FREE_BARS = 32  # a take without a length: at most this long
AFTER_SECONDS = 0.2  # after the last frame, before the buffer is written
SPLIT_SECONDS = 0.1  # stopped: the second synth takes over this much later
READY_SECONDS = 0.08  # a recording starting now: this much later (its bundle on time)
STOP_MARGIN = 0.35  # seconds a stop needs before its bar (else the next one)

SCD = f"""(
SynthDef(\\{MONO}, {{ |in = 0, buf = 0, offset = 0|
    RecordBuf.ar(In.ar(in, 1), buf, offset, loop: 0, doneAction: 2);
}}).add;
SynthDef(\\{STEREO}, {{ |in = 0, buf = 0, offset = 0|
    RecordBuf.ar(In.ar(in, 2), buf, offset, loop: 0, doneAction: 2);
}}).add;
SynthDef(\\{RING}, {{ |in = 0, ring = 0, phase = 0|
    var at = Phasor.ar(0, 1, 0, BufFrames.kr(ring));
    BufWr.ar(In.ar(in, 2), ring, at, loop: 1);
    Out.kr(phase, A2K.kr(at));
}}).add;
SynthDef(\\{GRAB_MONO}, {{ |ring = 0, phase = 0, buf = 0, frames = 0, offset = 0|
    var from = Latch.kr(In.kr(phase), Impulse.kr(0)) - frames;
    var at = (from + Phasor.ar(0, 1, 0, 1e9)).wrap(0, BufFrames.kr(ring));
    RecordBuf.ar(BufRd.ar(2, ring, at, loop: 1, interpolation: 1)[0], buf, offset, loop: 0);
    Line.kr(0, 0, frames / SampleRate.ir, doneAction: 2);
}}).add;
SynthDef(\\{GRAB_STEREO}, {{ |ring = 0, phase = 0, buf = 0, frames = 0, offset = 0|
    var from = Latch.kr(In.kr(phase), Impulse.kr(0)) - frames;
    var at = (from + Phasor.ar(0, 1, 0, 1e9)).wrap(0, BufFrames.kr(ring));
    RecordBuf.ar(BufRd.ar(2, ring, at, loop: 1, interpolation: 1), buf, offset, loop: 0);
    Line.kr(0, 0, frames / SampleRate.ir, doneAction: 2);
}}).add;
SynthDef(\\{PROBE}, {{ |out = 0|
    Out.ar(out, DC.ar(0) * 0);
}}).add;
)
"""

TAKE = re.compile(r"take(\d+)\.\w+$")


def take_name(folder: Path) -> str:
    """take1.wav, take2.wav, …: one more than the highest there."""
    try:
        names = os.listdir(folder)
    except OSError:
        names = []
    numbers = [int(m.group(1)) for name in names if (m := TAKE.fullmatch(name))]
    return f"take{max(numbers, default=0) + 1}.wav"


def start_beat(now: float, bar: float, click: bool = True) -> float:
    """Where a take begins (`now`: the beat heard when rec was pressed):
    with the count-in, a whole bar after the next bar line (that bar clicks:
    one, two, three, four, then the take); without it, the bar line before
    `now` (or the next one, if that is less than half a beat away): what was
    played before the recording could start comes from the ring.
    The take's player plays it from wherever it ends (loop_code)."""
    if click:
        return math.ceil((now + 0.25) / bar) * bar + bar
    return math.floor((now + 0.5) / bar) * bar


def sample_name(path: Path, root: Path) -> str:
    """What `loop()` is given: below the pack without the extension, else the path."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return str(path)
    return relative.with_suffix("").as_posix()


def placeholder(path: Path, channels: int, rate: float) -> None:
    """A WAV file without frames: Renardo finds a file of that name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(3)
        out.setframerate(round(rate))


class Looper:
    """One take at a time. `emit("loop_record", state=…, **fields)` tells the IDE.
    `input(channel, stereo)` switches the input on and gives its bus (None:
    not ready)."""

    def __init__(
        self,
        namespace: dict[str, Any],
        emit: Callable[..., None],
        log: Callable[[str, str], None],
        cache: Path,
        root: Path | None = None,
        clicks: Callable[[], tuple[Any, Any] | None] = lambda: None,
        input: Callable[[int, bool], int | None] = lambda channel, stereo: None,  # noqa: A002
    ) -> None:
        self.namespace, self.emit, self.log, self.cache = namespace, emit, log, cache
        self.root = bounce.pack_root() if root is None else root
        self.clicks = clicks  # (clock, click voice) for the count-in, or None
        self.input = input
        self.take: dict[str, Any] | None = None  # the one being made
        self._ring: dict[str, Any] | None = None  # buf, frames, rate; {} while made
        self._lock = threading.Lock()

    # --- requests ---

    def start(self, bars: int = 4, channel: int = 1, stereo: bool = False,
              click: bool = True, offset: float = 0.0) -> dict[str, Any]:  # fmt: skip
        """Arms a take: `bars` long (0: until stop()), from input `channel`
        (1 the first, as Renardo's audioin; `stereo`: that one and the
        next), `offset` milliseconds later than the beat (the sound card's
        round trip)."""
        bars, channel = int(bars), int(channel)
        if not 0 <= bars <= MAX_BARS:
            raise ValueError(f"loop record: 0 (free) to {MAX_BARS} bars")
        if channel < 1:
            raise ValueError("loop record: channel 1 is the first")
        clock = self.namespace["Clock"]
        bar = float(clock.bar_length())
        folder = self.root / FOLDER
        path = folder / take_name(folder)
        take = {
            "bars": bars, "bar": bar, "beats": (bars or FREE_BARS) * bar, "free": bars == 0,
            "channel": channel, "stereo": bool(stereo), "click": bool(click),
            "offset": float(offset), "path": path, "sample": sample_name(path, self.root),
            "state": "", "start": None, "end": None, "stop": False,
            "pressed": self._heard(clock),
        }  # fmt: skip
        with self._lock:
            if self.take is not None:
                raise RuntimeError("loop record: one at a time")
            self.take = take
        thread = threading.Thread(target=self._run, args=(take,), name="caw-agent-looper")
        thread.daemon = True
        thread.start()
        return {"sample": take["sample"], "path": str(path), "beats": take["beats"]}

    @staticmethod
    def _heard(clock: Any) -> float:
        """The beat one hears now (Renardo's clock runs `latency` ahead)."""
        return float(clock.now()) - float(clock.latency) * float(clock.get_bpm()) / 60.0

    def ring_on(self, channel: int, stereo: bool) -> None:
        """While the looper's input is on: a ring of its last RING_SECONDS,
        so a take begun on the bar before rec has what was played before
        the recording could start (and its synths are loaded ahead)."""
        with self._lock:
            if self._ring is not None:
                return
            self._ring = {}  # being made
        thread = threading.Thread(
            target=self._make_ring, args=(channel, stereo), name="caw-agent-loop-ring", daemon=True
        )
        thread.start()

    def _make_ring(self, channel: int, stereo: bool) -> None:
        from . import synthcheck

        clock, samples = self.namespace["Clock"], self.namespace["Samples"]
        server = clock.server
        scsynth = bounce.Server(str(server.addr), int(server.port))
        probe = synthcheck.Probe(str(server.addr), int(server.port))
        made = None
        try:
            rate = scsynth.sample_rate()
            bus = self._input_bus({"channel": channel, "stereo": stereo})
            if rate is None or bus is None or not self._defs_ready(probe):
                self.log("loop record: no ring (takes start when they can)", "verbose")
                return
            frames = round(RING_SECONDS * rate)
            buf = samples._getNextBufnum()
            samples._buffers[buf] = object()  # Renardo leaves it alone
            scsynth.send(message("/b_alloc", buf, frames, 2))
            if not scsynth.synced():
                samples._buffers[buf] = None
                return
            scsynth.send(message("/s_new", RING, RING_NODE, 3, INPUT_NODE, "in", bus,
                                 "ring", buf, "phase", RING_PHASE_BUS))  # fmt: skip
            made = {"buf": buf, "frames": frames, "rate": rate}
        except Exception as exc:
            self.log(f"loop record: no ring ({exc!r})", "normal")
        finally:
            scsynth.close()
            probe.close()
            with self._lock:
                wanted, self._ring = self._ring, made
            if made is not None and wanted is None:  # switched off meanwhile
                self.ring_off()

    def ring_off(self) -> None:
        """The ring away; its buffer a little later (a take may still read it)."""
        with self._lock:
            ring, self._ring = self._ring, None
        if not ring:
            return
        server = self.namespace["Clock"].server
        samples = self.namespace["Samples"]
        scsynth = bounce.Server(str(server.addr), int(server.port))
        try:
            scsynth.send(message("/n_free", RING_NODE))
        finally:
            scsynth.close()

        def free() -> None:
            scsynth = bounce.Server(str(server.addr), int(server.port))
            try:
                scsynth.send(message("/b_free", ring["buf"]))
            finally:
                scsynth.close()
                samples._buffers[ring["buf"]] = None

        timer = threading.Timer(RING_SECONDS + 1.0, free)
        timer.daemon = True
        timer.start()

    def stop(self) -> bool:
        """Ends the take on the bar line nearest now (a free one, or one cut short)."""
        heard = self._heard(self.namespace["Clock"])
        with self._lock:
            take = self.take
            if take is None or take["state"] not in ("armed", "recording"):
                return False
            take["stop"], take["stopped"] = True, heard
        return True

    def cancel(self) -> bool:
        """Throws the take away, unless its code runs already (the last bar)."""
        with self._lock:
            take = self.take
            if take is None or take["state"] not in ("", "armed", "recording"):
                return False
            take["state"] = "cancelled"
        return True

    # --- the take ---

    def _tell(self, take: dict[str, Any], state: str, **fields: Any) -> bool:
        """Moves the take on; False if it was cancelled."""
        with self._lock:
            if take["state"] == "cancelled":
                return False
            take["state"] = state
        self.emit(
            "loop_record", state=state, sample=take["sample"], path=str(take["path"]),
            beats=take["beats"], start=take["start"], end=take["end"], bar=take["bar"], **fields,
        )  # fmt: skip
        return True

    def _wait_until(self, take: dict[str, Any], at: float, stops: bool = False) -> bool:
        """Sleeps until Unix time `at`; False if cancelled (or, with `stops`, stopped)."""
        while (left := at - time.time()) > 0:
            if take["state"] == "cancelled" or (stops and take["stop"]):
                return False
            time.sleep(min(left, 0.02))
        return take["state"] != "cancelled"

    def _input_bus(self, take: dict[str, Any]) -> int | None:
        """The input's bus, switched on if it was not; waits a little for it."""
        deadline = time.monotonic() + 2.0
        while True:
            bus = self.input(take["channel"], take["stereo"])
            if bus is not None or time.monotonic() > deadline:
                return bus
            time.sleep(0.1)

    def _run(self, take: dict[str, Any]) -> None:
        from . import synthcheck

        clock, samples = self.namespace["Clock"], self.namespace["Samples"]
        server = clock.server
        scsynth = bounce.Server(str(server.addr), int(server.port))
        probe = synthcheck.Probe(str(server.addr), int(server.port))
        self._bufs: list[int] = []  # allocated here, freed at the end unless kept
        self._kept: int | None = None  # the buffer that plays on
        path = take["path"]
        try:
            made = self._prepare(take, scsynth, probe, samples)
            made = self._through(take, scsynth, samples, *made) if made else None
            if made is not None:
                self._write(take, scsynth, *made)
        except Exception as exc:
            self._fail(take, f"failed: {exc!r}")
        finally:
            if take["state"] == "cancelled":
                self.emit("loop_record", state="cancelled", sample=take["sample"], path=str(path))
            taken = take["state"] in ("last_bar", "writing", "done")
            for buf in self._bufs:  # the ones not played
                if not (taken and buf == self._kept):
                    self._free(scsynth, samples, buf, take.get("at", 0.0))
            if not taken:
                self._unregister(samples, path)
            scsynth.close()
            probe.close()
            with self._lock:
                self.take = None

    def _prepare(self, take: dict[str, Any], scsynth: Any, probe: Any,
                 samples: Any) -> tuple[int, int, int] | None:  # fmt: skip
        """The defs, the input, the buffer and the timed start: (buffer,
        frames, channels), or None (told why)."""
        clock = self.namespace["Clock"]
        if not self._defs_ready(probe):
            self._fail(take, "its synths are not on the server, try again")
            return None
        rate = scsynth.sample_rate()
        if rate is None:
            self._fail(take, "SuperCollider does not answer")
            return None
        bus = self._input_bus(take)
        if bus is None:
            self._fail(take, "the input is not ready, try again")
            return None
        take["rate"], take["bus"] = rate, bus
        channels = 2 if take["stereo"] else 1
        bpm, bar, beats = float(clock.get_bpm()), take["bar"], take["beats"]
        start = start_beat(take["pressed"], bar, take["click"])
        take["start"], take["end"] = start, start + beats
        at = clock.osc_message_time() - clock.beat_dur(clock.now() - start)
        take["at"], take["bpm"] = at + take["offset"] / 1000.0, bpm
        frames = bounce.frames_for(beats, bpm, rate)
        buf = self._alloc(scsynth, samples, frames, channels)
        if not scsynth.synced():
            self._fail(take, "SuperCollider does not answer")
            return None
        # the take's first frame is `at`; begun already: from where it is now
        begin = max(take["at"], time.time() + READY_SECONDS)
        skipped = round((begin - take["at"]) * rate)
        if skipped >= frames:  # over before it could start
            self._fail(take, "too late for the bar, try again")
            return None
        synth = STEREO if take["stereo"] else MONO
        record = message("/s_new", synth, RECORD_NODE, 3, INPUT_NODE, "in", bus, "buf", buf,
                         "offset", skipped)  # fmt: skip
        sent = [record, *self._grab(take, buf, skipped, rate, begin)]
        scsynth.send(bounce.bundle(begin, *sent))
        if not take["free"]:
            placeholder(take["path"], channels, rate)
            self._register(samples, take["path"], buf, channels)
            self._kept = buf
        return buf, frames, channels

    def _grab(self, take: dict[str, Any], buf: int, skipped: int, rate: float,
              begin: float) -> list[bytes]:  # fmt: skip
        """The frames before `begin` out of the ring into the take's first
        `skipped` (as much of them as the ring holds): a synth started with
        the recording, after the ring, reads where it writes in that block."""
        ring = self._ring
        if not ring or skipped <= 0 or ring["rate"] != rate:
            return []
        frames = min(skipped, ring["frames"] - round(RING_SPARE * rate))
        if frames <= 0:
            return []
        take["grabbed"] = begin + frames / rate  # by then the take's start is in
        synth = GRAB_STEREO if take["stereo"] else GRAB_MONO
        return [message("/s_new", synth, GRAB_NODE, 3, RING_NODE, "ring", ring["buf"],
                        "phase", RING_PHASE_BUS, "buf", buf, "frames", frames,
                        "offset", skipped - frames)]  # fmt: skip

    def _through(self, take: dict[str, Any], scsynth: Any, samples: Any, buf: int, frames: int,
                 channels: int) -> tuple[int, int] | None:  # fmt: skip
        """Count-in, recording, last bar (or a stop): the buffer that plays
        and its frames, or None (cancelled, failed)."""
        at, bar, bpm, beats = take["at"], take["bar"], take["bpm"], take["beats"]
        if not self._tell(take, "armed"):
            return None
        self._count_in(take)
        if not self._wait_until(take, at) or not self._tell(take, "recording"):
            return None
        last = at + max(0.0, beats - bar) * 60.0 / bpm
        reached = self._wait_until(take, last, stops=True)
        if take["state"] == "cancelled":
            return None
        if reached and take["free"]:  # FREE_BARS: it stops by itself
            take["stop"] = True
        elif reached and not self._tell(take, "last_bar"):
            return None
        if take["stop"] and take["state"] == "recording":
            buf, frames = self._cut_short(take, scsynth, samples, buf, channels)
        return (buf, frames) if buf is not None else None

    def _write(self, take: dict[str, Any], scsynth: Any, buf: int, frames: int) -> None:
        rate, path = take["rate"], take["path"]
        self._wait_until(take, take["at"] + frames / rate + AFTER_SECONDS)
        take["state"] = "writing"
        write = message("/b_write", buf, str(path), "wav", "int24", frames, 0, 0)
        answer = scsynth.ask(write, bounce._about("/b_write"), 10.0)
        if answer[:2] != ["/done", "/b_write"]:
            self._fail(take, f"{path.name} not written ({' '.join(map(str, answer))})")
            return
        self._tell(take, "done")
        self.log(f"loop record: {take['sample']} ({frames / rate:.3f} s)", "normal")

    def _alloc(self, scsynth: Any, samples: Any, frames: int, channels: int) -> int:
        buf = samples._getNextBufnum()
        samples._buffers[buf] = object()  # Renardo leaves it alone
        self._bufs.append(buf)
        scsynth.send(message("/b_alloc", buf, frames, channels))
        return buf

    def _cut_short(self, take: dict[str, Any], scsynth: Any, samples: Any, first: int,
                   channels: int) -> tuple[int | None, int]:  # fmt: skip
        """Stopped: the take ends on the bar line nearest the stop (its
        length in whole bars, at least one). Still to come and far enough:
        a buffer of exactly that length takes the rest at once, gets the
        start copied in and plays from the end on. Passed (or too near):
        that much is copied once it is in; the loop joins at the next bar."""
        bpm, bar, rate, at = take["bpm"], take["bar"], take["rate"], take["at"]
        stopped = take.get("stopped", take["end"])
        end = max(round((stopped - take["start"]) / bar) * bar + take["start"],
                  take["start"] + bar)  # fmt: skip
        wall = lambda beat: at + (beat - take["start"]) * 60.0 / bpm  # noqa: E731
        if end >= take["end"]:  # the take ends there anyway: as it is
            if take["free"]:
                placeholder(take["path"], channels, rate)
                self._register(samples, take["path"], first, channels)
                self._kept = first
            last = at + (take["beats"] - bar) * 60.0 / bpm
            if not self._wait_until(take, last) or not self._tell(take, "last_bar"):
                return None, 0
            return first, bounce.frames_for(take["beats"], bpm, rate)
        beats = end - take["start"]
        frames = bounce.frames_for(beats, bpm, rate)
        buf = self._alloc(scsynth, samples, frames, channels)
        # the copy waits until the ring has filled the take's start
        split = max(time.time() + SPLIT_SECONDS, take.get("grabbed", 0.0) + 0.02)
        if not scsynth.synced():
            self._fail(take, "SuperCollider does not answer")
            return None, 0
        path = take["path"]
        if wall(end) - split < STOP_MARGIN - SPLIT_SECONDS:  # passed: all of it from A
            if not self._wait_until(take, max(wall(end), take.get("grabbed", 0.0)) + 0.05):
                return None, 0
            scsynth.send(message("/b_gen", buf, "copy", 0, first, 0, frames))
            scsynth.send(message("/n_free", RECORD_NODE))
            if not scsynth.synced():
                self._fail(take, "SuperCollider does not answer")
                return None, 0
            done = frames
        else:
            done = max(0, min(frames, round((split - at) * rate)))
            synth = STEREO if take["stereo"] else MONO
            rest = message("/s_new", synth, REST_NODE, 3, INPUT_NODE, "in", take["bus"],
                           "buf", buf, "offset", done)  # fmt: skip
            scsynth.send(bounce.bundle(at + done / rate, rest))
        placeholder(path, channels, rate)
        self._register(samples, path, buf, channels)
        self._kept = buf
        take["beats"], take["end"] = beats, end
        late = {"late": True} if done == frames else {}  # its end has passed: next bar
        if not self._tell(take, "last_bar", **late):
            return None, 0
        if done < frames:
            time.sleep(max(0.0, at + done / rate + 0.05 - time.time()))
            scsynth.send(message("/b_gen", buf, "copy", 0, first, 0, done))
            scsynth.send(message("/n_free", RECORD_NODE))
        return buf, frames

    def _fail(self, take: dict[str, Any], text: str) -> None:
        self.log(f"loop record: {text}", "normal")
        with self._lock:
            cancelled = take["state"] == "cancelled"
            take["state"] = "failed"
        if not cancelled:
            self.emit(
                "loop_record", state="failed", sample=take["sample"], path=str(take["path"]),
                message=text,
            )  # fmt: skip

    def _defs_ready(self, probe: Any) -> bool:
        from . import synthcheck

        if probe.has(PROBE):  # there already: no loading, no waiting
            return True
        path = self.cache / "jamcoder_looper.scd"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SCD, encoding="utf-8")
        server = self.namespace["Clock"].server
        have = synthcheck.load_until(probe, (PROBE,), lambda: server.loadSynthDef(str(path)))
        return PROBE in have

    def _count_in(self, take: dict[str, Any]) -> None:
        if not take["click"]:
            return
        found = self.clicks()
        if found is None:
            return
        from .controllers import live_play

        clock, voice = found
        going = lambda: take["state"] == "armed"  # noqa: E731
        threading.Thread(
            target=live_play.count_in,
            args=(clock, voice, take["start"], take["bar"], going),
            kwargs={"since": take["start"] - take["bar"], "on_start": False},
            name="caw-agent-loop-click",
            daemon=True,
        ).start()

    @staticmethod
    def _register(samples: Any, path: Path, buf: int, channels: int) -> None:
        """Renardo's buffer list: the recording's buffer is that file's."""
        from renardo_lib.SynthDefManagement.BufferManagement import Buffer

        entry = Buffer(os.path.abspath(path), buf, channels)
        samples._buffers[buf] = entry
        samples._fn_to_buf[entry.fn] = entry

    @staticmethod
    def _unregister(samples: Any, path: Path) -> None:
        if samples._fn_to_buf.pop(os.path.abspath(path), None) is not None:
            try:
                path.unlink()
            except OSError:
                pass

    @staticmethod
    def _free(scsynth: Any, samples: Any, buf: int, at: float) -> None:
        """A buffer away, and the recordings into it; `at`: when the first
        starts, if that is still to come: it is stopped then, too."""
        try:
            for node in (RECORD_NODE, REST_NODE, GRAB_NODE):
                scsynth.send(message("/n_free", node))
            if at > time.time():
                scsynth.send(bounce.bundle(at + 0.001, message("/n_free", RECORD_NODE)))
            scsynth.send(message("/b_free", buf))
        finally:
            samples._buffers[buf] = None
