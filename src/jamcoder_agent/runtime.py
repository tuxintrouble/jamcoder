"""Adapter between the agent server and renardo_lib.

Everything that touches Renardo lives here, so the server can be tested with a
fake runtime. Facts about Renardo relied on here are documented with their
source in docs/renardo-internals.md.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import math
import os
import platform
import re
import sys
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import (
    arrange,
    audio_in,
    bounce,
    controllers,
    cue,
    executor,
    loop_back,
    looper,
    meters,
    osc,
    own_synths,
    protocol,
    smooth_time,
    synthcheck,
)
from .controllers.live_play import SAMPLE_SYNTHS
from .protocol import FADER_UNITY

ATTR_REPR_LIMIT = 80


def _cache() -> Path:
    """~/.cache/jamcoder: synthdefs, meters and bounce write their files here."""
    return Path(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")) / "jamcoder"


# Not offered: hydra.scd defines \video, so `hydra` never reaches the server;
# `video` drives visuals, it makes no sound (see renardo-internals.md).
HIDDEN_SYNTHS = ("hydra", "video")
MAX_CHORD = 8  # pitches reported per note at most
MAX_PARTS = 32  # messages reported per note at most
FILE_SYNTHS = ("loop", "stretch")  # play a file whole or from a place in it


_reported: set[tuple] = set()


def _report(exc: BaseException) -> None:
    """Say once per place and kind that something was skipped. The agent
    carries on whatever happens, but not without a word."""
    try:
        frame = sys._getframe(1)
        key = (frame.f_code.co_name, frame.f_lineno, type(exc).__name__)
        if key not in _reported and len(_reported) < 100:
            _reported.add(key)
            print(f"[caw-agent] {key[0]}: skipped after {exc!r}", flush=True)
    except Exception:  # noqa: S110  (reporting must never be the thing that fails)
        pass


def _changing(value: Any, depth: int = 0) -> bool:
    """A random pattern or a var anywhere in a value (PRand, var, linvar …):
    then a player has no fixed run."""
    if value is None or depth > 8:
        return False
    names = {c.__name__ for c in type(value).__mro__}
    if names & {"GeneratorPattern", "TimeVar"}:
        return True
    data = getattr(value, "data", None)
    if isinstance(data, (list, tuple)):
        return any(_changing(item, depth + 1) for item in data)
    return False


def _numbers(value: Any, limit: int = MAX_CHORD) -> list[float]:
    """The numbers in an event value: a number, or a PGroup (chord) of them."""
    data = getattr(value, "data", None)
    items = data if isinstance(data, (list, tuple)) else [value]
    out = []
    for item in items:
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            out.append(float(item))
        elif getattr(item, "data", None) is not None:
            out.extend(_numbers(item, limit))
        if len(out) >= limit:
            break
    return out[:limit]


def _plain(item: Any, depth: int = 0) -> Any:
    """A pattern item as JSON: number, text, None, or a list for a group."""
    if item is None or isinstance(item, (bool, int, str)):
        return item
    if isinstance(item, float):
        return round(item, 6)
    if depth < 4 and hasattr(item, "__iter__"):
        try:
            return [_plain(part, depth + 1) for part in list(item)[:16]]
        except Exception:
            return repr(item)[:40]
    try:
        number = float(item)
        return int(number) if number == int(number) else round(number, 6)
    except Exception:
        text = str(item)
        return text if len(text) <= 40 else text[:39] + "…"


PREVIEW_PLAYER = cue.PREVIEW  # hidden from players and notes events
LIVE_PLAYER = cue.LIVE  # the looper's live monitor with effects, hidden as well
LIVE_DUR = 4  # beats a note of it lasts (audioin fades its notes into each other)
SYNC_WAIT_STEPS = 40
SYNC_WAIT_SECONDS = 0.25  # per step
PREVIEW_BEATS = 1  # a preview is stopped after this
PREVIEW_FADE_SECONDS = 0.05  # a preview cut short fades out in this time
SAMPLE_LOAD_SECONDS = 0.3  # a sample heard for the first time: time to load it


def _source_file(synth: Any) -> str:
    """The SuperCollider file a SynthDef is read from (Renardo's
    `SimpleSynthDef.filename`, a .scd), if it is there; else ""."""
    try:
        name = str(getattr(synth, "filename", "") or "")
        return name if name and os.path.isfile(name) else ""
    except Exception:  # a synth that cannot say is simply without its file
        return ""


MAX_VALUES = 32  # attributes a `player_values` request may ask for


def _number(value: Any, depth: int = 3) -> float | None:
    """A plain number from what Player.now gives: a number, a TimeVar not
    yet worked out, or a group of numbers (its first)."""
    for _ in range(depth):
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value) if math.isfinite(value) else None
        if hasattr(value, "now"):
            value = value.now()
        elif isinstance(value, (list, tuple)) or hasattr(value, "data"):
            items = list(getattr(value, "data", value))
            if not items:
                return None
            value = items[0]
        else:
            return None
    return None


# the gap between two arguments without a comma
_NEXT_PARAM = re.compile(r"(?<=[\w\])])\s+(?=[a-z]\w*\s*(?:=|,|\Z))")


def scd_params(text: str) -> list[list[Any]]:
    """The arguments of a SynthDef in SuperCollider code, in order, with
    their defaults: `SynthDef(\\bass, {|amp=1, sus=1, cutoff=4000|` ->
    [["amp", 1.0], ["sus", 1.0], ["cutoff", 4000.0]]. A default that is no
    plain number (an array, an expression) is None. SuperCollider needs no
    commas: `|bus=0 freq=440|` is two as well."""
    start = text.find("|", text.find("{"))
    end = text.find("|", start + 1)
    if text.find("{") < 0 or start < 0 or end < 0:
        return []
    parts, depth, current = [], 0, ""
    for char in _NEXT_PARAM.sub(", ", text[start + 1 : end]):
        depth += char in "[(" and 1 or (-1 if char in "])" else 0)
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    out: list[list[Any]] = []
    for part in parts:
        name, _, default = part.partition("=")
        name = name.strip()
        if not name.isidentifier():
            continue
        try:
            value: float | None = float(default.strip())
        except ValueError:
            value = None
        out.append([name, value])
    return out


def _synth_params(path: str) -> list[list[Any]]:
    """scd_params of a synth's file; [] when it cannot be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return scd_params(file.read())
    except OSError:
        return []


def _effects_source() -> str:
    """The Python file where Renardo defines its effects (all in one), or ""."""
    module = sys.modules.get(
        "renardo_lib.runtime.synthdefs_initialisation.python_defined_effect_synthdefs"
    )
    name = str(getattr(module, "__file__", "") or "")
    return name if name and os.path.isfile(name) else ""


_TWO_LETTERS = re.compile(r"[a-z][a-z0-9]\Z")


MIDI_OUT_SCD = """// JamCoder: Renardo's MidiOut to the MIDI outputs midi_out() names
(
var routes = [%s];  // [channel, part of a name], from midi_out(amsynth=0)
var fallback = "%s";  // the other channels; "": SuperCollider's own, as Renardo
var outs = IdentityDictionary.new, other, held = IdentityDictionary.new, count = 0;
var plain = { |s| s.asString.toLower.select(_.isAlphaNum) };
var find = { |wanted|
    var dest = MIDIClient.destinations.detect { |d|
        plain.(d.device ++ d.name).contains(plain.(wanted))
    };
    if (dest.isNil) {
        ("JamCoder MIDI out: no " ++ wanted.quote ++ " in "
            ++ MIDIClient.destinations.collect(_.device).asSet.asArray.sort.reject { |d|
                d == "SuperCollider" or: { d.beginsWith("RtMidi") }
            }.join(", ")).postln;
        nil
    } {
        ("JamCoder MIDI out: " ++ wanted ++ " is " ++ dest.device ++ " / " ++ dest.name).postln;
        MIDIOut.newByName(dest.device, dest.name).latency_(0)
    }
};
// init lists the ports; later, list again: a synth started since (amsynth) is found too
if (MIDIClient.initialized.not) { MIDIClient.init } { MIDIClient.list };
// MIDIOut's own latency (0.2 s) would put every note behind Renardo's synths,
// which play at the bundle's time: the clock here already schedules them
other = if (fallback.isEmpty) { MIDIOut(0).latency_(0) } { find.(fallback) ? \\none };
routes.do { |route| outs[route[0]] = find.(route[1]) ? \\none };
AbstractResponderFunc.allFuncProxies.do { |list|
    list.copy.do { |f|
        if (f.isKindOf(OSCFunc) and: { f.path.asString == "/foxdot_midi" }) { f.free }
    }
};
OSCdef(\\jamcoderMidi, { |msg, time|
    var note = msg[2], vel = msg[3].round.clip(0, 127).asInteger;
    // a channel from a pattern may come as 1.0: the table has 1
    var sus = msg[4], channel = msg[5].asInteger, nudge = msg[6], key = channel * 128 + note;
    var out = outs[channel] ? other;  // \\none: a synth not found, its notes fall away
    // amp 0 (a muted player: amplify 0) gives Renardo's velocity -1: no note
    if (vel > 0 and: { out != \\none }) {
        SystemClock.schedAbs(time + nudge, {
            var id = count = count + 1;
            // a pitch still sounding ends first, as from a sequencer; its own
            // end later (or at this very moment) is left out, it would cut this one
            if (held[key].notNil) { out.noteOff(channel, note, 0) };
            held[key] = id;
            out.noteOn(channel, note, vel);
            SystemClock.sched(sus, {
                if (held[key] == id) { out.noteOff(channel, note, 0); held.removeAt(key) };
                nil
            });
            nil
        });
    };
}, '/foxdot_midi');
)
"""


def _sc_string(text: str) -> str:
    return str(text).replace("\\", "").replace('"', "")


def midi_out_code(fallback: str = "", routes: list[tuple[int, str]] | None = None) -> str:
    """sclang code that sends Renardo's MIDI channel by channel to the outputs
    whose names hold the given part ("" for the others: SuperCollider's own)."""
    pairs = ", ".join(f'[{int(c)}, "{_sc_string(name)}"]' for c, name in routes or [])
    return MIDI_OUT_SCD % (pairs, _sc_string(fallback))


