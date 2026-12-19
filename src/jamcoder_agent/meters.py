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

The pictures in the editor (`switch_picture`), each a second synth beside a
player's meter: the spectrum splits the same pair into `BANDS` bands, evenly
spaced in pitch. The scope writes the sound into a buffer, from a crossing of
zero upwards on (of the sound without its overtones, so that it is the same
place each time), and sends two periods of it as `POINTS` values.

A name such as "d1+d2" is the sum of these players (a Group in the code): their
pairs are added onto one more pair, with a meter and pictures of its own, in a
group of its own at the end of ours.

`take()` gives {player: [peak, rms]} (0..1, the louder of left and right)
of what came since the last call; "@master" has a third value, how alike left
and right are: 1 the same, 0 unrelated, -1 opposite (gone in mono). Never raises into Renardo.
"""

from __future__ import annotations

import math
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
MASTER_PHASE = 1_999_962
MASTER_ID = 999  # its meter id
INPUT = "jamcoder_input"  # the sound card's input for the looper (looper.py)
INPUT_NAME = "@input"
INPUT_ID = 998
INPUT_NODE = 1_999_950  # at the head of the root: before anything reads its bus
REPLY = "/jc_level"
SPECTRUM = "jamcoder_spectrum"
SPECTRUM_REPLY = "/jc_spectrum"
FIRST_SPECTRUM = 1_998_000  # node of player n's: FIRST_SPECTRUM + n
SCOPE = "jamcoder_scope"
SCOPE_REPLY = "/jc_scope"
FIRST_SCOPE = 1_997_000
POINTS = 128  # of a wave
SILENT = 0.001  # a wave that stays below is a flat line
FIRST_SUM = 1_996_000  # the group of a sum
PICTURES = {"spectrum": (SPECTRUM, FIRST_SPECTRUM), "scope": (SCOPE, FIRST_SCOPE)}
PHASE = "jamcoder_phase"
PHASE_REPLY = "/jc_phase"
BANDS = 24
LOWEST, HIGHEST = 40.0, 16000.0  # Hz: the middle of the first and the last band
QUIETEST, LOUDEST = -72.0, -12.0  # dB a band shows as 0 and 100
READY = "/jc_ready"  # sclang: the defs are on the server
RELOAD_SECONDS = 3.0  # no READY by then (sclang still starting): send the defs again
RATE = 20  # values a second
GROUP = 1_999_980  # ours, at the tail of the root: after Renardo's group 1
FIRST_NODE = 1_999_000  # meter synth n is FIRST_NODE + n
MAX_METERS = 900
SHARE = 0.5  # of Renardo's buses, at most: its notes need the others
QUIET_SECONDS = 3.0  # meters made but no value back: the server is new, start again
GONE_CHECK_SECONDS = 2.0  # how often stopped players lose their meter


# the pair `in`, silent where it is no number: a filter would keep that for ever
CLEAN = "In.ar(in, 2).collect({ |s| Select.ar(CheckBadValues.ar(s, 0, 0) > 0, [s, DC.ar(0)]) })"


def scd(port: int) -> str:
    """The defs, and sclang handing the values on to the agent's `port`."""
    return f"""(
SynthDef(\\{TAP}, {{ |bus = 0, out = 0|
    Out.ar(out, In.ar(bus, 2));
}}).add;
SynthDef(\\{METER}, {{ |in = 0, id = 0|
    SendPeakRMS.kr(In.ar(in, 2), {RATE}, 3, '{REPLY}', id);
}}).add;
SynthDef(\\{SPECTRUM}, {{ |in = 0, id = 0|
    var ratio = ({HIGHEST} / {LOWEST}) ** (1 / {BANDS - 1});
    var clean = {CLEAN};
    var sig = clean.sum * 0.5;
    var bands = BPF.ar(sig, Array.geom({BANDS}, {LOWEST}, ratio), ratio - 1);
    SendReply.kr(Impulse.kr({RATE}), '{SPECTRUM_REPLY}',
        A2K.kr(LagUD.ar(bands.abs, 0.01, 0.08)), id);
}}).add;
SynthDef(\\{SCOPE}, {{ |in = 0, id = 0|
    var clean = {CLEAN};
    var sig = LeakDC.ar(clean.sum * 0.5);
    var buf = LocalBuf(4096).clear;
    var freq = Pitch.kr(sig, 100, 30, 2000, {RATE}, median: 3, ampThreshold: 0.002)[0];
    var len = (2 / freq).clip(0.002, 0.04) * SampleRate.ir;
    var start = Trig1.ar(LPF.ar(sig, (freq * 1.5).clip(40, 3000)), 0.048);
    var done = A2K.kr(Sweep.ar(start, SampleRate.ir)) >= len;
    RecordBuf.ar(sig, buf, loop: 0, trigger: start);
    SendReply.kr(done, '{SCOPE_REPLY}',
        BufRd.kr(1, buf, (0..{POINTS - 1}) / {POINTS - 1} * len, 0, 2), id);
}}).add;
SynthDef(\\{PHASE}, {{ |in = 0|
    var l, r;
    #l, r = {CLEAN};
    SendReply.kr(Impulse.kr(10), '{PHASE_REPLY}',
        A2K.kr(LPF.ar([l * r, l * l, r * r], 0.5)));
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
OSCdef(\\jamcoder_spectra, {{ |msg| NetAddr("127.0.0.1", {int(port)}).sendMsg(*msg) }},
    '{SPECTRUM_REPLY}');
OSCdef(\\jamcoder_scopes, {{ |msg| NetAddr("127.0.0.1", {int(port)}).sendMsg(*msg) }},
    '{SCOPE_REPLY}');
OSCdef(\\jamcoder_phase, {{ |msg| NetAddr("127.0.0.1", {int(port)}).sendMsg(*msg) }},
    '{PHASE_REPLY}');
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


def spectrum_of(address: str, args: list[Any]) -> tuple[int, list[int]] | None:
    """(meter id, 0..100 for each band) of a spectrum's reply."""
    if address != SPECTRUM_REPLY or len(args) != BANDS + 2:
        return None
    out = []
    for value in (float(v) for v in args[2:]):
        level = 20 * math.log10(max(value, 1e-9)) if math.isfinite(value) else QUIETEST
        part = (level - QUIETEST) / (LOUDEST - QUIETEST)
        out.append(round(100 * max(0.0, min(1.0, part))))
    return int(args[1]), out


def wave_of(address: str, args: list[Any]) -> tuple[int, list[int]] | None:
    """(meter id, POINTS values -100..100) of a scope's reply: as high as it
    goes, however loud; how loud it is the level says."""
    if address != SCOPE_REPLY or len(args) != POINTS + 2:
        return None
    values = [float(v) for v in args[2:]]
    peak = max(abs(v) for v in values)
    if not all(map(math.isfinite, values)) or peak < SILENT:
        return int(args[1]), [0] * POINTS
    return int(args[1]), [round(100 * v / peak) for v in values]


def phase_of(address: str, args: list[Any]) -> float | None:
    """-1..1 of the master's reply (node, id, left * right, left², right²,
    averaged); None: another reply, or silence. Over the sum of both, not their
    product: with one side almost silent that says -1 or 1 of its noise."""
    if address != PHASE_REPLY or len(args) != 5:
        return None
    both, left, right = (float(v) for v in args[2:])
    if not math.isfinite(both + left + right) or left + right <= SILENT**2:
        return None
    return max(-1.0, min(1.0, 2 * both / (left + right)))


PICTURE_OF = {SPECTRUM_REPLY: ("spectrum", spectrum_of), SCOPE_REPLY: ("scope", wave_of)}


class Meters:
    """Hooks Renardo once (`install`); `enabled` switches the taps on."""

    def __init__(
        self,
        namespace: dict[str, Any],
        cache: Path,
        report: Callable[[BaseException], None] = lambda exc: None,
    ) -> None:
        self.namespace, self.cache, self.report = namespace, cache, report
        self.enabled = False  # notes get their tap: for the levels or a picture
        self._levels = False  # the IDE wants every player's level
        # the players whose picture it wants, and what came of them
        # ("level": of sums only, a player's comes with all levels)
        self._shown: dict[str, frozenset[str]] = dict.fromkeys((*PICTURES, "level"), frozenset())
        self._sums: dict[str, tuple[str, ...]] = {}  # "d1+d2" wanted: its players
        self._tapped: frozenset[str] = frozenset()  # whose notes a picture needs
        self.pictures: dict[str, dict[str, list[int]]] = {kind: {} for kind in PICTURES}
        self.phase: float | None = None  # the master's, see `take`
        self.buses: dict[str, int] = {}  # player name -> its bus pair
        self.ids: dict[str, int] = {}  # player name -> meter id (and node)
        self.names: dict[int, str] = {MASTER_ID: MASTER_NAME, INPUT_ID: INPUT_NAME}  # id -> name
        self._spare: list[tuple[int, int]] = []  # (bus, id) of sums nobody wants any more
        self._added: dict[str, set[str]] = {}  # sum that runs: the players added up in it
        self.made: set[str] = set()  # players whose meter synth runs
        self.levels: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        # what the IDE wants, changed by its threads and met by the read loop: held
        # around `_lock`, never inside it
        self._switching = threading.RLock()
        # whose note is being made, per thread: the keyboard and previews make
        # notes in their own threads, beside the clock's
        self._making = threading.local()
        self._group = False
        self._left = True  # nodes of ours may be there: an older agent's, or forgotten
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
        name = getattr(player, "id", None)
        if not isinstance(name, str) or not name:
            return
        if not self._levels and name not in self._tapped:
            return
        bus = self._meter_for(name)
        if bus is None:
            return
        from renardo_lib.OSC3 import OSCMessage

        values = [[str(m.address), *m.values()] for m in note.values() if hasattr(m, "address")]
        args = tap_args(values, bus)
        if args is not None:
            tap = OSCMessage("/s_new")
            tap.append(args)
            note.append(tap)

    def _meter_for(self, name: str) -> int | None:
        """The player's bus pair; its meter synth made if it is not there."""
        with self._lock:
            if not self._bus_for(name):
                return None
            if name not in self.made and self._send_meter(name):
                self.made.add(name)
                self._made_at = time.monotonic()
                self._make_sums()
            return self.buses[name] if name in self.made else None

    def _bus_for(self, name: str) -> bool:
        """It has a bus pair and an id of its own, now or before."""
        if name not in self.buses:
            if self._spare:
                self.buses[name], self.ids[name] = self._spare.pop()
            else:
                server, taken = self.server, 2 * len(self.ids)
                whole = server.max_busses + taken
                if len(self.ids) >= MAX_METERS or taken + 2 > SHARE * whole:
                    return False
                server.max_busses -= 2  # the top pair is ours from now on
                self.buses[name] = int(server.max_busses)
                self.ids[name] = len(self.ids)
            self.names[self.ids[name]] = name
        return True

    def _give_back(self, name: str) -> None:
        """A sum nobody wants: the next one takes its bus and id (under the lock)."""
        if name in self.ids:
            number = self.ids.pop(name)
            self.names.pop(number, None)
            self._spare.append((self.buses.pop(name), number))

    def _make_sums(self) -> None:
        """Those wanted of which a player plays, if they are not there, with
        each player that has played (under the lock)."""
        for name, players in self._sums.items():
            if not self.made.intersection(players) or not self._bus_for(name):
                continue
            group, new = FIRST_SUM + self.ids[name], name not in self.made
            if new:
                self._added[name] = set()
                self._send(message("/g_new", group, 1, GROUP))  # after the meters
            for player in players:
                if player in self.buses and player not in self._added[name]:
                    self._added[name].add(player)
                    args = ("bus", self.buses[player], "out", self.buses[name])
                    self._send(message("/s_new", TAP, -1, 0, group, *args))  # before its meter
            if new:
                args = ("in", self.buses[name], "id", self.ids[name])
                self._send(message("/s_new", METER, FIRST_NODE + self.ids[name], 1, group, *args))
                self.made.add(name)
                self._send_pictures(name)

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
            if self._left:  # what is there would be added up once more
                self._left = False
                self._send(message("/error", 0))  # mostly there is nothing to free
                self._send(message("/n_free", GROUP))
                self._send(message("/error", 1))
            self._send(message("/g_new", GROUP, 1, 0))  # tail of the root
        node = FIRST_NODE + self.ids[name]
        args = ("in", self.buses[name], "id", self.ids[name])
        self._send(message("/s_new", METER, node, 0, GROUP, *args))
        self._send_pictures(name)
        return True

    def _send_pictures(self, name: str) -> None:
        for kind, shown in self._shown.items():
            if name in shown:
                self._send_picture(kind, name)

    def _send_picture(self, kind: str, name: str) -> None:
        if kind not in PICTURES:  # a level: its meter is there
            return
        synth, first = PICTURES[kind]
        # a sum's after what adds it up
        place = (1, FIRST_SUM + self.ids[name]) if name in self._sums else (0, GROUP)
        args = ("in", self.buses[name], "id", self.ids[name])
        self._send(message("/s_new", synth, first + self.ids[name], *place, *args))

    def _free_picture(self, kind: str, name: str) -> None:
        if kind in PICTURES:
            self._send(message("/n_free", PICTURES[kind][1] + self.ids[name]))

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
            self._send(message("/s_new", PHASE, MASTER_PHASE, 1, MASTER_GROUP, "in", 0))
        else:
            self._send(message("/n_free", MASTER_METER))
            self._send(message("/n_free", MASTER_PHASE))
            self.phase = None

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
            self._group, self._left = False, True
            self._loaded = self._ready = False  # a new server or sclang: ours again
            self._master_made = self._master_meter = False
            self._input_made = False
            self._master_due = time.monotonic() + 1.0  # the defs first

    def switch_picture(self, kind: str, players: frozenset[str]) -> None:
        """The players (or sums of them, "d1+d2") whose picture (PICTURES) the
        IDE wants; nobody else's is measured. "level": the sums whose level
        comes with the players'."""
        with self._switching:
            if players != self._shown[kind]:
                self._switch_picture(kind, players)
                self._switched()

    def _switch_picture(self, kind: str, players: frozenset[str]) -> None:
        with self._lock:
            before = self._shown[kind]
            self._shown[kind] = players
            for name in before - players:
                self.pictures.get(kind, {}).pop(name, None)
            wanted = frozenset().union(*self._shown.values())
            sums = {n: tuple(dict.fromkeys(filter(None, n.split("+")))) for n in wanted if "+" in n}
            self._tapped = wanted.union(*sums.values())
            for name in self._sums.keys() - sums.keys():
                if name in self.made:
                    self._free(name)
                self._give_back(name)
            self._sums = sums
            for name in (before ^ players) & self.made:  # the others: with their meter
                try:
                    if name in players:
                        self._send_picture(kind, name)
                    else:
                        self._free_picture(kind, name)
                except OSError as exc:
                    self.report(exc)
            self._make_sums()

    def switch(self, on: bool) -> None:
        """The IDE wants levels or not."""
        with self._switching:
            if on and not self._levels:
                with self._lock:
                    self.levels.clear()  # old peaks: nobody took them
            self._levels = bool(on)
            self._switched()

    def _switched(self) -> None:
        """Nobody wants anything: the meters go (and taps stop). Under `_switching`."""
        on = self._levels or any(self._shown.values())
        self.enabled = on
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
            for found in self.pictures.values():
                found.clear()
        if not made:  # no group yet: freeing it only gives a FAILURE in the log
            return
        try:
            self._send(message("/n_free", GROUP))
        except OSError:
            pass

    # --- reading ------------------------------------------------------------------------

    def _hear(self, found: tuple[str, list[Any]], now: float) -> None:
        """sclang has the defs, or a player's picture or the master's phase came."""
        if found[0] == READY:
            self._ready = True
            self.set_master(self.master)
            with self._switching:
                self._meter_master(self.enabled)
            return
        if found[0] == PHASE_REPLY:
            self.phase = phase_of(*found)
        kind, read = PICTURE_OF.get(found[0], ("", None))
        values = read(*found) if read is not None else None
        if values is None:
            return
        self._last_value = now
        name = self.names.get(values[0])
        if name in self._shown[kind]:
            with self._lock:
                self.pictures[kind][name] = values[1]

    def _read_loop(self) -> None:
        while True:
            try:
                sock = self._sock
                if sock is None:
                    time.sleep(0.2)
                    continue
                try:
                    data = sock.recv(8192)  # a wave has some 700 bytes
                except TimeoutError:
                    data = b""
                except OSError:
                    time.sleep(0.2)
                    continue
                now = time.monotonic()
                found = parse(data) if data else None
                if found:
                    self._hear(found, now)
                wanted = self.enabled or self.input is not None
                level = level_of(*found) if found and wanted else None
                if level is not None:
                    self._last_value = now
                    name = self.names.get(level[0])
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
                    with self._switching:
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
            for name in list(self.made):
                if playing.isdisjoint(self._sums.get(name, (name,))):
                    self._free(name)

    def _free(self, name: str) -> None:
        """Its meter and pictures go (under the lock)."""
        self.made.discard(name)
        self.levels.pop(name, None)
        for found in self.pictures.values():
            found.pop(name, None)
        try:
            if name in self._sums:  # all in its group
                self._send(message("/n_free", FIRST_SUM + self.ids[name]))
                return
            self._send(message("/n_free", FIRST_NODE + self.ids[name]))
            for kind, shown in self._shown.items():
                if name in shown:
                    self._free_picture(kind, name)
        except OSError:
            pass

    def take_pictures(self, kind: str) -> dict[str, list[int]]:
        """The newest one of each player that has one since the last call."""
        with self._lock:
            out, self.pictures[kind] = self.pictures[kind], {}
        return out

    def take(self) -> dict[str, list[float]]:
        """The loudest values since the last call, by player."""
        with self._lock:
            out, self.levels = self.levels, {}
        found = {name: [round(p, 4), round(r, 4)] for name, (p, r) in out.items()}
        if MASTER_NAME in found and self.phase is not None:
            found[MASTER_NAME].append(round(self.phase, 2))
        return found
