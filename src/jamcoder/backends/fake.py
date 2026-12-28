"""Offline backend for `--offline` mode and tests.

Executes nothing but behaves plausibly: accepts code, reports syntax errors
via compile(), emits clock ticks and one fake note per beat for every player
it has seen in executed code, so GUI features can be built and tested without
Renardo or SuperCollider.
"""

from __future__ import annotations

import ast
import math
import re
import threading
import time
import types
import wave
from collections.abc import Callable
from pathlib import Path

from jamcoder_agent import arrange, looper
from jamcoder_agent.controllers import apc_mini, arpeggio
from jamcoder_agent.controllers.launchpad import LaunchpadMini, LaunchpadX
from jamcoder_agent.controllers.live_play import SAMPLE_SYNTHS, counted, take
from jamcoder_agent.protocol import FADER_UNITY

from .. import inspector
from .base import Backend, Capabilities, ExecResult
from .renardo.language import RenardoLanguage

FAKE_ATTRIBUTES = ["degree", "oct", "dur", "delay", "blur", "amplify", "scale", "sample", "sus"]
FAKE_ATTRIBUTES += ["pan", "amp", "root"]
FAKE_EFFECTS = {
    "lpf": {"lpf": 0, "lpr": 1},
    "hpf": {"hpf": 0, "hpr": 1},
    "room": {"room": 0, "mix": 0.1},
    "echo": {"echo": 0, "echotime": 1},
    "chop": {"chop": 0, "sus": 1},
}
FAKE_SAMPLES = {
    "x": {
        "description": "Bass drum",
        "files": [{"index": n, "name": f"kick{n}.wav", "path": ""} for n in range(3)],
    },
    "o": {"description": "Snare drum", "files": [{"index": 0, "name": "snare.wav", "path": ""}]},
    "-": {"description": "Hi hat closed", "files": [{"index": 0, "name": "hat.wav", "path": ""}]},
    "*": {"description": "Clap", "files": []},
    "loops/": {  # a folder of the JamCoder pack: loop() plays its files
        "description": "~/Music/JamCoder/samples/loops",
        "own": True,
        "folder": True,
        "files": [{"index": 0, "name": "beat.wav", "path": "", "own": True, "loop": "loops/beat"}],
    },
}
FAKE_SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "minorPentatonic": [0, 3, 5, 7, 10],
    "chromatic": list(range(12)),
}
_DEFAULT_SCALE = re.compile(r"""^\s*Scale\.default\s*=\s*(?:Scale\.(\w+)|["'](\w+)["'])""", re.M)
_DEFAULT_ROOT = re.compile(r"""^\s*Root\.default\s*=\s*(?:(-?\d+)|["']([A-Ga-g][#b]?)["'])""", re.M)
_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# the arguments most of Renardo's synth files have (bass.scd), for the player view
_ENVELOPED = [["amp", 1], ["sus", 1], ["pan", 0], ["freq", 0], ["vib", 0], ["fmod", 0],
              ["rate", 0], ["bus", 0], ["blur", 1], ["beat_dur", 1], ["atk", 0.01],
              ["decay", 0.01], ["rel", 0.01], ["peak", 1], ["level", 0.8]]  # fmt: skip
FAKE_SYNTHS = [
    {"name": "pluck", "category": "lead", "args": {"amp": 1, "sus": 1}, "params": _ENVELOPED},
    {"name": "pads", "category": "pad", "args": {"amp": 1, "sus": 1}, "params": _ENVELOPED},
    {"name": "bass", "category": "bass", "args": {"amp": 1, "sus": 1}, "params": _ENVELOPED},
    {"name": "acidbass", "category": "bass", "args": {"amp": 1, "sus": 1}},
    {"name": "keys", "category": "keys", "args": {"amp": 1, "sus": 1}},
    *(
        {"name": name, "category": category, "args": {"amp": 1, "sus": 1}}
        for name, category in (
            # more of Renardo's, as the examples play them
            ("bell", "keys"),
            ("kalimba", "keys"),
            ("klank", "keys"),
            ("organ2", "keys"),
            ("rhpiano", "keys"),
            ("jbass", "bass"),
            ("sawbass", "bass"),
            ("charm", "lead"),
            ("prophet", "lead"),
            ("pulse", "lead"),
            ("saw", "lead"),
            ("supersaw", "lead"),
            ("ambi", "pad"),
            ("space", "pad"),
            ("strings", "pad"),
            ("swell", "pad"),
            ("pink", "fx"),
            ("shore", "fx"),
        )
    ),  # fmt: skip
    {"name": "play", "category": "perc", "args": {"sample": 0}},
    {"name": "audioin", "category": "input", "args": {"amp": 1, "sus": 1, "channel": 1}},
]
MAJOR = (0, 2, 4, 5, 7)  # the first five degrees of C major, in semitones
LATENCY = 0.25
BEATS_PER_BAR = 4

_PLAYER = re.compile(r"^\s*(\w+)\s*>>\s*(\w+)", re.MULTILINE)
_STOP = re.compile(r"^\s*(\w+)\.stop\(", re.MULTILINE)


