"""What JamCoder needs around it to make sound, checked and, where it can,
put right: SuperCollider, the sound server (Linux), Renardo, Renardo's SuperCollider classes, the
sample pack, MIDI in Renardo's Python, sc3-plugins (no Tk).

`jamcoder --setup` runs it in a terminal (the install scripts end with it);
Help > Check setup shows the same list in a window. Renardo is never
imported here: what needs it runs in Renardo's own Python.
"""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .backends.renardo import sclang as sc
from .backends.renardo.places import find_renardo

RENARDO_VERSION = "0.9.13"
SAMPLE_PACK = "0_foxdot_default"
SC3_RELEASES = "https://github.com/supercollider/sc3-plugins/releases/download"
SC_DOWNLOADS = "https://supercollider.github.io/downloads"
# libraries of sc3-plugins whose files say they are there (BhobNoise has
# Gendy5 for radio, MdaUGens MdaPiano for piano)
SC3_MARKS = ("BhobNoise", "MdaUGens")
Say = Callable[[str], None]


def system() -> str:
    if os.name == "nt":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


@dataclass
class Places:
    """Where SuperCollider and Renardo keep their files, for one system."""

    kind: str
    home: Path
    environ: dict = field(default_factory=dict)

    @classmethod
    def here(cls) -> Places:
        return cls(system(), Path.home(), dict(os.environ))

    @property
    def sc_user(self) -> Path:
        """SuperCollider's user folder (Renardo writes start_renardo.scd here)."""
        if self.kind == "windows":
            return Path(self.environ.get("LOCALAPPDATA", self.home / "AppData" / "Local")) / (
                "SuperCollider"
            )
        if self.kind == "macos":
            return self.home / "Library" / "Application Support" / "SuperCollider"
        return self.home / ".local" / "share" / "SuperCollider"

    @property
    def extensions(self) -> Path:
        return self.sc_user / "Extensions"

    @property
    def renardo_config(self) -> Path:
        if self.kind == "windows":
            roaming = self.environ.get("APPDATA", self.home / "AppData" / "Roaming")
            return Path(roaming) / "renardo"
        if self.kind == "macos":
            return self.home / "Library" / "Application Support" / "renardo"
        return self.home / ".config" / "renardo"

    @property
    def samples(self) -> Path:
        return self.renardo_config / "samples" / SAMPLE_PACK

    def plugin_folders(self) -> list[Path]:
        """Where scsynth finds plugins: the user's extensions, the system's."""
        folders = [self.extensions]
        if self.kind == "linux":
            folders += [
                Path("/usr/lib/SuperCollider/plugins"),
                Path("/usr/local/lib/SuperCollider/plugins"),
                Path("/usr/share/SuperCollider/Extensions"),
            ]
        elif self.kind == "macos":
            folders.append(Path("/Library/Application Support/SuperCollider/Extensions"))
        return folders


@dataclass
class Check:
    """One line of the list: what, whether it is there, and what can be done."""

    key: str
    label: str
    ok: bool
    detail: str = ""
    fix: str = ""  # what the button does ("" : nothing JamCoder can do)
    hint: str = ""  # what to do by hand
    optional: bool = False


# --- finding things ---------------------------------------------------------------


def renardo_python(
    starter: str | None,
    kind: str | None = None,
    environ: dict[str, str] | None = None,
    home: Path | None = None,
) -> str | None:
    """The Python that runs Renardo, from its starter: the starter's first
    line (pipx and uv write it there), else its folder. On Windows the
    starter is an .exe: next to it (pip), or in the venv uv or pipx made."""
    if not starter:
        return None
    kind = kind or system()
    path = Path(starter).resolve()
    if kind == "windows":
        environ = os.environ if environ is None else environ
        home = home or Path(environ.get("USERPROFILE") or Path.home())
        appdata = Path(environ.get("APPDATA") or home / "AppData/Roaming")
        uv = environ.get("UV_TOOL_DIR")
        pipx = environ.get("PIPX_HOME")
        venvs = [
            Path(uv) if uv else appdata / "uv/tools",
            Path(pipx) / "venvs" if pipx else home / "pipx/venvs",
            home / ".local/pipx/venvs",
        ]
        for python in [path.parent / "python.exe"] + [
            venv / "renardo/Scripts/python.exe" for venv in venvs
        ]:
            if python.is_file():
                return str(python)
        return None
    try:
        with open(path, "rb") as f:
            first = f.readline().decode("utf-8", errors="replace").strip()
    except OSError:
        return None
    if first.startswith("#!"):
        command = first[2:].strip().split()
        if command and Path(command[0]).name != "env" and Path(command[0]).is_file():
            return command[0]
    python = path.parent / "python"
    return str(python) if python.is_file() else None


