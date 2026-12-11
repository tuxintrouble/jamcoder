"""Light copies of videos for the projection (no Tk).

A video file costs above all its decoding: every frame of an H.264 video
must be decoded, also those never shown, at its full size. A Full HD video
at 30 frames a second takes about half of one processor core for that
alone. A copy at the size it is shown in and at the pictures a second asked
for costs a fraction (360p at 15: about a tenth of the original's cost).

ffmpeg makes the copy once, in the background and at low priority, into
the cache (~/.cache/jamcoder/video); until it is ready the original plays.
Without ffmpeg the original plays always.
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable
from pathlib import Path

from . import capture, paths

HEIGHTS = (360, 540, 720, 1080)  # a copy's height: the smallest that covers the place
KEEP = 24  # copies kept in the cache, the newest


def cache() -> Path:
    return paths.user_dir("cache") / "video"


def height_for(place_height: int) -> int:
    for height in HEIGHTS:
        if height >= place_height:
            return height
    return HEIGHTS[-1]


def needed_height(place: tuple[int, int], rotate: int = 0) -> int:
    """The height a 16:9 video needs to cover the place (turned or not)."""
    width, height = place[::-1] if rotate in (90, 270) else place
    return int(max(height, width * 9 / 16))


def copy_name(source: str, height: int, fps: int) -> str | None:
    """The copy's file name: changes with the file, the size and the rate."""
    try:
        stat = os.stat(source)
    except OSError:
        return None
    text = f"{os.path.abspath(source)}|{stat.st_mtime_ns}|{stat.st_size}|{height}|{fps}"
    return hashlib.sha1(text.encode()).hexdigest()[:20] + ".mp4"  # noqa: S324 - a name


def command(program: str, source: str, out: str, height: int, fps: int) -> list[str]:
    """Smaller (never larger), at `fps`, without sound; a key frame a second
    so that a loop starts again at once."""
    return [
        program, "-v", "error", "-y", "-i", source, "-an",
        "-vf", f"scale=-2:'min({height},ih)':flags=bilinear,fps={fps}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-g", str(max(1, fps)),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", out,
    ]  # fmt: skip


class Copies:
    """The copies made or being made in this session."""

    def __init__(
        self,
        folder: Path | None = None,
        program: str | None = None,
        runner: Callable[[list[str]], str] | None = None,
    ) -> None:
        self.folder = folder if folder is not None else cache()
        self.program = program if program is not None else capture.ffmpeg()
        self.runner = runner or (lambda args: capture.run(args, timeout=3600))
        self.making: set[str] = set()
        self.failed: dict[str, str] = {}
        self._lock = threading.Lock()

    def path(self, source: str, place_height: int, fps: int) -> str:
        """The copy if it is ready, else the source (and the copy is started)."""
        if not source or self.program is None:
            return source
        name = copy_name(source, height_for(place_height), fps)
        if name is None:
            return source
        out = self.folder / name
        if out.is_file():
            return str(out)
        with self._lock:
            if out.is_file():  # made while we looked
                return str(out)
            if name in self.making or name in self.failed:
                return source
            self.making.add(name)
        args = (source, height_for(place_height), fps, name)
        threading.Thread(target=self._make, args=args, name="video-copy", daemon=True).start()
        return source

    def _make(self, source: str, height: int, fps: int, name: str) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            part = self.folder / f".{name}.part.mp4"
            problem = self.runner(command(self.program, source, str(part), height, fps))
            if problem:
                self.failed[name] = problem
                part.unlink(missing_ok=True)
                return
            part.replace(self.folder / name)
            self._tidy()
        except OSError as exc:
            self.failed[name] = str(exc)
        finally:
            with self._lock:
                self.making.discard(name)

    def _tidy(self) -> None:
        """Only the newest KEEP copies stay."""
        try:
            copies = sorted(
                (p for p in self.folder.glob("*.mp4") if not p.name.startswith(".")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in copies[KEEP:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass
