"""Level meters per player, for the mixer's strips (stdlib only).

While the IDE wants levels (`enabled`), every note of a player gets one more
synth in its group, after Renardo's `makeSound`: the tap of bounce.py, which
adds the note's private bus onto a bus pair of that player's own (the top of
Renardo's range, taken away from it as bounce does). Notes of one player
playing at once add up there. A meter synth per player, in a group of our
own after Renardo's group 1, measures that pair with `SendPeakRMS` some 20
times a second. scsynth sends those values only to clients that asked with
`/notify`, and Renardo starts it with `-l 1`: one client, sclang. So the
defs' file (which sclang runs, Renardo.sc's `/foxdot`) also holds an
`OSCdef` that hands them on to a UDP socket of the agent. What the audience
hears does not change: the tap only reads the note's bus.

The master (`set_master`): one more synth in a group of its own at the very
end, that scales the output pair 0/1 (`ReplaceOut`, as SuperCollider's own
`s.volume`); while meters run, one more meter after it measures the sum,
as "@master".

sclang compiles the defs when it gets to them (at Renardo's start it is
busy for seconds), so nothing is made on the server before the file says
`/jc_ready` (after `s.sync`); until then a note goes without its tap and
the master waits.

`take()` gives {player: [peak, rms]} (0..1, the louder of left and right)
of what came since the last call. Never raises into Renardo.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .bounce import TAP, tap_args
from .oscmsg import message, parse
from .protocol import fader_gain

MASTER_MOST = fader_gain(1.0)  # the master fader at the top: +6 dB

METER = "jamcoder_meter"
MASTER = "jamcoder_master"
MASTER_NAME = "@master"  # the master's level among the players'
MASTER_GROUP = 1_999_970  # the very end, after ours (made later, at the tail too)
MASTER_NODE = 1_999_960
MASTER_METER = 1_999_961
MASTER_ID = 999  # its meter id
INPUT = "jamcoder_input"  # the sound card's input for the looper (looper.py)
INPUT_NAME = "@input"
INPUT_ID = 998
INPUT_NODE = 1_999_950  # at the head of the root: before anything reads its bus
REPLY = "/jc_level"
READY = "/jc_ready"  # sclang: the defs are on the server
RELOAD_SECONDS = 3.0  # no READY by then (sclang still starting): send the defs again
RATE = 20  # values a second
GROUP = 1_999_980  # ours, at the tail of the root: after Renardo's group 1
FIRST_NODE = 1_999_000  # meter synth n is FIRST_NODE + n
MAX_METERS = 900
QUIET_SECONDS = 3.0  # meters made but no value back: the server is new, start again
GONE_CHECK_SECONDS = 2.0  # how often stopped players lose their meter


def scd(port: int) -> str:
    """The defs, and sclang handing the values on to the agent's `port`."""
    return f"""(
SynthDef(\\{TAP}, {{ |bus = 0, out = 0|
    Out.ar(out, In.ar(bus, 2));
}}).add;
SynthDef(\\{METER}, {{ |in = 0, id = 0|
    SendPeakRMS.kr(In.ar(in, 2), {RATE}, 3, '{REPLY}', id);
}}).add;
SynthDef(\\{INPUT}, {{ |in = 0, stereo = 0, gain = 1, monitor = 0, bus = 0, id = 0, mout = 0|
    var left = SoundIn.ar(in), right = Select.ar(stereo, [left, SoundIn.ar(in + 1)]);
    var sig = [left, right] * Lag.kr(gain, 0.05);
    SendPeakRMS.kr(sig, {RATE}, 3, '{REPLY}', id);
    Out.ar(bus, sig);
    Out.ar(mout, sig * Lag.kr(monitor, 0.05));  // mout: the hall's 0, or the cue's (cue.py)
}}).add;
SynthDef(\\{MASTER}, {{ |amp = 1, pan = 0|
    var sig = In.ar(0, 2) * Lag.kr(amp, 0.05);
    ReplaceOut.ar(0, Balance2.ar(sig[0], sig[1], Lag.kr(pan, 0.05)));
}}).add;
OSCdef(\\jamcoder_levels, {{ |msg| NetAddr("127.0.0.1", {int(port)}).sendMsg(*msg) }}, '{REPLY}');
fork {{ Server.default.sync; NetAddr("127.0.0.1", {int(port)}).sendMsg('{READY}') }};
)
"""


