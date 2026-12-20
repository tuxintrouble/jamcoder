"""Linux: whom SuperCollider plays to, and whether it will find them (no Tk).

scsynth knows JACK only. Either a JACK server runs, or PipeWire takes its
place, with a `libjack` of its own. Some systems (Ubuntu, Debian) install
that library beside the one of JACK, which the linker then loads: it tries to
start a JACK server on a card PipeWire holds, and scsynth ends. `pw-jack`
puts PipeWire's library in front; JamCoder does the same for the
SuperCollider it starts. Nothing is played or opened here: only sockets,
processes and libraries are looked at.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

LIBRARY = "libjack.so.0"
# where PipeWire keeps its libjack when it is not the system's
FOLDERS = (
    "/usr/lib/*/pipewire-0.3/jack",
    "/usr/lib64/pipewire-0.3/jack",
    "/usr/lib/pipewire-0.3/jack",
)
INSTALL = (
    "sudo apt install pipewire-jack (Arch: pacman -S pipewire-jack,"
    " Fedora: dnf install pipewire-jack-audio-connection-kit)"
)
START_JACK = "start JACK with the right card first (e.g. in QjackCtl), or use PipeWire"


@dataclass
class Audio:
    """What was found: `server` is jack, pipewire, pulse or "" (none)."""

    server: str
    ok: bool
    detail: str
    hint: str = ""
    folder: str = ""  # to put in front of the library path; "": as it is
    sure: bool = True  # False: it may work all the same (JACK starts itself)


# --- what runs ---------------------------------------------------------------------


def runtime_dir(environ: dict[str, str]) -> Path:
    return Path(environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")


def jack_runs() -> bool:
    """A JACK server of this user. jackdbus alone says nothing: it waits
    until it is told to start one, which then has its socket."""
    import psutil

    uid = os.getuid()
    names = set()
    for process in psutil.process_iter(["name", "uids"]):
        uids = process.info["uids"]
        if uids is not None and uids.real == uid:
            names.add(process.info["name"])
    if "jackd" in names:
        return True
    return "jackdbus" in names and bool(glob.glob(f"/dev/shm/jack_*_{uid}_0"))


def server(environ: dict[str, str]) -> str:
    """PipeWire before PulseAudio: it answers in Pulse's place too."""
    if jack_runs():
        return "jack"
    folder = runtime_dir(environ)
    if (Path(environ.get("PIPEWIRE_RUNTIME_DIR") or folder) / "pipewire-0").exists():
        return "pipewire"
    return "pulse" if (folder / "pulse" / "native").exists() else ""


# --- which library -----------------------------------------------------------------


def find_scsynth(sclang: str | None) -> str | None:
    """sclang starts the scsynth on PATH."""
    found = shutil.which("scsynth")
    if found is None and sclang:
        beside = Path(sclang).resolve().with_name("scsynth")
        found = str(beside) if beside.is_file() else None
    return found


def loaded_libjack(program: str, environ: dict[str, str]) -> str | None:
    """The libjack the linker would give `program`; "" if it wants none or
    has none, None if that cannot be told."""
    try:
        done = subprocess.run(
            ["ldd", program], env={**environ, "LC_ALL": "C"}, capture_output=True,
            text=True, errors="replace", timeout=5, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    match = re.search(rf"{re.escape(LIBRARY)} => (/\S+)", done.stdout)
    return match.group(1) if match else ""


def is_pipewires(library: str) -> bool:
    """By what is in it: on Arch PipeWire's has the usual name and place."""
    try:
        return b"libpipewire" in Path(library).read_bytes()
    except OSError:
        return False


def in_front(folder: str, environ: dict[str, str]) -> dict[str, str]:
    """The environment with `folder` first on the library path."""
    if not folder:
        return dict(environ)
    before = environ.get("LD_LIBRARY_PATH")
    return {**environ, "LD_LIBRARY_PATH": f"{folder}:{before}" if before else folder}


def pipewire_folder(program: str, environ: dict[str, str]) -> str:
    """The folder that gives `program` PipeWire's library, tried out with
    the linker (one for another processor does not count); "" if none."""
    for pattern in FOLDERS:
        for folder in sorted(glob.glob(pattern)):
            if is_pipewires(loaded_libjack(program, in_front(folder, environ)) or ""):
                return folder
    return ""


# --- the answer --------------------------------------------------------------------


def look(
    sclang: str | None,
    environ: dict[str, str] | None = None,
    runs: Callable[[dict[str, str]], str] = server,
) -> Audio | None:
    """None where there is nothing to say: no scsynth, one that is not built
    for JACK, or a system that does not tell."""
    environ = dict(os.environ if environ is None else environ)
    program = find_scsynth(sclang)
    if program is None:
        return None
    library = loaded_libjack(program, environ)
    if not library:
        return None
    running = runs(environ)
    pipewires = is_pipewires(library)
    if running == "jack" and not pipewires:
        return Audio("jack", True, "JACK")
    if running == "pipewire":
        if pipewires:
            return Audio("pipewire", True, "PipeWire")
        folder = pipewire_folder(program, environ)
        if folder:
            return Audio("pipewire", True, "PipeWire, with its own JACK library", folder=folder)
        return Audio("pipewire", False, "PipeWire runs, its JACK library is missing", INSTALL)
    if pipewires:
        hint = "start PipeWire: systemctl --user start pipewire wireplumber"
        return Audio(running, False, "PipeWire does not run", hint)
    said = "PulseAudio runs, but no JACK server" if running else "no JACK server runs"
    return Audio(running, False, said, START_JACK, sure=False)
