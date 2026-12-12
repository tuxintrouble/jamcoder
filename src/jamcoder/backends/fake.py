"""Offline backend for `--offline` mode and tests.

Executes nothing but behaves plausibly: accepts code, reports syntax errors
via compile(), emits clock ticks and one fake note per beat for every player
it has seen in executed code, so GUI features can be built and tested without
Renardo or SuperCollider.
"""

from __future__ import annotations

import re
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

from jamcoder_agent.controllers import apc_mini
from jamcoder_agent.controllers.launchpad import LaunchpadMini, LaunchpadX
from jamcoder_agent.controllers.live_play import counted, take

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
FAKE_SYNTHS = [
    {"name": "pluck", "category": "lead", "args": {"amp": 1, "sus": 1}},
    {"name": "pads", "category": "pad", "args": {"amp": 1, "sus": 1}},
    {"name": "bass", "category": "bass", "args": {"amp": 1, "sus": 1}},
    {"name": "acidbass", "category": "bass", "args": {"amp": 1, "sus": 1}},
    {"name": "keys", "category": "keys", "args": {"amp": 1, "sus": 1}},
    {"name": "play", "category": "perc", "args": {"sample": 0}},
    {"name": "audioin", "category": "input", "args": {"amp": 1, "sus": 1, "channel": 1}},
]
SAMPLE_SYNTHS = ("play", "play1", "play2", "loop")
MAJOR = (0, 2, 4, 5, 7)  # the first five degrees of C major, in semitones
LATENCY = 0.25
BEATS_PER_BAR = 4

PAGES = 4
BUTTON_HELP = {
    "play": "start all",
    "stop": "stop all",
    "rec": "record keys",
    "rew": "BPM −1",
    "ff": "BPM +1",
    "marker_set": "show mapping",
    "marker_prev": "unassigned",
    "marker_next": "unassigned",
}


class FakeController:
    """A nanoKONTROL2 that controls nothing: same state and events as the real
    module's snapshot(), so the panel works offline. Channel n is bound to the
    n-th player seen in executed code."""

    def __init__(self) -> None:
        self.param_mode = False
        self.page = 0
        self.bank = 0
        self.vol = [0.8] * (8 * PAGES)
        self.pan = [0.5] * (8 * PAGES)
        self.mute = [False] * (8 * PAGES)
        self.stopped: set[str] = set()
        self.knobs: list[float | None] = [None] * (8 * PAGES)
        self.faders: list[float | None] = [None] * (8 * PAGES)

    def set_control(self, kind: str, strip: int, value: float) -> None:
        if kind not in ("knob", "fader") or not 1 <= strip <= 8:
            raise ValueError(f"no control {kind!r} {strip!r}")
        value = max(0.0, min(1.0, float(value)))
        if self.param_mode:
            (self.knobs if kind == "knob" else self.faders)[self.page * 8 + strip - 1] = value
        else:
            (self.pan if kind == "knob" else self.vol)[self.bank * 8 + strip - 1] = value

    def press(self, button: str, players: list[str]) -> str | None:
        """Handle a button press; returns a log text for transport buttons."""
        if button == "cycle":
            self.param_mode = not self.param_mode
        elif button in ("track_prev", "track_next"):
            step = -1 if button == "track_prev" else 1
            if self.param_mode:
                self.page = (self.page + step) % PAGES
            else:
                self.bank = (self.bank + step) % PAGES
        elif button[:1] in ("s", "m", "r") and button[1:].isdigit():
            channel = self.bank * 8 + int(button[1:]) - 1
            if not 0 <= int(button[1:]) - 1 < 8:
                raise KeyError(button)
            if button[0] == "m":
                self.mute[channel] = not self.mute[channel]
            elif channel < len(players):
                self.stopped ^= {players[channel]}
        elif button in BUTTON_HELP:
            return f"{BUTTON_HELP[button]} (offline)"
        else:
            raise KeyError(button)
        return None

    def snapshot(self, players: list[str]) -> dict:
        strips = []
        for i in range(8):
            channel = self.bank * 8 + i
            player = players[channel] if channel < len(players) else ""
            if self.param_mode:
                n = self.page * 8 + i
                controls = [
                    {
                        "value": values[n],
                        "untouched": values[n] is None,
                        "text": f"{prefix}[{n + 1}]\n–",
                        "linked": False,
                    }
                    for prefix, values in (("nkp", self.knobs), ("nkf", self.faders))
                ]
            else:
                mute = "  mute" if self.mute[channel] else ""
                controls = [
                    {
                        "value": self.pan[channel],
                        "untouched": False,
                        "text": f"pan {self.pan[channel] * 2 - 1:+.2f}",
                        "linked": bool(player),
                    },
                    {
                        "value": self.vol[channel],
                        "untouched": False,
                        "text": f"vol {self.vol[channel]:.2f}{mute}",
                        "linked": bool(player),
                    },
                ]
            strips.append(
                {
                    "channel": channel + 1,
                    "player": player,
                    "knob": controls[0],
                    "fader": controls[1],
                    "s": player in self.stopped,
                    "m": self.mute[channel],
                    "r": False,
                }
            )
        return {
            "present": True,
            "dock": None,
            "device": "nanoKONTROL2",
            "connected": False,
            "port": "",
            "mode": "param" if self.param_mode else "mixer",
            "page": self.page + 1,
            "bank": self.bank + 1,
            "pages": PAGES,
            "strips": strips,
            "buttons": dict(BUTTON_HELP),
            "groups": [],
            "auto": False,
            "bound": {},
            "mixer": True,
        }


