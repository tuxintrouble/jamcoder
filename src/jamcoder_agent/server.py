"""TCP server of the in-process agent.

Listens on 127.0.0.1, checks the token in the first `hello` message,
dispatches requests and pushes events (docs/agent-protocol.md).

Threads (all daemons, none of them may ever raise into Renardo):
- accept: takes connections; the newest authenticated one replaces the old,
  so a restarted IDE can reconnect even if the old socket lingers;
- one reader per connection: answers the quick requests itself (stop_all,
  panic, values) and hands the rest on;
- work: requests that may take long or run user code (inspect, lists,
  previews, controller buttons), so they never hold up stop_all;
- exec: runs code blocks in order, for the same reason. Blocks for the next
  bar run in the clock's own thread, as Renardo's @nextBar does;
- send: the only thread that writes to the socket. Everyone else queues, so
  a slow or dead IDE never holds up the clock, the MIDI thread or a request;
- clock: polls the clock and emits one `clock` event per beat. Polling keeps
  the tick out of Renardo's queue, where `Clock.clear()` would remove it;
- controller: polls the controller state and emits `controller` when it changed;
- notes: sends the notes collected by the `Player.send` hook, at most every 30 ms;
- poll: emits `players` when the running players changed and `server` (scsynth
  load) once a second.
"""

from __future__ import annotations

import math
import os
import queue
import socket
import threading
import time
from pathlib import Path
from typing import Any

from . import protocol, sclang_pipe
from .osc import describe_osc

CLOCK_POLL_SECONDS = 0.02
IDLE_POLL_SECONDS = 0.25
CONTROLLER_POLL_SECONDS = 0.06
PLUG_SECONDS = 2.0  # how often the MIDI inputs are looked at for hot-plug
NOTES_FLUSH_SECONDS = 0.03
PLAYERS_POLL_SECONDS = 0.2
LEVELS_SECONDS = 0.05  # level meters: some 20 pictures a second
PICTURE_SECONDS = 0.05
# `subscribe` names the players for these; the event that brings them
PICTURE_EVENTS = {"spectrum": "spectrum", "scope": "scope", "level": "levels"}
SERVER_EVERY = 5  # polls between two load queries
LEARN_TIMEOUT_SECONDS = 20.0
ACCEPT_RETRY_SECONDS = 0.1
FAILURES_BEFORE_SLOW = 50  # a loop that keeps failing polls slowly from here on
HELLO_TIMEOUT_SECONDS = 5.0  # a connection must say hello within this time
OUTBOX_EVENTS = 200  # with more than this waiting, new events are dropped
NOTES_MAX = 500  # notes kept between two packets
OSC_MAX = 2000  # OSC messages kept between two packets; more are counted as dropped
OSC_FLUSH_SECONDS = 0.1
# Requests that may take long or run user code: off the reader thread.
SLOW_REQUESTS = frozenset(
    {
        "inspect",
        "list_synths",
        "list_attributes",
        "list_samples",
        "list_scales",
        "play_sample",
        "play_file",
        "find_sample",
        "play_synth",
        "restart_players",
        "midi_ports",
        "keyboard_port",
        "midi_roles",
        "keyboard_synth",
        "keyboard_fx",
        "keyboard_hold",
        "keyboard_arp",
        "midi_monitor",
        "controller_button",
    }
)
DEFAULT_EVENTS = protocol.DEFAULT_EVENTS


