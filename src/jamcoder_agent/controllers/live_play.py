"""Play Renardo synths live from a MIDI keyboard, without the clock's latency.

Renardo's clock processes every note 0.25 s ahead (`Clock.latency`) and sends
it with a timestamp, which is right for patterns and far too late for keys.
This module builds the very same OSC bundle a Player would send (synth plus
its effect chain, see `Server.get_bundle`) and sends it with timestamp 0, which
SuperCollider plays at once. Parameters are evaluated per note like in a
Player, so TimeVars (var, linvar, knobs as jcmidi.cc(21)) stay live.

    jckey.synth(pluck, amp=0.8, sus=1, lpf=2000, room=0.3)  # jckey: the keyboard
    jckey.synth(pads, sus=4, room=0.6)       # another sound, like >>
    jckey.set(lpf=jcmidi.cc(21).hz(200, 8000))      # change single parameters
    jckey.hold = False                       # the synth's own length, not the key's
    jckey.release = 0.5                      # the fade after key up, in seconds
    jckey.stats()                            # how long Python takes per note

Runs inside the Renardo process. Needs mido (with python-rtmidi) only for the
MIDI input; `jckey.note(60)` plays without any keyboard.
"""

from __future__ import annotations

import contextlib
import math
import socket
import threading
import time
from pathlib import Path
from typing import Any

from ..oscmsg import bundle, message, typed
from .arpeggio import Arpeggiator, rate_beats

LOG_LEVELS = {"quiet": 0, "normal": 1, "verbose": 2, "debug": 3}
SKIP_PORTS = ("midi through", "nanokontrol")
PREFERRED_PORTS = ("keystation",)
SAMPLE_SYNTHS = ("play", "play1", "play2", "loop")  # no pitch: their degree picks a sample
RECENT_NOTES = 8
# a note this part of a bar before a recording's start counts as on it (an
# eager first note, half a beat in 4/4); earlier ones are the count-in
EARLY = 1 / 8
# a stop in the first half of a bar ends the take at the bar line before:
# what was struck after it (the next round's start, mostly) goes; so does a
# note this part of a bar before the end (the next round's eager first note)
LATE_STOP = 1 / 2
EAGER_END = 1 / 32
CLICK_HIGH, CLICK_LOW = 84, 79  # the count-in: C6 on the one, G5 on the other beats
RELEASE_SECONDS = 0.2  # a key let go fades out in this time
RELEASE_DEF = "jamcoder_release"
# Renardo's synths have no gate: their length is fixed when they start. A key
# let go puts this synth right after the note's own one in its group; it fades
# the note's bus out, and Renardo's makeSound frees the group once it is
# silent (effects such as reverb ring out). Compiled by sclang (SCgf 2) from:
#   SynthDef(\jamcoder_release, { |bus = 0, rel = 0.2|
#       var sig = In.ar(bus, 2);
#       ReplaceOut.ar(bus, sig * EnvGen.kr(Env([1, 0], [rel], -4)));
#   })
RELEASE_BYTES = bytes.fromhex(
    "53436766000000020001106A616D636F6465725F72656C65617365000000053F80000000000000C2C6000040"
    "A00000C080000000000002000000003E4CCCCD0000000203627573000000000372656C000000010000000607"
    "436F6E74726F6C0100000000000000020000010102496E020000000100000002000000000000000000000202"
    "06456E7647656E010000000D000000010000FFFFFFFF00000000FFFFFFFF00000000FFFFFFFF00000001FFFF"
    "FFFF00000000FFFFFFFF00000001FFFFFFFF00000000FFFFFFFF00000000FFFFFFFF00000002FFFFFFFF0000"
    "0002FFFFFFFF000000010000000000000001FFFFFFFF00000003FFFFFFFF00000004010C42696E6172794F70"
    "5547656E020000000200000001000200000001000000000000000200000000020C42696E6172794F70554765"
    "6E020000000200000001000200000001000000010000000200000000020A5265706C6163654F757402000000"
    "030000000000000000000000000000000000030000000000000004000000000000"
)


# Held keys: Renardo's synths have no gate, their length is fixed when they
# start. These have a gate variant (hold_synths.scd): the same sound, held
# until the key is let go, then its own release.
GATE_SYNTHS = ("pads", "keys", "saw", "bass", "ambi", "viola")
GATE_PREFIX = "jamcoder_hold_"
GATE_FILE = Path(__file__).with_name("hold_synths.scd")
GATE_WAIT_SECONDS = 60.0  # the server may still start: the fade def is sent until then
GATE_PROBE_NODE = 1_999_996  # next to synthcheck's and bounce's own
# These die away by themselves: held, they play their own length, and a key
# let go fades what is left.
DECAYING_SYNTHS = ("pluck", "blip", "piano", "epiano", "sinepad")
# These are stretched to max_hold_beats while a key is held. A long sus
# changes many synths: an attack that grows with it, a filter that opens
# with it, levels far above 1. Rendered offline with sus 0.5 s and 16 s
# (2026-12-11, renardo_lib 0.9.13), these sounded alike in the first 0.4 s;
# any synth not here plays its own length, like DECAYING_SYNTHS.
STRETCH_SYNTHS = frozenset({
    "abass", "acidbass", "alva", "angel", "arpy", "bassguitar", "bchaos", "bell",
    "bellmod", "benoit", "birdy", "blips", "borgan", "bounce", "bphase", "charm",
    "chipsy", "click", "cluster", "cs80lead", "dafbass", "dirt", "donk", "donorgan",
    "dust", "ebass", "ecello", "faim", "filthysaw", "flute", "fm", "fmbass", "fmrhodes",
    "four", "fuzz", "garfield", "glitchbass", "gong", "hoover", "jbass", "keys", "ladder",
    "lapin", "lazer", "linesaw", "longsaw", "marimba", "mhpad", "mhping", "moogpluck",
    "noise", "noisynth", "nylon", "organ2", "orient", "pasha", "pbass", "phazer",
    "pianovel", "pink", "pmcrotal", "ppad", "prayerbell", "prophet", "pulse", "quin",
    "radio", "rave", "razz", "rhodes", "rhpiano", "risseto", "rissetobell", "rlead",
    "rsaw", "rsin", "saw", "sawbass", "scatter", "sillyvoice", "sine", "siren", "snick",
    "sosbell", "space", "spick", "sputter", "square", "ssaw", "star", "steeldrum",
    "strings", "subbass", "subbass2", "supersaw", "total", "tremsynth", "tribell",
    "tritri", "triwave", "twang", "tworgan", "tworgan2", "tworgan3", "tworgan4",
    "varicelle", "vibass", "vinsine", "windmaker", "wobble", "wobblebass", "wsaw",
    "wsawbass", "zap",
})  # fmt: skip
SUSTAIN_PEDAL = 64  # CC: 64 and above is down
MOD_WHEEL = 1  # CC
VOLUME_CC = 7  # the volume fader of most keyboards, the Keystation's too
LEARN_NOT = (64, 120, 123)  # sustain, sound off, notes off: never learned
BEND_RANGE = 2.0  # semitones the pitch wheel bends up and down
# A note's last synth: Renardo's makeSound, or the cue's copy (cue.py)
EXITS = ("makeSound", "jamcoder_makesound_cue")