def sc_version(sclang: str | None) -> str | None:
    """'3.13.0' from `sclang -v`; None if it does not answer."""
    if not sclang:
        return None
    try:
        out = subprocess.run(
            [sclang, "-v"], capture_output=True, text=True, timeout=20, env=sc.build_env()
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"(\d+\.\d+\.\d+)", out)
    return found.group(1) if found else None


def has_modules(python: str | None, *modules: str) -> bool:
    if not python:
        return False
    try:
        code = "import " + ", ".join(modules)
        return subprocess.run([python, "-c", code], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def classes_written(places: Places) -> bool:
    """The three files Renardo's TUI writes (`is_renardo_sc_classes_initialized`)."""
    return (
        (places.extensions / "Renardo.sc").is_file()
        and (places.extensions / "StageLimiter.sc").is_file()
        and (places.sc_user / "start_renardo.scd").is_file()
    )


def sc3_plugins_found(places: Places) -> Path | None:
    """The file of a plugin library (not only its classes: scsynth needs it)."""
    for folder in places.plugin_folders():
        try:
            for mark in SC3_MARKS:
                for path in folder.rglob(f"{mark}*"):
                    if path.suffix in (".so", ".scx", ".dll"):
                        return path
        except OSError:
            continue
    return None


# --- the list -----------------------------------------------------------------------


def checks(places: Places | None = None, wanted_sclang: str = "") -> list[Check]:
    places = places or Places.here()
    kind = places.kind
    out = []
    sclang = sc.find_sclang(wanted_sclang)
    out.append(
        Check(
            "sclang", "SuperCollider", sclang is not None, sclang or "not found",
            fix={"windows": "install", "macos": "install"}.get(kind, "") if not sclang else "",
            hint=sclang_hint(kind),
        )
    )  # fmt: skip
    audio = audio_check(sclang, places) if kind == "linux" else None
    if audio is not None:
        out.append(audio)
    starter = find_renardo()
    python = renardo_python(starter, kind, places.environ, places.home)
    out.append(
        Check(
            "renardo", "Renardo", starter is not None, starter or "not found",
            fix="install" if starter is None and shutil.which("uv") else "",
            hint=f"uv tool install --python 3.12 renardo=={RENARDO_VERSION}"
            ' --with "mido[ports-rtmidi]"',
        )
    )  # fmt: skip
    written = classes_written(places)
    out.append(
        Check(
            "classes", "Renardo's SuperCollider classes", written,
            str(places.extensions / "Renardo.sc") if written else "not written",
            fix="write" if not written and starter else "", hint="renardo -c -N",
        )
    )  # fmt: skip
    samples = (places.samples / "downloaded_at.txt").is_file()
    out.append(
        Check(
            "samples", "samples", samples, str(places.samples) if samples else "not downloaded",
            fix="download" if not samples and python else "",
            hint="about 60 MB from collections.renardo.org",
        )
    )  # fmt: skip
    midi = has_modules(python, "mido", "rtmidi")
    out.append(
        Check(
            "mido", "MIDI in Renardo", midi,
            "mido and rtmidi" if midi else "mido or rtmidi missing",
            fix="add" if not midi and python else "",
            hint="controllers and keyboards need it", optional=True,
        )
    )  # fmt: skip
    plugins = sc3_plugins_found(places)
    out.append(
        Check(
            "sc3_plugins", "sc3-plugins", plugins is not None,
            str(plugins.parent) if plugins else "not found",
            fix="install" if plugins is None and sclang and kind != "linux" else "",
            hint=sc3_hint(kind), optional=True,
        )
    )  # fmt: skip
    from . import dx7, library

    voices = dx7.has_hexter(library.config_dir())
    out.append(
        Check(
            "dx7", "DX7 sounds for jc_fmsyn", voices,
            "hexter's 426" if voices else "not downloaded",
            fix="download" if not voices else "",
            hint="Yamaha's DX7, TX7, FB-01 factory sounds, from hexter's repository "
            "(the license notice comes along)", optional=True,
        )
    )  # fmt: skip
    return out


def audio_check(sclang: str | None, places: Places) -> Check | None:
    """Linux: does SuperCollider find JACK or PipeWire? Not needed for sure
    where JACK may start itself."""
    from . import audio_system

    try:
        audio = audio_system.look(sclang, places.environ)
    except Exception as exc:  # the rest of the list is worth showing
        return Check("audio", "audio", False, f"cannot check: {exc!r}", optional=True)
    if audio is None:
        return None
    return Check("audio", "audio", audio.ok, audio.detail, hint=audio.hint, optional=not audio.sure)


def sclang_hint(kind: str) -> str:
    return {
        "windows": "winget install -e --id SuperCollider.SuperCollider",
        "macos": "brew install --cask supercollider",
        "linux": "sudo apt install supercollider (Arch: pacman -S supercollider)",
    }[kind] + f" · {SC_DOWNLOADS}"


def sc3_hint(kind: str) -> str:
    if kind == "linux":
        return (
            "crush, bits, radio need them: sudo apt install sc3-plugins-server"
            " (Arch: pacman -S sc3-plugins)"
        )
    return "crush, bits, radio need them"


# --- putting things right -------------------------------------------------------------


QUIET_LIMIT = 180.0  # seconds without a line: the command is taken as stuck


def run(
    command: list[str], say: Say, env: dict | None = None, quiet_limit: float = QUIET_LIMIT
) -> bool:
    """Run a command, its output line by line to `say`. One that says
    nothing for `quiet_limit` seconds (a download that stalls) is ended."""
    say("$ " + " ".join(command))
    try:
        proc = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            errors="replace", env=env, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except OSError as exc:
        say(f"cannot run {command[0]}: {exc}")
        return False
    lines: queue.Queue[str | None] = queue.Queue()

    def read() -> None:
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=read, daemon=True).start()
    while True:
        try:
            line = lines.get(timeout=quiet_limit)
        except queue.Empty:
            proc.kill()
            say(f"nothing for {quiet_limit:.0f} s: stopped; try again later")
            return False
        if line is None:
            break
        if line.strip():
            say(line.rstrip())
    return proc.wait() == 0


