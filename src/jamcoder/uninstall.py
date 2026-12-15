"""`jamcoder --uninstall`: take out what the one-command install put in.

Without `--all` that is the start menu entry, JamCoder and (asked) the
Renardo uv installed. `--all` also offers JamCoder's settings, Renardo's
settings with its samples, Renardo's SuperCollider classes and the
sc3-plugins JamCoder unpacked; each one asked on its own. Never touched:
SuperCollider itself, your sets and the JamCoder sample pack in your music
folder (your own recordings and bounces)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, starter
from .backends.renardo.places import find_renardo
from .setup_check import Places, renardo_python

Say = Callable[[str], None]
Ask = Callable[[str], bool]

SUPERCOLLIDER = {
    "windows": "winget uninstall SuperCollider.SuperCollider",
    "macos": "brew uninstall --cask supercollider",
    "linux": "your package manager, e.g. sudo apt remove supercollider sc3-plugins-server",
}


@dataclass
class Part:
    """One thing to take out: files and folders, or a uv tool."""

    key: str
    label: str
    files: list[Path] = field(default_factory=list)
    tool: str = ""  # `uv tool uninstall <tool>`
    asked: bool = True  # False: goes without a question


def find_uv(environ: dict | None = None) -> str | None:
    environ = os.environ if environ is None else environ
    found = shutil.which("uv")
    if found:
        return found
    home = Path(environ.get("USERPROFILE") or environ.get("HOME") or Path.home())
    for name in ("uv", "uv.exe"):
        candidate = home / ".local/bin" / name
        if candidate.is_file():
            return str(candidate)
    return None


def tool_dir(uv: str | None) -> Path | None:
    """Where uv keeps its tools' venvs (`uv tool dir`)."""
    if not uv:
        return None
    try:
        done = subprocess.run([uv, "tool", "dir"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout.strip()
    return Path(text) if done.returncode == 0 and text else None


def inside(path: Path | str | None, folder: Path | None) -> bool:
    if not path or not folder:
        return False
    try:  # no resolve(): a venv's python is a link to uv's own Python
        Path(os.path.abspath(path)).relative_to(os.path.abspath(folder))
        return True
    except ValueError:
        return False


def size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def megabytes(n: int) -> str:
    return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{n / 1e3:.0f} kB"


def parts(
    places: Places,
    everything: bool,
    tools: Path | None,
    prefix: Path,
    renardo: str | None,
    user_dirs: list[Path],
) -> list[Part]:
    """What there is to take out, in the order it goes (JamCoder last)."""
    out = [
        Part(
            "starter",
            "start menu entry",
            [starter.where(places.kind, places.home, places.environ)],
            asked=False,
        )
    ]
    if everything:
        out.append(Part("settings", "JamCoder's settings, backups and cache", user_dirs))
        out.append(
            Part(
                "renardo_config",
                "Renardo's settings and samples (also those of packs you added there)",
                [places.renardo_config],
            )
        )
        out.append(
            Part(
                "classes",
                "Renardo's SuperCollider classes",
                [
                    places.extensions / "Renardo.sc",
                    places.extensions / "StageLimiter.sc",
                    places.sc_user / "start_renardo.scd",
                ],
            )
        )
        out.append(Part("sc3", "sc3-plugins JamCoder unpacked", [places.extensions / "SC3plugins"]))
    if inside(renardo, tools):
        out.append(Part("renardo", "Renardo (installed with uv)", tool="renardo"))
    if inside(prefix, tools):
        out.append(Part("jamcoder", "JamCoder", tool="jamcoder", asked=False))
    return out


def there(part: Part) -> list[Path]:
    return [p for p in part.files if p.exists()]


def remove_files(found: list[Path], say: Say) -> bool:
    ok = True
    for path in found:
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            say(f"  removed {path}")
        except OSError as error:
            say(f"  could not remove {path}: {error}")
            ok = False
    return ok


LATER_LOG = "jamcoder-uninstall.log"


def later_command(uv: str, log: Path) -> str:
    """cmd's line: wait (ping, as timeout wants a console a detached process
    lacks), then let uv take JamCoder out. Given as one string: Python would
    write the quotes as \\", which cmd does not read."""
    return f'cmd /c "ping -n 4 127.0.0.1 >nul & "{uv}" tool uninstall jamcoder >"{log}" 2>&1"'


def uninstall_later(uv: str) -> Path:
    """Windows keeps the running jamcoder.exe locked: uv takes it out once
    this process has ended. Returns the log it writes."""
    log = Path(tempfile.gettempdir()) / LATER_LOG
    line = later_command(uv, log)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
    try:  # out of a job (a terminal's, CI's) that ends its processes with it
        subprocess.Popen(line, creationflags=flags | breakaway, close_fds=True)
    except OSError:  # the job does not let it go
        subprocess.Popen(line, creationflags=flags, close_fds=True)
    return log


def ask_terminal(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes", "j", "ja")
    except EOFError:
        return False


def main(
    everything: bool = False,
    yes: bool = False,
    say: Say = print,
    ask: Ask = ask_terminal,
    places: Places | None = None,
) -> int:
    places = places or Places.here()
    uv = find_uv(places.environ)
    tools = tool_dir(uv)
    renardo = renardo_python(find_renardo(), places.kind, places.environ, places.home)
    user_dirs = [paths.user_dir(kind) for kind in ("config", "state", "cache")]
    found = parts(places, everything, tools, Path(sys.prefix), renardo, user_dirs)
    if not any(p.key == "jamcoder" for p in found):
        say(f"JamCoder runs from {sys.prefix}: not installed with uv.")
        say("Remove that folder (or the folder you unpacked) yourself.")
    failed = False
    for part in found:
        files = there(part)
        if part.files and not files:
            continue
        if part.asked and not yes:
            what = ", ".join(f"{p} ({megabytes(size(p))})" for p in files) if files else ""
            if not ask(f"Remove {part.label}?" + (f"\n  {what}" if what else "")):
                say(f"kept: {part.label}")
                continue
        say(f"{part.label}:")
        if part.key == "starter":
            say("  " + starter.remove(places.kind, places.home, places.environ))
        elif part.tool and part.key == "jamcoder" and places.kind == "windows":
            log = uninstall_later(uv or "uv")
            say(f"  goes when this window closes (log: {log})")
        elif part.tool:
            done = subprocess.run([uv or "uv", "tool", "uninstall", part.tool], check=False)
            failed |= done.returncode != 0
        else:
            failed |= not remove_files(files, say)
    say("")
    say("Kept: your sets, and the JamCoder sample pack in your music folder.")
    say(f"SuperCollider stays; to remove it: {SUPERCOLLIDER.get(places.kind, '')}")
    return 1 if failed else 0