# In place of Renardo's startSound (hold_synths.scd): bends and modulates.
LIVE_START = "jamcoder_live_start"
DEFAULT_GROUP = 1  # Renardo puts each note's group in it
# Renardo's makeSound frees a note's group after sus * 8 seconds, held or not:
# a held key gets this much (a safety net), its end comes with the key.
GATE_LIMIT_SECONDS = 600.0


def gate_bundle(decoded: list, synth: str, variant: str) -> bytes:
    """A note's bundle (as decodeOSC gives it) with the synth swapped for its
    gate variant, to be played at once; makeSound waits for the key."""
    return live_bundle(decoded, synth, variant)


def live_bundle(
    decoded: list,
    synth: str,
    variant: str | None = None,
    start: list[Any] | None = None,
    at: float = 0.0,
) -> bytes:
    """A note's bundle (as decodeOSC gives it), to be played at once (or at
    the wall time `at`). `variant`: the synth's gate variant in its place,
    makeSound waits for the key. `start`: LIVE_START in place of startSound,
    with these arguments (pairs of name and float) added."""
    messages = []
    for item in decoded[2:]:
        address, tags, *args = item
        if address == "/s_new" and args and variant is not None and args[0] == synth:
            args = [variant, *args[1:]]
        elif address == "/s_new" and args and variant is not None and args[0] in EXITS:
            if "sus" in args:
                args = list(args)
                args[args.index("sus") + 1] = GATE_LIMIT_SECONDS / 8
        elif address == "/s_new" and args and start is not None and args[0] == "startSound":
            args = [LIVE_START, *args[1:], *start]
            tags = tags + "sf" * (len(start) // 2)
        messages.append(typed(address, tags, args))
    return bundle(*messages, at=at)


def bend_ratio(amount: float, semitones: float = BEND_RANGE) -> float:
    """The pitch wheel (-1 to 1) as a factor on the frequency."""
    return 2.0 ** (max(-1.0, min(1.0, amount)) * semitones / 12.0)


QUIET = message("/error", -1)
"""First in a bundle: scsynth does not report its failures. A key let go may
find its note already ended (died away, or panic), which is fine."""


def cue_context() -> Any:
    """Notes built in here are the keyboard's, for cueing; nothing without it."""
    from .. import cue

    found = cue.ACTIVE
    return found.building(cue.KEYBOARD) if found is not None else contextlib.nullcontext()


def quietly(*messages: bytes) -> bytes:
    return bundle(QUIET, *messages)


def gate_off(node: int) -> bytes:
    return quietly(message("/n_set", int(node), "gate", 0))


def _setting() -> str:
    """The keyboard port from the IDE's settings ("" without the IDE)."""
    try:
        from . import keyboard_port
    except ImportError:  # loaded on its own, outside the agent's package
        return ""
    return keyboard_port


def _more_setting() -> list[str]:
    """Further keyboard ports from the IDE's settings."""
    try:
        from . import keyboard_more
    except ImportError:
        return []
    return list(keyboard_more)


def _log_level(value: Any) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    return int(text) if text.isdigit() else LOG_LEVELS.get(text, 1)


def midi_to_freq(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69.0) / 12.0)


def velocity_gain(velocity: int, amount: float) -> float:
    """1.0 at full velocity; `amount` 0 ignores velocity, 1 follows it fully."""
    amount = min(max(float(amount), 0.0), 1.0)
    v = min(max(int(velocity), 0), 127) / 127.0
    return (1.0 - amount) + amount * v


def choose_port(names: list[str], wanted: str | None = None) -> str | None:
    """Pick an input: `wanted` as a substring, else a Keystation, else the first
    port that is neither MIDI Through nor the nanoKONTROL2."""
    lowered = [(name, name.lower()) for name in names]
    if wanted:
        try:
            from . import find_port  # also finds a name stored with old ALSA numbers
        except ImportError:  # loaded on its own, outside the agent's package
            return next((name for name, low in lowered if wanted.lower() in low), None)
        return find_port(names, wanted)
    for pref in PREFERRED_PORTS:
        for name, low in lowered:
            if pref in low:
                return name
    for name, low in lowered:
        if not any(skip in low for skip in SKIP_PORTS):
            return name
    return None


def _plain(value: Any) -> bool:
    """A value JSON can carry as it is."""
    return isinstance(value, (int, float, str, bool)) or value is None


def _synth_name_and_params(synth: Any) -> tuple[str, dict[str, Any]]:
    """Accepts pluck, pluck(sus=2) (a SynthDefProxy) or "pluck"."""
    if isinstance(synth, str):
        return synth, {}
    if callable(synth) and not hasattr(synth, "name"):
        return getattr(synth, "__name__", "?"), {}  # e.g. the play() function
    kwargs = getattr(synth, "kwargs", None)
    name = getattr(synth, "name", None) or str(synth)
    return str(name), dict(kwargs or {})


def note_nodes(decoded: Any, synth: str) -> tuple[int, int | None, int | None]:
    """(group, the synth's node, its bus) of a note bundle as decodeOSC gives
    it: ['#bundle', time, ['/g_new', tags, group, ...], ['/s_new', tags,
    name, node, action, target, 'bus', bus, ...], ...]."""
    group = int(decoded[2][2])
    for msg in decoded[3:]:
        if msg[0] == "/s_new" and msg[2] == synth:
            args = msg[2:]
            bus = args[args.index("bus") + 1] if "bus" in args else None
            return group, int(msg[3]), None if bus is None else int(bus)
    return group, None, None


def release_packet(node: int, bus: int, seconds: float, with_def: bool = False) -> bytes:
    """The release synth, right after `node`. Quiet, for a note that has died
    away already. `with_def`: sends the def first and starts the synth once
    the server has it; that start comes later, outside the bundle, so it is
    only for the first time (the def is sent when LivePlay starts)."""
    start = message("/s_new", RELEASE_DEF, -1, 3, int(node), "bus", int(bus), "rel", float(seconds))
    if with_def:
        return message("/d_recv", RELEASE_BYTES, start)
    return quietly(start)


def counted(rec: dict[str, Any] | None) -> int:
    """Notes a recording has so far, without those of the count-in."""
    if rec is None:
        return 0
    first = rec["start"] - rec["bar"] * EARLY
    return sum(1 for entry in rec["notes"] if entry[0] >= first)


def clicks(click: Any) -> str:
    """A recording's click: "count-in" (until the start, the default),
    "through" (on to its end) or "off"; true and false as count-in and off."""
    if click is True or click is None:
        return "count-in"
    if click is False:
        return "off"
    return str(click) if str(click) in ("count-in", "through", "off") else "count-in"


def take_end(rec: dict[str, Any], end: float) -> float | None:
    """Where a take ends, in beats from its start: after its `bars` if it
    has a length; stopped in the first half of a bar (late), at the bar line
    before; else None (the bar the stop fell in is played to its end)."""
    bar = rec["bar"]
    if rec.get("bars"):
        return float(rec["bars"]) * bar
    played = end - rec["start"]
    whole = math.floor(played / bar + 1e-9)
    if whole >= 1 and played - whole * bar < bar * LATE_STOP:
        return whole * bar
    return None


def take(rec: dict[str, Any], end: float) -> dict[str, Any]:
    """The notes of a recording relative to its start, as whole bars. A note
    struck a little before the start (an eager first note) counts as on it;
    a key still down ends with the recording. A take with a length, or one
    stopped a little late, ends on its bar line (`take_end`): notes after it
    go, and held ones end there."""
    start, bar = rec["start"], rec["bar"]
    early = bar * EARLY
    line = take_end(rec, end)
    last = line - bar * EAGER_END if line is not None else math.inf
    notes = []
    for beat, note, velocity, length in rec["notes"]:
        if beat < start - early:  # the count-in (the same limit as `counted`)
            continue
        at = max(0.0, beat - start)
        if at > 0 and at >= last:  # after the end, or the next round's eager first note
            continue
        held = length if length is not None else max(0.0, end - beat)
        if line is not None:
            held = min(held, line - at)
        notes.append({"beat": at, "note": note, "velocity": velocity, "length": held})
    if line is not None:
        bars = max(1, round(line / bar))
    else:
        played = max(end - start, max((n["beat"] + 1e-6 for n in notes), default=0.0))
        bars = max(1, math.ceil(played / bar - 1e-6))
    out = {"notes": notes, "bars": bars, "beats_per_bar": bar, "start": start}
    if rec.get("bars"):
        out["fixed"] = True  # its length was asked for: kept whole
    if rec.get("arp"):  # played by the arpeggiator: its step and settings
        out["arp"] = dict(rec["arp"])
    return out


BRIDGE_AHEAD = 0.08  # seconds: a bridged note is sent so early, with its time
BRIDGE_BARS = 2  # a bridge no player takes over from ends after so many bars


def bridge_notes(
    notes: list[dict[str, Any]], origin: float, length: float, since: float, until: float
) -> list[tuple[float, int, int, float]]:
    """(beat, note, velocity, length) of a take looped from `origin`, `length`
    beats a round, for the notes heard from `since` until before `until`."""
    if not notes or length <= 0 or until <= since:
        return []
    out = []
    first = math.floor((since - origin) / length)
    rounds = math.ceil((until - since) / length) + 1
    for k in range(first, first + rounds + 1):
        for n in notes:
            beat = origin + k * length + float(n["beat"])
            if since <= beat < until:
                out.append((beat, int(n["note"]), int(n["velocity"]), float(n["length"])))
    return sorted(out)


def click_voice(name: str, say: Any = lambda level, text: None) -> RenardoVoice | None:
    """A voice of its own for a count-in's click (its Player's name starts
    with "_", so its notes are not shown); None if Renardo has none."""
    try:
        voice = RenardoVoice(name)
        voice.configure("blip", {"amp": 0.6, "sus": 0.15}, replace=True)
        return voice
    except Exception as exc:
        say(1, f"no click: {exc!r}")
        return None


def count_in(
    clock: Any, voice: Any, start: float, bar: float, going: Any,
    say: Any = lambda level, text: None, since: float = -math.inf, on_start: bool = True,
    through: bool = False,
) -> None:  # fmt: skip
    """A click on each beat from `since` until `start` (the one of the
    recording: the last click; not with `on_start=False`), higher on the
    one, while `going()`; `through`: on past the start, as long as it goes
    (a metronome for the whole take). Waits for the beat one hears
    (`clock.beat()`) and plays at once, like a key."""
    clicked = -math.inf
    since = math.ceil(since) if math.isfinite(since) else -math.inf
    while going():
        try:
            now = clock.beat()
            # the next whole beat; waking a hair early must not click it twice
            beat = max(math.floor(now + 1e-6) + 1, clicked + 1, since)
            if not through and (beat > start or (beat >= start and not on_start)):
                return
            time.sleep(max(0.0, (beat - now) * 60.0 / clock.bpm()))
            if not going():
                return
            accent = beat % bar == 0
            voice.play(CLICK_HIGH if accent else CLICK_LOW, 1.0 if accent else 0.7)
            clicked = beat
            if beat >= start and not through:
                return
        except Exception as exc:  # no click is better than a broken Renardo
            say(1, f"click failed: {exc!r}")
            return


class RenardoVoice:
    """Turns a note into Renardo's OSC bundle and sends it immediately."""

    def __init__(self, name: str = "_live_play") -> None:
        from renardo_lib.OSC3 import decodeOSC
        from renardo_lib.Patterns import PGroup
        from renardo_lib.runtime import Player, SynthDefs

        self._Player = Player
        self._synthdefs = SynthDefs
        self._PGroup = PGroup
        self._decode = decodeOSC
        self._release_def = False  # the server has the release synth
        self._lock = threading.Lock()
        # A Player that is never scheduled: it only holds the attributes and
        # evaluates them per note, exactly like a running Player would.
        self.player = Player(name)
        self.player.reset()
        self.server = self.player.metro.server
        self.synth_name = "pluck"
        self._sock: socket.socket | None = None  # for the release synth (a blob)
        self.gates: set[str] = set()  # synths whose gate variant the server has
        self.live_start = False  # the server has LIVE_START (same file as the gates)
        self.bend_ratio, self.mod_amount = 1.0, 0.0

    def load_gates(self) -> None:
        """Let sclang compile the gate variants; ask the server in a thread
        which ones it has (until then a held key plays the old way)."""
        from .. import sclang_pipe

        names = [GATE_PREFIX + name for name in GATE_SYNTHS]
        sclang_pipe.QUIET_NAMES.update(names)  # the questions stay out of the log
        threading.Thread(target=self._load_release, daemon=True,
                         name="live-release").start()  # fmt: skip
        threading.Thread(target=self._ask_gates, args=(names,), daemon=True,
                         name="live-gates").start()  # fmt: skip

    def _load_release(self) -> None:
        """Give the server the fade for any other synth, until it says /done:
        a def sent while scsynth still boots is lost. Until then each fade
        sends the def along (release_packet's `with_def`)."""
        from ..bounce import Server, _about

        server = Server(str(self.server.addr), int(self.server.port))
        try:
            deadline = time.monotonic() + GATE_WAIT_SECONDS
            while time.monotonic() < deadline and not self._release_def:
                answer = server.ask(message("/d_recv", RELEASE_BYTES), _about("/d_recv"), 1.0)
                if answer[:1] == ["/done"]:
                    self._release_def = True
            if not self._release_def:
                print("[live] the fade synth is not on the server yet", flush=True)
        except Exception as exc:
            print(f"[live] fade synth not sent: {exc!r}", flush=True)
        finally:
            server.close()

    def _ask_gates(self, names: list[str]) -> None:
        from ..synthcheck import Probe, load_until

        # its own node: Renardo's synth check probes at the same time
        probe = Probe(str(self.server.addr), int(self.server.port), node=GATE_PROBE_NODE)
        try:
            have = load_until(probe, names, lambda: self.server.loadSynthDef(str(GATE_FILE)))
            self.gates.update(name[len(GATE_PREFIX) :] for name in have)
            self.live_start = len(have) == len(names)  # compiled with them, before them
            held = ", ".join(sorted(self.gates)) or "none"
            print(f"[live] held keys with a gate: {held}", flush=True)
        except Exception as exc:
            print(f"[live] gate synths not asked for: {exc!r}", flush=True)
        finally:
            probe.close()

    def can_gate(self) -> bool:
        return self.synth_name in self.gates

    def bend(self, ratio: float) -> None:
        """Bend every note of the keyboard, sounding and to come."""
        self.bend_ratio = float(ratio)
        self._control("jamcoder_bend", self.bend_ratio)

    def modulate(self, amount: float) -> None:
        """The mod wheel's vibrato (0 to 1) on every note of the keyboard."""
        self.mod_amount = float(amount)
        self._control("jamcoder_mod", self.mod_amount)

    def _control(self, name: str, value: float) -> None:
        if self.live_start:
            self._send(quietly(message("/n_set", DEFAULT_GROUP, name, value)))

    def _send(self, data: bytes) -> None:
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.sendto(data, (str(self.server.addr), int(self.server.port)))

    def beat(self) -> float:
        """The beat one hears now. Clock.now() is the block being planned, which
        is `latency` ahead; _now() is the clock's time, the sound follows it
        by `latency` (see renardo-internals.md)."""
        clock = self.player.metro
        now = clock._now() if hasattr(clock, "_now") else clock.now()
        return float(now) - float(clock.latency) * float(clock.get_bpm()) / 60.0

    def bar_length(self) -> float:
        return float(self.player.metro.bar_length())

    def bpm(self) -> float:
        return float(self.player.metro.get_bpm())

    def configure(self, synth: str, params: dict[str, Any], replace: bool) -> None:
        if synth in SAMPLE_SYNTHS or synth not in self._synthdefs:
            raise ValueError(f"not a playable synth: {synth!r}; try pluck, pads or keys")
        with self._lock:
            p = self.player
            if replace:
                p.reset()
            p.synthdef = synth
            if replace or "scale" in params:
                p.scale = params.pop("scale", self._Player.default_scale)
            if replace or "root" in params:
                p.root = params.pop("root", self._Player.default_root)
            for key, value in params.items():
                setattr(p, key, value)
            self.synth_name = synth

    def play(
        self,
        note: float,
        gain: float,
        sus_beats: float | None = None,
        gate: bool = False,
        at: float = 0.0,
    ) -> Any:
        """Send one note now (or to be heard at the wall time `at`); returns
        what release() needs to end it, or None. `gate`: its gate variant,
        held until release()."""
        with self._lock:
            p = self.player
            p.event_n = 0  # parameters are constants or TimeVars: take element 0
            p.get_event()
            packet = {}
            for key, value in p.event.items():
                if isinstance(value, self._PGroup):
                    value = value[0] if len(value) else 0
                packet[key] = value
            if sus_beats is not None:
                packet["sus"] = sus_beats
            packet["amp"] = packet.get("amp", 1) * packet.get("amplify", 1) * gain
            message = p.new_message_header(packet)
            if message.get("amp", 0) <= 0:
                return None
            message["freq"] = midi_to_freq(note)
            message["midinote"] = note
            synth = p.get_synth_name()
            with cue_context():  # the keyboard may be cued (cue.py)
                notes = self.server.get_bundle(synth, message, timestamp=at)
        gated = gate and synth in self.gates
        if gated or self.live_start:
            try:
                decoded = self._decode(notes.getBinary())
                start = None
                if self.live_start:
                    start = ["jamcoder_bend", self.bend_ratio, "jamcoder_mod", self.mod_amount]
                variant = GATE_PREFIX + synth if gated else None
                data = live_bundle(decoded, synth, variant, start, at)
                group, node, bus = note_nodes(decoded, synth)
                self._send(data)
                return (group, node, bus, True) if gated else (group, node, bus)
            except Exception as exc:  # then as Renardo sends it
                print(f"[live] the note as Renardo plays it: {exc!r}", flush=True)
        self.server.sendOSC(notes)
        try:
            return note_nodes(self._decode(notes.getBinary()), synth)
        except Exception as exc:  # the note plays, but key-up cannot end it
            print(f"[live] no group id, hold will not release: {exc!r}", flush=True)
            return None

    def release(self, handle: Any, seconds: float = 0.0) -> None:
        """End a note: fade it out in `seconds`, or free it at once (0). A
        gate note goes on to its own release (and is freed at once by 0)."""
        group, node, bus = handle[:3]
        if len(handle) > 3 and seconds > 0 and node is not None:
            try:
                self._send(gate_off(node))
                return
            except Exception as exc:
                print(f"[live] gate not closed, the note is cut: {exc!r}", flush=True)
        if seconds > 0 and node is not None and bus is not None:
            try:
                self._send(release_packet(node, bus, seconds, not self._release_def))
                return
            except Exception as exc:  # then without a fade
                print(f"[live] no fade, the note is cut: {exc!r}", flush=True)
        self._send(quietly(message("/n_free", int(group))))


