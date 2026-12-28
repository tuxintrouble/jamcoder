"""Cueing: players heard in the headphones before the hall hears them.

A cued player's notes end in JamCoder's copy of Renardo's makeSound that
writes to the cue output (channels `out`, `out` + 1, 3/4 by default) instead
of 1/2; everything else about the note (synth, effects, clock) is Renardo's.
Renardo builds a note's bundle in `Server.get_bundle`, which asks
`get_exit_node` for that last synth: this swaps it while a cued player's
note is being built (`Player.push_osc_to_server` says whose). The keyboard
(KEYBOARD), the looper's input monitor (INPUT) and the previews (PREVIEWS)
can be cued too; with INPUT goes the hidden player that plays the input
through effects (LIVE), with PREVIEWS the agent's preview player (PREVIEW),
which stops after every preview and stays cued all the same.
A note whose exit another hook made (audioin's seamless one) keeps it and
gets the cue's `out`.

A player that plays already changes its way at the next bar, so the hall
loses or gets it on the beat; one that does not play yet is cued at once,
before its first note. A cued player that stops is no longer cued.

The cue pair gets a volume and a limiter of its own (jamcoder_cue_out, at
the tail of the root), made anew whenever something is cued. Until
sclang has the defs on the server, or if anything here fails, notes go out
as Renardo sends them. Never raises into Renardo.
"""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .oscmsg import bundle, message

EXIT = "jamcoder_makesound_cue"
OUT = "jamcoder_cue_out"
DEF_FILE = Path(__file__).with_name("cue.scd")
OUT_NODE = 1_999_940  # at the tail of the root, after every note
PROBE_NODE = 1_999_990  # next to the looper's own
KEYBOARD = "@keyboard"
INPUT = "@input"
PREVIEWS = "@preview"  # the browser's previews (and the editors' that use them)
SOURCES = (KEYBOARD, INPUT, PREVIEWS)  # cued by name, never "stopped" here
LIVE = "_jc_live"  # the looper's monitor through effects (runtime.LIVE_PLAYER)
PREVIEW = "_ide_preview"  # the agent's player for previews (runtime.PREVIEW_PLAYER)
DEFAULT_OUT = 2  # channels 3/4
ACTIVE: Cue | None = None  # the one installed, for the keyboard (live_play.py)