def midi_routes(*default: str, **channels: Any) -> tuple[str, list[tuple[int, str]]]:
    """midi_out()'s arguments as (the output for the other channels, [(channel,
    name)]); raises ValueError for what cannot be meant."""
    if len(default) > 1:
        raise ValueError("midi_out: one output for the other channels, the rest by channel")
    routes: list[tuple[int, str]] = []
    for name, wanted in channels.items():
        for channel in wanted if isinstance(wanted, (list, tuple)) else [wanted]:
            if not isinstance(channel, int) or not 0 <= channel <= 15:
                raise ValueError(f"midi_out: {name}={wanted!r}, channels are 0 to 15")
            if any(c == channel for c, _ in routes):
                raise ValueError(f"midi_out: channel {channel} named twice")
            routes.append((channel, name))
    return (str(default[0]) if default else ""), routes


def renardo_names() -> list[str]:
    """What Renardo's own namespace holds before any code runs: functions,
    classes, synths; without modules, without the players of two characters (a set
    may well name its own things so) and without names with `_`."""
    try:
        import renardo_lib.runtime as module

        return sorted(
            n
            for n, value in vars(module).items()
            if not n.startswith("_")
            and not _TWO_LETTERS.match(n)
            and not isinstance(value, types.ModuleType)  # its own imports: no loss
        )
    except Exception as exc:
        _report(exc)
        return []


class _StandIn:
    """Players that share a column as a group, before the group exists:
    to the mixer (controllers.members) it is a group like Renardo's."""

    def __init__(self, players: list) -> None:
        self.__dict__["players"] = list(players)


# how far past its first event a player of once() stops, in beats: the
# clock calls a player when its beat has come (the sound follows
# Clock.latency later), a little late at most, never early
MASTER_LOOK_SECONDS = 1.0  # a master control the set has not made yet: looked for again
ONCE_AFTER = 0.05
# once(now=True) is a pad pressed now, not a note planned ahead: its sound
# gets this lead (seconds) instead of Clock.latency (0.25, or 0.5 on "high"),
# enough for the bundle to reach the server in time on this computer
ONCE_LEAD = 0.03