class LivePlay:
    """A MIDI keyboard that plays a Renardo synth without the clock's latency."""

    _active: LivePlay | None = None

    def __init__(
        self,
        synth: Any = "pluck",
        port_name: str | None = None,
        hold: bool = True,
        velocity: float = 1.0,
        transpose: int = 0,
        log: str | int = "normal",
        voice: Any = None,
        connect: bool = True,
        dock: bool | None = None,
        **params: Any,
    ) -> None:
        # dock: the IDE shows its keyboard docked (True) or in a window
        # (False); None leaves it to the IDE (a window, unless changed there)
        self.dock = dock
        if LivePlay._active is not None:
            LivePlay._active.close()
        LivePlay._active = self
        self.log = log
        self.hold = hold  # a note lasts as long as its key; False: the synth's own length
        self.release = RELEASE_SECONDS  # the fade when a key is let go
        self.velocity = velocity
        self.transpose = int(transpose)
        self.max_hold_beats = 32.0
        self.bend_range = BEND_RANGE  # semitones up and down
        # the volume fader (CC 7) sets how loud the keyboard plays, with the
        # curve of .amp(); full until it is moved. False: jckey.volume is free
        # for other things (d1 >> play(..., amp=jckey.volume.amp()))
        self.own_volume = True
        self.level = 1.0
        self._ccs: dict[int, Any] = {}  # CC number -> Control (jckey.cc(7), jckey.volume)
        self._cc_values: dict[int, float] = {}  # the last value of every CC, 0..1
        self._voice = voice if voice is not None else RenardoVoice()
        if voice is None:
            try:
                self._voice.load_gates()
            except Exception as exc:  # held keys then play the old way
                self._print(1, f"no gate synths: {exc!r}")
        self.pedal = False  # the sustain pedal is down: let go keys sound on
        self._sustained: list[Any] = []  # notes the pedal holds
        self._port = None
        self._more: dict[str, Any] = {}  # further keyboard inputs: name -> port
        self.port_name: str | None = None
        self.wanted_port: str | None = port_name  # from live code; None = the IDE's setting
        self._recent: list[int] = []  # the last notes played, for the IDE
        self._played = 0
        self._pressed: set[int] = set()  # keys down now (MIDI or the IDE's keyboard)
        self._rec: dict[str, Any] | None = None  # a recording, armed or running
        self._click: Any = None  # the count-in's voice
        # a looped take played on by the live voice from its end until its
        # player takes over (Renardo starts a new player a little later)
        self._bridge: dict[str, Any] | None = None
        self._metro: object | None = None  # the metronome's turn while it clicks
        self._held: dict[int, list[Any]] = {}  # key -> its notes still sounding
        self._times: list[float] = []
        self._lock = threading.Lock()
        self._midi_wanted = connect  # False: played from code only, no port is opened
        # jckey.arp.on = True: held keys play as an arpeggio (arpeggio.py)
        self.arp = Arpeggiator(self._arp_play, self._arp_clock, self._print)
        self.synth(synth, **params)
        if connect:
            self.connect(port_name)

    # --- logging ----------------------------------------------------------------

    @property
    def log(self) -> int:
        return self._log

    @log.setter
    def log(self, value: str | int) -> None:
        self._log = _log_level(value)

    def _print(self, level: int, text: str) -> None:
        if self._log >= level:
            print(f"[live] {text}", flush=True)

    # --- sound ----------------------------------------------------------------

    def synth(self, synth: Any, **params: Any) -> LivePlay:
        """Choose the sound, like `>>`: unnamed parameters fall back to defaults."""
        name, proxy_params = _synth_name_and_params(synth)
        proxy_params.update(params)
        self._base = dict(proxy_params)  # what the live effects come on top of
        fx = dict(getattr(self, "fx", {}))
        self._voice.configure(name, {**proxy_params, **fx}, replace=True)
        self._print(1, f"synth {name}")
        return self

    def set_fx(self, **params: Any) -> LivePlay:
        """Live effects on top of the synth (`lpf=800, room=0.4`); the ones
        no longer named go back to the synth's own values."""
        self.fx = dict(params)
        name = getattr(self._voice, "synth_name", "") or "pluck"
        base = dict(getattr(self, "_base", {}))
        self._voice.configure(name, {**base, **self.fx}, replace=True)
        return self

    def set(self, **params: Any) -> LivePlay:
        """Change single parameters and keep the others."""
        name = getattr(self._voice, "synth_name", "")
        self._voice.configure(name, dict(params), replace=False)
        return self

    # --- notes ------------------------------------------------------------------

    def note(self, note: int, velocity: int = 100) -> None:
        """Play a note from code (also used by the MIDI input)."""
        start = time.perf_counter()
        gain = velocity_gain(velocity, self.velocity)
        if self.own_volume:
            gain *= self.level
        gate, sus = self._hold_mode()
        try:
            if gate:
                group = self._voice.play(note + self.transpose, gain, sus, gate=True)
            else:
                group = self._voice.play(note + self.transpose, gain, sus)
        except Exception as exc:  # never break Renardo
            self._print(1, f"note failed: {exc!r}")
            return
        elapsed = (time.perf_counter() - start) * 1000.0
        with self._lock:
            self._times.append(elapsed)
            del self._times[:-200]
            self._recent.append(int(note) + self.transpose)
            del self._recent[:-RECENT_NOTES]
            self._played += 1
            if self.hold and group is not None:
                self._held.setdefault(note, []).append(group)
        self._print(3, f"note {note} vel {velocity} {elapsed:.2f} ms")

    def _hold_mode(self) -> tuple[bool, float | None]:
        """(play the gate variant, the sus to send) for a key that goes down."""
        if not self.hold:
            return False, None
        name = getattr(self._voice, "synth_name", "")
        can_gate = getattr(self._voice, "can_gate", None)
        if can_gate is not None and can_gate():
            return True, None
        if name in STRETCH_SYNTHS and name not in DECAYING_SYNTHS:
            return False, self.max_hold_beats
        return False, None  # its own length; a key let go fades the rest

    def sustain(self, down: bool) -> None:
        """The sustain pedal: while it is down, keys let go sound on."""
        self.pedal = bool(down)
        self.arp.sustain(self.pedal)
        if not self.pedal:
            with self._lock:
                notes, self._sustained = self._sustained, []
            self._release(notes)

    def note_off(self, note: int) -> None:
        with self._lock:  # empty unless hold was on when the key went down
            groups = self._held.pop(note, [])
            if self.pedal:
                self._sustained += groups
                return
        self._release(groups)

    def _release(self, groups: list[Any]) -> None:
        for group in groups:
            try:
                self._voice.release(group, float(self.release))
            except Exception as exc:
                self._print(1, f"release failed: {exc!r}")

    def panic(self) -> None:
        """End every held note."""
        self._bridge = None
        self.arp.clear()
        with self._lock:
            groups = [g for gs in self._held.values() for g in gs] + self._sustained
            self._held.clear()
            self._sustained = []
            self._pressed.clear()
        for group in groups:
            try:
                self._voice.release(group, 0.0)  # at once
            except Exception as exc:
                self._print(3, f"panic release failed: {exc!r}")

    def stats(self) -> dict[str, float]:
        """Time Python needs per note (build and send), in milliseconds."""
        with self._lock:
            times = list(self._times)
        if not times:
            self._print(0, "no notes yet")
            return {}
        result = {
            "notes": len(times),
            "avg_ms": sum(times) / len(times),
            "max_ms": max(times),
        }
        self._print(
            0,
            f"{result['notes']} notes: avg {result['avg_ms']:.2f} ms, max {result['max_ms']:.2f} ms"
            " (Python only; add the audio buffer)",
        )
        return result

    # --- MIDI -------------------------------------------------------------------

    def key_down(self, note: int, velocity: int = 100) -> None:
        """A key goes down, on the MIDI keyboard or the IDE's: play and show it."""
        if self.arp.on:  # the arpeggio plays it, and a recording takes its notes
            self.arp.press(note, velocity)
            with self._lock:
                self._pressed.add(int(note))
            return
        self.note(note, velocity)  # the sound first
        with self._lock:
            self._pressed.add(int(note))
            rec = self._rec
            if rec is not None:
                beat = self._beat()
                if beat is not None:
                    rec["open"][int(note)] = len(rec["notes"])
                    rec["notes"].append([beat, int(note) + self.transpose, int(velocity), None])

    def key_up(self, note: int) -> None:
        self.arp.release(note)
        self.note_off(note)
        with self._lock:
            self._pressed.discard(int(note))
            rec = self._rec
            if rec is not None and int(note) in rec["open"]:
                entry = rec["notes"][rec["open"].pop(int(note))]
                beat = self._beat()
                if beat is not None:
                    entry[3] = max(0.0, beat - entry[0])

    # --- arpeggio ---------------------------------------------------------------

    def _arp_clock(self) -> tuple[float, float]:
        return self._voice.beat(), self._voice.bpm()

    def _arp_play(
        self, notes: tuple, velocities: tuple, sus: float, at: float, beat: float
    ) -> None:
        """One step of the arpeggio (in its thread): its notes, `sus` beats
        long, heard at `at`; a recording takes them at `beat`."""
        for note, velocity in zip(notes, velocities, strict=False):
            gain = velocity_gain(velocity, self.velocity)
            if self.own_volume:
                gain *= self.level
            try:
                self._voice.play(note + self.transpose, gain, sus, at=at)
            except Exception as exc:  # never break Renardo
                self._print(1, f"arpeggio note failed: {exc!r}")
                return
        with self._lock:
            self._recent = [*self._recent, *(int(n) + self.transpose for n in notes)]
            del self._recent[:-RECENT_NOTES]
            self._played += len(notes)
            rec = self._rec
            if rec is not None:
                for note, velocity in zip(notes, velocities, strict=False):
                    rec["notes"].append([beat, int(note) + self.transpose, int(velocity), sus])
                rec["arp"] = {"rate": rate_beats(self.arp.rate), "swing": self.arp.swing}

    # --- recording --------------------------------------------------------------

    def _beat(self) -> float | None:
        try:
            return self._voice.beat()
        except Exception as exc:  # no clock: no recording, the sound goes on
            self._print(3, f"no beat: {exc!r}")
            return None

    def record(
        self, action: str, click: Any = "count-in", bars: int = 0, loop: bool = False
    ) -> dict[str, Any]:
        """ "start": record from the next bar on (what comes before is the count-in,
        with a click on every beat unless `click` is False); with `bars` it
        stops by itself after them and the take goes out as a `recorded`
        event;
        "stop": end, and return the notes; "cancel": throw away; "toggle": start
        or stop, whichever fits (the REC button). `loop`: the take is to loop
        on: the live voice plays it on from its end until its player takes
        over (`handover`), so no note of the next round is missing.

        The notes come back relative to the start, in beats:
        {"notes": [{"beat", "note", "velocity", "length"}], "bars", "beats_per_bar"}."""
        if action == "toggle":
            action = "start" if self._rec is None else "stop"
        if action == "start":
            now, bar = self._voice.beat(), self._voice.bar_length()
            start = (math.floor(now / bar) + 1) * bar
            if start - now < bar / 2:  # too little time to get ready: one bar more
                start += bar
            rec = {"start": start, "bar": bar, "notes": [], "open": {}, "bars": max(0, int(bars)),
                   "loop": bool(loop)}  # fmt: skip
            with self._lock:
                self._rec = rec
            if rec["bars"]:
                threading.Thread(
                    target=self._stop_after, args=(rec,), name="live-rec-end", daemon=True
                ).start()
            click = clicks(click)
            if click != "off" and self._metro is None:  # the metronome clicks already
                threading.Thread(
                    target=self._count_in, args=(rec, click == "through"), name="live-count-in",
                    daemon=True,
                ).start()  # fmt: skip
            self._print(1, f"recording from beat {start:g}")
            return {"start": start, "beats_per_bar": bar}
        with self._lock:
            rec, self._rec = self._rec, None
        if action != "stop" or rec is None:
            return {}
        end = self._voice.beat()
        result = take(rec, end)
        self._bridge_take(rec, result)
        return result

    def _stop_after(self, rec: dict[str, Any]) -> None:
        """A take with a length: stopped at its end (a hair after, so the
        last note's end is in), its notes to the IDE as when stopped by hand."""
        end = rec["start"] + rec["bars"] * rec["bar"]
        try:
            while self._rec is rec:
                now = self._voice.beat()
                if now >= end:
                    break
                time.sleep(min(0.05, max(0.002, (end - now) * 60.0 / self._voice.bpm())))
            with self._lock:
                if self._rec is not rec:  # stopped or cancelled by hand meanwhile
                    return
                self._rec = None
            result = take(rec, self._voice.beat())
            self._bridge_take(rec, result)
            from . import mapped

            mapped.emit("recorded", **result)
            self._print(1, f"recorded {rec['bars']} bar(s)")
        except Exception as exc:  # the take is lost, the sound goes on
            self._print(0, f"recording's end: {exc!r}")

    def metronome(self, on: bool) -> dict[str, Any]:
        """A click on every beat one hears, higher on the one, as long as it
        is on (the count-in's voice; a recording's own clicks pause)."""
        if not on:
            self._metro = None
            return {"on": False}
        if self._metro is None:
            turn = self._metro = object()
            going = lambda: self._metro is turn  # noqa: E731 - off or on anew meanwhile
            threading.Thread(target=self._metronome, args=(going,), name="live-metronome",
                             daemon=True).start()  # fmt: skip
        return {"on": True}

    def _metronome(self, going: Any) -> None:
        voice = self._click_voice()
        if voice is None:
            self._metro = None
            return
        while going():  # a new bar length: on with it (a click that failed: a pause)
            bar = self._voice.bar_length()
            same = lambda b=bar: going() and self._voice.bar_length() == b  # noqa: E731
            count_in(self._voice, voice, math.inf, bar, same, self._print,
                     since=self._voice.beat(), through=True)  # fmt: skip
            if same():
                time.sleep(0.5)

    def _bridge_take(self, rec: dict[str, Any], result: dict[str, Any]) -> None:
        """A take that loops on: its next round on the live voice, at once."""
        if not rec.get("loop") or not result.get("notes"):
            return
        bridge = {"until": math.inf, "result": result, "origin": float(rec["start"])}
        self._bridge = bridge
        threading.Thread(target=self._play_bridge, args=(bridge,), name="live-bridge",
                         daemon=True).start()  # fmt: skip

    def handover(self, beat: float) -> None:
        """The take's player plays from `beat` on: the bridge ends before it."""
        bridge = self._bridge
        if bridge is not None:
            bridge["until"] = float(beat)
            self._print(2, f"loop taken over at beat {beat:g}")

    def _play_bridge(self, bridge: dict[str, Any]) -> None:
        result = bridge["result"]
        bar = float(result["beats_per_bar"])
        length = float(result["bars"]) * bar
        try:
            heard = self._voice.beat()
            limit = heard + max(length, BRIDGE_BARS * bar)
            for beat, note, velocity, sus in bridge_notes(
                result["notes"], bridge["origin"], length, heard - 0.01, limit
            ):
                while self._bridge is bridge:  # sleep till just before it
                    now = self._voice.beat()
                    seconds = (beat - now) * 60.0 / self._voice.bpm()
                    if seconds <= BRIDGE_AHEAD:
                        break
                    time.sleep(min(0.05, seconds - BRIDGE_AHEAD))
                if self._bridge is not bridge or beat >= bridge["until"]:
                    break
                at = time.time() + max(0.0, seconds)
                self._voice.play(note, velocity_gain(velocity, self.velocity), sus, at=at)
        except Exception as exc:  # the loop's player takes over all the same
            self._print(1, f"loop bridge: {exc!r}")
        finally:
            if self._bridge is bridge:
                self._bridge = None

    def _count_in(self, rec: dict[str, Any], through: bool = False) -> None:
        voice = self._click_voice()
        if voice is not None:
            going = lambda: self._rec is rec  # noqa: E731 - stopped or cancelled meanwhile
            count_in(self._voice, voice, rec["start"], rec["bar"], going, self._print,
                     through=through)  # fmt: skip

    def _click_voice(self) -> Any:
        if self._click is None:
            self._click = click_voice("_live_click", self._print)
        return self._click

    def _on_midi(self, msg: Any) -> None:
        """mido's callback, in its thread: an error is told, the next key works."""
        try:
            self._midi(msg)
        except Exception as exc:
            self._print(0, f"{msg}: {exc!r}")

    def _midi(self, msg: Any) -> None:
        kind = getattr(msg, "type", "")
        if kind == "note_on" and getattr(msg, "velocity", 0) > 0:
            self.key_down(msg.note, msg.velocity)
        elif kind == "note_off" or (kind == "note_on" and getattr(msg, "velocity", 0) == 0):
            self.key_up(msg.note)
        elif kind == "control_change" and getattr(msg, "control", None) in (120, 123):
            self.panic()  # all sound off / all notes off
        elif kind == "control_change" and getattr(msg, "control", None) == SUSTAIN_PEDAL:
            self.sustain(getattr(msg, "value", 0) >= 64)
        elif kind == "control_change" and getattr(msg, "control", None) == MOD_WHEEL:
            self.mod_wheel(getattr(msg, "value", 0) / 127)
        elif kind == "pitchwheel":
            self.pitch_bend(getattr(msg, "pitch", 0) / 8192)
        if kind == "control_change":
            self._cc(int(getattr(msg, "control", -1)), getattr(msg, "value", 0) / 127)

    def cc(self, number: int):
        """A knob or fader of the keyboard by its CC number, read like any
        control: `jckey.cc(74).hz(200, 8000)`, `jckey.cc(7).amp()`."""
        number = int(number)
        control = self._ccs.get(number)
        if control is None:
            from .controls import Control  # Renardo's TimeVar: only when used

            control = Control("jckey.cc", number)
            if number in self._cc_values:
                control._set(self._cc_values[number])
            self._ccs[number] = control
        return control

    @property
    def volume(self):
        """The volume fader (CC 7): `l1 >> pluck(amp=jckey.volume.amp())`."""
        return self.cc(VOLUME_CC)

    def learn(self, func) -> None:
        """Calls `func(kind, number, code)` for the next knob or fader of the
        keyboard that is moved ("cc", its number, "jckey.cc(7)"). None cancels."""
        self._learn = func

    def _cc(self, number: int, value: float) -> None:
        func = getattr(self, "_learn", None)
        if func is not None and number not in LEARN_NOT:
            self._learn = None  # learning must not change the sound
            try:
                func("cc", number, f"jckey.cc({number})")
            except Exception as exc:
                self._print(1, f"learn: {exc!r}")
            return
        value = max(0.0, min(1.0, value))
        self._cc_values[number] = value
        if number == VOLUME_CC and not getattr(self, "volume_is_master", False):
            self.level = value * value
        control = self._ccs.get(number)
        try:
            if control is not None:
                control._set(value)
        except Exception as exc:
            self._print(1, f"cc {number}: {exc!r}")

    def pitch_bend(self, amount: float) -> None:
        """The pitch wheel, -1 to 1: bends by up to `bend_range` semitones."""
        bend = getattr(self._voice, "bend", None)
        try:
            if bend is not None:
                bend(bend_ratio(amount, self.bend_range))
        except Exception as exc:  # the notes sound on unbent
            self._print(1, f"pitch wheel: {exc!r}")

    def mod_wheel(self, amount: float) -> None:
        """The mod wheel, 0 to 1: a vibrato of up to half a semitone."""
        modulate = getattr(self._voice, "modulate", None)
        try:
            if modulate is not None:
                modulate(max(0.0, min(1.0, amount)))
        except Exception as exc:
            self._print(1, f"mod wheel: {exc!r}")

    def snapshot(self) -> dict[str, Any]:
        """Plain data for the IDE's status line."""
        with self._lock:
            recent, played, pressed = list(self._recent), self._played, sorted(self._pressed)
            rec = self._rec
            recording = ""
            if rec is not None:
                beat = self._beat()
                recording = "on" if beat is not None and beat >= rec["start"] else "armed"
        return {
            "dock": self.dock,
            "port": self.port_name or "",
            "connected": self._port is not None,
            "synth": str(getattr(self._voice, "synth_name", "")),
            "hold": bool(self.hold),
            "transpose": self.transpose,
            "recent": recent,
            "played": played,
            "pressed": pressed,
            "recording": recording,
            "recorded": counted(rec),
            "arp": self.arp.snapshot(),
            "fx": {k: v for k, v in dict(getattr(self, "fx", {})).items() if _plain(v)},
        }

    def connect(self, port_name: str | None = None) -> bool:
        """Open a MIDI input; returns False (and keeps working from code) if none.
        Without a name: the one from live code, else the IDE's setting."""
        self._close_port()
        self._midi_wanted = True
        if port_name is None:
            port_name = self.wanted_port or _setting() or None
        else:
            self.wanted_port = port_name
        try:
            import mido
        except ImportError:
            self._print(1, "mido missing: play with jckey.note(60)")
            return False
        try:
            name = choose_port(list(mido.get_input_names()), port_name)
            if name is None:
                self._print(1, f"no MIDI input{f' like {port_name!r}' if port_name else ''}")
                return False
            self._port = mido.open_input(name, callback=self._on_midi)
            self.port_name = name
            self._print(1, f"listening on {name}")
            self.listen_more()
            return True
        except Exception as exc:
            self._print(1, f"MIDI failed: {exc!r}")
            return False

    def disconnect(self) -> None:
        """Close the input and leave it closed, also when the device comes back."""
        self._midi_wanted = False
        self._close_port()

    def replug(self, names: list[str]) -> None:
        """Called every few seconds with the inputs present: lets go of a
        device that was unplugged and opens it again when it is back."""
        if not self._midi_wanted:
            return
        for name in [n for n in self._more if n not in names]:
            self._print(1, f"{name} is gone")
            self._close_more(name)
        if self.port_name is not None:
            if self.port_name not in names:
                self._print(1, f"{self.port_name} is gone")
                self._close_port()
            elif len(self._more) < len(_more_setting()):
                self.listen_more(names)
            return
        if choose_port(list(names), self.wanted_port or _setting() or None) is not None:
            self.connect()

    def listen_more(self, names: list[str] | None = None) -> None:
        """Open the further keyboard inputs not open yet (the settings may
        have changed: those no longer named close)."""
        wanted = _more_setting()
        try:
            import mido

            names = list(mido.get_input_names()) if names is None else list(names)
        except ImportError:
            return
        found = {choose_port(names, w) for w in wanted} - {None, self.port_name}
        for name in [n for n in self._more if n not in found]:
            self._close_more(name)
        for name in sorted(found - set(self._more)):
            try:
                self._more[name] = mido.open_input(name, callback=self._on_midi)
                self._print(1, f"listening on {name} too")
            except Exception as exc:
                self._print(1, f"MIDI failed: {name}: {exc!r}")

    def _close_more(self, name: str) -> None:
        port = self._more.pop(name, None)
        if port is not None:
            try:
                port.close()
            except Exception as exc:
                self._print(3, f"port close failed: {exc!r}")

    def _close_port(self) -> None:
        for name in list(self._more):
            self._close_more(name)
        port, self._port = self._port, None
        if port is not None:
            try:
                port.close()
            except Exception as exc:
                self._print(3, f"port close failed: {exc!r}")
        self.port_name = None

    def close(self) -> None:
        self._metro = None
        self.panic()
        self.arp.close()
        self.disconnect()
        if LivePlay._active is self:
            LivePlay._active = None

    def __repr__(self) -> str:
        name = getattr(self._voice, "synth_name", "?")
        return f"<LivePlay {name} on {self.port_name or 'no input'}>"
