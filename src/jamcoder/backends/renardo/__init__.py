"""Renardo backend.

Starts `renardo --pipe [--boot]`, sends the bootstrap line that imports
`jamcoder_agent` inside Renardo, then talks JSON Lines over a localhost
socket (docs/agent-protocol.md). A Renardo left running by an earlier IDE is
found through the session file and reused.

Threads: one supervisor (start, connect, reconnect), one log tail, plus the
client's reader. All of them reach the GUI only through `post`.
"""

from __future__ import annotations

import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jamcoder_agent import protocol

from ..base import Backend, Capabilities, ExecResult, Option, option_values
from . import sclang
from .client import AgentClient
from .language import RenardoLanguage
from .launch import (
    Session,
    bootstrap_line,
    build_command,
    build_env,
    cut_log,
    default_state_dir,
    end_process,
    find_renardo,
    is_alive,
    is_renardo,
    keep_previous_log,
    launch,
    lock_file,
    sample_path_code,
    sclang_running,
    split_arguments,
)

__all__ = ["RenardoBackend", "bootstrap_line", "find_renardo", "free_port"]

HOST = "127.0.0.1"
CONNECT_TIMEOUT = 30.0
CONNECT_TIMEOUT_BOOT = 90.0  # sclang has to start first
BOOT_BY = ("JamCoder", "Renardo")


def jack() -> bool:
    """SuperCollider on Linux plays through JACK, which picks the device."""
    return sys.platform.startswith("linux")


RETRY_SECONDS = 0.2
ATTACH_SECONDS = 3.0  # how long a Renardo left running may take to answer
TAIL_SECONDS = 0.05  # how often the log is looked at
LOG_LIMIT = 16 * 1024 * 1024  # renardo.log is cut beyond this (the rest stays as .1)
REPORT_AGAIN_SECONDS = 2.0  # the same error is logged again only after this
# Synths whose sound does not follow freq (noise, input, sample players), found
# in renardo_lib's scsynth/*.scd: out of the keyboard's list (2026-12-11).
# sos picks its own frequencies too, but stays in: as a sound surface.
UNPITCHED = frozenset({
    "audioin", "brown", "clip", "gray", "gsynth", "hydra", "latoo", "lfnoise", "loop",
    "mySynth", "play1", "play2", "shore", "stretch", "video", "vrender",
})  # fmt: skip


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def exec_result(reply: dict[str, Any]) -> ExecResult:
    """Turn the agent's reply to `exec` into an ExecResult."""
    if reply.get("ok"):
        return ExecResult(ok=True)
    error = reply.get("error") or {}
    return ExecResult(
        ok=False,
        error_type=error.get("type") or "Error",
        message=error.get("message") or "",
        line=error.get("line"),
        traceback=error.get("traceback"),
    )


def short_port(name: str) -> str:
    """mido's "Device:Port 20:0" as the port alone: "Port"."""
    name = re.sub(r"\s+\d+:\d+\Z", "", name.strip())
    return name.partition(":")[2] or name


MIDI_OUT_OWN = "SuperCollider's own"  # Renardo's: connect it by hand (aconnect)


