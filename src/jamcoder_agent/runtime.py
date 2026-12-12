"""Adapter between the agent server and renardo_lib.

Everything that touches Renardo lives here, so the server can be tested with a
fake runtime. Facts about Renardo relied on here are documented with their
source in docs/renardo-internals.md.
"""

from __future__ import annotations

import ast
import importlib
import os
import platform
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import audio_in, bounce, controllers, executor, osc, smooth_time, synthcheck

ATTR_REPR_LIMIT = 80
SAMPLE_SYNTHS = ("play", "play1", "play2", "loop")  # no pitch: their degree picks a sample
# Not offered: hydra.scd defines \video, so `hydra` never reaches the server;
# `video` drives visuals, it makes no sound (see renardo-internals.md).
HIDDEN_SYNTHS = ("hydra", "video")
MAX_CHORD = 8  # pitches reported per note at most


_reported: set[tuple] = set()


def _report(exc: BaseException) -> None:
    """Say once per place and kind that something was skipped. The agent
    carries on whatever happens, but not without a word."""
    try:
        frame = sys._getframe(1)
        key = (frame.f_code.co_name, frame.f_lineno, type(exc).__name__)
        if key not in _reported and len(_reported) < 100:
            _reported.add(key)
            print(f"[ide-agent] {key[0]}: skipped after {exc!r}", flush=True)
    except Exception:  # noqa: S110  (reporting must never be the thing that fails)
        pass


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


PREVIEW_PLAYER = "_ide_preview"  # hidden from players and notes events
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


def _effects_source() -> str:
    """The Python file where Renardo defines its effects (all in one), or ""."""
    module = sys.modules.get(
        "renardo_lib.runtime.synthdefs_initialisation.python_defined_effect_synthdefs"
    )
    name = str(getattr(module, "__file__", "") or "")
    return name if name and os.path.isfile(name) else ""


class _StandIn:
    """Players that share a column as a group, before the group exists:
    to the mixer (controllers.members) it is a group like Renardo's."""

    def __init__(self, players: list) -> None:
        self.__dict__["players"] = list(players)


