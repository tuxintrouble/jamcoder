"""Install JamCoder from this folder, on Linux, macOS and Windows. The folder
is a checkout or the unpacked zip file (scripts/make_release.py), where
install.sh, install.command and install.bat start this script.

    python3 scripts/install.py            # Linux, macOS
    py scripts\\install.py                 # Windows
    python3 scripts/install.py --check    # only look, change nothing
    python3 scripts/install.py --remove   # take the starter out again

It makes a virtual environment in .venv, installs JamCoder there with what
shared sessions, pictures and banner fonts need, looks for Renardo and
SuperCollider, and puts a starter where the system looks for programs.
Standard library only: it runs before anything is installed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 11)
EXTRAS = ("collab", "images", "banners", "camera")  # each is optional: JamCoder runs without


def system() -> str:
    """ "windows", "macos" or "linux" (everything else counts as Linux)."""
    if os.name == "nt":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def venv_python(project: Path, kind: str, windowed: bool = False) -> Path:
    """The Python of the project's venv; `windowed`: the one without a console."""
    if kind == "windows":
        return project / ".venv" / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return project / ".venv" / "bin" / "python"


def pip_command(python: Path, project: Path, extras: tuple[str, ...]) -> list[str]:
    target = str(project) + (f"[{','.join(extras)}]" if extras else "")
    return [str(python), "-m", "pip", "install", "--editable", target]


def start_menu(home: Path, appdata: str = "") -> Path:
    roaming = type(home)(appdata) if appdata else home / "AppData" / "Roaming"
    return roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _quoted(path) -> str:
    """A path in single quotes for PowerShell."""
    return "'" + str(path).replace("'", "''") + "'"