class RenardoBackend(Backend):
    name = "renardo"

    def __init__(
        self,
        post,
        executable: str | None = None,
        boot: bool = True,
        sc3_plugins: bool = False,
        command: list[str] | None = None,
        state_dir: Path | None = None,
        connect_timeout: float | None = None,
        forced: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(post)
        self.executable = executable or find_renardo()
        self.boot = boot
        self.sc3_plugins = sc3_plugins
        self.boot_by = BOOT_BY[0]  # who starts SuperCollider: JamCoder or Renardo's --boot
        self.sclang = ""  # the sclang to start; "": found (sclang.find_sclang)
        self.audio_device = ""  # scsynth's device; "": the system's
        self.audio_input = ""  # its input when another than the device; "": the same
        self.audio_devices: sclang.Devices | None = None  # what SuperCollider listed last
        self._devices_thread: threading.Thread | None = None
        self.arguments = ["--pipe"]
        self.sample_folders: list[str] = []
        self.startup = ""  # code run once a Renardo this IDE started is ready
        self.midi_roles: dict[str, str] = {}  # port key -> role (controllers/roles.py)
        self.midi_ports: list[str] = []  # what the agent saw last
        self.midi_outputs: list[str] = []
        self.midi_out = ""  # where MidiOut plays; "": SuperCollider's own
        self.forced = dict(forced or {})  # from the command line: stronger than settings
        self.command = command
        self.state_dir = Path(state_dir) if state_dir else default_state_dir()
        self.connect_timeout = connect_timeout or (
            CONNECT_TIMEOUT_BOOT if boot else CONNECT_TIMEOUT
        )
        self.port = free_port()
        self.token = secrets.token_hex(16)
        self.pid: int | None = None
        self.info: dict[str, Any] = {}
        self._synths: list[dict[str, Any]] = []
        self.language = RenardoLanguage()
        self._proc: subprocess.Popen | None = None
        self._client = AgentClient(self._on_event, self._on_close)
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread: threading.Thread | None = None
        self._tails: dict[str, threading.Event] = {}  # source -> ends its log tail
        self._owner = None  # the lock that says: this IDE has the runtime
        self._sclang_proc: subprocess.Popen | None = None  # the one this IDE started
        self._greeted = False  # the agent of this Renardo has answered once
        self._hello_error = ""
        self._osc_wanted = False  # the OSC window is open
        self._levels_wanted = False  # the mixer or player view is shown: meters
        self._reported: tuple[str, float] = ("", 0.0)

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(
            execute=True,
            quantized_execute=True,
            completion=True,
            clock_events=True,
            note_events=True,
            players=True,
            sample_browser=True,
            synth_browser=True,
            controller=True,
            osc_stream=True,
            keyboard=True,
            record=True,
        )

    @property
    def connected(self) -> bool:
        return self._client.connected

    # --- lifecycle ------------------------------------------------------------------

    def options(self) -> list[Option]:
        found = find_renardo()
        return [
            Option("executable", "Renardo", "path", "", f"empty: {found or 'not found'}",
                   at_start=True),
            Option("arguments", "arguments", "text", "--pipe", "-m renardo --pipe for a python",
                   page="advanced", at_start=True),
            Option("boot", "SuperCollider", "bool", True, "boot it", at_start=True),
            Option("sclang", "sclang", "path", "", f"empty: {sclang.find_sclang() or 'not found'}",
                   at_start=True),
            Option("audio_device", "audio device", "pick", "", self._device_hint(),
                   tuple(self._audio_devices().outputs), at_start=True),
            Option("audio_input", "audio input", "pick", "",
                   "empty: the same as the device", tuple(self._audio_devices().inputs),
                   page="advanced", at_start=True),
            Option("boot_by", "booted by", "choice", BOOT_BY[0],
                   "JamCoder: any sclang, its log, the audio device · Renardo: its --boot",
                   BOOT_BY, page="advanced", at_start=True),
            Option("sc3_plugins", "sc3-plugins", "bool", False, "use their synths",
                   at_start=True),
            Option("startup", "startup code", "code", "",
                   "runs once Renardo is ready, e.g. imports for a controller",
                   at_start=True),
            Option("sample_folders", "sample folders", "folders", [], "also searched for files",
                   page="samples"),
            Option(
                "midi_roles",
                "MIDI devices",
                "roles",
                {},
                "JamCoder starts them when they are plugged in;"
                " a set that makes its own takes its place",
                tuple(self._midi_ports()),
                page="devices",
            ),
            Option(
                "midi_out",
                "MIDI out",
                "choice",
                MIDI_OUT_OWN,
                "where MidiOut plays",
                (MIDI_OUT_OWN, *sorted({*self.midi_outputs, self.midi_out} - {""})),
                page="devices",
            ),
        ]  # fmt: skip

    def _audio_devices(self) -> sclang.Devices:
        """What SuperCollider listed last (`look_for_choices` asks)."""
        return self.audio_devices or sclang.Devices([], [])

    def look_for_choices(self) -> None:
        """Ask SuperCollider for its audio devices, in the background (sclang
        once, a few seconds); the next `options()` has them."""
        if self._devices_thread is not None and self._devices_thread.is_alive():
            return
        if jack():  # SuperCollider has no list
            self.audio_devices = sclang.Devices([], [], listed=False)
            return
        found = sclang.find_sclang(self.sclang)
        if not found:
            return

        def ask() -> None:
            devices = sclang.list_devices(found)
            if devices is not None:
                self.audio_devices = devices

        self._devices_thread = threading.Thread(target=ask, name="audio-devices", daemon=True)
        self._devices_thread.start()

    def _device_hint(self) -> str:
        if jack():
            return "empty: JACK connects it (e.g. in qpwgraph)"
        return "empty: the system's; list asks SuperCollider"

    def sample_pack(self) -> str:
        from jamcoder_agent.bounce import pack_root

        return str(pack_root())

    def _midi_ports(self) -> list[str]:
        """The ports seen last; asks again, so that the next look is fresh."""
        if self._client.connected:
            self._client.request("midi_ports", self._got_midi_ports)
        return list(self.midi_ports)

    def _got_midi_ports(self, reply: dict[str, Any]) -> None:
        if reply.get("ok"):
            self.midi_ports = [str(name) for name in reply.get("ports") or []]
            # shown and kept short ("Device:Port 20:0" -> "Port"): sclang looks
            # for the name in its own list, by part
            self.midi_outputs = [short_port(str(name)) for name in reply.get("outputs") or []]

    def configure(self, values: dict[str, Any]) -> None:
        values = {**option_values(self.options(), values), **self.forced}
        # "Copy as path" in Windows' Explorer adds quotes
        path = str(values["executable"]).strip().strip('"').strip()
        self.executable = os.path.expanduser(path) or find_renardo()
        self.arguments = split_arguments(values["arguments"])
        self.boot = bool(values["boot"])
        self.boot_by = values["boot_by"] if values["boot_by"] in BOOT_BY else BOOT_BY[0]
        self.sclang = str(values["sclang"]).strip().strip('"').strip()
        self.audio_device = str(values["audio_device"]).strip()
        self.audio_input = str(values["audio_input"]).strip()
        self.sc3_plugins = bool(values["sc3_plugins"])
        self.startup = str(values["startup"])
        port = str(values["midi_out"])
        port = "" if port == MIDI_OUT_OWN else port
        before_out, self.midi_out = self.midi_out, port
        if port != before_out and self._client.connected:
            self._client.request("midi_out", self._report, port=port)
        roles = dict(values["midi_roles"])
        before, self.midi_roles = self.midi_roles, roles
        if self.midi_roles != before and self._client.connected:
            self._client.request("midi_roles", roles=self.midi_roles)
        folders, self.sample_folders = self.sample_folders, list(values["sample_folders"])
        if self.sample_folders != folders and self._client.connected:
            self._add_sample_folders()

    def _add_sample_folders(self) -> None:
        code = sample_path_code(self.sample_folders)
        if code:

            def reply(message: dict[str, Any]) -> None:
                result = exec_result(message)
                if not result.ok:
                    self._log(f"renardo: sample folders: {result.message}")

            self._client.request("exec", reply, code=code)

    def _run_startup(self) -> None:
        """The startup code, once per Renardo this IDE starts: not again on a
        reconnect or when an IDE attaches to a Renardo that kept running."""
        code = self.startup.strip()
        if not code:
            return

        def reply(message: dict[str, Any]) -> None:
            result = exec_result(message)
            if result.ok:
                self._log("renardo: startup code run")
                self._client.request("list_synths", self._got_synths)  # it may add some
            else:
                where = f" (line {result.line})" if result.line else ""
                self._log(f"renardo: startup code{where}: {result.error_type}: {result.message}")

        self._client.request("exec", reply, code=self.startup, quantize="now")

    def start(self) -> None:
        self._thread = threading.Thread(target=self._supervise, name="renardo", daemon=True)
        self._thread.start()

    def stop(self, keep_runtime: bool = False) -> None:
        """Disconnect. Ends Renardo unless `keep_runtime`; never leaves it orphaned.

        With `keep_runtime` Renardo keeps playing and the next IDE start
        reconnects through the session file.
        """
        self._stop.set()
        self._lost.set()
        try:
            # `_greeted`: also while a dropped connection is being made again
            if keep_runtime and (self.connected or self._greeted):
                self._client.close()
                return
            if self._owner is None and self._proc is None:
                return  # another IDE has the runtime: not ours to end
            if self.connected:
                self._client.call("shutdown", timeout=1.0)  # agent first ...
            self._client.close()
            if self.pid is not None:
                end_process(self.pid, self._proc)  # ... then Renardo
            Session.remove(self.state_dir)
            self._end_sclang()  # ... then the SuperCollider started for it
        finally:
            self._disown()

    def restart(self) -> bool:
        """Start Renardo again after it failed or exited. False if it is running."""
        if self._thread is not None and self._thread.is_alive():
            return False
        self._stop.clear()
        self._lost.clear()
        self._greeted = False
        self.port, self.token, self.pid, self._proc = free_port(), secrets.token_hex(16), None, None
        self.start()
        return True

    def _status(self, state: str) -> None:
        self.post(
            "status", {"backend": self.name, "state": state, "connected": state == "connected"}
        )

    def _log(self, text: str) -> None:
        self.post("log", {"level": "normal", "text": text})

    def _own(self) -> bool:
        """Take the runtime for this IDE. Two IDEs on one Renardo would throw
        each other out of the agent's single connection for ever, and the
        first to quit would end the music for the other."""
        if self._owner is not None:
            return True
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self._owner = lock_file(self.state_dir / "ide.lock")
        except OSError:
            return False
        return True

    def _disown(self) -> None:
        owner, self._owner = self._owner, None
        if owner is not None:
            owner.close()

    def _supervise(self) -> None:
        try:
            if not self._own():
                self._log("renardo: another JamCoder has it; this one has no sound")
                self._status("failed")
                return
            if not (self._attach() or self._launch()):
                self._status("failed")
                return
            while True:
                self._status("connected")
                self._lost.wait()
                if self._stop.is_set():
                    return
                self._lost.clear()
                self._status("disconnected")
                if not self._reconnect():
                    if not self._stop.is_set():
                        self._log("renardo: exited")
                        self._status("stopped")
                        Session.remove(self.state_dir)
                    return
        except Exception as exc:  # the IDE stays usable without Renardo
            self._log(f"renardo: {exc!r}")
            self._status("failed")
        finally:
            for stop in self._tails.values():
                stop.set()
            if not self._stop.is_set():
                self._disown()  # nothing runs any more: another IDE may start it

    def _check_code(self) -> None:
        """Renardo runs the agent's code as it was when it started; if the
        files changed since (or it is from before the stamp), say so."""
        try:
            from jamcoder_agent.stamp import code_stamp

            running, here = str(self.info.get("code") or ""), code_stamp()
        except Exception:
            return
        if running != here:
            self._log("renardo: runs older JamCoder agent code; Run > Restart engine loads the new")
            self.post("stale", {"running": running, "files": here})

    def _hello(self, port: int, token: str) -> bool:
        try:
            self.info = self._client.connect(HOST, port, token)
        except OSError as exc:
            self._hello_error = str(exc.strerror or exc)
            return False
        self._greeted = True
        self.pid = self.info.get("pid") or self.pid
        self._check_code()
        self._client.request("list_synths", self._got_synths)
        self._client.request("list_attributes", self._got_attributes)
        self._subscribe()
        self._add_sample_folders()
        self._client.request("midi_roles", roles=self.midi_roles)
        self._client.request("midi_ports", self._got_midi_ports)
        # ours each start, also for SuperCollider's own output ("" = MIDIOut(0),
        # as Renardo's): it sends no note for a muted player
        self._client.request("midi_out", self._report, port=self.midi_out)
        return True

    def _subscribe(self) -> None:
        events = protocol.DEFAULT_EVENTS | {"notes"}
        events |= {"osc"} if self._osc_wanted else set()
        events |= {"levels"} if self._levels_wanted else set()
        self._client.request("subscribe", events=sorted(events))

    def keyboard_note(self, note: int, velocity: int = 100, on: bool = True) -> None:
        self._client.request("keyboard_note", self._report, note=note, velocity=velocity, on=on)

    def keyboard_fx(self, fx: str) -> None:
        self._client.request("keyboard_fx", self._report, fx=fx)

    def keyboard_synth(self, synth: str) -> None:
        self._client.request("keyboard_synth", self._report, synth=synth)

    def record(self, path: str, on_done: Callable[[dict], None] | None = None) -> None:
        def reply(message: dict[str, Any]) -> None:
            self._report(message)
            if on_done is not None:
                data = {k: message.get(k) for k in ("ok", "time", "error", "message")}
                self.post("call", {"fn": on_done, "arg": data})

        self._client.request("record", reply, path=path)

    def keyboard_hold(self, hold: bool) -> None:
        self._client.request("keyboard_hold", self._report, hold=bool(hold))

    def midi_monitor(self, on: bool) -> None:
        self._client.request("midi_monitor", self._report, on=bool(on))

    def keyboard_arp(self, settings=None, sources=None, handover: str = "", on_done=None) -> None:
        def reply(message: dict[str, Any]) -> None:
            self._report(message)
            if on_done is not None:
                data = {"beat": message["beat"]} if "beat" in message else {}
                self.post("call", {"fn": on_done, "arg": data if message.get("ok") else {}})

        self._client.request(
            "keyboard_arp", reply, settings=settings or {}, sources=sources or {}, handover=handover
        )

    def loop_record(self, action: str = "start", **how: Any) -> None:
        self._client.request("loop_record", self._report, action=action, **how)

    def loop_input(self, on: bool, channel: int = 1, stereo: bool = False, gain: float = 1.0,
                   monitor: bool = False, fx: str = "") -> None:  # fmt: skip
        self._client.request("loop_input", self._report, on=on, channel=channel, stereo=stereo,
                             gain=gain, monitor=monitor, fx=fx)  # fmt: skip

    def keyboard_record(
        self, action: str, on_done: Callable[[dict], None] | None = None, click: bool = True
    ) -> None:
        def reply(message: dict[str, Any]) -> None:
            self._report(message)
            if on_done is not None:
                keys = ("notes", "bars", "beats_per_bar", "arp")
                data = {k: v for k, v in message.items() if k in keys}
                self.post("call", {"fn": on_done, "arg": data if message.get("ok") else {}})

        self._client.request("keyboard_record", reply, action=action, click=click)

    def watch_osc(self, on: bool) -> None:
        self._osc_wanted = bool(on)
        if self.connected:
            self._subscribe()

    def watch_levels(self, on: bool) -> None:
        if bool(on) != self._levels_wanted:
            self._levels_wanted = bool(on)
            if self.connected:
                self._subscribe()

    def _got_attributes(self, reply: dict[str, Any]) -> None:
        if reply.get("ok"):
            self.language.set_attributes(
                reply.get("attributes") or [], reply.get("effects") or {}, reply.get("names")
            )
            self.language.effect_files = dict(reply.get("effect_files") or {})
            self.language.effects_source = str(reply.get("effects_source") or "")

    def _got_synths(self, reply: dict[str, Any]) -> None:
        if reply.get("ok"):
            self._synths = list(reply.get("synths") or [])
            self.language.set_synths(self._synths)
            self.post("synths", {"synths": self._synths})

    def synths(self) -> list[dict[str, Any]]:
        return list(self._synths)

    def live_synths(self) -> list[str]:
        return [s["name"] for s in self._synths if s["name"] not in UNPITCHED]

    def _attach(self) -> bool:
        """Reuse a Renardo that an earlier IDE left running."""
        session = Session.load(self.state_dir)
        if session is None:
            return False
        # A Renardo that is still starting does not answer yet: give it a moment
        # before giving it up, or a second one would be started next to it.
        deadline = time.monotonic() + ATTACH_SECONDS
        while True:
            if not is_alive(session.pid):
                Session.remove(self.state_dir)
                return False
            if self._hello(session.port, session.token):
                break
            if self._stop.is_set():
                return False
            if time.monotonic() > deadline:
                # alive but unreachable: nobody could ever attach to it again
                if is_renardo(session.pid):
                    self._log(f"renardo: pid {session.pid} does not answer, ending it")
                    end_process(session.pid, None, grace=0)
                Session.remove(self.state_dir)
                return False
            time.sleep(RETRY_SECONDS)
        self.port, self.token = session.port, session.token
        self._tail(Path(session.log), from_end=True)
        running = sclang.Running.load(self.state_dir)
        if running is not None and sclang.is_sclang(running.pid):
            self._tail(Path(running.log), from_end=True, source="sclang")
        self._log(f"renardo: reattached (pid {self.pid})")
        return True

    def _launch(self) -> bool:
        command = self.command
        if command is None:
            if self.executable is None:
                self._log(
                    "renardo: not found · installed? Settings (Ctrl+,) > engine > Renardo"
                    " · else https://renardo.org"
                )
                return False
            boot = self.boot
            if boot and sclang_running():
                boot = False  # Renardo would crash; the running SuperCollider is used
                self._log("renardo: sclang is already running, not booting another one")
            if boot and self.boot_by == "JamCoder":
                boot = False  # Renardo gets a SuperCollider that runs already
                if not self._boot_sclang() and self._stop.is_set():
                    return False
            command = build_command(self.executable, boot, self.arguments)
        log_path = self.state_dir / "renardo.log"
        keep_previous_log(log_path)
        try:
            proc = launch(command, build_env(self.sc3_plugins), log_path, self.port, self.token)
        except OSError as exc:
            self._log(f"renardo: cannot start: {exc}")
            return False
        self._proc, self.pid = proc, proc.pid
        Session(proc.pid, self.port, self.token, str(log_path)).save(self.state_dir)
        self._status("starting")
        self._tail(log_path, from_end=False)
        deadline = time.monotonic() + self.connect_timeout
        while not self._stop.is_set():
            if self._hello(self.port, self.token):
                Session(self.pid, self.port, self.token, str(log_path)).save(self.state_dir)
                self._run_startup()
                return True
            if proc.poll() is not None:
                self._log(f"renardo: exited during start (code {proc.returncode})")
                break
            if time.monotonic() > deadline:
                why = f" ({self._hello_error})" if self._hello_error else ""
                self._log(f"renardo: agent not reachable after {self.connect_timeout:.0f} s{why}")
                end_process(proc.pid, proc, grace=0)
                break
            time.sleep(RETRY_SECONDS)
        if not self._stop.is_set():
            Session.remove(self.state_dir)
        return False

    def _boot_sclang(self) -> bool:
        """Start SuperCollider for Renardo and wait until its server runs.
        False if it could not: Renardo starts anyway, without sound."""
        found = sclang.find_sclang(self.sclang)
        if found is None:
            where = f" at {self.sclang}" if self.sclang else ""
            self._log(
                f"sclang: not found{where} · install SuperCollider, or Settings (Ctrl+,)"
                " > engine > sclang · https://supercollider.github.io"
            )
            return False
        try:
            proc, log_path = sclang.launch(
                found, self.state_dir, self.audio_device, self.audio_input
            )
        except OSError as exc:
            self._log(f"sclang: cannot start {found}: {exc}")
            return False
        sclang.Running(proc.pid, str(log_path)).save(self.state_dir)
        self._sclang_proc = proc
        device = f" on {self.audio_device}" if self.audio_device else ""
        if self.audio_input and self.audio_input != self.audio_device:
            device += f", input {self.audio_input}"
        self._log(f"sclang: starting SuperCollider{device} ({found})")
        self._status("starting")
        self._tail(log_path, from_end=False, source="sclang")
        ready = sclang.wait_ready(
            log_path, proc, CONNECT_TIMEOUT_BOOT, self._stop.is_set, self._log
        )
        if ready:
            self._log("sclang: SuperCollider ready")
        return ready

    def _end_sclang(self) -> None:
        """End the SuperCollider that JamCoder started (none that someone
        else started: only the one in sclang.json)."""
        running = sclang.Running.load(self.state_dir)
        if running is None:
            return
        if sclang.is_sclang(running.pid):
            sclang.quit_server()
            end_process(running.pid, self._sclang_proc, grace=1.5)
        sclang.Running.remove(self.state_dir)
        self._sclang_proc = None

    def _reconnect(self) -> bool:
        """After a dropped connection: retry while Renardo is alive."""
        while not self._stop.is_set():
            if self._hello(self.port, self.token):
                return True
            if self._proc is not None:
                self._proc.poll()  # reap it, or it stays a zombie
            if self.pid is None or not is_alive(self.pid):
                return False
            time.sleep(RETRY_SECONDS)
        return False

    # --- Renardo's own output -----------------------------------------------------

    def _tail(self, path: Path, from_end: bool, source: str = "renardo") -> None:
        """Follow a log (Renardo's, sclang's). One tail per source: the one
        before is told to end."""
        if source in self._tails:
            self._tails[source].set()
        self._tails[source] = stop = threading.Event()
        threading.Thread(
            target=self._tail_loop,
            args=(path, from_end, stop, source),
            name=f"{source}-log",
            daemon=True,
        ).start()

    def _tail_loop(
        self, path: Path, from_end: bool, stop: threading.Event, source: str = "renardo"
    ) -> None:
        try:
            with open(path, "rb") as f:
                if from_end:
                    f.seek(0, 2)
                rest = b""
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        if stop.is_set() or self._stop.is_set():
                            return
                        if f.tell() > LOG_LIMIT and cut_log(path, LOG_LIMIT):
                            self._log(f"{source}: log cut, the earlier part is in {path.name}.1")
                        if os.fstat(f.fileno()).st_size < f.tell():
                            f.seek(0)  # the file was cut: start over, not in the middle
                            rest = b""
                        time.sleep(TAIL_SECONDS)
                        continue
                    # zero bytes: a Renardo of an older IDE writes on after a cut
                    chunk = chunk.replace(b"\0", b"")
                    *lines, rest = (rest + chunk).split(b"\n")
                    if lines:  # one event per burst, not per line
                        text = b"\n".join(lines).decode("utf-8", errors="replace")
                        self.post("log", {"level": "normal", "text": text, "source": source})
        except OSError as exc:
            self._log(f"{source}: log unreadable: {exc}")

    # --- agent callbacks (reader thread) ---------------------------------------

    def _on_event(self, name: str, payload: dict[str, Any]) -> None:
        self.post(name, payload)

    def _on_close(self) -> None:
        self._lost.set()

    # --- commands ---------------------------------------------------------------------

    def execute(
        self,
        code: str,
        first_line: int = 1,
        quantize: str = "now",
        on_done: Callable[[ExecResult], None] | None = None,
    ) -> int | None:
        def reply(message: dict[str, Any]) -> None:
            if on_done is not None:
                self.post("call", {"fn": on_done, "arg": exec_result(message)})

        return self._client.request("exec", reply, code=code, quantize=quantize)

    def cancel(self, run: int) -> None:
        self._client.request("cancel_exec", self._report, exec=run)

    def stop_all(self) -> None:
        self._client.request("stop_all", self._report)

    def panic(self) -> None:
        self._client.request("panic", self._report)

    def fetch(self, kind: str, on_done) -> None:
        def reply(message: dict[str, Any]) -> None:
            data = message.get(kind) or {}
            if kind == "scales":
                self.language.scales = data
            self.post("call", {"fn": on_done, "arg": data})

        self._client.request(f"list_{kind}", reply)

    def inspect(self, code: str, on_done) -> None:
        def reply(message: dict[str, Any]) -> None:
            if message.get("ok"):
                result = {
                    k: message[k] for k in ("kind", "values", "length", "dur") if k in message
                }
            else:
                error = message.get("error") or {}
                result = {"error": f"{error.get('type')}: {error.get('message')}"}
            self.post("call", {"fn": on_done, "arg": result})

        self._client.request("inspect", reply, code=code)

    def play_sample(self, char: str, index: int, pack: int = 0) -> None:
        self._client.request("play_sample", self._report, char=char, index=index, pack=pack)

    def play_file(self, path: str, pos: float = 0.0, sus: float = 8.0, tempo: float = 0.0,
                  stretch: bool = False, on_start=None, back: bool = False) -> None:  # fmt: skip
        def reply(message: dict[str, Any]) -> None:
            self._report(message)
            if on_start is not None and message.get("ok") and message.get("at"):
                self.post("call", {"fn": on_start, "arg": float(message["at"])})

        self._client.request("play_file", reply, path=path, pos=pos, sus=sus, tempo=tempo,
                             stretch=stretch, back=back)  # fmt: skip

    def find_sample(self, name: str, on_done) -> None:
        def reply(message: dict[str, Any]) -> None:
            self.post("call", {"fn": on_done, "arg": str(message.get("path") or "")})

        self._client.request("find_sample", reply, name=name)

    def play_synth(self, synth: str, args: dict | None = None) -> None:
        self._client.request("play_synth", self._report, synth=synth, args=args or {})

    def stop_preview(self) -> None:
        self._client.request("stop_preview", self._report)

    def player_action(self, player: str, action: str) -> None:
        self._client.request("player_action", self._report, player=player, action=action)

    def set_attr(self, player: str, attr: str, value: float) -> None:
        self._client.request("set_attr", self._report, player=player, attr=attr, value=value)

    def player_values(self, player: str, attrs: list[str], on_done) -> None:
        def reply(message: dict[str, Any]) -> None:  # an error (not playing): nothing
            values = message.get("values") if message.get("ok") else None
            self.post("call", {"fn": on_done, "arg": dict(values or {})})

        self._client.request("player_values", reply, player=player, attrs=list(attrs))

    def set_value(self, target: str, value: float) -> None:
        self._client.request("set_value", self._report, target=target, value=value)

    def controller_learn(self, on_done=None, device=None) -> None:
        named = {"device": device} if device else {}
        if on_done is None:
            self._client.request("controller_learn", cancel=True, **named)
            return

        def reply(message: dict[str, Any]) -> None:
            if (message.get("error") or {}).get("type") == "Cancelled":
                return
            found = {"kind": message.get("kind"), "number": message.get("number")}
            if message.get("control"):
                found["control"] = str(message["control"])
            self.post("call", {"fn": on_done, "arg": found if message.get("ok") else None})

        self._client.request("controller_learn", reply, **named)

    def _report(self, reply: dict[str, Any], prefix: str = "renardo") -> None:
        """Log a failed request. A drag sends many: the same text only now and then."""
        error = reply.get("error") or {}
        if reply.get("ok") or error.get("type") == "Disconnected":
            return
        text = f"{prefix}: {error.get('type')}: {error.get('message')}"
        last, at = self._reported
        now = time.monotonic()
        if text != last or now - at > REPORT_AGAIN_SECONDS:
            self._reported = (text, now)
            self._log(text)

    def _report_controller(self, reply: dict[str, Any]) -> None:
        self._report(reply, "controller")

    def controller_control(self, kind: str, strip: int, value: float, device=None) -> None:
        named = {"device": device} if device else {}
        self._client.request(
            "controller_control",
            self._report_controller,
            kind=kind,
            strip=strip,
            value=value,
            **named,
        )

    def controller_button(self, button: str, pressed: bool = True, device=None) -> None:
        named = {"device": device} if device else {}
        self._client.request(
            "controller_button", self._report_controller, button=button, pressed=pressed, **named
        )

    def mixer_columns(self, columns: list[str], members: dict | None = None) -> None:
        named = {"members": {k: list(v) for k, v in members.items()}} if members else {}
        self._client.request("mixer_columns", self._report, columns=columns, **named)

    def device_steps(self, launcher: str, mixer: str) -> None:
        self._client.request("device_steps", self._report, launcher=launcher, mixer=mixer)

    def master_source(self, code: str) -> None:
        self._client.request("master_source", self._report, code=code)

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        self._client.request(
            "instrument_page", self._report, player=player, values=values, mode=mode, page=page
        )

    def mixer_input(self, strip: int, kind: str, value: float | None = None) -> None:
        self._client.request("mixer_input", self._report, strip=strip, kind=kind, value=value)

    def launcher(self, columns: list[str], lights: list[list], device=None, members=None,
                 buttons=None, dim=None) -> None:  # fmt: skip
        named = {"device": device} if device else {}
        if buttons:
            named["buttons"] = buttons
        if dim:
            named["dim"] = dim
        if members:
            named["members"] = {k: list(v) for k, v in members.items()}
        self._client.request("launcher", self._report, columns=columns, lights=lights, **named)