class RenardoRuntime:
    def __init__(self) -> None:
        from renardo_lib.Code.main_lib import FoxDotCode, clean

        self._code = FoxDotCode
        self._clean = clean
        self.namespace: dict[str, Any] = FoxDotCode.namespace
        self._guard_exit()
        # player name -> (amplify before the mute, the zero the mute put there);
        # a mute outlasts stopping and running the line again, till unmuted
        self._muted: dict[str, tuple[Any, Any]] = {}
        # muting is read and written from the poll, MIDI, reader and clock threads
        self._mute_lock = threading.RLock()
        self._hook_mutes()
        # player name -> what its last `>>` gave (a SynthDefProxy), and the
        # players that played before the last stop all or panic
        self._last_given: dict[str, Any] = {}
        self._before_stop: list[str] = []
        self._hook_given()
        loop_back.install()  # loop(…, tempo=…, rate=-1) from the right place
        self._sliders: dict[str, Any] = {}
        self._previews = 0
        # the notes of the preview player still sounding: (group, node, bus, start time)
        self._preview_notes: list[tuple[int, int | None, int | None, float]] = []
        self._preview_lock = threading.Lock()
        # Clock.now_flag starts every player Renardo starts meanwhile at once:
        # those who need it count, and code runs not while a preview has it
        self._now_users = 0
        self._now_lock = threading.Lock()  # held briefly, also by the clock thread
        self._exec_lock = threading.RLock()  # running code and a preview, one at a time
        self._preview_local = threading.local()  # the preview player is making a note
        self._preview_sock: Any = None
        self._slider_class: Any = None
        self._freq_and_midi: Any = None  # renardo_lib.Scale.get_freq_and_midi, once needed
        self._bouncer: bounce.Bouncer | None = None
        self._looper: looper.Looper | None = None
        self._loop_click: Any = None
        self._audio_in: audio_in.AudioIn | None = None
        self._cue: cue.Cue | None = None
        self.namespace["slider"] = self.slider
        self.namespace["once"] = self.once
        self.namespace["after"] = self.after
        self._block_local = threading.local()  # the block running in this thread
        self._events_out: Any = None  # the server, for the after events
        self._arranger = arrange.Arranger(
            lambda: self._clock,
            lambda fn, beat: self._clock.schedule(self._once(fn), beat),
            self._emit_after,
            self.run_of,
            self._is_playing,
            lambda name: self._player(name).stop(1),
            _report,
            lambda text: print(f"[caw-agent] {text}", flush=True),
        )
        self.namespace["midi_out"] = self.midi_out
        self._midi_routes: tuple[str, list[tuple[int, str]]] = ("", [])
        self._once_local = threading.local()  # notes of a once(now=True) being sent
        self._once_notes: dict[int, list[tuple[int, int | None, int | None, float]]] = {}
        self._once_hooked = False
        self._release_def_sent = False  # the release synth's def, once per run
        self.name_devices()  # jcmidi, jcmix, jcpar, jcctl, jclaunch, jckey: from the start

    # --- helpers --------------------------------------------------------------

    def _guard_exit(self) -> None:
        """Make exit()/quit() in live code harmless.

        The builtin ones close sys.stdin first. Renardo's main thread is
        blocked reading stdin, so that call never returns and would hang
        every later block. Renardo is ended by the IDE, not by live code.
        """

        def _exit(*args: Any) -> None:
            raise SystemExit(*args)

        for name in ("exit", "quit"):
            self.namespace[name] = _exit

    @property
    def _clock(self) -> Any:
        return self.namespace["Clock"]

    def _compile(self, code: str) -> Any:
        return self._code._compile(self._clean(code))

    # --- queries ----------------------------------------------------------------

    def info(self) -> dict[str, Any]:
        try:
            from importlib.metadata import version

            renardo_version = version("renardo")
        except Exception:
            renardo_version = str(self.namespace.get("FoxDot", "unknown"))
        return {
            "renardo_version": renardo_version,
            "python": platform.python_version(),
            "bpm": self._clock.get_bpm(),
            "synth_folders": self.synth_folders(),
        }

    def synth_folders(self) -> dict[str, str]:
        """Where Renardo's synths and effects are (.scd): to read, for ideas."""
        try:
            from .sclang_pipe import renardo_scd_folder

            folder = renardo_scd_folder()
            if folder is None:
                return {}
            return {"synths": str(folder), "effects": str(folder.parent / "sceffects")}
        except Exception as exc:
            _report(exc)
            return {}

    def clock(self) -> dict[str, Any]:
        clock = self._clock
        return {
            "now": float(clock.now()),
            "bpm": clock.get_bpm(),
            # Clock.next_bar() counts in meter[0] beats, so bars follow that too.
            "beats_per_bar": int(clock.meter[0]),
            "latency": float(clock.latency),
            **self.default_scale(),
        }

    def default_scale(self) -> dict[str, Any]:
        """Scale.default and Root.default, for the keyboard window's numbers.
        Empty where they cannot be read (a TimeVar, another tuning)."""
        try:
            scale = self.namespace["Scale"].default.scale
            data = scale.data.now() if hasattr(scale.data, "now") else scale.data
            steps = [float(step) for step in data]
            root = self.namespace["Root"].default.num
            root = float(root.now() if hasattr(root, "now") else root)
            if int(getattr(scale, "steps", 12) or 12) != 12:
                return {}
            return {
                "scale": str(scale.name or self._scale_name(steps)),
                "scale_steps": [int(s) if s == int(s) else s for s in steps],
                "root": int(root) if root == int(root) else root,
            }
        except Exception:
            return {}

    def players(self) -> list[dict[str, Any]]:
        out = []
        for player in list(self._clock.playing):
            if str(player.__dict__.get("id")).startswith("_"):
                continue  # the agent's own (previews, the looper's live monitor)
            try:
                attrs = {
                    str(key): repr(value)[:ATTR_REPR_LIMIT]
                    for key, value in dict(player.attr).items()
                }
                out.append(
                    {
                        "name": str(player.id),
                        "synth": str(player.synthdef),
                        "playing": bool(player.isplaying),
                        "line_number": player.line_number,
                        "attrs": attrs,
                    }
                )
            except Exception as exc:
                _report(exc)
                continue
        return out

    def synths(self) -> list[dict[str, Any]]:
        """All SynthDefs with their default arguments, plus `play`.

        `play` is a function in the namespace, not a SynthDef; it uses play1.
        """
        defs = dict(self.namespace.get("SynthDefs") or {})
        if "play" not in defs and "play" in self.namespace and "play1" in defs:
            defs["play"] = defs["play1"]
        out = []
        for name in sorted(defs):
            if name in HIDDEN_SYNTHS:
                continue
            try:
                defaults = dict(getattr(defs[name], "defaults", None) or {})
                args = {str(k): v for k, v in defaults.items() if isinstance(v, (int, float, str))}
            except Exception as exc:
                _report(exc)
                args = {}
            entry: dict[str, Any] = {"name": str(name), "args": args}
            source = _source_file(defs[name])
            if source:
                entry["file"] = source
                entry["params"] = _synth_params(source)  # its real arguments, in order
            out.append(entry)
        return out

    def attributes(self) -> dict[str, Any]:
        """Player keywords and the effects with their parameters and defaults."""
        player = self.namespace["Player"]
        effects: dict[str, dict[str, Any]] = {}
        files: dict[str, str] = {}
        try:
            for name, effect in dict(self.namespace.get("effect_manager") or {}).items():
                defaults = dict(getattr(effect, "defaults", None) or {})
                effects[str(name)] = {
                    str(k): v for k, v in defaults.items() if isinstance(v, (int, float, str))
                }
                source = _source_file(effect)  # the .scd Renardo writes from its Python
                if source:
                    files[str(name)] = source
        except Exception as exc:
            _report(exc)
            effects = {}
        if not effects:  # at least the names
            effects = {str(name): {str(name): 0} for name in player.get_fxs()}
        out = {"attributes": [str(a) for a in player.get_attributes()], "effects": effects}
        out["names"] = renardo_names()
        if files:
            out["effect_files"] = files
        source = _effects_source()
        if source:
            out["effects_source"] = source
        return out

    # --- library: samples and scales ------------------------------------------------

    def samples(self) -> dict[str, Any]:
        """Per character of a play string: description and the files, in the
        order Renardo numbers them (`sample=n`)."""
        from renardo_lib.SynthDefManagement import BufferManagement as buffers

        extensions = tuple(
            "." + str(e).lower() for e in getattr(self.namespace.get("Samples"), "_ext", ["wav"])
        )
        out: dict[str, Any] = {}
        for char, description in sorted(buffers.DESCRIPTIONS.items()):
            if self._bouncer is not None:  # Renardo's, then the other packs'
                paths = self._bouncer.files(char)
            else:
                try:
                    directory = buffers.sample_path_from_symbol(char)
                    names = sorted(os.listdir(directory)) if directory is not None else []
                except OSError:
                    names = []
                paths = [
                    (0, os.path.join(str(directory), n))
                    for n in names
                    if n.lower().endswith(extensions) and "Placeholder" not in n
                ]
            counted: dict[int, int] = {}  # each pack counts from 0
            files = []
            for pack, path in paths:
                index = counted[pack] = counted.get(pack, -1) + 1
                files.append(
                    {
                        "index": index,
                        "pack": pack,
                        "name": os.path.basename(path),
                        "path": path,
                        "own": pack != 0,
                    }
                )
            out[char] = {
                "description": str(description),
                "files": files,
                "own": any(f["own"] for f in files),
            }
        out.update(self._loop_folders())
        return out

    def _loop_folders(self) -> dict[str, Any]:
        """The folders loop() searches (Renardo's loops, the sample folders
        set in the IDE, the JamCoder pack) for the browser."""
        try:
            from renardo_lib.runtime import default_loop_path

            renardo = os.path.abspath(str(default_loop_path()))
            paths = list(dict.fromkeys(getattr(self.namespace.get("Samples"), "_paths", [])))
            roots = [(Path(p), os.path.abspath(str(p)) != renardo) for p in paths]
            skip = self._bouncer.root if self._bouncer is not None else None
            return bounce.loop_folders(roots, skip)
        except Exception as exc:
            _report(exc)
            return {}

    def _scale_name(self, steps: list[float]) -> str:
        """Scale.default = Scale.minor keeps the steps but not the name: the
        name of a scale with the same steps; major and minor before their modes."""
        library = self.namespace["Scale"].library()
        names = [n for n, s in library.items() if [float(x) for x in s.data] == steps]
        for name in ("major", "minor", *sorted(names)):
            if name in names:
                return str(name)
        return ""

    def scales(self) -> dict[str, list]:
        """Scale name -> semitones."""
        scale = self.namespace["Scale"]
        out = {}
        for name in scale.names():
            try:
                out[str(name)] = [
                    int(step) if float(step) == int(step) else float(step)
                    for step in scale.library()[name]
                ]
            except Exception as exc:
                _report(exc)
                continue
        return out

    def inspect(self, code: str, count: int = 16) -> dict[str, Any]:
        """Evaluate an expression and give its first values.

        A list, tuple or string counts as the pattern Renardo makes of it; a
        TimeVar shows the values it steps through. Chords come as lists.
        """
        from renardo_lib.Patterns.Main import asStream

        tree = ast.parse(code.strip(), "<inspect>", "eval")
        if any(isinstance(node, ast.RShift) for node in ast.walk(tree)):
            raise ValueError("a player line would start playing; inspect a pattern")
        value = eval(compile(tree, "<inspect>", "eval"), self.namespace)
        kind = type(value).__name__
        extra: dict[str, Any] = {}
        if isinstance(value, str):
            value = self.namespace["P"][value]
        elif isinstance(value, (list, tuple)):
            value = asStream(list(value))
        elif hasattr(value, "now") and hasattr(value, "values"):  # TimeVar
            extra["dur"] = _plain(getattr(value, "dur", None))
            value = asStream(value.values)
        try:
            length = len(value)
        except Exception:
            length = None  # generators (PRand, PWhite) have no length
        if hasattr(value, "__getitem__"):
            shown = count if length is None else min(count, max(length, 1) * 4, count)
            values = [_plain(value[i]) for i in range(shown)]
        else:
            values = [_plain(value)]
        return {"kind": kind, "values": values, "length": length, **extra}

    def _preview(self, code: str, values: dict[str, Any], delay: float = 0.0) -> float:
        """Play one note on a player of the agent's own, then stop it again.

        A player that still plays from the last preview is stopped first:
        Renardo restarts only a stopped player, a playing one keeps its old
        timing. Renardo also puts the first note on the grid of its `dur`
        (see renardo-internals.md): `now_flag` makes it sound now; without
        it the note came up to four beats late, or never, as the stop came
        first. `delay` waits for a sample that is just being loaded."""
        player = self._preview_player()
        self._previews += 1
        turn = self._previews
        # when it is heard (Unix time): known once it is sent (at once
        # without `delay`), a guess till then
        heard = [time.time() + delay + float(self._clock.latency)]

        def start() -> None:
            if self._previews != turn:
                return  # a newer preview came meanwhile
            clock = self._clock
            try:
                self._exec_lock.acquire()  # not while code runs: it would start now too
                if player.isplaying:
                    player.stop()
                # the last one ends where this one is heard (Clock.latency
                # from now): ended now, a loop played again lost its tail
                self._silence_previews(at=clock.osc_message_time())
                scope = dict(self.namespace)
                # dur = the beat now puts now exactly on the note's grid (see below)
                scope.update(values, _player=player, _now=max(1.0, float(clock.now())))
                # Even with quantise=False the first note waits for the grid of
                # its dur, counted from beat 0 (dur=4: up to 4 beats); with
                # now_flag it goes back to the last grid point, often more than
                # the latency ago, and Renardo drops it. With dur = the beat now
                # that grid point is now; the next note would come that many
                # beats later, but the preview stops after PREVIEW_BEATS.
                heard[0] = clock.osc_message_time()
                with self._now():
                    exec(code, scope)  # noqa: S102 - fixed code, values passed as variables
            except Exception as exc:
                _report(exc)
                return
            finally:
                self._exec_lock.release()

            def stop() -> None:
                if self._previews == turn:  # a newer preview keeps playing
                    player.stop()

            self._clock.future(PREVIEW_BEATS, self._once(stop))

        if delay > 0:
            timer = threading.Timer(delay, start)
            timer.daemon = True
            timer.start()
        else:
            start()
        return heard[0]

    def once(self, player: Any, now: bool = False, cut: bool = True) -> Any:
        """`once(p1)` after `p1 >> play("x")`: the player sounds its next event,
        then stops. `once(p1 >> play("x"))` works too; the line of its own keeps
        the player line as the editor and the launcher know it.

        Uses Renardo's own way of stopping a player (Player.stop with bars):
        `stopping` and `stop_point`, checked each time the clock calls it. The
        first event (at `event_index`) comes before the stop point, the second
        one finds the player stopped. A sample that is still sounding plays on.

        `now=True`: at once, not on the player's grid (a new player waits for
        the next bar). A function at the clock's next tick sends one event
        through the clock's block, as Player.__call__ does; the player's own
        call on its grid then finds the stop point passed. Its timestamp is
        ONCE_LEAD ahead, not Clock.latency. `cut` (with `now`): what this
        player still sounds from an earlier once(now=True) fades out first,
        as a sampler's pad retriggers.
        """
        players = getattr(player, "players", None)
        for one in players if players is not None else [player]:
            try:
                if getattr(one, "isplaying", True) is False:
                    # stopped, Renardo has reset its patterns (play("x") would
                    # look for the sample "0"): it needs its line again
                    name = getattr(one, "name", None) or "the player"
                    print(f"once: {name} has stopped; run it with its line", flush=True)
                    continue
                one.stopping = True
                if now:
                    clock = one.metro
                    one.stop_point = float(clock.now())
                    clock.schedule(self._once(self._fire(one, cut)), clock.now())
                else:
                    one.stop_point = float(one.event_index) + ONCE_AFTER
            except Exception as error:  # the sound comes first
                print(f"once: {error}", flush=True)
        return player

    def _fire(self, player: Any, cut: bool) -> Callable[[], None]:
        """One event of `player` now, from inside the clock's running block."""

        def fire() -> None:
            try:
                if cut:
                    self._release(self._once_notes.pop(id(player), []))
                self._hook_once()
                clock = player.metro
                block = clock.current_block
                player.set_queue_block(block)  # its messages go out with the block
                player.get_event()
                self._once_local.notes = notes = []
                try:
                    stamp = time.time() + ONCE_LEAD  # a pad, not a planned note
                    player.send(timestamp=stamp, verbose=clock.solo == player)
                finally:
                    self._once_local.notes = None
                self._once_notes[id(player)] = notes
            except Exception as error:
                print(f"once: {error}", flush=True)

        return fire

    def _hook_once(self) -> None:
        """Note down the notes a once(now=True) sends (server.get_bundle, the
        way the preview player does), so the next one can end them."""
        if self._once_hooked:
            return
        self._once_hooked = True
        server = self._clock.server
        make = server.get_bundle
        local = self._once_local

        def get_bundle(synthdef: Any, *args: Any, **kwargs: Any) -> Any:
            bundle = make(synthdef, *args, **kwargs)
            notes = getattr(local, "notes", None)
            if notes is not None:
                try:
                    found = self._hook_decode(bundle, str(synthdef))
                    notes.append((*found, float(kwargs.get("timestamp", 0) or 0)))
                except Exception as exc:  # the note plays all the same
                    _report(exc)
            return bundle

        server.get_bundle = get_bundle

    def _hook_decode(self, bundle: Any, synth: str) -> tuple[int, int | None, int | None]:
        """(group, node, bus) of a note bundle Renardo made."""
        from renardo_lib.OSC3 import decodeOSC

        from .controllers.live_play import note_nodes

        return note_nodes(decodeOSC(bundle.getBinary()), synth)

    def _preview_player(self) -> Any:
        """The agent's own player for previews; its notes are noted down, so
        stop_preview() and the next preview can end them."""
        player = self.namespace.get(PREVIEW_PLAYER)
        if player is not None:
            return player
        player = self.namespace[PREVIEW_PLAYER] = self.namespace["Player"](PREVIEW_PLAYER)
        local = self._preview_local
        push = player.push_osc_to_server  # Renardo's, bound to this player

        def push_osc_to_server(*args: Any, **kwargs: Any) -> Any:
            local.on = True
            try:
                return push(*args, **kwargs)
            finally:
                local.on = False

        # past Player.__setattr__, which takes any name for a player attribute
        object.__setattr__(player, "push_osc_to_server", push_osc_to_server)
        server = self._clock.server
        make = server.get_bundle

        def get_bundle(synthdef: Any, *args: Any, **kwargs: Any) -> Any:
            notes = make(synthdef, *args, **kwargs)
            if getattr(local, "on", False):
                try:
                    self._note_preview(notes, str(synthdef), kwargs.get("timestamp", 0))
                except Exception as exc:  # the preview plays its length
                    _report(exc)
            return notes

        server.get_bundle = get_bundle
        return player

    def _note_preview(self, notes: Any, synth: str, timestamp: float) -> None:
        from renardo_lib.OSC3 import decodeOSC

        from .controllers.live_play import note_nodes

        group, node, bus = note_nodes(decodeOSC(notes.getBinary()), synth)
        with self._preview_lock:
            self._preview_notes.append((group, node, bus, float(timestamp or 0)))

    def stop_preview(self) -> None:
        """End what a preview plays now, with a short fade."""
        self._previews += 1  # a preview still loading its sample does not start
        player = self.namespace.get(PREVIEW_PLAYER)
        try:
            if player is not None and player.isplaying:
                player.stop()
        finally:
            self._silence_previews()

    def _silence_previews(self, at: float = 0.0) -> None:
        """Fade out the notes of earlier previews (from Unix time `at` on,
        not before); one not started yet is ended once it has (its bundle
        waits for the clock's latency)."""
        with self._preview_lock:
            notes, self._preview_notes = self._preview_notes, []
        self._release(notes, at)

    def _release(self, notes: list[tuple[int, int | None, int | None, float]],
                 at: float = 0.0) -> None:  # fmt: skip
        """Fade out these notes (not before Unix time `at`); one not started
        yet is ended once it has (its bundle waits for the clock's latency)."""
        from .controllers.live_play import message, quietly, release_packet

        server = self._clock.server
        for group, node, bus, when in notes:
            if node is not None and bus is not None:
                # the def goes along the first time; after that the release is
                # quiet, for a note that has died away already (no "not found")
                first = not self._release_def_sent
                self._release_def_sent = True
                data = release_packet(node, bus, PREVIEW_FADE_SECONDS, with_def=first)
            else:
                data = quietly(message("/n_free", group))
            wait = max(when + 0.02, at) - time.time()
            if wait > 0:
                timer = threading.Timer(wait, self._send_server, (data, server))
                timer.daemon = True
                timer.start()
            else:
                self._send_server(data, server)

    def _send_server(self, data: bytes, server: Any) -> None:
        import socket

        try:
            if self._preview_sock is None:
                self._preview_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._preview_sock.sendto(data, (str(server.addr), int(server.port)))
        except Exception as exc:
            _report(exc)

    def play_sample(self, char: str, index: int, pack: int = 0) -> None:
        if len(char) != 1:
            raise ValueError("one character")
        self._preview(
            "_player >> play(_char, sample=_index, spack=_pack, dur=_now, sus=4, quantise=False)",
            {"_char": char, "_index": int(index), "_pack": int(pack)},
            SAMPLE_LOAD_SECONDS if self._load_sample(char, int(index), int(pack)) else 0.0,
        )

    def find_sample(self, name: str) -> str:
        """The file `loop(name)` plays ("" if none), as Renardo looks for it."""
        if not name:
            return ""
        found = self.namespace["Samples"]._findSample(name)
        return str(found) if found and os.path.isfile(found) else ""

    def play_file(self, path: str, pos: float = 0.0, sus: float = 8.0, tempo: float = 0.0,
                  stretch: bool = False, back: bool = False) -> float:  # fmt: skip
        """A sample file as loop() plays it: from beat `pos` for `sus` beats;
        `tempo`: the file's (0: the clock's), as `loop(…, tempo=…)`. With
        `stretch`: the whole file over `sus` beats, its pitch kept, as
        `stretch(…)` plays it; `back`: backwards (`rate=-1`), ending at
        `pos`. Returns when it is heard (Unix time)."""
        samples = self.namespace.get("Samples")
        if not os.path.isfile(path):
            raise LookupError(f"no file {path!r}")
        fresh = path not in samples._fn_to_buf
        if fresh:
            samples._allocateAndLoad(path)
        code = (
            "_player >> stretch(_path, dur=_now, sus=_sus, quantise=False)"
            if stretch
            else "_player >> loop(_path, _pos, dur=_now, sus=_sus, tempo=_tempo, rate=_rate,"
            " quantise=False)"
        )
        return self._preview(
            code,
            {
                "_path": path,
                "_pos": float(pos),
                "_sus": float(sus) or 8.0,
                "_tempo": float(tempo),
                "_rate": -1 if back else 1,
            },
            SAMPLE_LOAD_SECONDS if fresh else 0.0,
        )

    def _load_sample(self, char: str, index: int, pack: int = 0) -> bool:
        """Start loading a sample SuperCollider does not have yet; True if
        it was not there (Renardo loads on first use and plays at once,
        before the buffer is read: the first note would be silent)."""
        samples = self.namespace.get("Samples")
        try:
            from renardo_lib.SynthDefManagement.BufferManagement import sample_path_from_symbol

            path = self._bouncer.pack_file(char, pack, index) if self._bouncer else None
            if path is None:
                folder = sample_path_from_symbol(char)
                path = samples._findSample(folder, index) if folder is not None else None
            if path is None or path in samples._fn_to_buf:
                return False
            samples._allocateAndLoad(path)
            return True
        except Exception as exc:  # Renardo's own way still plays it, if late
            _report(exc)
            return False

    def play_synth(self, name: str, args: dict[str, Any] | None = None) -> None:
        synth = self.namespace.get(name)
        if name not in dict(self.namespace.get("SynthDefs") or {}) or synth is None:
            raise LookupError(f"no synth {name!r}")
        numbers = {
            str(k): v
            for k, v in (args or {}).items()
            if str(k).isidentifier() and isinstance(v, (int, float)) and not isinstance(v, bool)
        }
        self._preview(
            "_player >> _synth([0], **{'sus': 4, **_args, 'dur': _now, 'quantise': False})",
            {"_synth": synth, "_args": numbers},
        )

    # --- players -------------------------------------------------------------------

    def player_states(self) -> list[dict[str, Any]]:
        """The running players, small enough to send whenever something changes."""
        clock = self._clock
        solo = list(getattr(getattr(clock, "solo", None), "data", None) or [])
        out = []
        for player in list(clock.playing):
            try:
                attrs = player.__dict__
                name = str(attrs.get("id"))
                if name.startswith("_"):
                    continue
                out.append(
                    {
                        "name": name,
                        "synth": str(attrs.get("synthdef")),
                        "stopping": bool(attrs.get("stopping")),
                        "muted": self._is_muted(name, player),
                        "solo": any(player is other for other in solo),
                        "cued": self._cue is not None and name in self._cue.names,
                    }
                )
            except Exception as exc:
                _report(exc)
                continue
        if self._cue is not None:
            try:
                self._cue.tidy({p["name"] for p in out})
            except Exception as exc:
                _report(exc)
        return sorted(out, key=lambda p: p["name"])

    def _player(self, name: str) -> Any:
        player = self.namespace.get(name)
        if not isinstance(player, self.namespace["Player"]):
            raise LookupError(f"no player {name!r}")
        return player

    def _is_muted(self, name: str, player: Any) -> bool:
        """Muted by the IDE. Stopping a player, running its line again or a
        mixer strip put a new amplify there: the mute goes on, over it (the
        new one comes back with the unmute)."""
        with self._mute_lock:
            noted = self._muted.get(name)
            if noted is None:
                return False
            now = player.__dict__.get("attr", {}).get("amplify")
            if now is not noted[1]:
                player.amplify = 0
                attr = player.__dict__["attr"]["amplify"]
                self._muted[name] = (now if now is not None else 1, attr)
            return True

    def muted_names(self) -> list[str]:
        """The players muted here that do not play now (their M stays lit)."""
        playing = {str(p.__dict__.get("id")) for p in list(getattr(self._clock, "playing", []))}
        with self._mute_lock:
            return sorted(name for name in self._muted if name not in playing)

    def _hook_mutes(self) -> None:
        """A muted player that starts again is muted before it sounds."""
        try:
            from .controllers import mixer

            def remute(player: Any) -> None:
                name = str(player.__dict__.get("id"))
                if name in self._muted:
                    self._is_muted(name, player)

            mixer.after_play.append(remute)
            mixer.install_player_hook()
        except Exception as exc:
            _report(exc)

    def _hook_given(self) -> None:
        """Note what every `p1 >> synth(...)` gives, to start the player
        again as it was after a stop all or panic (which reset it)."""
        try:
            player_class = self.namespace["Player"]
            original = player_class.__dict__.get("__rshift__")
            if original is None or getattr(original, "_jc_given", False):
                return
            given = self._last_given

            def rshift(player, other):
                result = original(player, other)  # the sound first
                try:
                    name = str(player.__dict__.get("id"))
                    if not name.startswith("_"):
                        given[name] = other
                        block = getattr(self._block_local, "block", None)
                        if block is not None:
                            block.started.append(name)
                except Exception as exc:
                    _report(exc)
                return result

            rshift._jc_given = True  # type: ignore[attr-defined]
            player_class.__rshift__ = rshift
        except Exception as exc:
            _report(exc)

    def _note_playing(self) -> None:
        """Before a stop all or panic: who plays now. A second stop with
        nothing playing keeps the list."""
        try:
            names = []
            for player in list(getattr(self._clock, "playing", [])):
                name = str(player.__dict__.get("id"))
                if name in self._last_given and name not in names:
                    names.append(name)
            if names:
                self._before_stop = names
        except Exception as exc:
            _report(exc)

    def restart_players(self) -> list[str]:
        """Start again the players that played before the last stop all or
        panic, with their last `>>`. One that plays now is left alone."""
        started = []
        for name in self._before_stop:
            player = self.namespace.get(name)
            given = self._last_given.get(name)
            if player is None or given is None or player.__dict__.get("isplaying"):
                continue
            try:
                with self._exec_lock:  # not in the middle of a block that runs
                    player >> given
                started.append(name)
            except Exception as exc:
                _report(exc)
        return started

    def phase(self, name: str, origin: float, next_bar: bool = False, join: bool = False) -> float:
        """The player counts its pattern from beat `origin` instead of 0
        (Renardo's `Player.count` lines a pattern up with multiples of its
        length from beat 0): a take begun on bar 5 plays from its first bar
        when started right after it, and goes on seamlessly. 0 takes it out.
        Set before `>>`: a player that plays keeps its place until it starts
        anew. The player is made if it is still Renardo's empty one.
        `next_bar`: from the next bar on, where a `>>` now starts it (the
        pattern from its beginning, as a clip a DAW launches). `join`: the
        next `>>` starts it at once, with its next note in step, not at the
        next bar (a looped take goes on; the keyboard's bridge ends there)."""
        player_class = self.namespace["Player"]
        player = self.namespace.get(name)
        if player is None:
            player = self.namespace[name] = player_class(name)
        elif not isinstance(player, player_class):  # an EmptyPlayer: made real
            player.__class__ = player_class
            player.__init__(name)
        player.__dict__.pop("count", None)
        origin = float(self._clock.next_bar()) if next_bar else float(origin)
        if not origin:
            return 0.0
        original = player_class.count
        joining = [bool(join)]

        def count(time: Any = None, event_after: bool = False) -> tuple:
            try:
                now = time if time is not None else player.metro.now()
                if joining[0]:  # its start: the next note from now, not the next bar
                    joining[0] = False
                    now, event_after = player.metro.now(), True
                    n, at = original(player, now - origin, event_after)
                    self._handover(at + origin)
                    return n, at + origin
                n, at = original(player, now - origin, event_after)
                return n, at + origin
            except Exception as exc:  # Renardo's own count, rather than none
                print(f"jamcoder: phase of {name}: {exc!r}", flush=True)
                return original(player, time, event_after)

        object.__setattr__(player, "count", count)  # not a pattern attribute
        return origin

    def _handover(self, beat: float) -> None:
        """A looped take's player starts at `beat`: the keyboard's bridge ends."""
        try:
            self._keyboard().handover(beat)
        except Exception as exc:
            _report(exc)

    def player_action(self, name: str, action: str) -> None:
        """stop, stop_at_bar, mute (toggle), mute_on, mute_off or solo (toggle)."""
        player = self._player(name)
        if action == "stop":
            player.stop()
        elif action == "stop_at_bar":
            player.stop(1)
        elif action in ("mute", "mute_on", "mute_off"):
            with self._mute_lock:
                muted = self._is_muted(name, player)
                if muted == (action == "mute_on") and action != "mute":
                    return  # as it should be
                if muted:
                    player.amplify = self._muted.pop(name)[0]
                else:
                    before = player.__dict__.get("attr", {}).get("amplify", 1)
                    player.amplify = 0
                    self._muted[name] = (before, player.__dict__.get("attr", {}).get("amplify"))
        elif action == "solo":
            solo = self._clock.solo
            if any(player is other for other in solo.data):
                solo.reset()
            else:
                player.solo()
        else:
            raise ValueError(f"unknown action {action!r}")

    def player_values(self, name: str, attrs: list[str]) -> dict[str, float | None]:
        """What `attrs` of a player are now (Player.now: the note being
        scheduled, a var at this beat), for the player view's knobs that
        follow a var or a pattern. None for what is no number or not there."""
        player = self._player(name)
        given = player.__dict__.get("attr", {})
        out: dict[str, float | None] = {}
        for attr in list(attrs)[:MAX_VALUES]:
            attr = str(attr)
            try:
                out[attr] = _number(player.now(attr)) if attr in given else None
            except Exception:  # a value that cannot be worked out is just not shown
                out[attr] = None
        return out

    def set_attr(self, name: str, attr: str, value: Any) -> None:
        """Change one attribute of a player, as `p1.lpf = 300` would."""
        if not attr.isidentifier() or attr.startswith("_"):
            raise ValueError(f"bad attribute {attr!r}")
        setattr(self._player(name), attr, value)

    def install_note_hook(self, sink: Callable[[dict[str, Any]], None]) -> None:
        """Report every note a player sends: `sink({player, synth, n})`.

        `n` is the player's event counter; element n modulo the length of a
        pattern is the one that sounds. The hook wraps `Player.send` once and
        only swaps the sink afterwards. Whatever the sink does, the original
        `send` runs. `beat` and `parts` say what went to SuperCollider for it
        (`_hook_sent`).
        """
        player_class = self.namespace["Player"]
        state = player_class.__dict__.get("_ide_note_sink")
        if state is not None:
            state[0] = sink
            return
        state = [sink]
        original = player_class.send
        making = threading.local()  # `.parts`: of the note being sent in this thread
        try:
            self._hook_sent(player_class, making)
        except Exception as exc:  # notes without their parts
            _report(exc)

        def send(player, *args, **kwargs):
            note = None
            try:
                attrs = player.__dict__
                name = str(attrs.get("id"))
                if not name.startswith("_") or name in protocol.NOTED_HIDDEN:
                    note = {
                        "player": str(attrs.get("id")),
                        "synth": str(attrs.get("synthdef")),
                        "n": int(attrs.get("event_n") or 0),
                    }
                    note.update(self._note_shape(attrs, note["synth"]))
                    block = attrs.get("queue_block")
                    if block is not None:
                        note["beat"] = round(float(block.beat), 4)
                        note["parts"] = []
            except Exception as exc:
                _report(exc)
            making.note = note
            try:
                return original(player, *args, **kwargs)
            finally:
                making.note = None
                if note is not None:
                    try:
                        state[0](note)
                    except Exception as exc:
                        _report(exc)

        player_class._ide_note_sink = state
        player_class.send = send

    def _hook_sent(self, player_class: Any, making: threading.local) -> None:
        """Every message of a note, as it goes to SuperCollider (after
        patterns, random values and vars; not what stays silent), becomes one
        of the note's `parts`: [beats after the note, length in beats, what].
        `what` is the MIDI note, the character of a play string, or for a file
        (its path is the note's `file`) [from second, rate], rate 0: all of
        it, stretched."""
        push = player_class.push_osc_to_server
        server = self._clock.server
        make = server.get_bundle

        def push_osc_to_server(player, packet, *args, **kwargs):
            making.char = packet.get("degree") if isinstance(packet, dict) else None
            making.player = player
            return push(player, packet, *args, **kwargs)

        def get_bundle(synthdef, packet, *args, **kwargs):
            try:
                note = getattr(making, "note", None)
                if note is not None and "parts" in note and len(note["parts"]) < MAX_PARTS:
                    self._note_part(note, packet, making)
            except Exception as exc:  # the note sounds anyway
                _report(exc)
            return make(synthdef, packet, *args, **kwargs)

        player_class.push_osc_to_server = push_osc_to_server
        server.get_bundle = get_bundle

    @staticmethod
    def _note_part(note: dict[str, Any], packet: dict[str, Any], making: Any) -> None:
        at = float(packet.get("delay") or 0)
        length = float(packet["sus"]) / float(packet["beat_dur"])
        what: Any
        if note["synth"] in FILE_SYNTHS:
            note["file"] = str(making.player.samples.getBuffer(int(packet["buf"])).fn)
            whole = note["synth"] != "loop" or float(packet.get("beat_stretch") or 0) > 0
            what = [0.0, 0.0] if whole else [round(float(packet["pos"]), 4),
                                             round(float(packet["rate"]), 4)]  # fmt: skip
        elif note["synth"] in SAMPLE_SYNTHS:
            what = str(making.char)
        else:
            freq = float(packet["freq"])
            what = round(69 + 12 * math.log2(freq / 440), 2) if freq > 0 else 0.0
        note["parts"].append([round(at, 4), round(length, 4), what])

    def install_osc_tap(self, sink: Callable[[Any], None]) -> None:
        """Show what goes to SuperCollider: `sink(message)` after every send of
        Renardo's server client. The message goes out first; the sink only
        keeps the object (it runs in the clock thread)."""
        client = self.namespace["Server"].client
        state = client.__dict__.get("_ide_osc_sink")
        if state is not None:
            state[0] = sink
            return
        state = [sink]
        original = client.send

        def send(message, *args, **kwargs):
            result = original(message, *args, **kwargs)
            try:
                state[0](message)
            except Exception as exc:
                _report(exc)
            return result

        client._ide_osc_sink = state
        client.send = send

    def _note_shape(self, attrs: dict[str, Any], synth: str) -> dict[str, Any]:
        """`sec`: how long the note sounds; `pitch`: its MIDI notes (several for
        a chord, none for sample players). Renardo's own formula, from the
        event the player is about to send (`Players.new_message_header`)."""
        event = attrs.get("event") or {}
        out: dict[str, Any] = {}
        sus = _numbers(event.get("sus"), 1)
        if sus:
            out["sec"] = round(float(self._clock.beat_dur(sus[0])), 4)
        if synth in SAMPLE_SYNTHS:
            return out
        if self._freq_and_midi is None:
            from renardo_lib.Scale import get_freq_and_midi

            self._freq_and_midi = get_freq_and_midi
        octave = (_numbers(event.get("oct"), 1) or [5.0])[0]
        root = (_numbers(event.get("root"), 1) or [0.0])[0]
        scale = attrs.get("scale")
        pitches = []
        for degree in _numbers(event.get("degree")):
            midi = self._freq_and_midi(degree, octave, root, scale)[1]
            if midi is not None:
                pitches.append(round(float(midi), 2))
        out["pitch"] = pitches
        return out

    # --- sliders -----------------------------------------------------------------

    def slider(self, value: Any, lo: Any = None, hi: Any = None, _id: str | None = None) -> Any:
        """`lpf=slider(2000, 200, 8000)` in live code: a value the IDE can move.

        The IDE adds `_id` when it runs the block. The same id gives the same
        variable again, so players that already use it keep following it.
        `lo` and `hi` are unused here: the IDE reads the range from the code.
        """
        if self._slider_class is None:
            from renardo_lib.TimeVar import TimeVar

            class SliderVar(TimeVar):
                def __init__(self, start):
                    super().__init__([start])

                @property
                def value(self):
                    return self.now()

                @value.setter
                def value(self, new):
                    self.update([new])

            self._slider_class = SliderVar
        if _id is None:
            return self._slider_class(value)
        var = self._sliders.get(_id)
        if var is None:
            var = self._sliders[_id] = self._slider_class(value)
        else:
            var.value = value
        return var

    def set_value(self, target: str, value: Any) -> None:
        self._sliders[target].value = value

    # --- server load ---------------------------------------------------------------

    def server_status(self) -> dict[str, Any] | None:
        server = self.namespace.get("Server")
        return osc.query_status(str(server.addr), int(server.port))

    def repair_synthdefs(self, log, running) -> None:
        """Load the file SynthDefs again that the server missed at the start."""
        server = self.namespace.get("Server")
        synth_defs = self.namespace.get("SynthDefs") or {}
        synths = {
            str(name): (synth.add, str(getattr(synth, "filename", "")))
            for name, synth in dict(synth_defs).items()
            if hasattr(synth, "load_in_server_from_file")
            and hasattr(synth, "add")
            and name not in HIDDEN_SYNTHS
        }
        if server is None or not synths:
            return
        probe = synthcheck.Probe(str(server.addr), int(server.port))
        try:
            synthcheck.repair(
                probe,
                synths,
                log,
                running,
                load_file=server.loadSynthDef,
                folder=_cache() / "synthdefs",
            )
        finally:
            probe.close()

    def install_smooth_time(self) -> None:
        """Note times without the clock thread's delay (smooth_time.py)."""
        if not smooth_time.install(self._clock, _report):
            print("[caw-agent] note times as Renardo sets them", flush=True)

    def install_audio_in(self) -> None:
        """`audioin` notes that follow each other crossfade (audio_in.py)."""
        if self._audio_in is not None:
            return
        audio = audio_in.AudioIn(self.namespace["Clock"].server, _report)
        audio.install(load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._audio_in = audio

    def load_table(self, buf: int, values: list, done, offset: int = 0, total=None) -> None:
        """Numbers in a buffer of the server for a synth to read (tables.py)."""
        from . import tables

        server, samples = self.namespace["Clock"].server, self.namespace["Samples"]
        tables.load(server, samples, buf, values, done, offset, total)

    def own_synths(self) -> own_synths.OwnSynths:
        """Synths of one's own, from the IDE's .scd files (own_synths.py)."""
        found = getattr(self, "_own_synths", None)
        if found is None:
            found = own_synths.OwnSynths(self.namespace, _cache() / "own_synths", _report)
            self._own_synths = found
        return found

    def install_cue(self) -> None:
        """Cueing: players heard in the headphones first (cue.py)."""
        if self._cue is not None:
            return
        found = cue.Cue(
            self.namespace["Clock"].server, _report,
            schedule_bar=self.schedule_next_bar, on_input=self._cue_input,
        )  # fmt: skip
        found.install(self.namespace["Player"], load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._cue = found

    def _cue_input(self, out: int) -> None:
        found = getattr(self, "_meters", None)
        if found is not None:
            found.monitor_to(out)

    def cue(self, names: list[str], on: bool | None = None) -> None:
        """Cue players (or "@keyboard", "@input"), or take them back to the
        hall; `on` None: each the other way. A player that plays changes
        at the next bar."""
        if self._cue is None:
            raise RuntimeError("cueing is not installed")
        playing = {str(p.__dict__.get("id")) for p in list(getattr(self._clock, "playing", []))}
        for name in names:
            name = str(name)
            want = (name not in self._cue.names) if on is None else bool(on)
            self._cue.set(name, want, name in playing)

    def cue_stop(self) -> list[str]:
        """Stop every cued player."""
        return self._cue.stop_all(self.namespace) if self._cue is not None else []

    def cue_config(self, out: int | None = None, volume: float | None = None) -> None:
        if self._cue is not None:
            self._cue.configure(out, volume)

    def cued_names(self) -> list[str]:
        """What is cued now, the keyboard and input among them."""
        return sorted(self._cue.names) if self._cue is not None else []

    def install_meters(self) -> None:
        """Level meters per player, while the IDE wants them (meters.py)."""
        if getattr(self, "_meters", None) is not None:
            return
        found = meters.Meters(self.namespace, _cache(), report=_report)
        found.install(load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._meters = found
        self._the_mix().on_master = found.set_master  # the master fader: the output
        self._the_mix().on_master_pan = found.set_master_pan

    def watch_levels(self, on: bool) -> None:
        found = getattr(self, "_meters", None)
        if found is not None:
            found.switch(on)

    def watch_picture(self, kind: str, players: frozenset[str]) -> None:
        found = getattr(self, "_meters", None)
        if found is not None:
            found.switch_picture(kind, players)

    def pictures(self, kind: str) -> dict[str, list[int]]:
        found = getattr(self, "_meters", None)
        return found.take_pictures(kind) if found is not None else {}

    def levels(self) -> dict[str, list[float]]:
        found = getattr(self, "_meters", None)
        return found.take() if found is not None else {}

    def install_bounce(
        self, log: Callable[[str, str], None], emit: Callable[..., None] | None = None
    ) -> None:
        """`bounce(p1, dur=4, filename=..., path=...)` in live code, and the
        JamCoder sample pack in play strings and loop(); `emit` tells the
        IDE's bounce window how a bounce goes."""
        if self._bouncer is not None:
            return
        bouncer = bounce.Bouncer(self.namespace, log, _cache(), report=_report, emit=emit)
        bouncer.run_code = self.execute
        bouncer.silence = lambda names, out: self._cue is not None and self._cue.silence(names, out)
        # the tests leave a SuperCollider that is not theirs alone
        bouncer.install(load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._bouncer = bouncer
        self.namespace["bounce"] = bouncer

    def install_looper(self, emit: Callable[..., None], log: Callable[[str, str], None]) -> None:
        """Takes of the audio input (looper.py), asked for by the IDE."""
        if self._looper is None:
            self._looper = looper.Looper(
                self.namespace, emit, log, _cache(), clicks=self._clicks, input=self._looper_input
            )

    def loop_input(self, on: bool, channel: int = 1, stereo: bool = False, gain: float = 1.0,
                   monitor: bool = False, fx: str = "") -> bool:  # fmt: skip
        """The looper's input (meters.py): on with these, or off; True once it
        runs. `monitor` with `fx` ("lpf=800, room=0.4"): heard through those
        effects, by a hidden player of `audioin`; without, as it comes."""
        found = getattr(self, "_meters", None)
        if found is None:
            return False
        live = on and monitor and bool(str(fx or "").strip())
        found.set_input(on, channel, stereo, gain, monitor and not live)
        self._live_monitor(live, channel, stereo, gain, str(fx or ""))
        if self._looper is not None:  # the ring of the input's last seconds
            if on:
                self._looper.ring_on(channel, stereo)
            else:
                self._looper.ring_off()
        return found.input_ready()

    def _live_monitor(self, on: bool, channel: int, stereo: bool, gain: float, fx: str) -> None:
        """The input heard through the effects `fx`, or not (the hidden player stops)."""
        player = self.namespace.get(LIVE_PLAYER)
        if not on:
            if player is not None and player in list(self._clock.playing):
                player.stop()
            return
        effects = eval(f"dict({fx})", self.namespace)  # noqa: S307 - the user's own code
        if player is None:
            player = self.namespace[LIVE_PLAYER] = self.namespace["Player"](LIVE_PLAYER)
        if stereo:
            args = {"channel": (channel, channel + 1), "pan": (-1, 1)}
        else:
            args = {"channel": channel}
        args = {"dur": LIVE_DUR, "amp": gain, **args, **effects}
        player >> self.namespace["audioin"]([0], **args)

    def _looper_input(self, channel: int, stereo: bool) -> int | None:
        """A take's input: as it is if it fits, else switched (its gain and
        monitor kept); its bus, None while it is not running."""
        found = getattr(self, "_meters", None)
        if found is None:
            return None
        now = found.input or {}
        if not (now and now["in"] == channel - 1 and bool(now["stereo"]) == bool(stereo)):
            gain, monitor = now.get("gain", 1.0), bool(now.get("monitor", 0))
            found.set_input(True, channel, stereo, gain, monitor)
        return found.input_bus if found.input_ready() else None

    def _clicks(self) -> tuple[Any, Any] | None:
        """The count-in's clock and voice: a voice of its own (it knows the beat one hears)."""
        if self._loop_click is None:
            from .controllers import live_play

            self._loop_click = live_play.click_voice("_loop_click")
        voice = self._loop_click
        return None if voice is None else (voice, voice)

    def bounce_plan(self, names: list[str], **how: Any) -> dict[str, Any]:
        if self._bouncer is None:
            raise RuntimeError("bounce: not ready")
        return self._bouncer.plan(names, **how)

    def bounce_start(self, names: list[str], dur: float, **how: Any) -> str:
        if self._bouncer is None:
            raise RuntimeError("bounce: not ready")
        return self._bouncer.start(names, dur, **how)

    def bounce_cancel(self) -> bool:
        return self._bouncer is not None and self._bouncer.cancel()

    def loop_record(self, **how: Any) -> dict[str, Any]:
        if self._looper is None:
            raise RuntimeError("loop record: not ready")
        return self._looper.start(**how)

    def loop_cancel(self) -> bool:
        return self._looper is not None and self._looper.cancel()

    def loop_stop(self) -> bool:
        return self._looper is not None and self._looper.stop()

    # --- controller -------------------------------------------------------------

    def controllers(self) -> dict[str, dict[str, Any]]:
        """{name: state} of every controller live code made, oldest first,
        but the one shown (made last) at the end."""
        out = {}
        found = controllers.devices()
        shown = controllers.shown()
        order = sorted(found, key=lambda name: found[name] is shown)
        for name in order:
            device = found[name]
            try:
                out[name] = {**device.snapshot(), "name": name}
            except Exception as exc:  # one broken device must not hide the others
                print(f"[agent] {name}: {exc!r}", flush=True)
        return out

    def midi_ports(self) -> dict[str, Any]:
        return {"ports": controllers.midi_ports()}

    def midi_out(self, *default: str, **channels: Any) -> None:
        """In a set: `midi_out(amsynth=0, helm=[1, 2])` sends MidiOut's channel
        0 to the output whose name holds "amsynth" (letters and digits, any
        case), 1 and 2 to Helm; `midi_out("scarlett")` the other channels too.
        Without: SuperCollider's own, as Renardo has it. sclang does it (a
        file through /foxdot): Renardo's OSCFunc for /foxdot_midi gives way to
        ours, so no note goes twice and a muted player sends none."""
        self._midi_routes = midi_routes(*default, **channels)
        self.apply_midi_out()

    def apply_midi_out(self) -> None:
        """The routing midi_out() set last, to sclang (again after a start)."""
        path = _cache() / "jamcoder_midi_out.scd"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(midi_out_code(*self._midi_routes), encoding="utf-8")
        self.namespace["Server"].loadSynthDef(str(path))

    def keyboard(self) -> dict[str, Any] | None:
        """State of the LivePlay keyboard live code created, or None."""
        keyboard = controllers.active_keyboard()
        return None if keyboard is None else keyboard.snapshot()

    def keyboard_port(self, name: str) -> None:
        controllers.set_keyboard_port(name)

    def midi_roles(self, roles: dict[str, str]) -> None:
        """What each MIDI input is for (the IDE's settings, page devices);
        each device tells the IDE its mode (the IDE may be new)."""
        from .controllers import mapped

        controllers.set_roles(roles)
        # grid controllers are in both lists, devices with controls only in the second
        for device in {*controllers.devices().values(), *mapped.devices}:
            try:
                getattr(device, "tell_mode", lambda: None)()
            except Exception as exc:  # the sound comes first
                print(f"caw: device mode: {exc!r}", flush=True)

    def midi_plug(self) -> None:
        """Every few seconds: follow MIDI devices that were plugged in or out."""
        controllers.plug_tick()
        self.name_devices()

    def name_devices(self) -> None:
        """The names live code reaches the views and devices by: jcmidi,
        jcmix, jcpar, jcctl, jclaunch, jckey, and a grid controller's free faders
        (apf) when it does not mix. Only where the name is free or still
        holds what was put there before; never over the set's. All are
        longer than two characters, so they hide none of Renardo's players."""
        from .controllers import views
        from .controllers.jcmidi import jcmidi

        wanted: dict[str, Any] = {"jcmidi": jcmidi}  # controls learned on devices
        for name in ("jcmix", "jcpar", "jcctl", "jclaunch", "jckey"):  # the views (views.py)
            wanted[name] = getattr(views, name)
        for device in controllers.devices().values():
            if getattr(device, "mixer", True) is False and getattr(device, "faders", 0):
                wanted[device.free_name] = device.free
        put = self.__dict__.setdefault("_named", {})
        for name, thing in wanted.items():
            here = self.namespace.get(name)
            if here is None or (name in put and here is put[name]):
                self.namespace[name] = put[name] = thing

    def _keyboard(self) -> Any:
        return controllers.keyboard()

    def keyboard_note(self, note: int, velocity: int, on: bool) -> None:
        keyboard = self._keyboard()
        if on:
            keyboard.key_down(note, velocity)
        else:
            keyboard.key_up(note)

    def metronome(self, on: bool) -> dict[str, Any]:
        return self._keyboard().metronome(bool(on))

    def keyboard_synth(self, synth: str) -> None:
        self._keyboard().synth(synth)

    def keyboard_fx(self, fx: str) -> None:
        """Live effects for the keyboard, as code ("lpf=800, room=0.4"; "": none)."""
        text = str(fx or "").strip()
        params = eval(f"dict({text})", self.namespace) if text else {}  # noqa: S307 - the user's own code
        self._keyboard().set_fx(**params)

    def record(self, path: str) -> dict[str, Any]:
        """Record what is heard: SuperCollider writes it to `path` (a 32-bit
        float WAV, whatever the name says); "" stops. `time`: when it was
        asked for (the wall clock), to lay the sound under a video."""
        server = self.namespace.get("Server")
        if server is None or not hasattr(server, "record"):
            raise RuntimeError("no sound server to record")
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            server.record(path)  # sclang: s.record(path), from Renardo's Record.scd
            return {"recording": True, "path": path, "time": time.time()}
        server.stopRecording()
        return {"recording": False, "time": time.time()}

    def keyboard_hold(self, hold: bool) -> None:
        """True: a note lasts as long as its key; False: the synth's own length."""
        self._keyboard().hold = bool(hold)

    def keyboard_arp(
        self, settings: dict[str, Any], sources: dict[str, str], handover: str = ""
    ) -> dict[str, Any]:
        """The keyboard's arpeggiator: `settings` (on, pattern, rate,
        octaves, gate, swing, velocity, latch); `sources` binds "rate" or
        "gate" to a control named as in code ("jckey.cc(21)"; "" lets go);
        `handover`: a Player plays the arpeggio now, the arpeggiator stops
        where it starts. Returns {"beat": its first beat} for a handover."""
        arp = self._keyboard().arp
        if settings:
            arp.set(**settings)
        for name, code in sources.items():
            if name not in ("rate", "gate"):
                raise ValueError(f"no arpeggio setting {name!r} for a control")
            if not code:
                arp.controls.pop(name, None)
                arp.sources.pop(name, None)
                continue
            control = eval(compile(code, "<arp>", "eval"), self.namespace)  # noqa: S307
            if not hasattr(control, "raw"):
                raise ValueError(f"{code} is not a control")
            arp.controls[name], arp.sources[name] = control, code
        if not handover:
            return {}
        player = self.namespace.get(handover)
        beat = getattr(player, "event_index", None)
        if beat is None or not getattr(player, "isplaying", False):
            arp.clear()  # nothing to hand over to: it stops now
            return {}
        arp.hand_over(float(beat))
        return {"beat": float(beat)}

    def midi_monitor(self, on: bool) -> None:
        """The settings page *devices* opened: every MIDI input says what it
        sends (`midi_heard` events), until it closes."""
        from .controllers import mapped, monitor

        monitor.switch(on, mapped.emit)

    def keyboard_record(
        self, action: str, click: Any = "count-in", bars: int = 0, loop: bool = False
    ) -> dict[str, Any]:
        return self._keyboard().record(action, click=click, bars=bars, loop=loop)

    def set_launch_hook(self, hook: Callable[[dict], None]) -> None:
        """A press on a grid controller (launch_grid) goes to the IDE."""
        importlib.import_module(controllers.ALIASES["launch_grid"]).set_launch_hook(hook)
        controllers.set_namer(self._name_of)

    def _name_of(self, thing) -> str:
        """The name the live code gives `thing` (a Group knows none itself)."""
        found = [name for name, value in list(self.namespace.items()) if value is thing]
        # own names may start with "_" (`_drums`); not "_" alone or Python's own
        found = [n for n in found if n != "_" and not n.startswith("__")]
        return min(found, key=lambda n: (n.startswith("_"), n), default="")

    def launcher(
        self,
        columns: list[str],
        lights: list,
        device: str | None = None,
        members: dict | None = None,
        buttons: dict | None = None,
        dim: str = "",
    ) -> None:
        """The IDE's launcher grid for a controller that shows it: the players
        of the columns (for its faders) and the pads' lights, each light
        [column, row, state, colour]. `device`: its name (default: the one
        shown). `members`: {group column: its players' names}, as the text
        has them; they stand in for a group whose line has not run yet."""
        shown = controllers.named(device)
        if shown is None or not hasattr(shown, "set_columns"):
            return
        names = [str(name or "") for name in columns]
        if dim and hasattr(shown, "set_dim"):
            shown.set_dim(dim)
        found = [self._column(name, (members or {}).get(name)) for name in names]
        shown.set_columns(names, found)
        shown.set_lights({(c, r): (str(s), str(k or "")) for c, r, s, k in lights})
        if buttons and hasattr(shown, "set_buttons"):
            shown.set_buttons(buttons)

    def _column(self, name: str, players: Any) -> Any:
        """A column's player or group; for a group not made yet (its line
        has not run), its players together, the same object every time."""
        if not name:
            return None
        found = self.namespace.get(name)
        if found is not None or not isinstance(players, list):
            return found
        them = [self.namespace.get(str(n)) for n in players]
        them = [p for p in them if p is not None]
        if not them:
            return None
        key = (name, tuple(id(p) for p in them))
        cache = self.__dict__.setdefault("_stand_ins", {})
        if key not in cache:
            cache[key] = _StandIn(them)
        return cache[key]

    # --- the mixer view (controllers/jcmix.py) ------------------------------------------

    def _the_mix(self) -> Any:
        if getattr(self, "_mix", None) is None:
            from .controllers import jcmix

            self._mix = jcmix.shared()
        return self._mix

    def mixer_columns(self, columns: list[str], members: dict | None = None) -> None:
        """The launcher's columns, for the mixer view's strips (as `launcher`)."""
        names = [str(name or "") for name in columns]
        found = [self._column(name, (members or {}).get(name)) for name in names]
        self._the_mix().set_columns(names, found)

    def mixer_levels(self, levels: dict[str, Any]) -> None:
        """{name: [place 0 … 1, pan]} of the set's mix line."""
        self._the_mix().levels({str(n): (float(v[0]), float(v[1])) for n, v in levels.items()})

    def device_steps(self, steps: dict) -> None:
        """What the devices' arrows and bank buttons move: {"launcher": "page"
        or "column", "mixer": the same}."""
        for device in list(controllers.devices().values()):
            try:
                if hasattr(device, "set_step"):  # a pad grid: its arrows
                    device.set_step(steps.get("launcher", ""))
                if hasattr(device, "set_steps"):  # a mapped device: its bank buttons
                    device.set_steps(steps)
            except Exception as exc:  # the others still hear it
                print(f"[caw-agent] steps: {exc!r}", flush=True)

    def mixer(self) -> list[dict[str, Any]] | None:
        """The mixer view's columns, None before the IDE sent any."""
        mix = getattr(self, "_mix", None)
        return None if mix is None else mix.snapshot()

    def mixer_master(self) -> dict[str, Any]:
        """The master fader: its level and the control that moves it ("" none)."""
        mix = getattr(self, "_mix", None)
        level = FADER_UNITY if mix is None else float(mix.master_level)
        pan = 0.0 if mix is None else float(mix.master_pan)
        return {"level": round(level, 4), "pan": round(pan, 4),
                "source": getattr(self, "_master_code", "")}  # fmt: skip

    def master_source(self, code: str) -> None:
        """A device's control that moves the master, as live code names it
        ("jckey.cc(7)", "jcmidi.cc(21)", "apf[9]"); "" for none. The APC mini's
        ninth fader moves it anyway. A name the set has not made yet (`kb`
        still Renardo's own player at the start) waits: `master_tick` looks
        again every second."""
        code = str(code or "").strip()
        compiled = compile(code, "<master>", "eval") if code else None  # SyntaxError: told
        self._master_code, self._master_compiled = code, compiled
        self._master_control = None
        self._master_look = 0.0
        self._resolve_master()

    def _resolve_master(self) -> None:
        compiled = getattr(self, "_master_compiled", None)
        control = None
        if compiled is not None:
            try:
                control = eval(compiled, self.namespace)  # noqa: S307
            except Exception:
                control = None
            if not hasattr(control, "_set"):
                control = None  # not there yet
        self._master_control = control
        self._master_raw = getattr(control, "raw", None)
        from .controllers import active_keyboard

        keyboard = active_keyboard()
        if keyboard is not None:  # its volume fader then moves the master only
            volume = getattr(keyboard, "_ccs", {}).get(7)
            keyboard.volume_is_master = control is not None and control is volume

    def master_tick(self) -> None:
        """The control bound to the master moved: the master follows."""
        control = getattr(self, "_master_control", None)
        if control is None:
            if getattr(self, "_master_compiled", None) is None:
                return
            now = time.monotonic()
            if now - self._master_look < MASTER_LOOK_SECONDS:
                return
            self._master_look = now
            self._resolve_master()
            control = self._master_control
            if control is None:
                return
        raw = getattr(control, "raw", None)
        if raw is not None and raw != self._master_raw:
            self._master_raw = raw
            self._the_mix().master(float(raw))

    def mixer_bound(self) -> dict[str, str]:
        """What `jcmix` binds in code ({"3": "drums"}); the other strips
        follow the text."""
        from .controllers.views import jcmix

        return jcmix.names()

    def mixer_input(self, strip: int, kind: str, value: float | None = None) -> None:
        """Strip `strip` (1-based): "vol" 0 … 1, "pan" -1 … 1, "S" stop / start
        now, "R" at the bar."""
        mix = self._the_mix()
        if kind == "master" and value is not None:  # `strip` does not count
            mix.master(value)
        elif kind == "master_pan" and value is not None:
            mix.pan_master(value)
        elif kind in ("vol", "pan") and value is not None:
            mix.set(strip - 1, kind, value)
        elif kind in ("S", "R"):
            mix.press(strip - 1, kind)
        else:
            raise ValueError(f"unknown mixer input {kind!r}")

    def set_device_hook(self, hook: Callable[[dict], None]) -> None:
        """Devices with a mapping (mapped.py) say `instrument` and `nav` here;
        their lights ask for the players' states."""
        from .controllers import mapped, views

        mapped.set_hook(hook)
        views.set_hook(hook)  # jcpar.focus(), jcpar.page()
        mapped.set_states(lambda: {p["name"]: p for p in self.player_states()})

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        """What the controls of the player view (`mode` "player") or the
        fixed controls ("controls") stand for now, for soft takeover."""
        from .controllers import mapped

        for device in list(mapped.devices):
            device.instrument_page(player, values, mode, page)

    def controller_control(self, kind: str, strip: int, value: float, device=None) -> None:
        self._controller(device).set_control(kind, strip, value)

    def controller_button(self, button: str, pressed: bool, device=None) -> None:
        self._controller(device).press(button, pressed)

    def controller_learn(self, func: Callable[..., None] | None, device=None) -> None:
        """The next control moved on any device that can learn (the named
        one, the others, the keyboard) answers: `func(kind, number, code)`;
        `code` names it in live code ("apf[2]", "jckey.cc(7)", "jcmidi.cc(21)").
        None cancels."""
        found = [self._controller(device)] if device or controllers.shown() else []
        found += [d for d in controllers.devices().values() if d not in found]
        keyboard = controllers.active_keyboard()
        if keyboard is not None and keyboard not in found:
            found.append(keyboard)
        from .controllers import mapped

        found += [d for d in list(mapped.devices) if d not in found]
        found = [d for d in found if callable(getattr(d, "learn", None))]
        if not found:
            raise LookupError("no controller")
        if func is None:
            for each in found:
                each.learn(None)
            return
        done = []

        def learned(kind: str, number: int, code: str | None = None) -> None:
            if done:
                return
            done.append(1)
            for each in found:  # the others stop listening
                try:
                    each.learn(None)
                except Exception as exc:  # the answer goes out all the same
                    print(f"[caw-agent] learn: {exc!r}", flush=True)
            func(kind, number, code)

        for each in found:
            each.learn(learned)

    def _controller(self, device: str | None = None) -> Any:
        found = controllers.named(device)
        if found is None:
            raise LookupError(f"no controller {device}" if device else "no controller")
        return found

    # --- actions ----------------------------------------------------------------

    def check(self, code: str) -> dict[str, Any] | None:
        return executor.check_code(code, self._compile)

    def execute(self, code: str) -> dict[str, Any] | None:
        # Same wait as FoxDotCode.__call__, but bounded.
        for _ in range(SYNC_WAIT_STEPS):
            if not getattr(self.namespace.get("_Clock"), "waiting_for_sync", False):
                break
            time.sleep(SYNC_WAIT_SECONDS)
        with self._exec_lock:  # never inside a preview's now_flag
            return self._run_block(code, in_clock=False)

    def execute_in_clock(self, code: str, beat: float | None = None) -> dict[str, Any] | None:
        """Run a block from inside the clock's block thread: without the sync
        wait. The players of this bar run right after it, and what comes
        later than `Clock.latency` is dropped by Renardo. `beat`: the one it
        was planned for, where its `after` counts from."""
        return self._run_block(code, in_clock=True, beat=beat)

    def _run_block(
        self, code: str, in_clock: bool, beat: float | None = None
    ) -> dict[str, Any] | None:
        """Run a block, noting the players it starts and its `after`: these
        are planned from where the block starts (the beat it was planned for,
        else the next bar, where Renardo starts new players)."""
        block = arrange.Block()
        self._block_local.block = block
        try:
            error = executor.run_code(code, self.namespace, self._compile)
        finally:
            self._block_local.block = None
        if error is None and (block.started or block.asked):
            try:
                clock = self._clock
                if beat is not None:
                    start = beat
                elif in_clock:  # now_flag is on there: now() is the wall clock, past the bar
                    bar = float(clock.meter[0])
                    start = math.floor(clock.now() / bar + 1e-6) * bar
                else:
                    start = clock.next_bar()
                self._arranger.close(block, float(start))
            except Exception as exc:  # the block ran; only its after is lost
                _report(exc)
        return error

    # --- after ------------------------------------------------------------------

    def after(self, times: Any = None, scene: Any = None, player: Any = None,
              bars: Any = None, scene_players: Any = None) -> None:  # fmt: skip
        """`after(bars=8, scene="verse", player=d1)` in a block: after 8 bars
        the target starts (`times=4`: after 4 runs of its longest player);
        without one its players stop; `after()` takes it away (arrange.py).
        `scene_players`: the IDE's, for a scene's own after (its players)."""
        block = getattr(self._block_local, "block", None)
        if block is None:
            print("[caw-agent] after: only in a block run from JamCoder", flush=True)
            return
        block.asked.append({"times": times, "scene": scene, "player": player, "bars": bars,
                            "scene_players": scene_players})  # fmt: skip

    def arrange(self, on: bool, skip: float = 0.0) -> None:
        """Play or pause the arrangement (arrange.py)."""
        self._arranger.set_on(on, skip)

    def install_arranger(self, emit: Callable[..., None]) -> None:
        """The `after` events go to the IDE."""
        self._events_out = types.SimpleNamespace(emit=emit)

    def _emit_after(self, f: dict[str, Any]) -> None:
        out = self._events_out
        if out is not None:
            out.emit("after", id=f["id"], state=f["state"], players=f["players"],
                     times=f["times"], run=f["run"], start=f["start"], end=f["end"],
                     scene=f["scene"], player=f["player"], beat=f.get("beat"))  # fmt: skip

    def _is_playing(self, name: str) -> bool:
        player = self.namespace.get(name)
        return bool(player is not None and player.__dict__.get("isplaying"))

    def run_of(self, name: str) -> float | None:
        """Beats of one run of a player: till the lists its `>>` gave (and
        its degree and dur) come round together. None if its notes or
        durations are random or a var."""
        player = self.namespace.get(name)
        attrs = getattr(player, "attr", None) if player is not None else None
        if not attrs or "dur" not in attrs:
            return None
        given = self._last_given.get(name)
        keys = {"degree", "dur", *(getattr(given, "kwargs", None) or {})}
        lengths = [len(attrs[k]) for k in keys if k in attrs and hasattr(attrs[k], "__len__")]
        dur = attrs["dur"]
        durs = [dur[i] for i in range(len(dur))]
        fixed = not any(_changing(attrs.get(k)) for k in ("degree", "dur"))
        return arrange.run_length(lengths, durs, fixed)

    def latency(self) -> float:
        return float(getattr(self._clock, "latency", 0.0) or 0.0)

    def _once(self, fn: Callable[[], None]) -> Callable[[], None]:
        """`fn` for `Clock.schedule`, taken off the clock's list again after
        it ran. Renardo keeps every scheduled callable in `Clock.items` until
        `Clock.clear()` and looks through that list for every note."""
        clock = self._clock

        def run() -> None:
            try:
                fn()
            finally:
                try:
                    clock.items.remove(run)
                except (ValueError, AttributeError):
                    pass

        return run

    @contextlib.contextmanager
    def _now(self):
        """Clock.now_flag on while this runs; off when no one else needs it."""
        clock = self._clock
        with self._now_lock:
            self._now_users += 1
            clock.now_flag = True
        try:
            yield
        finally:
            with self._now_lock:
                self._now_users -= 1
                clock.now_flag = self._now_users > 0

    def schedule_at(self, fn: Callable[[], None], beat: float) -> float:
        """Run `fn` at `beat` (an `after`'s end), or at the next bar if that
        has passed. Returns the beat."""
        clock = self._clock
        if float(beat) <= float(clock.now()):
            return self.schedule_next_bar(fn)

        def switch() -> None:
            with self._now():
                fn()

        clock.schedule(self._once(switch), beat)
        return float(beat)

    def schedule_next_bar(self, fn: Callable[[], None]) -> float:
        """Run `fn` at the next bar, like Renardo's @nextBar. Returns the beat."""
        clock = self._clock

        def switch() -> None:
            with self._now():
                fn()

        beat = clock.next_bar()
        clock.schedule(self._once(switch), beat)
        return float(beat)

    def stop_all(self) -> None:
        self._note_playing()
        self._arranger.clear()
        self._clock.clear()

    def panic(self) -> None:
        """Clear the clock and free every node. The second step is the one
        that silences the server, so it runs even if the first one fails."""
        self._note_playing()
        self._arranger.clear()
        try:
            self._clock.clear()
        finally:
            self.namespace["Server"].freeAllNodes()