def level_of(address: str, args: list[Any]) -> tuple[int, float, float] | None:
    """(meter id, peak, rms) of a SendPeakRMS reply: node, id, then peak and
    rms per channel; the louder channel counts."""
    if address != REPLY or len(args) < 4:
        return None
    try:
        values = [float(v) for v in args[2:]]
        peaks, rmss = values[0::2], values[1::2]
        return int(args[1]), max(peaks), max(rmss or [0.0])
    except (TypeError, ValueError):
        return None


class Meters:
    """Hooks Renardo once (`install`); `enabled` switches the taps on."""

    def __init__(
        self,
        namespace: dict[str, Any],
        cache: Path,
        report: Callable[[BaseException], None] = lambda exc: None,
    ) -> None:
        self.namespace, self.cache, self.report = namespace, cache, report
        self.enabled = False
        self.buses: dict[str, int] = {}  # player name -> its bus pair
        self.ids: dict[str, int] = {}  # player name -> meter id (and node)
        self.made: set[str] = set()  # players whose meter synth runs
        self.levels: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        # whose note is being made, per thread: the keyboard and previews make
        # notes in their own threads, beside the clock's
        self._making = threading.local()
        self._group = False
        self._sock: socket.socket | None = None
        self._last_value = 0.0
        self._made_at = 0.0
        self._gone_check = 0.0
        self._loaded = False
        self._ready = False  # sclang said the defs are there
        self._load_at = 0.0
        self.master = 1.0  # the master fader, 0..1 (amplitude)
        self.master_pan = 0.0  # its balance, -1 (left) .. 1
        self._master_made = False
        self._master_meter = False
        self._master_due = 0.0  # after a new server: make the master again then
        self.input: dict[str, Any] | None = None  # the looper's input while on: its settings
        self.monitor_out = 0  # where the input monitor plays: 0 the hall, else the cue
        self.input_bus: int | None = None  # its pair, taken from Renardo's range
        self._input_made = False

    @property
    def server(self) -> Any:
        return self.namespace["Clock"].server

    def install(self, load: bool = True) -> None:
        """`load`: give the server the defs now (else with the first meter)."""
        self._hook_notes()
        if load:
            self._load_defs()
        threading.Thread(target=self._read_loop, name="caw-agent-meters", daemon=True).start()

    # --- in the clock thread: notes get their tap -----------------------------------

    def _hook_notes(self) -> None:
        player_class, server = self.namespace["Player"], self.server
        push, make = player_class.push_osc_to_server, server.get_bundle

        def push_osc_to_server(player, *args, **kwargs):
            if not self.enabled:
                return push(player, *args, **kwargs)
            self._making.player = player
            try:
                return push(player, *args, **kwargs)
            finally:
                self._making.player = None

        def get_bundle(*args, **kwargs):
            result = make(*args, **kwargs)
            player = getattr(self._making, "player", None)
            if self.enabled and player is not None:
                try:
                    self._add_tap(result, player)
                except Exception as exc:  # the note sounds anyway
                    self.report(exc)
            return result

        player_class.push_osc_to_server = push_osc_to_server
        server.get_bundle = get_bundle

    def _add_tap(self, note: Any, player: Any) -> None:
        from renardo_lib.OSC3 import OSCMessage

        name = getattr(player, "id", None)
        if not isinstance(name, str) or not name:
            return
        bus = self._meter_for(name)
        if bus is None:
            return
        values = [[str(m.address), *m.values()] for m in note.values() if hasattr(m, "address")]
        args = tap_args(values, bus)
        if args is not None:
            tap = OSCMessage("/s_new")
            tap.append(args)
            note.append(tap)

    def _meter_for(self, name: str) -> int | None:
        """The player's bus pair; its meter synth made if it is not there."""
        with self._lock:
            if name not in self.buses:
                if len(self.buses) >= MAX_METERS:
                    return None
                server = self.server
                server.max_busses -= 2  # the top pair is ours from now on
                self.buses[name] = int(server.max_busses)
                self.ids[name] = len(self.ids)
            if name not in self.made and self._send_meter(name):
                self.made.add(name)
                self._made_at = time.monotonic()
            return self.buses[name] if name in self.made else None

    # --- the line to scsynth ----------------------------------------------------------

    def _open(self) -> socket.socket:
        """Our UDP socket: sclang sends the values to it, we send to scsynth."""
        if self._sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("127.0.0.1", 0))
            sock.settimeout(0.5)
            self._sock = sock
        return self._sock

    def _send(self, data: bytes) -> None:
        server = self.server
        self._open().sendto(data, (str(server.addr), int(server.port)))

    def _defs_ready(self) -> bool:
        """True once sclang has our defs on the server. Else the read loop
        sends them, soon: this runs in the clock thread, which must not write
        files."""
        if not self._ready and not self._loaded:
            self._open()  # the read loop waits for its socket
            self._loaded = True
            self._load_at = time.monotonic() - RELOAD_SECONDS  # due now
        return self._ready

    def _send_meter(self, name: str) -> bool:
        if not self._defs_ready():
            return False
        if not self._group:
            self._group = True
            self._send(message("/g_new", GROUP, 1, 0))  # tail of the root
        node = FIRST_NODE + self.ids[name]
        args = ("in", self.buses[name], "id", self.ids[name])
        self._send(message("/s_new", METER, node, 0, GROUP, *args))
        return True

    # --- the master --------------------------------------------------------------------

    def set_master(self, value: float) -> None:
        """The whole output times `value` (0 .. +6 dB, see protocol.fader_gain).
        Made only once it is not 1."""
        self.master = max(0.0, min(MASTER_MOST, float(value)))
        try:
            if (self._master_made or self.master != 1.0) and self._make_master():
                self._send(message("/n_set", MASTER_NODE, "amp", self.master))
        except OSError as exc:
            self.report(exc)

    def set_master_pan(self, value: float) -> None:
        """The output's balance, -1 (left) .. 1. Made only once it is not 0."""
        self.master_pan = max(-1.0, min(1.0, float(value)))
        try:
            if (self._master_made or self.master_pan != 0.0) and self._make_master():
                self._send(message("/n_set", MASTER_NODE, "pan", self.master_pan))
        except OSError as exc:
            self.report(exc)

    def _make_master(self) -> bool:
        """True when it is there (made now or before); not before the defs."""
        if not self._defs_ready():
            return False
        with self._lock:
            if self._master_made:
                return True
            self._master_made = True
        self._send(message("/g_new", MASTER_GROUP, 1, 0))  # tail of the root
        args = ("amp", self.master, "pan", self.master_pan)
        self._send(message("/s_new", MASTER, MASTER_NODE, 0, MASTER_GROUP, *args))
        return True

    def _meter_master(self, on: bool) -> None:
        """The master's meter, after the master: while the IDE wants levels."""
        if on == self._master_meter:
            return
        if on and not self._make_master():
            return  # when the defs are there (the read loop)
        self._master_meter = on
        if on:
            args = ("in", 0, "id", MASTER_ID)
            self._send(message("/s_new", METER, MASTER_METER, 1, MASTER_GROUP, *args))
        else:
            self._send(message("/n_free", MASTER_METER))

    # --- the looper's input ------------------------------------------------------------

    def set_input(self, on: bool, channel: int = 1, stereo: bool = False, gain: float = 1.0,
                  monitor: bool = False) -> int | None:  # fmt: skip
        """The sound card's input `channel` (1 the first; `stereo`: and the
        next) times `gain` onto a bus pair of its own, measured as "@input"
        and, with `monitor`, heard. Returns that bus; None when off or before
        the defs are there."""
        if not on:
            self.input = None
            if self._input_made:
                self._input_made = False
                self._send(message("/n_free", INPUT_NODE))
            return None
        self.input = {"in": max(0, int(channel) - 1), "stereo": int(bool(stereo)),
                      "gain": max(0.0, float(gain)), "monitor": int(bool(monitor)),
                      "mout": self.monitor_out}  # fmt: skip
        if self.input_bus is None:  # the top pair of Renardo's buses is ours
            server = self.server
            server.max_busses -= 2
            self.input_bus = int(server.max_busses)
        if not self._defs_ready():
            return None
        args = [x for k, v in self.input.items() for x in (k, v)]
        if self._input_made:
            self._send(message("/n_set", INPUT_NODE, *args))
        else:
            self._input_made = True
            args += ["bus", self.input_bus, "id", INPUT_ID]
            self._send(message("/s_new", INPUT, INPUT_NODE, 0, 0, *args))  # head of the root
        return self.input_bus

    def monitor_to(self, out: int) -> None:
        """Where the input is heard (`monitor`): channel `out` and the next,
        0 the hall's pair, the cue's when the input is cued (cue.py)."""
        self.monitor_out = max(0, int(out))
        if self.input is not None:
            self.input["mout"] = self.monitor_out
        if self._input_made:
            self._send(message("/n_set", INPUT_NODE, "mout", self.monitor_out))

    def input_ready(self) -> bool:
        return self.input is not None and self._input_made

    def _load_defs(self) -> None:
        self._loaded = True
        self._load_at = time.monotonic()
        path = self.cache / "jamcoder_meters.scd"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(scd(self._open().getsockname()[1]), encoding="utf-8")
        self.server.loadSynthDef(str(path))

    def _forget(self) -> None:
        """The server is new (or lost our nodes): make them again when needed."""
        with self._lock:
            self.made.clear()
            self._group = False
            self._loaded = self._ready = False  # a new server or sclang: ours again
            self._master_made = self._master_meter = False
            self._input_made = False
            self._master_due = time.monotonic() + 1.0  # the defs first

    def switch(self, on: bool) -> None:
        """The IDE wants levels or not; off frees the meters (and taps stop)."""
        self.enabled = bool(on)
        try:
            self._meter_master(self.enabled)
        except OSError as exc:
            self.report(exc)
        if on or self._sock is None:
            return
        with self._lock:
            made, self._group = self._group, False
            self.made.clear()
            self.levels.clear()
        if not made:  # no group yet: freeing it only gives a FAILURE in the log
            return
        try:
            self._send(message("/n_free", GROUP))
        except OSError:
            pass

    # --- reading ------------------------------------------------------------------------

    def _read_loop(self) -> None:
        names: dict[int, str] = {}
        while True:
            try:
                sock = self._sock
                if sock is None:
                    time.sleep(0.2)
                    continue
                try:
                    data = sock.recv(512)
                except TimeoutError:
                    data = b""
                except OSError:
                    time.sleep(0.2)
                    continue
                now = time.monotonic()
                found = parse(data) if data else None
                if found and found[0] == READY:
                    self._ready = True
                    self.set_master(self.master)
                    self._meter_master(self.enabled)
                wanted = self.enabled or self.input is not None
                level = level_of(*found) if found and wanted else None
                if level is not None:
                    self._last_value = now
                    if level[0] not in names:
                        names = {i: n for n, i in self.ids.items()}
                        names[MASTER_ID] = MASTER_NAME
                        names[INPUT_ID] = INPUT_NAME
                    name = names.get(level[0])
                    if name is not None:
                        with self._lock:
                            peak, rms = self.levels.get(name, [0.0, 0.0])
                            self.levels[name] = [max(peak, level[1]), max(rms, level[2])]
                elif (
                    self.made
                    and now - self._made_at > QUIET_SECONDS
                    and now - self._last_value > QUIET_SECONDS
                ):
                    self._made_at = now
                    self._forget()
                if self._master_due and now > self._master_due:
                    self._master_due = 0.0
                    self.set_master(self.master)
                    self._meter_master(self.enabled)
                if self.input is not None and not self._input_made and self._ready:
                    self.set_input(True, self.input["in"] + 1, bool(self.input["stereo"]),
                                   self.input["gain"], bool(self.input["monitor"]))  # fmt: skip
                if self._loaded and not self._ready and now - self._load_at > RELOAD_SECONDS:
                    self._load_defs()  # sclang was not there yet
                if now - self._gone_check > GONE_CHECK_SECONDS:
                    self._gone_check = now
                    self._free_stopped()
            except Exception as exc:  # never in the way: a meter less
                self.report(exc)
                time.sleep(0.5)

    def _free_stopped(self) -> None:
        """A player that no longer plays loses its meter synth (its bus stays)."""
        playing = set()
        try:
            for player in list(getattr(self.namespace["Clock"], "playing", []) or []):
                name = getattr(player, "id", None)
                if isinstance(name, str):
                    playing.add(name)
        except Exception:
            return
        with self._lock:
            gone = [name for name in self.made if name not in playing]
            for name in gone:
                self.made.discard(name)
                self.levels.pop(name, None)
        for name in gone:
            try:
                self._send(message("/n_free", FIRST_NODE + self.ids[name]))
            except OSError:
                pass

    def take(self) -> dict[str, list[float]]:
        """The loudest values since the last call, by player."""
        with self._lock:
            out, self.levels = self.levels, {}
        return {name: [round(p, 4), round(r, 4)] for name, (p, r) in out.items()}