def starter(kind: str, project: Path, home: Path, appdata: str = "") -> tuple[Path, str] | None:
    """Where the starter goes and what is in it. Linux has install_desktop.py.
    Windows: a shortcut (the start menu shows nothing else), made by the
    PowerShell script returned here."""
    if kind == "windows":
        link = start_menu(home, appdata) / "JamCoder.lnk"
        python = venv_python(project, kind, windowed=True)
        icon = project / "src" / "jamcoder" / "assets" / "icon.ico"
        script = (
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut("
            f"{_quoted(link)}); $s.TargetPath = {_quoted(python)}; "
            f"$s.Arguments = '-m jamcoder'; $s.WorkingDirectory = {_quoted(project)}; "
            f"$s.IconLocation = {_quoted(icon)}; $s.Description = 'JamCoder'; $s.Save()"
        )
        return link, script
    if kind == "macos":
        python = venv_python(project, kind)
        text = f'#!/bin/sh\ncd "{project}"\nexec "{python}" -m jamcoder "$@"\n'
        return home / "Applications" / "JamCoder.command", text
    return None


def problems(version: tuple[int, int], has_tk: bool, has_venv: bool, kind: str) -> list[str]:
    """What stops the installation, each with what to do about it."""
    found = []
    if version < MIN_PYTHON:
        need = ".".join(map(str, MIN_PYTHON))
        found.append(f"Python {version[0]}.{version[1]} is too old: JamCoder needs {need} or newer")
    hint = {
        "linux": "install it, e.g. sudo apt install python3-tk python3-venv",
        "macos": "install Python from python.org, or: brew install python-tk",
        "windows": "run the Python installer again and tick 'tcl/tk and IDLE'",
    }[kind]
    if not has_tk:
        found.append(f"tkinter is missing: {hint}")
    if not has_venv:
        found.append(f"the venv module is missing: {hint}")
    return found


FFMPEG_HINT = {
    "windows": "winget install ffmpeg",
    "macos": "brew install ffmpeg",
    "linux": "e.g. sudo apt install ffmpeg",
}


def advice(
    renardo: str | None, sclang: str | None, ffmpeg: str = "", kind: str = "linux"
) -> list[str]:
    """What is not needed to install, but to make sound (and to record it)."""
    lines = []
    if ffmpeg is None:
        lines.append(
            f"ffmpeg not found ({FFMPEG_HINT[kind]}): recordings stay WAV, no video;"
            " the rest works without it"
        )
    if renardo is None:
        lines.append("Renardo not found: https://renardo.org explains how to install it")
        lines.append("installed already? JamCoder's settings (engine > Renardo) take where it is")
    if sclang is None:
        lines.append("SuperCollider (sclang) not found: https://supercollider.github.io/downloads")
    if renardo is None or sclang is None:
        lines.append("until then JamCoder runs with --offline")
    return lines


def find_ffmpeg(kind: str) -> str | None:
    """On the PATH, or where winget, scoop, Homebrew … put it (src/.../programs.py)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "jamcoder_programs", PROJECT / "src" / "jamcoder" / "programs.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.find_ffmpeg(kind)


def find_renardo(kind: str) -> str | None:
    """On the PATH, or where pipx, pip or uv usually put it (src/.../places.py)."""
    import importlib.util

    places = PROJECT / "src" / "jamcoder" / "backends" / "renardo" / "places.py"
    spec = importlib.util.spec_from_file_location("jamcoder_places", places)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.find_renardo(kind == "windows")


def _has(module: str) -> bool:
    try:
        __import__(module)
    except ImportError:
        return False
    return True


def _run(command: list[str]) -> bool:
    print("  " + " ".join(command))
    return subprocess.run(command, check=False).returncode == 0


def install_packages(python: Path, project: Path) -> None:
    """JamCoder with all extras; if one of them cannot be built here, each
    alone, so the rest still comes."""
    if _run(pip_command(python, project, EXTRAS)):
        return
    print("not everything could be installed, trying the parts one by one")
    if not _run(pip_command(python, project, ())):
        sys.exit("JamCoder itself could not be installed (see above)")
    for extra in EXTRAS:
        if not _run(pip_command(python, project, (extra,))):
            print(f"left out: {extra} (JamCoder runs without it)")


def install_starter(kind: str, python: Path) -> None:
    if kind == "linux":
        _run([str(python), str(PROJECT / "scripts" / "install_desktop.py")])
        return
    path, text = starter(kind, PROJECT, Path.home(), os.environ.get("APPDATA", ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "windows":
        old = path.with_suffix(".cmd")  # earlier versions: never shown in the start menu
        old.unlink(missing_ok=True)
        if not _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", text]):
            print("no start menu entry: the shortcut could not be made (see above)")
            return
        print(f"wrote {path}")
        return
    path.write_text(text, encoding="utf-8", newline="")
    if kind == "macos":
        path.chmod(0o755)
    print(f"wrote {path}")


def remove_starter(kind: str, python: Path) -> None:
    if kind == "linux":
        _run([str(python), str(PROJECT / "scripts" / "install_desktop.py"), "--remove"])
        return
    path, _ = starter(kind, PROJECT, Path.home(), os.environ.get("APPDATA", ""))
    path.unlink(missing_ok=True)
    path.with_suffix(".cmd").unlink(missing_ok=True)  # from earlier versions
    print(f"removed {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="only look, change nothing")
    parser.add_argument("--remove", action="store_true", help="take the starter out again")
    parser.add_argument("--no-starter", action="store_true", help="no start menu entry")
    args = parser.parse_args()
    kind = system()
    python = venv_python(PROJECT, kind)
    if args.remove:
        remove_starter(kind, python if python.exists() else Path(sys.executable))
        return
    found = problems(sys.version_info[:2], _has("tkinter"), _has("venv"), kind)
    notes = advice(find_renardo(kind), shutil.which("sclang"), find_ffmpeg(kind), kind)
    for line in found + notes:
        print(line)
    if found:
        sys.exit(1)
    if args.check:
        print(f"ready to install into {PROJECT / '.venv'}")
        return
    if not python.exists():
        print(f"creating {PROJECT / '.venv'}")
        if not _run([sys.executable, "-m", "venv", str(PROJECT / ".venv")]):
            sys.exit("the virtual environment could not be created (see above)")
    install_packages(python, PROJECT)
    if not args.no_starter:
        install_starter(kind, python)
    print("\ndone. Start JamCoder from the start menu, or:")
    offline = any("--offline" in line for line in notes)
    print(f"  {python} -m jamcoder" + (" --offline" if offline else ""))


if __name__ == "__main__":
    main()