SAMPLES_CODE = """
import functools, sys
import requests
# Renardo asks without a time limit: a connection that stalls would wait for
# ever and its own retries never come; 30 s each lets them do their work
requests.get = functools.partial(requests.get, timeout=30)
from renardo_gatherer import collections
class Say:  # Renardo tells each file: here every hundredth
    count = 0
    failed = 0
    def write_line(self, text):
        if text.startswith("Downloaded "):
            self.count += 1
            if self.count % 100:
                return
            text = f"{self.count} files"
        elif text.startswith("Failed to download"):
            self.failed += 1
        elif text.startswith(("Error downloading", "Retrying")):
            return
        print(text.strip(), flush=True)
said = Say()
collections.download_default_sample_pack(said)
print(f"{said.count} files", flush=True)
if said.failed:  # Renardo marks the pack done anyway: next time it tries again
    marker = collections.SAMPLES_DIR_PATH / collections.DEFAULT_SAMPLES_PACK_NAME
    (marker / "downloaded_at.txt").unlink(missing_ok=True)
    print(f"{said.failed} files missing: try again later", flush=True)
    sys.exit(1)
"""


def fix(key: str, say: Say, places: Places | None = None) -> bool:
    """Put one thing right; what happens goes to `say`. True if it went."""
    places = places or Places.here()
    kind = places.kind
    starter = find_renardo()
    python = renardo_python(starter, kind, places.environ, places.home)
    if key == "sclang":
        if kind == "windows":
            return run(["winget", "install", "-e", "--id", "SuperCollider.SuperCollider"], say)
        if kind == "macos" and shutil.which("brew"):
            return run(["brew", "install", "--cask", "supercollider"], say)
        say(sclang_hint(kind))
        return False
    if key == "renardo":
        uv = shutil.which("uv")
        if uv is None:
            say("uv is needed: https://docs.astral.sh/uv/")
            return False
        command = [uv, "tool", "install", "--python", "3.12", f"renardo=={RENARDO_VERSION}"]
        return run([*command, "--with", "mido[ports-rtmidi]"], say)
    if key == "classes" and starter:
        # Renardo writes into Extensions but does not make it: on a machine
        # where SuperCollider never ran, that folder is not there yet
        places.extensions.mkdir(parents=True, exist_ok=True)
        return run([starter, "-c", "-N"], say) and classes_written(places)
    if key == "samples" and python:
        return (
            run([python, "-u", "-c", SAMPLES_CODE], say)
            and (places.samples / "downloaded_at.txt").is_file()
        )
    if key == "mido" and python:
        packages = ["mido", "python-rtmidi"]
        uv = shutil.which("uv")
        if uv:
            return run([uv, "pip", "install", "--python", python, *packages], say)
        return run([python, "-m", "pip", "install", *packages], say)
    if key == "dx7":
        from . import dx7, library

        return dx7.get_hexter(library.config_dir(), say)
    if key == "sc3_plugins":
        version = sc_version(sc.find_sclang())
        if version is None:
            say("sc3-plugins: SuperCollider first")
            return False
        return install_sc3_plugins(version, kind, places.extensions, say)
    say(f"{key}: nothing JamCoder can do here")
    return False