class AgentServer:
    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        runtime: Any = None,
        keepalive_fd: int | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.token = token
        if runtime is None:
            from .runtime import RenardoRuntime

            runtime = RenardoRuntime()
        self.runtime = runtime
        self.keepalive_fd = keepalive_fd
        self._sock: socket.socket | None = None
        self._conn: socket.socket | None = None
        self._outbox: queue.Queue = queue.Queue()
        self._encode_failed = False
        self._running = False
        self._exec_queue: queue.Queue = queue.Queue()
        self._work_queue: queue.Queue = queue.Queue()
        self._scheduled: set[int] = set()
        self._scheduled_lock = threading.Lock()
        self._events: frozenset[str] = DEFAULT_EVENTS
        # players, for the events "spectrum" and "scope"
        self._pictured: dict[str, frozenset[str]] = {}
        self._controller_sent: Any = None
        self._keyboard_sent: Any = None  # (connection, state) sent last
        self._mixer_sent: Any = None  # the same for the mixer view
        self._plug_due = 0.0  # when the MIDI inputs are looked at next
        self._osc: list[tuple[float, Any]] = []
        self._osc_dropped = 0
        self._osc_lock = threading.Lock()
        self._notes: list[dict[str, Any]] = []
        self._notes_lock = threading.Lock()
        self._learning: int | None = None  # id of the pending controller_learn

    # --- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.listen(2)
        self._running = True
        try:  # first: a blocked sclang loads no SynthDef (see sclang_pipe)
            if sclang_pipe.keep_draining(sclang_pipe.find_process() or object()):
                print("[caw-agent] reading sclang's output", flush=True)
        except Exception as exc:
            print(f"[caw-agent] sclang output not read: {exc!r}", flush=True)
        try:
            self.runtime.install_note_hook(self.note)
        except Exception as exc:
            print(f"[caw-agent] no note events: {exc!r}", flush=True)
        hook = getattr(self.runtime, "set_launch_hook", None)
        if hook is not None:  # a launcher pad on a controller: the IDE runs the block
            hook(lambda payload: self.emit("launch", **payload))
        hook = getattr(self.runtime, "set_device_hook", None)
        if hook is not None:  # a mapped device: `instrument` and `nav` for the IDE
            hook(lambda payload: self.emit(payload.pop("event"), **payload))
        try:
            self.runtime.install_osc_tap(self.osc)
        except Exception as exc:
            print(f"[caw-agent] no osc events: {exc!r}", flush=True)
        self._install_hooks()
        for name, target in (
            ("caw-agent", self._accept_loop),
            ("caw-agent-send", self._send_loop),
            ("caw-agent-exec", self._exec_loop),
            ("caw-agent-work", self._work_loop),
            ("caw-agent-clock", self._clock_loop),
            ("caw-agent-controller", self._controller_loop),
            ("caw-agent-notes", self._notes_loop),
            ("caw-agent-osc", self._osc_loop),
            ("caw-agent-poll", self._poll_loop),
            ("caw-agent-levels", self._levels_loop),
            ("caw-agent-pictures", self._pictures_loop),
            ("caw-agent-synthdefs", self._repair_synthdefs),
        ):
            threading.Thread(target=target, name=name, daemon=True).start()

    def _repair_synthdefs(self) -> None:
        """Once after the start: synths the server missed are loaded again."""
        repair = getattr(self.runtime, "repair_synthdefs", None)
        if repair is None or os.environ.get("JAMCODER_NO_SYNTHCHECK"):
            return
        try:
            repair(self.log, lambda: self._running)
        except Exception as exc:  # the sound goes on without them
            print(f"[caw-agent] synthdefs not checked: {exc!r}", flush=True)

    def stop(self) -> None:
        self._running = False
        for waiting in (self._exec_queue, self._work_queue, self._outbox):
            waiting.put(None)
        for s in (self._conn, self._sock):
            _close(s)
        self._conn = None

    # --- connection handling -------------------------------------------------

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, _ = self._sock.accept()
            except OSError as exc:
                if not self._running:
                    break
                # e.g. too many open files: the music goes on, and so must the door
                print(f"[agent] accept failed: {exc}", flush=True)
                time.sleep(ACCEPT_RETRY_SECONDS)
                continue
            threading.Thread(
                target=self._serve_safely, args=(conn,), name="caw-agent-conn", daemon=True
            ).start()

    def _serve_safely(self, conn: socket.socket) -> None:
        try:
            self._serve(conn)
        except Exception as exc:  # keep Renardo alive
            print(f"[caw-agent] connection error: {exc!r}", flush=True)
        finally:
            if self._conn is conn:
                self._conn = None
            _close(conn)

    def _serve(self, conn: socket.socket) -> None:
        buffer = protocol.LineBuffer()
        authenticated = False
        conn.settimeout(HELLO_TIMEOUT_SECONDS)  # nobody may hold a thread without a hello

        def bad_line(exc: Exception) -> None:
            if not authenticated:
                raise exc
            self.send(protocol.result_error(0, "ProtocolError", str(exc)))

        while self._running:
            data = conn.recv(65536)
            if not data:
                return
            for message in buffer.feed(data, bad_line):
                if not authenticated:
                    if message.get("type") != "hello" or message.get("token") != self.token:
                        return
                    authenticated = True
                    conn.settimeout(None)
                    old, self._conn = self._conn, conn
                    self._events = DEFAULT_EVENTS
                    if old is not None and old is not conn:
                        _close(old)
                if message.get("type") in SLOW_REQUESTS:
                    self._work_queue.put(message)
                    continue
                reply = self.handle(message)
                if reply is not None:
                    self.send(reply)

    def _work_loop(self) -> None:
        while self._running:
            message = self._work_queue.get()
            if message is None:
                continue
            reply = self.handle(message)
            if reply is not None:
                self.send(reply)

    def send(self, message: dict[str, Any]) -> None:
        """Queue a message for the IDE that is connected right now. Never
        blocks and never raises: this is called from Renardo's own threads."""
        conn = self._conn
        if conn is None:
            return
        is_event = message.get("type") == "event"
        if is_event and self._outbox.qsize() > OUTBOX_EVENTS:
            return  # the IDE is not keeping up: results still go, events can be lost
        try:
            data = protocol.encode(message)
        except (ValueError, TypeError) as exc:  # e.g. a lone surrogate in an error text
            if not self._encode_failed:
                self._encode_failed = True
                print(f"[caw-agent] message not sent: {exc!r}", flush=True)
            if is_event:
                return
            # the IDE waits for this answer: it gets one it can read
            data = protocol.encode(
                protocol.result_error(message.get("id", 0), "EncodeError", ascii(str(exc)))
            )
        self._outbox.put((conn, data))

    def _send_loop(self) -> None:
        while self._running:
            item = self._outbox.get()
            if item is None:
                continue
            conn, data = item
            if conn is not self._conn:
                continue  # for an IDE that is gone: not the next one's business
            try:
                conn.sendall(data)
            except OSError:
                pass

    def emit(self, name: str, /, **fields: Any) -> None:
        """Push an event if the IDE is connected and subscribed."""
        if self._conn is not None and name in self._events:
            self.send(protocol.event(name, **fields))

    def log(self, text: str, level: str = "normal") -> None:
        """Agent message: to the IDE if connected, otherwise to stdout."""
        if self._conn is not None and "log" in self._events:
            self.emit("log", level=level, text=text)
        else:
            print(f"[caw-agent] {text}", flush=True)

    # --- dispatch --------------------------------------------------------------

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Handle one request. Returns the reply, or None if it is sent later."""
        msg_id = message.get("id", 0)
        kind = message.get("type")
        try:
            handler = getattr(self, f"on_{kind}", None) if isinstance(kind, str) else None
            if handler is None:
                return protocol.result_error(msg_id, "UnknownRequest", f"unknown type {kind!r}")
            return handler(msg_id, message)
        except Exception as exc:
            return protocol.result_error(msg_id, type(exc).__name__, str(exc))

    def on_hello(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        from . import __version__, stamp

        theirs = message.get("protocol_version")
        if theirs not in (None, protocol.PROTOCOL_VERSION):  # both go on all the same
            client = str(message.get("client") or "client")[:40]
            mine = protocol.PROTOCOL_VERSION
            self.log(f"{client} speaks protocol {theirs!r}, the agent {mine}")
        return protocol.result_ok(
            msg_id,
            agent_version=__version__,
            protocol_version=protocol.PROTOCOL_VERSION,
            pid=os.getpid(),
            code=stamp.LOADED,
            **self.runtime.info(),
        )

    def on_subscribe(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        events = frozenset(message.get("events") or ()) & protocol.EVENT_NAMES
        self._pictured = {
            "spectrum": frozenset(str(name) for name in message.get("spectrum") or ()),
            "scope": frozenset(str(name) for name in message.get("scope") or ()),
            "level": frozenset(str(name) for name in message.get("level") or ()),
        }
        self._events = events
        return protocol.result_ok(msg_id, events=sorted(events))

    def on_players(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, players=self.runtime.players())

    def on_list_synths(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, synths=self.runtime.synths())

    def on_list_attributes(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, **self.runtime.attributes())

    def on_list_samples(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, samples=self.runtime.samples())

    def on_list_scales(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, scales=self.runtime.scales())

    def on_inspect(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        count = max(1, min(64, int(message.get("count") or 16)))
        return protocol.result_ok(
            msg_id, **self.runtime.inspect(str(message.get("code") or ""), count)
        )

    def on_play_sample(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.play_sample(
            str(message.get("char")), int(message.get("index") or 0), int(message.get("pack") or 0)
        )
        return protocol.result_ok(msg_id)

    def on_launcher(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.launcher(
            list(message.get("columns") or []),
            list(message.get("lights") or []),
            message.get("device") or None,
            dict(message.get("members") or {}),
            dict(message.get("buttons") or {}),
            str(message.get("dim") or ""),
        )
        return protocol.result_ok(msg_id)

    def on_stop_preview(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.stop_preview()
        return protocol.result_ok(msg_id)

    def on_play_file(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        heard = self.runtime.play_file(
            str(message.get("path") or ""),
            pos=float(message.get("pos") or 0.0),
            sus=float(message.get("sus") or 8.0),
            tempo=float(message.get("tempo") or 0.0),
            stretch=bool(message.get("stretch", False)),
            back=bool(message.get("back", False)),
        )
        return protocol.result_ok(msg_id, at=heard)

    def on_find_sample(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(
            msg_id, path=self.runtime.find_sample(str(message.get("name") or ""))
        )

    def on_play_synth(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        args = message.get("args")
        self.runtime.play_synth(str(message.get("synth")), args if isinstance(args, dict) else None)
        return protocol.result_ok(msg_id)

    def on_stop_all(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        try:
            self.runtime.stop_all()
        finally:
            self._cancel_scheduled()
        return protocol.result_ok(msg_id)

    def on_restart_players(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, players=self.runtime.restart_players())

    def on_cue(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """Cue players ("@keyboard", "@input" too), `on` true or false, or
        null: each the other way."""
        on = message.get("on")
        self.runtime.cue(list(message.get("players") or []), None if on is None else bool(on))
        return protocol.result_ok(msg_id)

    def on_cue_stop(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, stopped=self.runtime.cue_stop())

    def on_cue_config(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        out, volume = message.get("out"), message.get("volume")
        self.runtime.cue_config(
            None if out is None else int(out), None if volume is None else float(volume)
        )
        return protocol.result_ok(msg_id)

    def on_load_synth(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any] | None:
        """A synth of one's own: answered once the server has it (or not)."""

        def done(ok: bool, text: str) -> None:
            if ok:
                self.send(protocol.result_ok(msg_id, message=text))
            else:
                self.send(protocol.result_error(msg_id, "SynthError", text))

        self.runtime.own_synths().load(
            str(message.get("name") or ""), str(message.get("code") or ""), done
        )
        return None

    def on_load_synths(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """Every .scd of a folder; `synth_loaded` events tell how each went."""
        folder = str(message.get("folder") or "")
        names: list[str] = []

        def done_for(ok: bool, text: str) -> None:
            name = text.split(":", 1)[0]
            self.emit("synth_loaded", name=name, ok=ok, message=text)

        if folder:
            names = self.runtime.own_synths().load_folder(Path(folder), done_for)
        return protocol.result_ok(msg_id, names=names)

    def on_load_table(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """Numbers into a buffer of the server (the DX7 voices); a
        `table_loaded` event tells how it went."""
        buf = int(message.get("buf") or 0)
        values = list(message.get("values") or [])
        offset = int(message.get("offset") or 0)
        total = message.get("total")
        last = total is None or offset + len(values) >= int(total)

        def done(ok: bool, text: str) -> None:
            if last or not ok:  # one event for the whole table
                self.emit("table_loaded", buf=buf, ok=ok, message=text)

        self.runtime.load_table(buf, values, done, offset, None if total is None else int(total))
        return protocol.result_ok(msg_id)

    def on_arrange(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """The arrangement plays (after() hands over) or not (by hand)."""
        self.runtime.arrange(bool(message.get("on")), float(message.get("skip") or 0.0))
        return protocol.result_ok(msg_id)

    def on_panic(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        try:
            self.runtime.panic()
        finally:
            self._cancel_scheduled()
        return protocol.result_ok(msg_id)

    def on_shutdown(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """Let Renardo end: release its stdin so the next read hits EOF.

        Renardo then leaves through its own `handle_stdin()` exit path, as soon
        as the IDE has closed its end too. The controllers go dark first.
        """
        try:
            from . import controllers

            controllers.lights_out()
        except Exception as exc:  # Renardo must end all the same
            print(f"[caw-agent] lights out: {exc!r}", flush=True)
        fd, self.keepalive_fd = self.keepalive_fd, None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        return protocol.result_ok(msg_id, released=fd is not None)

    def on_midi_ports(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, **self.runtime.midi_ports())

    def on_midi_roles(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        roles = message.get("roles")
        self.runtime.midi_roles(roles if isinstance(roles, dict) else {})
        return protocol.result_ok(msg_id)

    def on_keyboard_port(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.keyboard_port(str(message.get("name") or ""))
        return protocol.result_ok(msg_id)

    def on_keyboard_note(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """Fast: played on the reader thread, like stop_all."""
        self.runtime.keyboard_note(
            int(message.get("note")),
            int(message.get("velocity", 100)),
            bool(message.get("on", True)),
        )
        return protocol.result_ok(msg_id)

    def on_keyboard_record(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """start (from the next bar), stop (answers with the notes), cancel or toggle."""
        action = str(message.get("action") or "")
        if action not in ("start", "stop", "cancel", "toggle"):
            raise ValueError(f"record: start, stop, cancel or toggle, not {action!r}")
        click = message.get("click", "count-in")
        bars = int(message.get("bars") or 0)
        loop = bool(message.get("loop"))
        return protocol.result_ok(msg_id, **self._record(action, click, bars, loop))

    def _record(
        self, action: str, click: Any = "count-in", bars: int = 0, loop: bool = False
    ) -> dict[str, Any]:
        """Every take goes to the IDE as a `recorded` event, wherever it was
        stopped (one with a length stops by itself and says so too)."""
        result = self.runtime.keyboard_record(action, click, bars, loop)
        if "notes" in result:
            self.emit("recorded", **result)
        return result

    def on_midi_out(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.apply_midi_out()
        return protocol.result_ok(msg_id)

    def on_keyboard_fx(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.keyboard_fx(str(message.get("fx") or ""))
        return protocol.result_ok(msg_id)

    def on_metronome(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, **self.runtime.metronome(bool(message.get("on"))))

    def on_keyboard_synth(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.keyboard_synth(str(message.get("synth") or "pluck"))
        return protocol.result_ok(msg_id)

    def on_bounce(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """The bounce window: "plan" (which players play, a dur that fits, the
        file), "start" or "cancel"; `bounce` events tell how it goes."""
        action = str(message.get("action") or "plan")
        if action == "cancel":
            return protocol.result_ok(msg_id, cancelled=self.runtime.bounce_cancel())
        names = [str(n) for n in message.get("players") or []]
        how = {"filename": message.get("filename") or None, "path": message.get("path") or None}
        if action == "plan":
            plan = self.runtime.bounce_plan(names, dur=float(message.get("dur") or 0), **how)
            return protocol.result_ok(msg_id, **plan)
        if action != "start":
            raise ValueError(f"bounce: plan, start or cancel, not {action!r}")
        code = message.get("code") or {}
        code = {str(k): str(v) for k, v in code.items()} if isinstance(code, dict) else {}
        path = self.runtime.bounce_start(
            names, float(message.get("dur") or 0), code=code, copy=bool(message.get("copy")), **how
        )
        return protocol.result_ok(msg_id, path=path)

    def on_loop_record(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """start a take of the audio input (in step, from a loop's first bar) or cancel it;
        `loop_record` events tell how it goes."""
        action = str(message.get("action") or "start")
        if action == "cancel":
            return protocol.result_ok(msg_id, cancelled=self.runtime.loop_cancel())
        if action == "stop":
            return protocol.result_ok(msg_id, stopped=self.runtime.loop_stop())
        if action != "start":
            raise ValueError(f"loop record: start, stop or cancel, not {action!r}")
        result = self.runtime.loop_record(
            bars=message.get("bars", 4),
            channel=message.get("channel", 1),
            stereo=bool(message.get("stereo", False)),
            click=bool(message.get("click", True)),
            offset=float(message.get("offset") or 0.0),
        )
        return protocol.result_ok(msg_id, **result)

    def on_loop_input(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """The looper's input on (its channel, gain, monitor) or off; levels as "@input"."""
        ready = self.runtime.loop_input(
            bool(message.get("on", True)),
            channel=int(message.get("channel") or 1),
            stereo=bool(message.get("stereo", False)),
            gain=float(message.get("gain", 1.0)),
            monitor=bool(message.get("monitor", False)),
            fx=str(message.get("fx") or ""),
        )
        return protocol.result_ok(msg_id, ready=ready)

    def on_record(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        return protocol.result_ok(msg_id, **self.runtime.record(str(message.get("path") or "")))

    def on_keyboard_hold(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.keyboard_hold(bool(message.get("hold")))
        return protocol.result_ok(msg_id)

    def on_keyboard_arp(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        result = self.runtime.keyboard_arp(
            dict(message.get("settings") or {}),
            {str(k): str(v or "") for k, v in (message.get("sources") or {}).items()},
            str(message.get("handover") or ""),
        )
        return protocol.result_ok(msg_id, **result)

    def on_midi_monitor(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.midi_monitor(bool(message.get("on")))
        return protocol.result_ok(msg_id)

    def on_mixer_columns(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.mixer_columns(
            [str(name or "") for name in message.get("columns") or []],
            message.get("members") or {},
        )
        return protocol.result_ok(msg_id)

    def on_mixer_levels(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.mixer_levels(message.get("levels") or {})
        return protocol.result_ok(msg_id)

    def on_device_steps(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.device_steps(
            {
                "launcher": str(message.get("launcher") or ""),
                "mixer": str(message.get("mixer") or ""),
            }
        )
        return protocol.result_ok(msg_id)

    def on_instrument_page(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        values = message.get("values")
        if not isinstance(values, dict):
            return protocol.result_error(msg_id, "ProtocolError", "instrument_page needs values")
        mode = "controls" if message.get("mode") == "controls" else "player"
        page = int(message.get("page") or 0)  # another page: soft takeover afresh
        self.runtime.instrument_page(str(message.get("player") or ""), values, mode, page)
        return protocol.result_ok(msg_id)

    def on_master_source(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        try:
            self.runtime.master_source(str(message.get("code") or ""))
        except Exception as exc:  # a name that is not there, a typo
            return protocol.result_error(msg_id, type(exc).__name__, str(exc))
        return protocol.result_ok(msg_id)

    def on_mixer_input(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        value = message.get("value")
        self.runtime.mixer_input(
            int(message.get("strip")),
            str(message.get("kind")),
            None if value is None else float(value),
        )
        return protocol.result_ok(msg_id)

    def on_controller_control(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.controller_control(
            str(message.get("kind")),
            int(message.get("strip")),
            float(message.get("value")),
            message.get("device") or None,
        )
        return protocol.result_ok(msg_id)

    def on_controller_button(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.controller_button(
            str(message.get("button")),
            bool(message.get("pressed", True)),
            message.get("device") or None,
        )
        return protocol.result_ok(msg_id)

    def on_controller_learn(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any] | None:
        """Answer with the next control that is moved: `kind`, `number`."""
        device = message.get("device") or None
        previous, self._learning = self._learning, None
        if previous is not None:
            self.send(protocol.result_error(previous, "Cancelled", "learn cancelled"))
        if message.get("cancel"):
            self.runtime.controller_learn(None, device)
            return protocol.result_ok(msg_id)

        def learned(kind: str, number: int, code: str | None = None) -> None:
            if self._learning == msg_id:
                self._learning = None
                named = {"control": code} if code else {}
                self.send(protocol.result_ok(msg_id, kind=kind, number=number, **named))

        def timeout() -> None:
            if self._learning == msg_id:
                self._learning = None
                try:
                    self.runtime.controller_learn(None, device)
                finally:
                    self.send(protocol.result_error(msg_id, "Timeout", "no control moved"))

        self.runtime.controller_learn(learned, device)
        self._learning = msg_id
        timer = threading.Timer(LEARN_TIMEOUT_SECONDS, timeout)
        timer.daemon = True
        timer.start()
        return None

    def on_player_action(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        self.runtime.player_action(str(message.get("player")), str(message.get("action")))
        return protocol.result_ok(msg_id)

    def on_phase(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        origin = self.runtime.phase(str(message.get("player")),
                                    float(message.get("origin") or 0.0),
                                    bool(message.get("next_bar")),
                                    bool(message.get("join")))  # fmt: skip
        return protocol.result_ok(msg_id, origin=origin)

    def on_set_attr(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        value = message.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return protocol.result_error(msg_id, "ProtocolError", "set_attr needs a number")
        self.runtime.set_attr(str(message.get("player")), str(message.get("attr")), value)
        return protocol.result_ok(msg_id)

    def on_player_values(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        attrs = message.get("attrs")
        if not isinstance(attrs, list):
            return protocol.result_error(msg_id, "ProtocolError", "player_values needs attrs")
        values = self.runtime.player_values(str(message.get("player")), [str(a) for a in attrs])
        return protocol.result_ok(msg_id, values=values)

    def on_set_value(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        value = message.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return protocol.result_error(msg_id, "ProtocolError", "set_value needs a number")
        self.runtime.set_value(str(message.get("target")), value)
        return protocol.result_ok(msg_id)

    # --- exec ---------------------------------------------------------------------

    def on_exec(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any] | None:
        code = message.get("code")
        if not isinstance(code, str):
            return protocol.result_error(msg_id, "ProtocolError", "exec needs a string 'code'")
        if not code.strip():
            return protocol.result_ok(msg_id)
        if message.get("quantize") == "bar":
            at = message.get("at")
            if isinstance(at, bool) or not isinstance(at, (int, float)):
                at = None
            return self._exec_at_bar(msg_id, code, at)
        self._exec_queue.put((msg_id, code))
        return None

    def _exec_at_bar(
        self, msg_id: int, code: str, at: float | None = None
    ) -> dict[str, Any] | None:
        error = self.runtime.check(code)  # report syntax errors right away
        if error is not None:
            return _error_reply(msg_id, error)

        planned: list[float] = []  # the beat it runs at

        def run() -> None:
            with self._scheduled_lock:
                if msg_id not in self._scheduled:
                    return  # cancelled
                self._scheduled.discard(msg_id)
            self._run(msg_id, code, in_clock=True, beat=planned[0] if planned else None)

        with self._scheduled_lock:
            self._scheduled.add(msg_id)
        try:
            if at is not None and hasattr(self.runtime, "schedule_at"):
                planned.append(self.runtime.schedule_at(run, at))  # an after's end
            else:
                planned.append(self.runtime.schedule_next_bar(run))
        except Exception:
            with self._scheduled_lock:
                self._scheduled.discard(msg_id)
            raise
        return None

    def on_cancel_exec(self, msg_id: int, message: dict[str, Any]) -> dict[str, Any]:
        """A block waiting for the bar does not run: its exec answers Cancelled.
        Too late (it ran, or never waited) changes nothing."""
        target = message.get("exec")
        with self._scheduled_lock:
            waiting = target in self._scheduled
            self._scheduled.discard(target)
        if waiting:
            self.send(protocol.result_error(target, "Cancelled", "cancelled before the bar"))
        return protocol.result_ok(msg_id, cancelled=waiting)

    def _cancel_scheduled(self) -> None:
        """Answer quantized blocks that the cleared clock will never run."""
        with self._scheduled_lock:
            cancelled, self._scheduled = sorted(self._scheduled), set()
        for msg_id in cancelled:
            self.send(protocol.result_error(msg_id, "Cancelled", "clock cleared before next bar"))

    def _run(
        self, msg_id: int, code: str, in_clock: bool = False, beat: float | None = None
    ) -> None:
        try:
            # in the clock's thread nothing may wait: the players of this bar come next
            if in_clock:
                error = self.runtime.execute_in_clock(code, beat)
            else:
                error = self.runtime.execute(code)
            reply = protocol.result_ok(msg_id) if error is None else _error_reply(msg_id, error)
        except BaseException as exc:
            reply = protocol.result_error(msg_id, type(exc).__name__, str(exc))
        self.send(reply)

    def _exec_loop(self) -> None:
        while self._running:
            item = self._exec_queue.get()
            if item is None:
                continue
            self._run(*item)

    # --- clock events ---------------------------------------------------------------

    def _clock_loop(self) -> None:
        last = None
        failures = 0
        while self._running:
            if self._conn is None or "clock" not in self._events:
                last = None
                time.sleep(IDLE_POLL_SECONDS)
                continue
            try:
                state = self.runtime.clock()
                beat = math.floor(state["now"])
                if beat != last:
                    last = beat
                    self.emit("clock", **clock_fields(state))
                failures = 0
            except Exception as exc:
                failures += 1
                if failures == 1:
                    self.log(f"clock: {exc!r}", level="verbose")
            if failures:
                time.sleep(
                    CLOCK_POLL_SECONDS if failures < FAILURES_BEFORE_SLOW else IDLE_POLL_SECONDS
                )
            else:
                time.sleep(clock_sleep(state))

    # --- notes, players and server load --------------------------------------------

    def note(self, item: dict[str, Any]) -> None:
        """Called from Renardo's clock thread for every note: only collect."""
        if self._conn is not None and "notes" in self._events:
            with self._notes_lock:
                if len(self._notes) < NOTES_MAX:
                    self._notes.append(item)

    def _notes_loop(self) -> None:
        failed = False
        while self._running:
            if self._conn is None or "notes" not in self._events:
                time.sleep(IDLE_POLL_SECONDS)  # nobody listens: no need to wake 33 times a second
                continue
            time.sleep(NOTES_FLUSH_SECONDS)
            if not self._notes:
                continue
            with self._notes_lock:
                items, self._notes = self._notes, []
            try:
                self.emit("notes", items=items, latency=self.runtime.latency())
            except Exception as exc:
                if not failed:  # once: this would repeat with every packet
                    failed = True
                    self.log(f"notes: {exc!r}", level="verbose")

    def osc(self, message: Any) -> None:
        """Called after every message to SuperCollider: keep it, nothing more."""
        if self._conn is not None and "osc" in self._events:
            with self._osc_lock:
                if len(self._osc) < OSC_MAX:
                    self._osc.append((time.time(), message))
                else:
                    self._osc_dropped += 1

    def _osc_loop(self) -> None:
        """Turn the kept messages into text here, not in the clock thread."""
        failed = False
        while self._running:
            if self._conn is None or "osc" not in self._events:
                time.sleep(IDLE_POLL_SECONDS)
                continue
            time.sleep(OSC_FLUSH_SECONDS)
            if not self._osc and not self._osc_dropped:
                continue
            with self._osc_lock:
                kept, self._osc = self._osc, []
                dropped, self._osc_dropped = self._osc_dropped, 0
            try:
                items = []
                for sent, message in kept:
                    timetag = getattr(message, "timetag", 0) or 0
                    ahead = timetag - sent if 0 < timetag - sent < 60 else None
                    items.append({"t": sent, "ahead": ahead, "lines": describe_osc(message)})
                self.emit("osc", items=items, dropped=dropped)
            except Exception as exc:
                if not failed:
                    failed = True
                    self.log(f"osc: {exc!r}", level="verbose")

    def _install_hooks(self) -> None:
        """What the agent adds to Renardo; each may fail alone, the sound goes on."""
        for name, args, without in (
            ("install_smooth_time", (), "note times as Renardo sets them"),
            ("install_audio_in", (), "audioin as Renardo plays it"),
            ("install_cue", (), "no cueing"),  # after audio_in: its exit comes first
            ("install_bounce", (self.log, self.emit), "no bounce"),
            ("install_looper", (self.emit, self.log), "no loop recording"),
            ("install_arranger", (self.emit,), "no after"),
            ("install_meters", (), "no level meters"),  # after bounce: both tap notes
        ):
            install = getattr(self.runtime, name, None)
            try:
                if install is not None:
                    install(*args)
            except Exception as exc:
                print(f"[caw-agent] {without}: {exc!r}", flush=True)

    def _pictures_loop(self) -> None:
        """What the IDE draws of a player's sound, of the players it named."""
        watching: dict[str, frozenset[str]] = dict.fromkeys(PICTURE_EVENTS, frozenset())
        while self._running:
            time.sleep(PICTURE_SECONDS if any(watching.values()) else LEVELS_SECONDS)
            try:
                for kind, before in list(watching.items()):
                    on = self._conn is not None and PICTURE_EVENTS[kind] in self._events
                    wanted = self._pictured.get(kind, frozenset()) if on else frozenset()
                    if wanted != before:
                        watching[kind] = wanted
                        self.runtime.watch_picture(kind, wanted)
                    found = self.runtime.pictures(kind) if wanted and kind != "level" else {}
                    if found and kind == "spectrum":
                        self.emit("spectrum", spectra=found)
                    elif found:
                        self.emit("scope", waves=found)
            except Exception as exc:
                self.log(f"pictures: {exc!r}", level="verbose")
                time.sleep(1.0)

    def _levels_loop(self) -> None:
        """The players' levels, LEVELS_SECONDS apart, while the IDE wants them."""
        watching = False
        while self._running:
            time.sleep(LEVELS_SECONDS)
            try:
                wanted = self._conn is not None and "levels" in self._events
                if wanted != watching:
                    watching = wanted
                    switch = getattr(self.runtime, "watch_levels", None)
                    if switch is not None:
                        switch(wanted)
                if wanted:
                    levels = getattr(self.runtime, "levels", dict)()
                    if levels:
                        self.emit("levels", levels=levels)
            except Exception as exc:
                self.log(f"levels: {exc!r}", level="verbose")
                time.sleep(1.0)

    def _poll_loop(self) -> None:
        sent: Any = None
        tick = 0
        while self._running:
            time.sleep(PLAYERS_POLL_SECONDS)
            conn = self._conn
            if conn is None:
                sent = None
                continue
            tick += 1
            try:
                if "players" in self._events:
                    states = self.runtime.player_states()
                    muted = self.runtime.muted_names()
                    cued = getattr(self.runtime, "cued_names", list)()
                    if (conn, states, muted, cued) != sent:
                        sent = (conn, states, muted, cued)
                        self.emit("players", players=states, muted=muted, cued=cued)
                if "server" in self._events and tick % SERVER_EVERY == 0:
                    status = self.runtime.server_status()
                    if status is not None:
                        self.emit("server", **status)
            except Exception as exc:
                if tick % FAILURES_BEFORE_SLOW == 1:
                    self.log(f"poll: {exc!r}", level="verbose")

    # --- controller events --------------------------------------------------------

    def _plug_tick(self) -> None:
        """MIDI devices plugged in or out; never in the way of the loop."""
        now = time.monotonic()
        if now < self._plug_due:
            return
        self._plug_due = now + PLUG_SECONDS
        try:
            plug = getattr(self.runtime, "midi_plug", None)
            if plug is not None:
                plug()
        except Exception as exc:
            self.log(f"midi: {exc!r}", level="verbose")

    def _controller_loop(self) -> None:
        failures = 0
        while self._running:
            self._plug_tick()
            tick = getattr(self.runtime, "master_tick", None)
            if tick is not None:
                try:
                    tick()
                except Exception as exc:  # the master stays where it was
                    self.log(f"master: {exc!r}", level="verbose")
            conn = self._conn
            watched = {"controller", "keyboard", "mixer"} & self._events
            if conn is None or not watched:
                self._controller_sent = self._keyboard_sent = self._mixer_sent = None
                time.sleep(IDLE_POLL_SECONDS)
                continue
            try:
                if "controller" in watched:
                    self._controller_tick(conn)
                if "keyboard" in watched:
                    self._keyboard_tick(conn)
                if "mixer" in watched:
                    self._mixer_tick(conn)
                failures = 0
            except Exception as exc:
                failures += 1
                if failures == 1:
                    self.log(f"controller: {exc!r}", level="verbose")
            slow = failures >= FAILURES_BEFORE_SLOW
            time.sleep(IDLE_POLL_SECONDS if slow else CONTROLLER_POLL_SECONDS)

    def _controller_tick(self, conn: Any) -> None:
        """An event per controller whose state changed, or all of them for a
        new connection; `present: false` with the name of one that went.
        The one shown (made last) comes last, so an IDE that shows only one
        shows that."""
        states = self.runtime.controllers()
        if self._controller_sent is None or self._controller_sent[0] is not conn:
            self._controller_sent = (conn, {})
        before = self._controller_sent[1]
        for name in states:
            if before.get(name) != states[name]:
                self.emit("controller", present=True, **states[name])
        for name in before:
            if name not in states:
                self.emit("controller", present=False, name=name)
        self._controller_sent = (conn, states)

    def _mixer_tick(self, conn: Any) -> None:
        """The mixer's columns, when they changed (none until the IDE sent some)."""
        mixer = getattr(self.runtime, "mixer", None)
        state = mixer() if mixer is not None else None
        bound = getattr(self.runtime, "mixer_bound", None)
        names = bound() if bound is not None else {}
        found = getattr(self.runtime, "mixer_master", None)
        master = found() if found is not None else {"level": 1.0, "source": ""}
        sent = (conn, state, names, master)
        if state is not None and sent != self._mixer_sent:
            self._mixer_sent = sent
            self.emit("mixer", columns=state, bound=names, master=master)

    def _keyboard_tick(self, conn: Any) -> None:
        """The same for the LivePlay keyboard: an event when it changed."""
        keys = getattr(self.runtime, "keyboard", None)
        state = keys() if keys is not None else None
        sent = (conn, state)
        if sent != self._keyboard_sent:
            first = self._keyboard_sent is None or self._keyboard_sent[0] is not conn
            self._keyboard_sent = sent
            if state is not None:
                self.emit("keyboard", present=True, **state)
            elif not first:
                self.emit("keyboard", present=False)


def clock_sleep(state: dict[str, Any]) -> float:
    """How long the clock loop may sleep: until just before the next beat,
    then in short steps. Between beats there is nothing to see."""
    try:
        now, bpm = float(state["now"]), float(state.get("bpm") or 0)
        if bpm <= 0:
            return CLOCK_POLL_SECONDS
        to_beat = (math.floor(now) + 1 - now) * 60.0 / bpm
    except (TypeError, ValueError, KeyError):
        return CLOCK_POLL_SECONDS
    return max(CLOCK_POLL_SECONDS, min(IDLE_POLL_SECONDS, to_beat - CLOCK_POLL_SECONDS))


def clock_fields(state: dict[str, Any]) -> dict[str, Any]:
    """Fields of a `clock` event from a runtime clock state.

    `beat` is 0-based within the bar, `bar` is 1-based. The clock runs ahead of
    the sound by `latency` seconds.
    """
    per_bar = max(1, int(state.get("beats_per_bar") or 4))
    total = math.floor(state["now"])
    return {
        "bpm": state.get("bpm"),
        "beat": total % per_bar,
        "bar": total // per_bar + 1,
        "beats_per_bar": per_bar,
        "latency": state.get("latency", 0.0),
        **{key: state[key] for key in ("scale", "scale_steps", "root") if key in state},
    }


def _error_reply(msg_id: int, error: dict[str, Any]) -> dict[str, Any]:
    return protocol.result_error(
        msg_id,
        error.get("type", "Error"),
        error.get("message", ""),
        error.get("line"),
        error.get("traceback"),
    )


def _close(sock: socket.socket | None) -> None:
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass
