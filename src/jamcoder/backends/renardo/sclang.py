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
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

READY = "jamcoder: SuperCollider ready"
NO_CLASSES = "Renardo's SuperCollider classes are missing: run  renardo -c -N  once"
# what sclang says when something is wrong, and what we tell instead
PROBLEMS = {
    "Class not defined": NO_CLASSES,
    "Server 'localhost' exited with exit code": "scsynth ended: is the audio device free?",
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


def start_code(device: str = "") -> str:
    """The start file: device, Renardo's server, a line once it runs."""
    lines = ["// written by JamCoder at each start of SuperCollider"]
    if device.strip():
        lines.append(f"Server.default.options.device = {sc_string(device.strip())};")
    lines += [
        "Renardo.start;",
        f"Server.default.doWhenBooted({{ {sc_string(READY)}.postln }});",
    ]
    return "\n".join(lines) + "\n"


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


def launch(sclang: str, state_dir: Path, device: str = "") -> tuple[subprocess.Popen, Path]:
    """Start sclang with our start file; its output goes to sclang.log
    (the last run's stays as sclang.log.1). Raises OSError."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    scd = state_dir / "start_sclang.scd"
    scd.write_text(start_code(device), encoding="utf-8")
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
            env=build_env(),
            cwd=str(state_dir),
            **extra,
        )
    return proc, log_path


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