# how far past its first event a player of once() stops, in beats: the
# clock calls a player when its beat has come (the sound follows
# Clock.latency later), a little late at most, never early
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
        # player name -> (amplify before the mute, the zero the mute put there)
        self._muted: dict[str, tuple[Any, Any]] = {}
        self._sliders: dict[str, Any] = {}
        self._previews = 0
        # the notes of the preview player still sounding: (group, node, bus, start time)
        self._preview_notes: list[tuple[int, int | None, int | None, float]] = []
        self._preview_lock = threading.Lock()
        self._preview_local = threading.local()  # the preview player is making a note
        self._preview_sock: Any = None
        self._slider_class: Any = None
        self._freq_and_midi: Any = None  # renardo_lib.Scale.get_freq_and_midi, once needed
        self._bouncer: bounce.Bouncer | None = None
        self._audio_in: audio_in.AudioIn | None = None
        self.namespace["slider"] = self.slider
        self.namespace["once"] = self.once
        self._once_local = threading.local()  # notes of a once(now=True) being sent
        self._once_notes: dict[int, list[tuple[int, int | None, int | None, float]]] = {}
        self._once_hooked = False
        self._release_def_sent = False  # the release synth's def, once per run
        self.namespace.setdefault("Controller", controllers.Controller)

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
        }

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

    def _preview(self, code: str, values: dict[str, Any], delay: float = 0.0) -> None:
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

        def start() -> None:
            if self._previews != turn:
                return  # a newer preview came meanwhile
            clock = self._clock
            try:
                if player.isplaying:
                    player.stop()
                self._silence_previews()  # the last one ends before this one
                scope = dict(self.namespace)
                # dur = the beat now puts now exactly on the note's grid (see below)
                scope.update(values, _player=player, _now=max(1.0, float(clock.now())))
                # Even with quantise=False the first note waits for the grid of
                # its dur, counted from beat 0 (dur=4: up to 4 beats); with
                # now_flag it goes back to the last grid point, often more than
                # the latency ago, and Renardo drops it. With dur = the beat now
                # that grid point is now; the next note would come that many
                # beats later, but the preview stops after PREVIEW_BEATS.
                clock.now_flag = True
                try:
                    exec(code, scope)  # noqa: S102 - fixed code, values passed as variables
                finally:
                    clock.now_flag = False
            except Exception as exc:
                _report(exc)
                return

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

    def _silence_previews(self) -> None:
        """Fade out the notes of earlier previews; one not started yet is
        ended once it has (its bundle waits for the clock's latency)."""
        with self._preview_lock:
            notes, self._preview_notes = self._preview_notes, []
        self._release(notes)

    def _release(self, notes: list[tuple[int, int | None, int | None, float]]) -> None:
        """Fade out these notes; one not started yet is ended once it has
        (its bundle waits for the clock's latency)."""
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
            wait = when - time.time() + 0.02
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

    def play_file(self, path: str) -> None:
        """A sample file of a loop folder, as loop() plays it."""
        samples = self.namespace.get("Samples")
        if not os.path.isfile(path):
            raise LookupError(f"no file {path!r}")
        fresh = path not in samples._fn_to_buf
        if fresh:
            samples._allocateAndLoad(path)
        self._preview(
            "_player >> loop(_path, dur=_now, sus=8, quantise=False)",
            {"_path": path},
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
                        "muted": self._is_muted(name, player) or self._channel_muted(player),
                        "solo": any(player is other for other in solo),
                    }
                )
            except Exception as exc:
                _report(exc)
                continue
        return sorted(out, key=lambda p: p["name"])

    def _player(self, name: str) -> Any:
        player = self.namespace.get(name)
        if not isinstance(player, self.namespace["Player"]):
            raise LookupError(f"no player {name!r}")
        return player

    def _is_muted(self, name: str, player: Any) -> bool:
        """Muted by the IDE and still so. Stopping a player, running its line
        again or `Clock.clear()` put a new amplify there: then the mute is over,
        whatever was noted here."""
        noted = self._muted.get(name)
        if noted is None:
            return False
        if player.__dict__.get("attr", {}).get("amplify") is noted[1]:
            return True
        del self._muted[name]
        return False

    @staticmethod
    def _bound(player: Any) -> tuple[Any, Any]:
        """The controller and the channel the player is bound to, or Nones."""
        nk = controllers.active()
        channel = nk.channel_of(player) if nk is not None else None
        return (nk, channel) if channel is not None else (None, None)

    def _channel_muted(self, player: Any) -> bool:
        """Muted on its controller channel (M on the device or the panel)."""
        try:
            channel = self._bound(player)[1]
            return channel is not None and bool(channel.mute.value)
        except Exception as exc:  # a broken controller must not hide the players
            _report(exc)
            return False

    def player_action(self, name: str, action: str) -> None:
        """stop, stop_at_bar, mute (toggle) or solo (toggle). A player bound
        to a controller channel is muted there, so that the device, its panel
        and the editor agree."""
        player = self._player(name)
        if action == "stop":
            player.stop()
        elif action == "stop_at_bar":
            player.stop(1)
        elif action == "mute" and self._bound(player)[1] is not None:
            nk, channel = self._bound(player)
            if self._is_muted(name, player):  # muted here before it was bound
                player.amplify = self._muted.pop(name)[0]
            nk.toggle_mute(channel)
        elif action == "mute":
            if self._is_muted(name, player):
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

    def set_attr(self, name: str, attr: str, value: Any) -> None:
        """Change one attribute of a player, as `p1.lpf = 300` would."""
        if not attr.isidentifier() or attr.startswith("_"):
            raise ValueError(f"bad attribute {attr!r}")
        setattr(self._player(name), attr, value)

    def install_note_hook(self, sink: Callable[[dict[str, Any]], None]) -> None:
        """Report every note a player sends: `sink({player, synth, n})`.

        `n` is the player's event counter; element n modulo the length of a
        pattern is the one that sounds. The hook wraps `Player.send` once and
        only swaps the sink afterwards. The sound always goes first: whatever
        the sink does, the original `send` runs.
        """
        player_class = self.namespace["Player"]
        state = player_class.__dict__.get("_ide_note_sink")
        if state is not None:
            state[0] = sink
            return
        state = [sink]
        original = player_class.send

        def send(player, *args, **kwargs):
            try:
                attrs = player.__dict__
                if not str(attrs.get("id")).startswith("_"):
                    note = {
                        "player": str(attrs.get("id")),
                        "synth": str(attrs.get("synthdef")),
                        "n": int(attrs.get("event_n") or 0),
                    }
                    note.update(self._note_shape(attrs, note["synth"]))
                    state[0](note)
            except Exception as exc:
                _report(exc)
            return original(player, *args, **kwargs)

        player_class._ide_note_sink = state
        player_class.send = send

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
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        probe = synthcheck.Probe(str(server.addr), int(server.port))
        try:
            synthcheck.repair(
                probe,
                synths,
                log,
                running,
                load_file=server.loadSynthDef,
                folder=Path(cache) / "jamcoder" / "synthdefs",
            )
        finally:
            probe.close()

    def install_smooth_time(self) -> None:
        """Note times without the clock thread's delay (smooth_time.py)."""
        if not smooth_time.install(self._clock, _report):
            print("[ide-agent] note times as Renardo sets them", flush=True)

    def install_audio_in(self) -> None:
        """`audioin` notes that follow each other crossfade (audio_in.py)."""
        if self._audio_in is not None:
            return
        audio = audio_in.AudioIn(self.namespace["Clock"].server, _report)
        audio.install(load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._audio_in = audio

    def install_bounce(self, log: Callable[[str, str], None]) -> None:
        """`bounce(p1, dur=4, filename=..., path=...)` in live code, and the
        JamCoder sample pack in play strings and loop()."""
        if self._bouncer is not None:
            return
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        bouncer = bounce.Bouncer(self.namespace, log, Path(cache) / "jamcoder", report=_report)
        # the tests leave a SuperCollider that is not theirs alone
        bouncer.install(load=not os.environ.get("JAMCODER_NO_SYNTHCHECK"))
        self._bouncer = bouncer
        self.namespace["bounce"] = bouncer

    # --- controller -------------------------------------------------------------

    def controller(self) -> dict[str, Any] | None:
        """State of the controller live code created last, or None if there is none."""
        shown = controllers.shown()
        return None if shown is None else shown.snapshot()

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
        return {"ports": controllers.midi_ports(), "port": controllers.preferred_port()}

    def controller_port(self, name: str) -> None:
        controllers.set_port(name)

    def keyboard(self) -> dict[str, Any] | None:
        """State of the LivePlay keyboard live code created, or None."""
        keyboard = controllers.active_keyboard()
        return None if keyboard is None else keyboard.snapshot()

    def keyboard_port(self, name: str) -> None:
        controllers.set_keyboard_port(name)

    def midi_roles(self, roles: dict[str, str]) -> None:
        """What each MIDI input is for (the IDE's settings, page devices)."""
        controllers.set_roles(roles)

    def midi_plug(self) -> None:
        """Every few seconds: follow MIDI devices that were plugged in or out."""
        controllers.plug_tick()
        self.name_devices()

    def name_devices(self) -> None:
        """The names MIDI learn writes, for devices code did not name (a
        role started them): kb, nkp and nkf, apf. Only where the name is
        free or still holds what was put there before; never over the set's.
        A player that does not play counts as free: Renardo makes one for
        every name of two characters, `kb` too (renardo-internals.md)."""
        wanted: dict[str, Any] = {}
        keyboard = controllers.active_keyboard()
        if keyboard is not None:
            wanted["kb"] = keyboard
        for device in controllers.devices().values():
            if type(device).__name__ == "NanoKontrol2":
                wanted["nkp"], wanted["nkf"] = device.knobs, device.faders
            elif getattr(device, "mixer", True) is False and getattr(device, "faders", 0):
                wanted[device.free_name] = device.free
        put = self.__dict__.setdefault("_named", {})
        for name, thing in wanted.items():
            here = self.namespace.get(name)
            if here is None or (name in put and here is put[name]) or self._idle_player(here):
                self.namespace[name] = put[name] = thing

    def _keyboard(self) -> Any:
        """The LivePlay keyboard; one with `pluck` if live code made none."""
        keyboard = controllers.active_keyboard()
        if keyboard is None:
            module = importlib.import_module(controllers.ALIASES["live_play"])
            keyboard = module.LivePlay("pluck")
        return keyboard

    def keyboard_note(self, note: int, velocity: int, on: bool) -> None:
        keyboard = self._keyboard()
        if on:
            keyboard.key_down(note, velocity)
        else:
            keyboard.key_up(note)

    def keyboard_synth(self, synth: str) -> None:
        self._keyboard().synth(synth)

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

    def keyboard_record(self, action: str, click: bool = True) -> dict[str, Any]:
        return self._keyboard().record(action, click=click)

    def set_record_hook(self, hook: Callable[[], None]) -> None:
        controllers.set_record_hook(hook)

    def set_launch_hook(self, hook: Callable[[dict], None]) -> None:
        """A press on a pad controller (launch_grid) goes to the IDE."""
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
        found = [self._column(name, (members or {}).get(name)) for name in names]
        shown.set_columns(names, found)
        if hasattr(shown, "set_lights"):  # a nanoKONTROL2 with auto=True has none
            shown.set_lights({(c, r): (str(s), str(k or "")) for c, r, s, k in lights})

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

    def _idle_player(self, thing: Any) -> bool:
        """Renardo's stand-in for a two-letter name, or a player that is not
        playing (the stand-in turns into one when something is asked of it)."""
        if type(thing).__name__ == "EmptyPlayer":
            return True
        player = self.namespace.get("Player")
        if not isinstance(player, type) or not isinstance(thing, player):
            return False
        playing = getattr(self.namespace.get("Clock"), "playing", [])
        return thing not in list(playing)

    def controller_control(self, kind: str, strip: int, value: float, device=None) -> None:
        self._controller(device).set_control(kind, strip, value)

    def controller_button(self, button: str, pressed: bool, device=None) -> None:
        self._controller(device).press(button, pressed)

    def controller_learn(self, func: Callable[..., None] | None, device=None) -> None:
        """The next control moved on any device that can learn (the named
        one, the others, the keyboard) answers: `func(kind, number, code)`;
        `code` names it in live code ("apf[2]", "kb.cc(7)") or is None (nkp,
        nkf). None cancels."""
        found = [self._controller(device)] if device or controllers.shown() else []
        found += [d for d in controllers.devices().values() if d not in found]
        keyboard = controllers.active_keyboard()
        if keyboard is not None and keyboard not in found:
            found.append(keyboard)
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
                    print(f"[ide-agent] learn: {exc!r}", flush=True)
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
        return executor.run_code(code, self.namespace, self._compile)

    def execute_in_clock(self, code: str) -> dict[str, Any] | None:
        """Run a block from inside the clock's block thread: without the sync
        wait. The players of this bar run right after it, and what comes
        later than `Clock.latency` is dropped by Renardo."""
        return executor.run_code(code, self.namespace, self._compile)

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

    def schedule_next_bar(self, fn: Callable[[], None]) -> float:
        """Run `fn` at the next bar, like Renardo's @nextBar. Returns the beat."""
        clock = self._clock

        def switch() -> None:
            clock.now_flag = True
            try:
                fn()
            finally:
                clock.now_flag = False

        beat = clock.next_bar()
        clock.schedule(self._once(switch), beat)
        return float(beat)

    def stop_all(self) -> None:
        self._clock.clear()

    def panic(self) -> None:
        """Clear the clock and free every node. The second step is the one
        that silences the server, so it runs even if the first one fails."""
        try:
            self._clock.clear()
        finally:
            self.namespace["Server"].freeAllNodes()