def players_in(code: str, players: dict[str, str]) -> dict[str, str]:
    """Update {player: synth} the way running `code` roughly would."""
    players = dict(players)
    for name, synth in _PLAYER.findall(code):
        if not name.startswith("_"):  # hidden, as the agent keeps them (previews)
            players[name] = synth
    for name in _STOP.findall(code):
        players.pop(name, None)
    if re.search(r"\bClock\.clear\(", code):
        players.clear()
    return players


def after_calls(code: str) -> list[dict]:
    """The `after(times=…, scene=…, player=…, bars=…)` calls of a block, as the agent
    notes them: numbers, texts and lists of them; a player by its name."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    def value(node: ast.AST):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return node.id  # player=d1
        if isinstance(node, (ast.List, ast.Tuple)):
            return [value(item) for item in node.elts]
        return None

    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "after":
            asked = dict(zip(("times", "scene", "player"), map(value, node.args), strict=False))
            asked.update({k.arg: value(k.value) for k in node.keywords if k.arg})
            keys = ("times", "scene", "player", "bars")
            noted = {k: asked.get(k) for k in keys}
            if asked.get("scene_players"):  # a scene's own after (launcher.with_scene_players)
                noted["scene_players"] = asked["scene_players"]
            found.append(((node.lineno, node.col_offset), noted))
    return [asked for _at, asked in sorted(found, key=lambda f: f[0])]  # the text's order


def silence(path: str, seconds: float, rate: int = 44100) -> None:
    """A stereo WAV of silence, as the fake's recording."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(4 * int(max(0.0, seconds) * rate)))


class FakeBackend(Backend):
    name = "offline"
    # pictures for the manual: it looks like a session with Renardo and the
    # devices plugged in (status, ports); nothing else changes
    staged = False
    STAGED_PORTS = {
        "APC mini mk2": "APC mini mk2:APC mini mk2 Control 24:0",
        "keyboard": "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 32:0",
    }

    def _dress(self, state: dict, device: str) -> dict:
        """A device's state as if it were plugged in, when staged."""
        if self.staged:
            state = {**state, "connected": True, "port": self.STAGED_PORTS.get(device, device)}
        return state

    def __init__(self, post, bpm: float = 120.0) -> None:
        super().__init__(post)
        self.recording: tuple[str, float] | None = None  # (path, start) of a sound recording
        self.bpm = bpm
        self.players: dict[str, str] = {}
        # after(): planned as the agent does (arrange.py), counted in bars offline
        self._planned: list[tuple[float, Callable[[], None]]] = []
        self._planned_lock = threading.Lock()
        self.phases: dict[str, float] = {}  # player -> the beat it counts from
        self.joined: set[str] = set()  # players started at once, in step (a looped take)
        self.metronome_on = False
        self._bouncing: dict | None = None  # the bounce under way
        self.bounced: set[str] = set()  # files bounced
        self.arranger = arrange.Arranger(
            lambda: types.SimpleNamespace(meter=(4, 4)),
            self._plan,
            lambda fields: self.post("after", fields),
            lambda name: None,  # no runs offline: bars
            lambda name: name in self.players,
            lambda name: self.player_action(name, "stop_at_bar"),
            lambda exc: self.post("log", {"level": "normal", "text": f"after: {exc!r}"}),
            log=lambda text: None,
        )
        self._before_stop: dict[str, str] = {}  # who played before the last stop all
        self.mix_levels: dict[str, dict] = {}  # the mixer view's columns: vol, pan
        self.now_values: dict[tuple, float] = {}  # player_values offline, for tests
        self.pages: list[tuple] = []  # the instrument pages sent, for tests
        self.fixed_pages: list[dict] = []  # the fixed pages sent, for tests
        self.master = {
            "level": FADER_UNITY,
            "pan": 0.0,
            "source": "",
        }  # the master fader, as the agent's
        self.muted: set[str] = set()
        self.cued: set[str] = set()  # players, "@keyboard", "@input": in the headphones
        self.own_synths: list[str] = []  # loaded with load_synth, as a .scd would be
        self.solo: str | None = None
        self.values: dict[tuple, float] = {}  # what set_attr and set_value received
        self.apc = None  # a grid controller (launch_grid), once code makes one
        self.configured: dict = {}  # what configure received last
        self.language = RenardoLanguage()
        self.language.set_synths(FAKE_SYNTHS)
        self.language.set_attributes(FAKE_ATTRIBUTES, FAKE_EFFECTS)
        self.language.scales = dict(FAKE_SCALES)
        self.samples = {char: dict(entry) for char, entry in FAKE_SAMPLES.items()}
        self.previews: list[tuple] = []  # what would have been played
        self.executed: list[str] = []
        self.hold_bar = False  # tests: "bar" blocks wait for next_bar()
        self._waiting: dict[int, tuple] = {}  # run id -> (code, first_line, on_done)
        self._runs = 0
        self.scale, self.root = "major", 0  # Scale.default and Root.default
        self.panics = 0
        self.osc_wanted = False
        self.levels_wanted = False
        self.pictures_wanted: dict[str, frozenset[str]] = {}
        self._started = time.monotonic()
        self._rec: dict | None = None
        self._loop: dict | None = None  # a take of the audio input, as the agent's looper
        self._takes = 0
        self.loop_in: dict | None = None  # the looper's input, while on
        self.sample_folders: list[str] = []  # where find_sample looks (tests set them)
        self.monitoring = False  # the settings page shows what MIDI inputs send
        self.keyboard = {
            "dock": None,
            "port": "",
            "connected": False,
            "synth": "pluck",
            "hold": True,
            "transpose": 0,
            "recent": [],
            "played": 0,
            "pressed": [],
            "arp": {
                "on": False,
                "pattern": "up",
                "rate": "1/16",
                "octaves": 1,
                "gate": 0.5,
                "swing": 0.0,
                "velocity": "played",
                "latch": False,
                "steps": [],
                "phase": 0,
                "sources": {},
            },
            "fx": {},
        }
        self._arp_keys: dict[int, int] = {}  # the fake arpeggio's chord, in the order pressed
        self._running = False
        self._thread: threading.Thread | None = None

    def configure(self, values: dict) -> None:
        self.configured = dict(values)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            execute=True,
            quantized_execute=self.hold_bar,  # tests that wait for the bar
            completion=True,
            note_events=True,
            clock_events=True,
            players=True,
            sample_browser=True,
            synth_browser=True,
            controller=True,
            osc_stream=True,
            keyboard=True,
            record=True,
            cue=True,
            own_synths=True,
        )

    def watch_osc(self, on: bool) -> None:
        self.osc_wanted = bool(on)

    def _pictured(self, kind: str) -> list[tuple[int, str]]:
        """Whose picture of this kind is wanted and plays ("d1+d2": one of
        them), numbered."""
        names = sorted(self.pictures_wanted.get(kind, ()))
        return [(n, name) for n, name in enumerate(names)
                if any(player in self.players for player in name.split("+"))]  # fmt: skip

    def watch_picture(self, kind: str, players: frozenset[str]) -> None:
        self.pictures_wanted[kind] = players

    def watch_levels(self, on: bool) -> None:
        self.levels_wanted = bool(on)  # tests post the levels themselves

    def keyboard_note(self, note: int, velocity: int = 100, on: bool = True) -> None:
        """As the agent's LivePlay: keys down, the last notes, then an event."""
        keys, rec = self.keyboard, self._rec
        arp = keys["arp"]
        if arp["on"]:
            if on:
                if not keys["pressed"] and arp["latch"]:
                    self._arp_keys.clear()
                self._arp_keys[note] = velocity
            elif not arp["latch"]:
                self._arp_keys.pop(note, None)
            self._arp_steps()
        if on:
            keys["pressed"] = sorted({*keys["pressed"], note})
            keys["recent"] = [*keys["recent"], note][-8:]
            keys["played"] += 1
            if rec is not None:
                rec["open"][note] = len(rec["notes"])
                rec["notes"].append([self.beat(), note, velocity, None])
        else:
            keys["pressed"] = [n for n in keys["pressed"] if n != note]
            if rec is not None and note in rec["open"]:
                entry = rec["notes"][rec["open"].pop(note)]
                entry[3] = max(0.0, self.beat() - entry[0])
        self._post_keyboard()

    def beat(self) -> float:
        """The fake clock's beat, for recordings (tests may replace it)."""
        return (time.monotonic() - self._started) * self.bpm / 60.0

    def record(self, path: str, on_done=None) -> None:
        """Like the sound server: on stop the file is there (silence, as
        long as the recording ran)."""
        now = time.time()
        if path:
            self.recording = (path, now)
        elif self.recording is not None:
            target, start = self.recording
            self.recording = None
            silence(target, now - start)
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": {"ok": True, "time": now}})

    def keyboard_record(
        self, action: str, on_done=None, click: str = "count-in", bars: int = 0,
        loop: bool = False,
    ) -> None:  # fmt: skip
        """Like the agent's LivePlay.record, with the fake clock; a take goes
        out as a `recorded` event, as from the agent (with `bars`, by itself
        at its end: `record_due`)."""
        if action == "toggle":
            action = "start" if self._rec is None else "stop"
        if action == "start":
            now = self.beat()
            start = (int(now // BEATS_PER_BAR) + 1) * BEATS_PER_BAR
            if start - now < BEATS_PER_BAR / 2:
                start += BEATS_PER_BAR
            bar = float(BEATS_PER_BAR)
            self._rec = {"start": float(start), "bar": bar, "notes": [], "open": {},
                         "bars": max(0, int(bars))}  # fmt: skip
            self._post_keyboard()
            return
        rec, self._rec = self._rec, None
        data = take(rec, self.beat()) if action == "stop" and rec is not None else {}
        self._post_keyboard()
        if data:
            self.post("recorded", data)
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": data})

    def record_due(self, now: float) -> None:
        """A take with a length at its end: stopped, as the agent does."""
        rec = self._rec
        if rec is not None and rec.get("bars") and now >= rec["start"] + rec["bars"] * rec["bar"]:
            self.keyboard_record("stop")

    def _post_keyboard(self) -> None:
        """The keyboard's state as a `keyboard` event, as the agent sends it."""
        keys, rec = self.keyboard, self._rec
        if rec is not None:
            keys["recording"] = "on" if self.beat() >= rec["start"] else "armed"
            keys["recorded"] = counted(rec)
        else:
            keys["recording"], keys["recorded"] = "", 0
        self.post("keyboard", {"present": True, **self._dress(keys, "keyboard")})

    def metronome(self, on: bool) -> None:
        self.metronome_on = bool(on)  # tests look; the fake clock clicks not

    def keyboard_synth(self, synth: str) -> None:
        self.keyboard["synth"] = synth
        self.post("keyboard", {"present": True, **self._dress(self.keyboard, "keyboard")})

    def keyboard_hold(self, hold: bool) -> None:
        self.keyboard["hold"] = bool(hold)
        self.post("keyboard", {"present": True, **self._dress(self.keyboard, "keyboard")})

    def midi_monitor(self, on: bool) -> None:
        """Tests post `midi_heard` themselves; this says whether it is on."""
        self.monitoring = bool(on)

    def keyboard_arp(self, settings=None, sources=None, handover: str = "", on_done=None) -> None:
        """As the agent's arpeggiator, without sound: its settings and the
        steps of the keys held come back in the `keyboard` events."""
        arp = self.keyboard["arp"]
        for key, value in (settings or {}).items():
            if key in arp:
                arp[key] = value
        for key, code in (sources or {}).items():
            if code:
                arp["sources"][key] = code
            else:
                arp["sources"].pop(key, None)
        if not arp["on"] or handover:
            self._arp_keys.clear()
        self._arp_steps()
        self._post_keyboard()
        if on_done is not None:
            answer = {"beat": float(self.beat())} if handover else {}
            self.post("call", {"fn": on_done, "arg": answer})

    def _arp_steps(self) -> None:
        arp = self.keyboard["arp"]
        steps = arpeggio.sequence(list(self._arp_keys.items()), arp["pattern"], arp["octaves"])
        arp["steps"] = [[list(n), list(v)] for n, v in steps]

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._tick, name="fake-clock", daemon=True)
        self._thread.start()
        if self.staged:
            self.post("status", {"connected": True, "backend": "renardo", "state": "connected"})
            self.post("server", {"avg_cpu": 3.0, "peak_cpu": 5.0, "synths": 12, "ugens": 480})
            self.post("keyboard", {"present": True, **self._dress(self.keyboard, "keyboard")})
        else:
            self.post("status", {"connected": True, "backend": self.name, "state": "offline"})
        self._post_controller()

    def _post_controller(self) -> None:
        """Everything that follows from the players: `players`, the devices."""
        self.post(
            "players",
            {
                "players": [
                    {
                        "name": name,
                        "synth": synth,
                        "stopping": False,
                        "muted": name in self.muted,
                        "solo": name == self.solo,
                        "cued": name in self.cued,
                    }
                    for name, synth in sorted(self.players.items())
                ],
                "muted": sorted(self.muted - set(self.players)),
                "cued": sorted(self.cued),
            },
        )
        if self.apc is not None:
            apc = self._dress(self.apc.snapshot(), "APC mini mk2")
            self.post("controller", {"present": True, **apc, "name": apc["device"]})
        self._post_mixer()

    def phase(self, player: str, origin: float, next_bar: bool = False, on_done=None,
              join: bool = False) -> None:  # fmt: skip
        if next_bar:  # as Renardo's Clock.next_bar()
            origin = (int(self.beat() // BEATS_PER_BAR) + 1) * BEATS_PER_BAR
        self.phases[player] = float(origin)  # tests look; the fake clock has no patterns
        if join:
            self.joined.add(player)
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": float(origin)})

    def player_action(self, player: str, action: str) -> None:
        if action in ("stop", "stop_at_bar"):
            self.players.pop(player, None)
            self.cued.discard(player)  # as the agent: a cued player that stops is not cued
        elif action == "mute":
            self.muted ^= {player}
        elif action == "mute_on":
            self.muted.add(player)
        elif action == "mute_off":
            self.muted.discard(player)
        elif action == "solo":
            self.solo = None if self.solo == player else player
        self._post_controller()

    def load_synth(self, name: str, code: str, on_done) -> None:
        """Offline: a SynthDef of that name loads, anything else is an error
        as sclang prints it (the app reads the log)."""
        from jamcoder_agent.own_synths import def_name

        if def_name(code) == name:
            if name not in self.own_synths:
                self.own_synths.append(name)
            self.language.set_synths(self.synths())
            self.post("synths", {"synths": self.synths()})
            self.post("call", {"fn": lambda pair: on_done(*pair), "arg": (True, f"{name}: loaded")})
            return
        text = "ERROR: syntax error, unexpected ';'\n  in interpreted text\n  line 1 char 1:"
        self.post("log", {"text": text})
        self.post(
            "call", {"fn": lambda pair: on_done(*pair), "arg": (False, f"{name}: not loaded")}
        )

    def cue(self, players: list[str], on: bool | None = None) -> None:
        for name in players:
            want = (name not in self.cued) if on is None else on
            self.cued = self.cued | {name} if want else self.cued - {name}
        self._post_controller()

    def cue_stop(self) -> None:
        for name in [n for n in self.cued if not n.startswith("@")]:
            self.players.pop(name, None)
            self.cued.discard(name)
        self._post_controller()

    def fetch(self, kind: str, on_done) -> None:
        data = {"samples": self.samples, "scales": FAKE_SCALES}.get(kind, {})
        self.post("call", {"fn": on_done, "arg": data})

    def inspect(self, code: str, on_done) -> None:
        try:
            result = inspector.literal(code)
        except (ValueError, SyntaxError):
            result = {"error": "offline: lists and numbers only"}
        self.post("call", {"fn": on_done, "arg": result})

    def play_sample(self, char: str, index: int, pack: int = 0) -> None:
        self.previews.append(("sample", char, index, pack) if pack else ("sample", char, index))

    def play_file(self, path: str, pos: float = 0.0, sus: float = 8.0, tempo: float = 0.0,
                  stretch: bool = False, on_start=None, back: bool = False) -> None:  # fmt: skip
        if on_start is not None:  # heard after the latency, as Renardo's
            self.post("call", {"fn": on_start, "arg": time.time() + 0.25})
        if stretch:
            self.previews.append(("stretch", path, sus))
            return
        if back:
            self.previews.append(("file", path, pos, sus, tempo, "back"))
            return
        self.previews.append(("file", path) if (pos, sus, tempo) == (0.0, 8.0, 0.0) else
                             ("file", path, pos, sus, tempo))  # fmt: skip

    def find_sample(self, name: str, on_done) -> None:
        """A path as given, or below the fake's sample folders, if the file is there."""
        found = ""
        for folder in ["", *self.sample_folders]:
            for ext in ("", ".wav", ".flac", ".aif", ".aiff"):
                path = Path(folder) / f"{name}{ext}" if folder else Path(f"{name}{ext}")
                if path.is_file():
                    found = found or str(path)
        self.post("call", {"fn": on_done, "arg": found})

    def play_synth(self, synth: str, args: dict | None = None) -> None:
        self.previews.append(("synth", synth, args or {}))

    def stop_preview(self) -> None:
        self.previews.append(("stop",))

    def set_attr(self, player: str, attr: str, value: float) -> None:
        self.values[(player, attr)] = value

    def player_values(self, player: str, attrs: list[str], on_done) -> None:
        """Offline nothing plays: what a test put in `now_values` {(player, attr): v}."""
        found = (
            {a: self.now_values.get((player, a)) for a in attrs} if player in self.players else {}
        )
        self.post("call", {"fn": on_done, "arg": found})

    def set_value(self, target: str, value: float) -> None:
        self.values[(target,)] = value

    def _apc_named(self, device) -> bool:
        """Is `device` the grid controller (None: the one made last, if any)?"""
        if self.apc is None:
            return False
        return device is None or device == self.apc.device

    def controller_learn(self, on_done=None, device=None) -> None:
        if on_done is not None:  # offline: pretend CC 1 was moved (jcmidi.cc(1))
            self.post("call", {"fn": on_done, "arg": {"kind": "knob", "number": 1}})

    def controller_control(self, kind: str, strip: int, value: float, device=None) -> None:
        if self._apc_named(device):
            self.apc.set_control(kind, strip, value)
            self._post_controller()

    def controller_button(self, button: str, pressed: bool = True, device=None) -> None:
        if self._apc_named(device):
            self.apc.press(button, pressed)
            self._post_controller()

    def _make_apc(self, made=apc_mini.ApcMini, dock=None) -> None:
        """The agent's own grid controller, without device and Renardo: its
        presses come back as `launch` events, as they would from the agent."""

        class Var:
            def __init__(self, value):
                self.value = value

        apc_mini.set_launch_hook(lambda payload: self.post("launch", payload))
        self.apc = made(auto_start=False, var=Var, dock=dock)

    def mixer_columns(self, columns: list[str], members: dict | None = None) -> None:
        self.mix_columns = list(columns)
        self.mix_members = {k: list(v) for k, v in (members or {}).items()}
        self._post_mixer()

    def mixer_levels(self, levels: dict[str, tuple[float, float]]) -> None:
        for name, (vol, pan) in levels.items():
            self.mix_levels[name] = {"vol": vol, "pan": pan}
        self._post_mixer()

    def keyboard_fx(self, fx: str) -> None:
        self.keyboard_effects = fx
        self.keyboard["fx"] = {}  # the fake hears nothing: it only names them

    def device_steps(self, launcher: str, mixer: str) -> None:
        self.steps = {"launcher": launcher, "mixer": mixer}
        if getattr(self, "apc", None) is not None:
            self.apc.set_step(launcher)

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        if mode == "player":
            self.pages.append((player, values, page))
        else:
            self.fixed_pages.append(values)

    def master_source(self, code: str) -> None:
        self.master = {**self.master, "source": str(code or "")}
        self._post_mixer()

    def mixer_input(self, strip: int, kind: str, value: float | None = None) -> None:
        if kind == "master" and value is not None:
            self.master = {**self.master, "level": max(0.0, min(1.0, float(value)))}
            self._post_mixer()
            return
        if kind == "master_pan" and value is not None:
            self.master = {**self.master, "pan": max(-1.0, min(1.0, float(value)))}
            self._post_mixer()
            return
        columns = getattr(self, "mix_columns", [])
        name = columns[strip - 1] if 0 < strip <= len(columns) else ""
        if not name:
            return
        levels = self.mix_levels.setdefault(name, {"vol": FADER_UNITY, "pan": 0.0})
        if kind in levels and value is not None:
            levels[kind] = value
        elif kind in ("S", "R"):
            for player in self.mix_members.get(name) or [name]:
                if player in self.players:
                    self.players.pop(player)
                else:
                    self.players[player] = "pluck"
            self._post_controller()
            return
        self._post_mixer()

    def _post_mixer(self) -> None:
        if not hasattr(self, "mix_columns"):
            return
        columns = []
        for number, name in enumerate(self.mix_columns, start=1):
            if not name:
                continue
            players = self.mix_members.get(name) or [name]
            levels = self.mix_levels.get(name, {"vol": FADER_UNITY, "pan": 0.0})
            playing = any(p in self.players for p in players)
            columns.append(
                {"strip": number, "name": name, "players": players, **levels,
                 "playing": playing, "stopping": False, "pending": False, "device": ""}
            )  # fmt: skip
        self.post("mixer", {"columns": columns, "master": dict(self.master)})

    def launcher(self, columns: list[str], lights: list[list], device=None, members=None,
                 buttons=None, dim=None) -> None:  # fmt: skip
        if self._apc_named(device):
            if dim:
                self.apc.set_dim(dim)
            self.apc.set_columns(columns)
            self.apc.set_lights({(c, r): (state, colour) for c, r, state, colour in lights})
            self.apc.set_buttons(dict(buttons or {}))

    def stop(self, keep_runtime: bool = False) -> None:
        self._running = False

    def restart(self) -> bool:
        """Run › Restart engine offline: the clock again, once the old one is gone."""
        if self._running or (self._thread is not None and self._thread.is_alive()):
            return False
        self.start()
        return True

    def loop_record(self, action: str = "start", **how) -> None:
        """As the agent's looper, on the fake clock's beats; nothing is recorded."""
        if action == "cancel":
            if self._loop is not None and self._loop["state"] in ("armed", "recording"):
                self._loop_tell("cancelled")
                self._loop = None
            return
        if action == "stop":
            take = self._loop
            if take is not None and take["state"] == "recording":  # the nearest bar line
                bars = round((self.beat() - take["start"]) / BEATS_PER_BAR)
                end = take["start"] + max(1, bars) * BEATS_PER_BAR
                if end < take["end"]:
                    take["end"], take["beats"] = end, end - take["start"]
                    take["late"] = end <= self.beat()
                    self._loop_tell("last_bar")
            return
        if self._loop is not None:
            self.post("log", {"level": "normal", "text": "loop record: one at a time"})
            return
        bars = int(how.get("bars", 4))
        beats = (bars or looper.FREE_BARS) * BEATS_PER_BAR
        start = int(looper.start_beat(self.beat(), BEATS_PER_BAR, bool(how.get("click", True))))
        self._takes += 1
        sample = f"{looper.FOLDER}/take{self._takes}"
        self._loop = {"sample": sample, "beats": beats, "start": start, "end": start + beats}
        self._loop_tell("armed")

    def bounce(self, action: str, on_done=None, **how) -> None:
        """As the agent's bouncer, on the fake clock: a playing player is
        "recorded" from the bar after next; the file is only named."""

        def answer(data: dict) -> None:
            if on_done is not None:
                self.post("call", {"fn": on_done, "arg": data})

        if action == "cancel":
            busy = self._bouncing is not None
            if busy:
                self.post("bounce", {"state": "cancelled", "path": self._bouncing["path"]})
                self._bouncing = None
            answer({"cancelled": busy})
            return
        names = [str(n) for n in how.get("players") or []]
        playing = [n for n in names if n in self.players]
        given = str(how.get("path") or "").strip()
        name = str(how.get("filename") or "-".join(playing) or "bounce")
        root = given.rstrip("/") if given.startswith("/") else (
            f"{self.sample_pack() or '/fake/samples'}/{given.strip('/')}".rstrip("/")
        )  # fmt: skip
        target = f"{root}/{name}.wav"
        if action == "plan":
            answer({"players": [{"name": n, "playing": n in self.players} for n in names],
                    "bar": float(BEATS_PER_BAR), "cycle": None, "fits": None, "hint": "",
                    "target": target, "exists": target in self.bounced,
                    "busy": self._bouncing is not None})  # fmt: skip
            return
        if self._bouncing is not None:
            answer({"error": "bounce: one at a time"})
            return
        code = how.get("code") or {}
        stopped = [n for n in names if n not in self.players and not code.get(n)]
        if not names or stopped:
            answer({"error": f"bounce: {', '.join(stopped) or 'which players?'} not playing"})
            return
        beats = float(how.get("dur") or 4)
        start = (int(self.beat() // BEATS_PER_BAR) + 2) * BEATS_PER_BAR  # the bar after next
        self._bouncing = {"path": target, "start": start, "beats": beats}
        self.post("bounce", {"state": "waiting", "start": start, "beats": beats,
                             "bpm": self.bpm, "names": ", ".join(names)})  # fmt: skip
        answer({"path": target})

    def bounce_beat(self, beat: float) -> None:
        """The bounce under way is written once its beats have passed."""
        job = self._bouncing
        if job is not None and beat >= job["start"] + job["beats"]:
            self._bouncing = None
            self.bounced.add(job["path"])
            seconds = job["beats"] * 60.0 / self.bpm
            self.post("bounce", {"state": "done", "path": job["path"], "seconds": seconds})

    def _loop_tell(self, state: str) -> None:
        take = self._loop
        take["state"] = state
        fields = ("sample", "beats", "start", "end")
        path = f"/fake/samples/{take['sample']}.wav"
        self.post(
            "loop_record",
            {
                "state": state,
                "path": path,
                "bar": BEATS_PER_BAR,
                "late": take.get("late", False),
                **{k: take[k] for k in fields},
            },
        )

    def loop_input(self, on: bool, channel: int = 1, stereo: bool = False, gain: float = 1.0,
                   monitor: bool = False, fx: str = "") -> None:  # fmt: skip
        """As the agent's: its level comes with the beats while it is on."""
        self.loop_in = {"channel": channel, "stereo": stereo, "gain": gain,
                        "monitor": monitor, "fx": fx} if on else None  # fmt: skip

    def _loop_beat(self, beat: float) -> None:
        """The take moves on with the clock."""
        take = self._loop
        if take is None:
            return
        if take["state"] == "armed" and beat >= take["start"]:
            self._loop_tell("recording")
        if take["state"] == "recording" and beat >= max(take["start"], take["end"] - BEATS_PER_BAR):
            self._loop_tell("last_bar")
        if take["state"] == "last_bar" and beat >= take["end"]:
            self._loop_tell("done")
            self._loop = None

    def beat_events(self, beat: int) -> list[tuple[str, dict]]:
        """The events of one beat (pure, so tests need no thread)."""
        events = [
            (
                "clock",
                {
                    "bpm": self.bpm,
                    "beat": beat % BEATS_PER_BAR,
                    "bar": beat // BEATS_PER_BAR + 1,
                    "beats_per_bar": BEATS_PER_BAR,
                    "latency": LATENCY,
                    "scale": self.scale,
                    "scale_steps": list(FAKE_SCALES[self.scale]),
                    "root": self.root,
                },
            )
        ]
        items = [
            {
                "player": name,
                "synth": synth,
                "n": beat,
                "beat": float(beat),
                "parts": [[0.0, 1.0, "x" if synth in SAMPLE_SYNTHS else 60.0 + MAJOR[beat % 5]]],
                "sec": 0.15 if synth in SAMPLE_SYNTHS else 0.8,
                # as the agent: MIDI notes from the degree (C major), none for samples
                **({} if synth in SAMPLE_SYNTHS else {"pitch": [60.0 + MAJOR[beat % 5]]}),
            }
            for name, synth in self.players.items()
        ]
        if items:
            events.append(("notes", {"items": items, "latency": LATENCY}))
        if self.loop_in is not None:  # the looper's input: a little louder with more gain
            gain = float(self.loop_in["gain"])
            level = min(1.2, 0.25 * gain * (1 + beat % 3) / 2)
            events.append(
                ("levels", {"levels": {"@input": [round(level, 3), round(level / 2, 3)]}})
            )
        if items and self.pictures_wanted.get("spectrum"):  # a hump per player, the next one higher
            spectra = {
                name: [max(0, 90 - 12 * abs(band - 3 - 4 * n % 20)) for band in range(24)]
                for n, name in self._pictured("spectrum")
            }
            events.append(("spectrum", {"spectra": spectra}))
        if items and self.pictures_wanted.get("scope"):  # a sine, an overtone more per player
            waves = {
                name: [
                    round(60 * math.sin(x / 127 * 4 * math.pi)
                          + 40 * math.sin((n + 2) * x / 127 * 4 * math.pi))
                    for x in range(128)
                ]
                for n, name in self._pictured("scope")
            }  # fmt: skip
            events.append(("scope", {"waves": waves}))
        if items and self.levels_wanted:  # a level per player, as the agent's meters
            levels = {
                name: [round(0.3 + 0.4 * ((beat + n) % 3) / 2, 3), round(0.15 + 0.05 * n, 3)]
                for n, name in enumerate(
                    [*self.players, *(name for _, name in self._pictured("level"))]
                )
            }
            events.append(("levels", {"levels": levels}))
        if items and self.osc_wanted:  # what Renardo would send: a group and a synth each
            now = time.time()
            osc = [
                {
                    "t": now,
                    "ahead": LATENCY,
                    "lines": [
                        f"/g_new {1000 + beat * 10 + k} 1 1",
                        f"/s_new {item['synth']} {1000 + beat * 10 + k} 0 1 amp 1",
                    ],
                }
                for k, item in enumerate(items)
            ]
            events.append(("osc", {"items": osc, "dropped": 0}))
        return events

    def _plan(self, fn: Callable[[], None], beat: float) -> None:
        with self._planned_lock:
            self._planned.append((beat, fn))

    def run_planned(self, beat: float) -> None:
        """What `after` planned up to `beat` (the clock's thread; tests)."""
        with self._planned_lock:
            due = [p for p in self._planned if p[0] <= beat]
            self._planned = [p for p in self._planned if p[0] > beat]
        for _at, fn in sorted(due, key=lambda p: p[0]):
            fn()

    def _tick(self) -> None:
        beat = 0
        while self._running:
            for name, payload in self.beat_events(beat):
                self.post(name, payload)
            self.run_planned(self.beat())
            self._loop_beat(self.beat())
            self.bounce_beat(self.beat())
            self.record_due(self.beat())
            beat += 1
            time.sleep(60.0 / self.bpm)

    def execute(
        self,
        code: str,
        first_line: int = 1,
        quantize: str = "now",
        on_done: Callable[[ExecResult], None] | None = None,
        at: float | None = None,
    ) -> int | None:
        self._runs += 1
        if quantize == "bar" and self.hold_bar:
            self._waiting[self._runs] = (code, first_line, on_done)
            return self._runs
        self._run_now(code, on_done)
        return self._runs

    def next_bar(self) -> None:
        """Tests: the blocks waiting for the bar run."""
        waiting, self._waiting = self._waiting, {}
        for code, _first, on_done in waiting.values():
            self._run_now(code, on_done)

    def cancel(self, run: int) -> None:
        found = self._waiting.pop(run, None)
        if found is not None and found[2] is not None:
            result = ExecResult(ok=False, error_type="Cancelled", message="cancelled")
            self.post("call", {"fn": found[2], "arg": result})

    def _run_now(self, code: str, on_done) -> None:
        self.executed.append(code)
        for name, made in (
            ("ApcMini(", apc_mini.ApcMini),
            ("LaunchpadMini(", LaunchpadMini),
            ("LaunchpadX(", LaunchpadX),
        ):
            if name in code:
                found = re.search(re.escape(name) + r"[^)]*\bdock=(True|False)", code)
                dock = None if found is None else found.group(1) == "True"
                if not isinstance(self.apc, made) or self.apc.dock != dock:
                    self._make_apc(made, dock)
        try:
            compile(code, "FoxDot", "exec")
            result = ExecResult(ok=True)
            self.players = players_in(code, self.players)
            self._defaults(code)
            self._afters(code)
        except SyntaxError as exc:
            result = ExecResult(
                ok=False, error_type="SyntaxError", message=exc.msg, line=exc.lineno
            )
        self._post_controller()
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": result})

    def _afters(self, code: str) -> None:
        """The block's players and its after, from the next bar (where a
        player starts), as the agent plans them."""
        started = [n for n, _synth in _PLAYER.findall(code) if not n.startswith("_")]
        asked = after_calls(code)
        if started or asked:
            start = math.ceil(self.beat() / 4 - 1e-9) * 4.0
            self.arranger.close(arrange.Block(started, asked), start)

    def _defaults(self, code: str) -> None:
        """Scale.default = Scale.minor, Root.default = "D", as Renardo takes them."""
        for match in _DEFAULT_SCALE.finditer(code):
            name = match.group(1) or match.group(2)
            if name in FAKE_SCALES:
                self.scale = name
        for match in _DEFAULT_ROOT.finditer(code):
            if match.group(1) is not None:
                self.root = int(match.group(1))
            else:
                name = match.group(2).title()
                flat = name.endswith("b")
                self.root = (
                    _NOTE_NAMES.index(name[0]) + (1 if name.endswith("#") else 0) - flat
                ) % 12

    def _note_playing(self) -> None:
        if self.players:
            self._before_stop = dict(self.players)

    def restart_players(self, on_done) -> None:
        names = [n for n in self._before_stop if n not in self.players]
        for name in names:
            self.players[name] = self._before_stop[name]
        self._post_controller()
        self.post("call", {"fn": on_done, "arg": names})

    def arrange(self, on: bool, skip: float = 0.0) -> None:
        self.arranger.set_on(on, skip)

    def stop_all(self) -> None:
        self._note_playing()
        self.arranger.clear()
        self.players = {}
        self.post("log", {"level": "normal", "text": "stop all (offline)"})
        self._post_controller()

    def panic(self) -> None:
        self.panics += 1
        self._note_playing()
        self.arranger.clear()
        self.players = {}
        self.post("log", {"level": "normal", "text": "panic (offline)"})
        self._post_controller()

    def synths(self):
        return list(FAKE_SYNTHS) + [{"name": n, "args": {}} for n in self.own_synths]

    def live_synths(self) -> list[str]:
        """As with Renardo: no sample players and no live input on a keyboard."""
        return [s["name"] for s in FAKE_SYNTHS if s["name"] not in (*SAMPLE_SYNTHS, "audioin")]