def sc3_zip_name(version: str, kind: str) -> str:
    suffix = {"windows": "Windows-64bit", "macos": "macOS", "linux": "Linux-x64-24.04"}[kind]
    return f"sc3-plugins-{version}-{suffix}.zip"


def unpack_sc3_plugins(archive: Path, extensions: Path) -> Path:
    """The zip's SC3plugins folder into the extensions (whatever lies above
    it in the zip); returns where it went."""
    target = extensions / "SC3plugins"
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
        for member in z.namelist():  # nothing outside the folder
            if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                raise ValueError(f"unsafe path in the zip: {member}")
        z.extractall(tmp)
        found = next(Path(tmp).rglob("SC3plugins"), None)
        source = found if found is not None and found.is_dir() else Path(tmp)
        if target.exists():
            shutil.rmtree(target)
        extensions.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target)
    return target


def install_sc3_plugins(version: str, kind: str, extensions: Path, say: Say) -> bool:
    name = sc3_zip_name(version, kind)
    url = f"{SC3_RELEASES}/Version-{version}/{name}"
    say(f"downloading {url}")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / name
            urllib.request.urlretrieve(url, archive)  # noqa: S310 - a fixed https URL
            target = unpack_sc3_plugins(archive, extensions)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        say(f"sc3-plugins: {exc}")
        return False
    say(f"sc3-plugins in {target}; restart the engine to use them")
    return True


# --- in a terminal ------------------------------------------------------------------


def report(found: list[Check]) -> list[str]:
    lines = []
    for check in found:
        mark = "ok" if check.ok else ("--" if check.optional else "!!")
        lines.append(f"{mark}  {check.label}: {check.detail}")
        if not check.ok and check.hint:
            lines.append(f"    {check.hint}")
    return lines


ORDER = ("sclang", "audio", "renardo", "classes", "samples", "mido", "sc3_plugins", "dx7")


def main(put_right: bool = True, say: Say | None = None) -> int:
    """`jamcoder --setup`: show the list, put right what can be, one after
    the other (Renardo first lets its classes be written); 0 if all that is
    needed is there."""
    say = say or (lambda text: print(text, flush=True))
    found = checks()
    for line in report(found):
        say(line)
    tried: set[str] = set()
    while put_right:
        todo = [c for c in found if not c.ok and c.fix and c.key not in tried]
        if not todo:
            break
        check = min(todo, key=lambda c: ORDER.index(c.key))
        tried.add(check.key)
        say(f"\n{check.label}: {check.fix}")
        fix(check.key, lambda text: say("  " + text))
        found = checks()
    if tried:
        say("")
        for line in report(found):
            say(line)
    return 0 if all(c.ok or c.optional for c in found) else 1
