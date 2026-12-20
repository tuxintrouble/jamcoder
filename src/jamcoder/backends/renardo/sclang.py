"""SuperCollider started by JamCoder itself, before Renardo (no Tk).

Renardo's `--boot` looks for sclang in one place on Windows only
(`C:\\Program Files\\SuperCollider*`), reads its output through a pipe it
stops reading after the boot (sclang can hang once it is full), and sets no
audio device. Here sclang runs like Renardo itself:
- found on PATH, in the usual folders or where the settings say;
- in daemon mode (`-D`, no input), its output in a log file, in its own
  session: it survives an IDE crash, the next IDE uses it again;
- with a start file of ours: the audio device, then `Renardo.start;`, then a
  line we wait for once the server runs.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ... import audio_system

READY = "jamcoder: SuperCollider ready"
NO_CLASSES = "Renardo's SuperCollider classes are missing: run  renardo -c -N  once"
# what sclang says when something is wrong, and what we tell instead
NO_AUDIO = "found no sound server: Help > Check setup says more (audio)"
# macOS, when the input is in use (SuperCollider's SC_CoreAudio.cpp)
TWO_RATES = (
    "input and output have different sample rates: set both the same in macOS's"
    " Audio MIDI Setup, or choose another audio input (settings, Audio)"
)
EXITED = "Server 'localhost' exited with exit code"
PROBLEMS = {
    "jack server is not running or cannot be started": NO_AUDIO,
    "ERROR: Input sample rate is": TWO_RATES,
    "Class not defined": NO_CLASSES,
    EXITED: "scsynth ended: is the audio device free?",
    "server failed to start": "scsynth did not start: is the audio device free?",
    "Exception in World_OpenUDP": "port 57110 is taken: another SuperCollider?",
}
SCSYNTH_PORT = 57110
# OSC "/quit" without arguments
QUIT = b"/quit\x00\x00\x00,\x00\x00\x00"


def places() -> list[str]:
    """Where SuperCollider is usually installed, for this system."""
    if sys.platform == "win32":
        roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)")]
        roots += [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
        found = []
        for root in filter(None, roots):
            found += sorted(glob.glob(os.path.join(root, "SuperCollider*", "sclang.exe")))[::-1]
        return found
    if sys.platform == "darwin":
        app = "SuperCollider.app/Contents/MacOS/sclang"
        return [f"/Applications/{app}", os.path.expanduser(f"~/Applications/{app}")]
    return ["/usr/bin/sclang", "/usr/local/bin/sclang"]


def find_sclang(wanted: str = "") -> str | None:
    """The sclang to start: the one in the settings, else on PATH, else in
    the usual places."""
    wanted = os.path.expanduser(wanted.strip().strip('"'))
    if wanted:
        return wanted if os.path.isfile(wanted) else None
    on_path = shutil.which("sclang")
    if on_path:
        return on_path
    return next((p for p in places() if os.path.isfile(p)), None)


def sc_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def start_code(device: str = "", input_device: str = "") -> str:
    """The start file: device, Renardo's server, a line once it runs.
    `device` is the output, and the input too unless `input_device` names
    another."""
    lines = ["// written by JamCoder at each start of SuperCollider"]
    device, input_device = device.strip(), input_device.strip()
    if input_device and input_device != device:
        if device:
            lines.append(f"Server.default.options.outDevice = {sc_string(device)};")
        lines.append(f"Server.default.options.inDevice = {sc_string(input_device)};")
    elif device:
        # an output only (headphones on a Mac) set as both would be looked for
        # as an input too: then only the output, the input stays the system's
        name = sc_string(device)
        lines.append(
            f"{{ if(ServerOptions.inDevices.includesEqual({name}))"
            f" {{ Server.default.options.device = {name} }}"
            f" {{ Server.default.options.outDevice = {name} }} }}"
            f".try {{ Server.default.options.device = {name} }};"
        )
    lines += [
        "Renardo.start;",
        f"Server.default.doWhenBooted({{ {sc_string(READY)}.postln }});",
    ]
    return "\n".join(lines) + "\n"


# Asks SuperCollider for its audio devices, then quits. On Linux (JACK) the
# primitive fails: caught, so sclang still reaches its exit.
DEVICES_CODE = """{
    ServerOptions.outDevices.do { |d| ("jamcoder: out " ++ d).postln };
    ServerOptions.inDevices.do { |d| ("jamcoder: in " ++ d).postln };
}.try { |error| "jamcoder: no device list".postln };
"jamcoder: devices end".postln;
0.exit;
"""


@dataclass
class Devices:
    """What SuperCollider lists; `listed` False: it has no list (JACK)."""

    outputs: list[str]
    inputs: list[str]
    listed: bool = True

    def names(self) -> list[str]:
        """Outputs first, then inputs that are only inputs."""
        return self.outputs + [d for d in self.inputs if d not in self.outputs]


def parse_devices(text: str) -> Devices | None:
    """The answer to DEVICES_CODE; None if it did not come to its end."""
    outputs, inputs, listed, ended = [], [], True, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("jamcoder: out "):
            outputs.append(line[len("jamcoder: out ") :])
        elif line.startswith("jamcoder: in "):
            inputs.append(line[len("jamcoder: in ") :])
        elif line == "jamcoder: no device list":
            listed = False
        elif line == "jamcoder: devices end":
            ended = True
    return Devices(outputs, inputs, listed) if ended else None


def print_devices(say: Callable[[str], None] = print) -> int:
    """`jamcoder --audio-devices`: what SuperCollider lists; 0 if it answered."""
    found = find_sclang()
    if not found:
        say("sclang: not found")
        return 1
    devices = list_devices(found)
    if devices is None:
        say(f"{found}: no answer")
        return 1
    if not devices.listed:
        say("no list: JACK connects the audio (e.g. in qpwgraph)")
    for name in devices.outputs:
        say(f"out  {name}")
    for name in devices.inputs:
        say(f"in   {name}")
    return 0


def list_devices(sclang: str, timeout: float = 60) -> Devices | None:
    """Run sclang once to ask for the audio devices (a few seconds: it
    compiles its classes first). None if it does not answer."""
    with tempfile.TemporaryDirectory() as folder:
        scd = Path(folder) / "devices.scd"
        scd.write_text(DEVICES_CODE, encoding="utf-8")
        try:
            done = subprocess.run(
                [sclang, str(scd)], capture_output=True, text=True, errors="replace",
                timeout=timeout, env=build_env(), stdin=subprocess.DEVNULL,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            return None
    return parse_devices(done.stdout)


def build_env(base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    # sclang is built with Qt: without a display it would not start
    if sys.platform.startswith("linux") and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    return env


@dataclass
class Running:
    """The sclang this IDE (or an earlier one) started; in sclang.json."""

    pid: int
    log: str

    @staticmethod
    def path(state_dir: Path) -> Path:
        return Path(state_dir) / "sclang.json"

    def save(self, state_dir: Path) -> None:
        Path(state_dir).mkdir(parents=True, exist_ok=True)
        self.path(state_dir).write_text(json.dumps({"pid": self.pid, "log": self.log}))

    @classmethod
    def load(cls, state_dir: Path) -> Running | None:
        try:
            data = json.loads(cls.path(state_dir).read_text())
            return cls(int(data["pid"]), str(data["log"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @classmethod
    def remove(cls, state_dir: Path) -> None:
        try:
            cls.path(state_dir).unlink()
        except OSError:
            pass


def launch(
    sclang: str, state_dir: Path, device: str = "", input_device: str = "", libraries: str = ""
) -> tuple[subprocess.Popen, Path]:
    """Start sclang with our start file; its output goes to sclang.log
    (the last run's stays as sclang.log.1). `libraries`: a folder to look
    for libraries first (audio_system.Audio.folder). Raises OSError."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    scd = state_dir / "start_sclang.scd"
    scd.write_text(start_code(device, input_device), encoding="utf-8")
    log_path = state_dir / "sclang.log"
    try:
        os.replace(log_path, log_path.with_name("sclang.log.1"))
    except OSError:
        pass
    extra: dict = {}
    if os.name == "posix":
        extra["start_new_session"] = True
    else:
        extra["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # no Ctrl+C from the IDE
    with open(log_path, "ab") as log:
        proc = subprocess.Popen(
            [sclang, "-D", str(scd)],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=audio_system.in_front(libraries, build_env()),
            cwd=str(state_dir),
            **extra,
        )
    return proc, log_path


class LogFilter:
    """What of sclang's log is worth the log panel. Not the agent's questions
    to the server (between the markers of jamcoder_agent.protocol), the
    "Loading SynthDef from" of every file Renardo loads, nor Renardo's own
    known trouble: the error of a .scd with a merge conflict (the agent
    mends the file) and a deprecation warning. The file keeps all."""

    LOADING = "Loading SynthDef from "
    DEPRECATED = "is deprecated and will be removed"
    DEFINITION = "The definition of '"
    ERROR_START = "ERROR: syntax error"
    ERROR_END = "ERROR: Command line parse failed"
    CONFLICT = "<<<<<<<"
    MOST_HIDDEN = 8  # a question is 2 lines: a lost marker hides no more
    MOST_HELD = 16  # an error longer than this is shown as it is

    def __init__(self) -> None:
        self.hiding = -1  # lines hidden since the opening marker; -1: none open
        self.held: list[str] | None = None  # a syntax error, until its end

    def lines(self, text: str) -> str:
        out: list[str] = []
        for line in text.split("\n"):
            out += self._feed(line)
        return "\n".join(out)

    def _feed(self, line: str) -> list[str]:
        from jamcoder_agent.protocol import PROBE_LOUD, PROBE_QUIET

        if PROBE_QUIET in line:
            self.hiding = 0
            return []
        if self.hiding >= 0:
            if PROBE_LOUD in line:
                self.hiding = -1
                return []
            self.hiding += 1
            if self.hiding <= self.MOST_HIDDEN:
                return []
            self.hiding = -1
        if PROBE_LOUD in line or line.startswith(self.LOADING) or self.DEPRECATED in line:
            return []
        if line.startswith(self.DEFINITION) and "is to be found here" in line:
            return []  # the deprecation's second line
        if self.held is None and line.startswith(self.ERROR_START):
            self.held = [line]
            return []
        if self.held is not None:
            self.held.append(line)
            if line.startswith(self.ERROR_END) or len(self.held) > self.MOST_HELD:
                held, self.held = self.held, None
                renardos = line.startswith(self.ERROR_END) and any(self.CONFLICT in h for h in held)
                return [] if renardos else held
            return []
        return [line]


def problem(line: str) -> str | None:
    """What to tell about a line of sclang's output, if it is a known problem."""
    return next((said for key, said in PROBLEMS.items() if key in line), None)


def wait_ready(
    log_path: Path,
    proc: subprocess.Popen,
    timeout: float,
    stop: Callable[[], bool],
    say: Callable[[str], None],
) -> bool:
    """Wait for our ready line in the log. Known problems are told once;
    False if sclang ended, stop() is true or the time ran out."""
    deadline = time.monotonic() + timeout
    told: set[str] = set()
    seen = 0
    while time.monotonic() < deadline and not stop():
        try:
            text = Path(log_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for line in text[seen:].splitlines():
            said = problem(line)
            if EXITED in line and told & {NO_AUDIO, TWO_RATES}:
                continue  # why it ended is said already
            if said and said not in told:
                told.add(said)
                say(f"sclang: {said}")
        seen = max(seen, text.rfind("\n") + 1)
        if READY in text:
            return True
        if proc.poll() is not None:
            say(f"sclang: ended during start (code {proc.returncode}), see sclang.log")
            return False
        time.sleep(0.1)
    if not stop():
        say(f"sclang: SuperCollider not ready after {timeout:.0f} s, see sclang.log")
    return False


def quit_server(port: int = SCSYNTH_PORT) -> None:
    """Ask scsynth to end (it may outlive a killed sclang otherwise)."""
    import socket

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(QUIT, ("127.0.0.1", port))
    except OSError:
        pass


def is_sclang(pid: int) -> bool:
    """Is this pid (from an old sclang.json) still an sclang?"""
    try:
        import psutil

        return "sclang" in (psutil.Process(pid).name() or "")
    except Exception:
        return False