_PLAYER = re.compile(r"^\s*(\w+)\s*>>\s*(\w+)", re.MULTILINE)
_STOP = re.compile(r"^\s*(\w+)\.stop\(", re.MULTILINE)


def players_in(code: str, players: dict[str, str]) -> dict[str, str]:
    """Update {player: synth} the way running `code` roughly would."""
    players = dict(players)
    for name, synth in _PLAYER.findall(code):
        players[name] = synth
    for name in _STOP.findall(code):
        players.pop(name, None)
    if re.search(r"\bClock\.clear\(", code):
        players.clear()
    return players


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
        "nanoKONTROL2": "nanoKONTROL2:nanoKONTROL2 _ CTRL 28:0",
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
        self.muted: set[str] = set()
        self.solo: str | None = None
        self.values: dict[tuple, float] = {}  # what set_attr and set_value received
        self.controller = FakeController()
        self.apc = None  # a pad controller (launch_grid), once code makes one
        self.configured: dict = {}  # what configure received last
        self.language = RenardoLanguage()
        self.language.set_synths(FAKE_SYNTHS)
        self.language.set_attributes(FAKE_ATTRIBUTES, FAKE_EFFECTS)
        self.language.scales = dict(FAKE_SCALES)
        self.samples = {char: dict(entry) for char, entry in FAKE_SAMPLES.items()}
        self.previews: list[tuple] = []  # what would have been played
        self.executed: list[str] = []
        self.scale, self.root = "major", 0  # Scale.default and Root.default
        self.panics = 0
        self.osc_wanted = False
        self._started = time.monotonic()
        self._rec: dict | None = None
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
        }
        self._running = False
        self._thread: threading.Thread | None = None

    def configure(self, values: dict) -> None:
        self.configured = dict(values)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            execute=True,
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
        )

    def watch_osc(self, on: bool) -> None:
        self.osc_wanted = bool(on)

    def keyboard_note(self, note: int, velocity: int = 100, on: bool = True) -> None:
        """As the agent's LivePlay: keys down, the last notes, then an event."""
        keys, rec = self.keyboard, self._rec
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

    def keyboard_record(self, action: str, on_done=None, click: bool = True) -> None:
        """Like the agent's LivePlay.record, with the fake clock; a take goes
        out as a `recorded` event, as from the agent."""
        if action == "toggle":
            action = "start" if self._rec is None else "stop"
        if action == "start":
            now = self.beat()
            start = (int(now // BEATS_PER_BAR) + 1) * BEATS_PER_BAR
            if start - now < BEATS_PER_BAR / 2:
                start += BEATS_PER_BAR
            bar = float(BEATS_PER_BAR)
            self._rec = {"start": float(start), "bar": bar, "notes": [], "open": {}}
            self._post_keyboard()
            return
        rec, self._rec = self._rec, None
        data = take(rec, self.beat()) if action == "stop" and rec is not None else {}
        self._post_keyboard()
        if data:
            self.post("recorded", data)
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": data})

    def _post_keyboard(self) -> None:
        """The keyboard's state as a `keyboard` event, as the agent sends it."""
        keys, rec = self.keyboard, self._rec
        if rec is not None:
            keys["recording"] = "on" if self.beat() >= rec["start"] else "armed"
            keys["recorded"] = counted(rec)
        else:
            keys["recording"], keys["recorded"] = "", 0
        self.post("keyboard", {"present": True, **self._dress(keys, "keyboard")})

    def keyboard_synth(self, synth: str) -> None:
        self.keyboard["synth"] = synth
        self.post("keyboard", {"present": True, **self._dress(self.keyboard, "keyboard")})

    def keyboard_hold(self, hold: bool) -> None:
        self.keyboard["hold"] = bool(hold)
        self.post("keyboard", {"present": True, **self._dress(self.keyboard, "keyboard")})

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
        """Everything that follows from the players: controller and `players`."""
        state = self.controller.snapshot(list(self.players))
        state["bindings"] = {name: n + 1 for n, name in enumerate(self.players)}
        state["recording"] = self._rec is not None
        self.muted &= set(self.players)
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
                    }
                    for name, synth in sorted(self.players.items())
                ]
            },
        )
        # an event per device, as the agent sends them: the one made last last
        self.post("controller", {**self._dress(state, "nanoKONTROL2"), "name": "nanoKONTROL2"})
        if self.apc is not None:
            apc = self._dress(self.apc.snapshot(), "APC mini mk2")
            self.post("controller", {"present": True, **apc, "name": apc["device"]})

    def player_action(self, player: str, action: str) -> None:
        if action in ("stop", "stop_at_bar"):
            self.players.pop(player, None)
        elif action == "mute":
            self.muted ^= {player}
        elif action == "solo":
            self.solo = None if self.solo == player else player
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

    def play_file(self, path: str) -> None:
        self.previews.append(("file", path))

    def play_synth(self, synth: str, args: dict | None = None) -> None:
        self.previews.append(("synth", synth, args or {}))

    def stop_preview(self) -> None:
        self.previews.append(("stop",))

    def set_attr(self, player: str, attr: str, value: float) -> None:
        self.values[(player, attr)] = value

    def set_value(self, target: str, value: float) -> None:
        self.values[(target,)] = value

    def _apc_named(self, device) -> bool:
        """Is `device` the pad controller (None: the one made last, if any)?"""
        if self.apc is None:
            return False
        return device is None or device == self.apc.device

    def controller_learn(self, on_done=None, device=None) -> None:
        if on_done is not None:  # offline: pretend knob 1 was moved
            self.post("call", {"fn": on_done, "arg": {"kind": "knob", "number": 1}})

    def controller_control(self, kind: str, strip: int, value: float, device=None) -> None:
        if self._apc_named(device):
            self.apc.set_control(kind, strip, value)
        else:
            self.controller.set_control(kind, strip, value)
        self._post_controller()

    def controller_button(self, button: str, pressed: bool = True, device=None) -> None:
        if self._apc_named(device):
            self.apc.press(button, pressed)
            self._post_controller()
        elif pressed:
            text = self.controller.press(button, list(self.players))
            if text:
                self.post("log", {"level": "normal", "text": text})
            self._post_controller()

    def _make_apc(self, made=apc_mini.ApcMini, dock=None) -> None:
        """The agent's own pad controller, without device and Renardo: its
        presses come back as `launch` events, as they would from the agent."""

        class Var:
            def __init__(self, value):
                self.value = value

        apc_mini.set_launch_hook(lambda payload: self.post("launch", payload))
        self.apc = made(auto_start=False, var=Var, dock=dock)

    def launcher(self, columns: list[str], lights: list[list], device=None, members=None) -> None:
        if self._apc_named(device):
            self.apc.set_columns(columns)
            self.apc.set_lights({(c, r): (state, colour) for c, r, state, colour in lights})

    def stop(self, keep_runtime: bool = False) -> None:
        self._running = False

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
                "sec": 0.15 if synth in SAMPLE_SYNTHS else 0.8,
                # as the agent: MIDI notes from the degree (C major), none for samples
                **({} if synth in SAMPLE_SYNTHS else {"pitch": [60.0 + MAJOR[beat % 5]]}),
            }
            for name, synth in self.players.items()
        ]
        if items:
            events.append(("notes", {"items": items, "latency": LATENCY}))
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

    def _tick(self) -> None:
        beat = 0
        while self._running:
            for name, payload in self.beat_events(beat):
                self.post(name, payload)
            beat += 1
            time.sleep(60.0 / self.bpm)

    def execute(
        self,
        code: str,
        first_line: int = 1,
        quantize: str = "now",
        on_done: Callable[[ExecResult], None] | None = None,
    ) -> None:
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
        except SyntaxError as exc:
            result = ExecResult(
                ok=False, error_type="SyntaxError", message=exc.msg, line=exc.lineno
            )
        self._post_controller()
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": result})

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

    def stop_all(self) -> None:
        self.players = {}
        self.post("log", {"level": "normal", "text": "stop all (offline)"})
        self._post_controller()

    def panic(self) -> None:
        self.panics += 1
        self.players = {}
        self.post("log", {"level": "normal", "text": "panic (offline)"})
        self._post_controller()

    def synths(self):
        return list(FAKE_SYNTHS)

    def live_synths(self) -> list[str]:
        """As with Renardo: no sample players and no live input on a keyboard."""
        return [s["name"] for s in FAKE_SYNTHS if s["name"] not in (*SAMPLE_SYNTHS, "audioin")]