class Cue:
    def __init__(
        self,
        server: Any,
        report: Callable[[BaseException], None],
        schedule_bar: Callable[[Callable[[], None]], float] | None = None,
        on_input: Callable[[int], None] | None = None,
    ) -> None:
        """`schedule_bar(fn)` runs fn at the next bar; `on_input(out)` puts
        the looper's input monitor on channel `out` (0: the hall)."""
        self.server, self.report = server, report
        self.schedule_bar = schedule_bar
        self.on_input = on_input
        self.names: set[str] = set()  # cued now
        self.silent: dict[str, int] = {}  # players heard by nobody: their notes' out bus
        self.seen: set[str] = set()  # cued players seen playing
        self.out = DEFAULT_OUT
        self.volume = 1.0
        self.ready = False  # the server has the defs
        self._local = threading.local()
        self._lock = threading.RLock()
        self._sock: socket.socket | None = None
        self.message_class: Any = None

    # --- in the clock thread: a cued note's last synth -----------------------------

    def install(self, player_class: Any, load: bool = True) -> None:
        server, local = self.server, self._local
        push, exit_node = player_class.push_osc_to_server, server.get_exit_node

        def push_osc_to_server(player, *args, **kwargs):
            before = getattr(local, "name", None)
            local.name = getattr(player, "id", None)
            try:
                return push(player, *args, **kwargs)
            finally:
                local.name = before

        def get_exit_node(node, bus, group_id, packet):
            name = getattr(local, "name", None)
            if self.ready and self.cued(name):
                try:
                    made, last = exit_node(node, bus, group_id, packet)
                    out = self.silent.get(name, self.out) if name is not None else self.out
                    return self._exit(made, last, bus, group_id, packet, out)
                except Exception as exc:  # the note sounds anyway, in the hall
                    self.report(exc)
            return exit_node(node, bus, group_id, packet)

        player_class.push_osc_to_server = push_osc_to_server
        server.get_exit_node = get_exit_node
        global ACTIVE
        ACTIVE = self
        if load:
            self.load()

    @contextlib.contextmanager
    def building(self, name: str) -> Iterator[None]:
        """Notes built in here are `name`'s (the keyboard's: LivePlay)."""
        before = getattr(self._local, "name", None)
        self._local.name = name
        try:
            yield
        finally:
            self._local.name = before

    def cued(self, name: str | None) -> bool:
        """Notes of `name` go to the cue pair."""
        names = self.names
        return name is not None and (
            name in names
            or name in self.silent
            or (name == LIVE and INPUT in names)
            or (name == PREVIEW and PREVIEWS in names)
        )

    def _exit(
        self, made: Any, node: int, bus: int, group_id: int, packet: dict, out: int | None = None
    ) -> tuple[Any, int]:
        """The exit Renardo (or a hook before) `made`, to the cue pair (or
        `out`): Renardo's makeSound becomes the cue's, another gets the `out`."""
        out = self.out if out is None else out
        if self.message_class is None:
            from renardo_lib.OSC3 import OSCMessage

            self.message_class = OSCMessage
        args = list(made.values()) if hasattr(made, "values") else list(made)[1:]
        if args and args[0] == "makeSound":
            args = exit_args(node, bus, group_id, packet, out)
        else:
            args = [*args, "out", int(out)]
        msg = self.message_class("/s_new")
        msg.append(args)
        return msg, node

    # --- from the IDE ------------------------------------------------------------------

    def silence(self, names: list[str], out: int | None) -> bool:
        """Players whose notes go to the bus `out`, which nobody hears (a
        bounce of players that were not playing), or back (`out` None).
        False if that cannot be done: the defs are not on the server."""
        with self._lock:
            if out is not None and not self.ready:
                return False
            for name in names:
                if out is None:
                    self.silent.pop(name, None)
                else:
                    self.silent[name] = int(out)
        return True

    def set(self, name: str, on: bool, playing: bool) -> None:
        """Cue `name` or take it back to the hall: at the next bar if it
        plays (and a bar can be waited for), else at once."""
        if playing and self.schedule_bar is not None and name not in SOURCES:
            self.schedule_bar(lambda: self._switch(name, on))
        else:
            self._switch(name, on)

    def _switch(self, name: str, on: bool) -> None:
        with self._lock:
            if on:
                self.names.add(name)
                self._make_out()  # anew each time: a server started again has none
            else:
                self.names.discard(name)
                self.seen.discard(name)
        if name == INPUT and self.on_input is not None:
            self.on_input(self.out if on else 0)

    def configure(self, out: int | None = None, volume: float | None = None) -> None:
        """The cue pair's first channel (0-based) and volume (0..2)."""
        with self._lock:
            if out is not None:
                self.out = max(0, int(out))
            if volume is not None:
                self.volume = max(0.0, min(2.0, float(volume)))
            if self.names:
                self._make_out()
        if out is not None and INPUT in self.names and self.on_input is not None:
            self.on_input(self.out)

    def stop_all(self, namespace: dict) -> list[str]:
        """Stop every cued player; none is cued afterwards. Returns their names."""
        with self._lock:
            names = sorted(n for n in self.names if n not in SOURCES)
            for name in names:
                self.names.discard(name)
                self.seen.discard(name)
        for name in names:
            try:
                namespace[name].stop()
            except Exception as exc:
                self.report(exc)
        return names

    def tidy(self, playing: set[str]) -> None:
        """A cued player that played and stopped is no longer cued; one not
        started yet stays (it starts at the next bar)."""
        with self._lock:
            for name in list(self.names):
                if name in SOURCES:
                    continue
                if name in playing:
                    self.seen.add(name)
                elif name in self.seen:
                    self.names.discard(name)
                    self.seen.discard(name)

    def state(self) -> dict[str, Any]:
        return {"players": sorted(self.names), "out": self.out, "volume": self.volume}

    # --- the server ----------------------------------------------------------------------

    def _make_out(self) -> None:
        """The cue pair's volume and limiter, made again (a new server has none)."""
        if not self.ready:
            return
        try:
            self._send(
                bundle(
                    message("/error", -1),
                    message("/n_free", OUT_NODE),
                    message("/s_new", OUT, OUT_NODE, 1, 0, "out", self.out, "amp", self.volume),
                )
            )
        except OSError as exc:
            self.report(exc)

    def _send(self, data: bytes) -> None:
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.sendto(data, (str(self.server.addr), int(self.server.port)))

    def load(self) -> None:
        from . import sclang_pipe

        sclang_pipe.QUIET_NAMES.update((EXIT, OUT))  # the questions stay out of the log
        threading.Thread(target=self._ask, daemon=True, name="cue").start()

    def _ask(self) -> None:
        from .synthcheck import Probe, load_until

        probe = Probe(str(self.server.addr), int(self.server.port), node=PROBE_NODE)
        try:
            names = (EXIT, OUT)
            have = load_until(probe, names, lambda: self.server.loadSynthDef(str(DEF_FILE)))
            self.ready = len(have) == len(names)
            if not self.ready:
                print("[caw-agent] no cueing (defs not loaded)", flush=True)
            elif self.names:
                self._make_out()
        except Exception as exc:
            self.report(exc)
        finally:
            probe.close()


def exit_args(node: int, bus: int, group_id: int, packet: dict, out: int) -> list[Any]:
    """The cue's exit for a note, as Renardo's `get_exit_node` builds its own."""
    return [EXIT, node, 1, group_id, "bus", bus, "sus", float(packet["sus"]), "out", int(out)]
