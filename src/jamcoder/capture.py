"""Recording what is heard and what the projection shows (no Tk).

Sound: SuperCollider writes its output itself (`s.record`, 32-bit float WAV),
which costs next to nothing and loses nothing. With ffmpeg the file is turned
into FLAC or MP3 afterwards.

Picture: ffmpeg grabs the projection window as a process of its own, at a
lower priority than the sound. Its frames carry the wall-clock time
(`-copyts`), the sound file starts at a time the agent reports, so the two
are laid together to within a few milliseconds when the recording stops.
Linux (X11, and Wayland through XWayland, where Tk runs) and Windows; macOS
can only grab the whole screen, which is not done here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from jamcoder_agent import userdirs

from . import programs

FORMATS = ("flac", "wav", "mp3")  # what the sound is kept as
FPS_CHOICES = (15, 25, 30)
DEFAULT_FPS = 25
STOP_SECONDS = 8  # ffmpeg gets this long to finish the file after "q"


def ffmpeg() -> str | None:
    return programs.find_ffmpeg()


def folder(setting: str = "") -> Path:
    """Where recordings go: the setting, else JamCoder in the music folder
    (~/Music, ~/Musik on a German desktop), or ~/JamCoder."""
    if setting.strip():
        return Path(setting.strip()).expanduser()
    return userdirs.jamcoder_folder()


def stamp(now: float | None = None) -> str:
    """jamcoder-2026-12-09-230145: sorts by time, one a second."""
    return time.strftime("jamcoder-%Y-%m-%d-%H%M%S", time.localtime(now))


def free_path(path: Path) -> Path:
    """`path`, or with -2, -3 … if a file of that name is there already."""
    n, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{n}{path.suffix}")
        n += 1
    return candidate


def can_grab(platform: str | None = None) -> bool:
    platform = platform or sys.platform
    return platform.startswith("linux") or platform == "win32"


def grab_command(
    program: str,
    out: Path,
    fps: int,
    window_id: int,
    title: str,
    platform: str | None = None,
    display: str | None = None,
) -> list[str] | None:
    """ffmpeg grabbing one window into `out` (Matroska, survives a crash);
    None where that is not possible."""
    platform = platform or sys.platform
    if platform.startswith("linux"):
        source = ["-f", "x11grab", "-draw_mouse", "0", "-framerate", str(fps)]
        source += ["-window_id", hex(window_id), "-i", display or os.environ.get("DISPLAY", ":0")]
    elif platform == "win32":
        source = [
            "-f",
            "gdigrab",
            "-draw_mouse",
            "0",
            "-framerate",
            str(fps),
            "-i",
            f"title={title}",
        ]
    else:
        return None
    return [
        program, "-hide_banner", "-loglevel", "error", "-y",
        *source,
        "-copyts",  # frames keep the wall-clock time: for laying the sound under them
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",  # H.264 wants even sizes
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
        str(out),
    ]  # fmt: skip


def first_frame_time(program: str, video: Path) -> float | None:
    """The wall-clock time of the first frame (from -copyts)."""
    probe = shutil.which("ffprobe") or programs.beside(program, "ffprobe")
    try:
        out = subprocess.run(
            [probe, "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time",
             "-of", "csv=p=0", "-read_intervals", "%+#1", str(video)],
            capture_output=True, text=True, timeout=20, check=False,
        ).stdout.split()  # fmt: skip
        return float(out[0]) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def sound_codec(suffix: str) -> list[str]:
    if suffix == ".flac":
        return ["-c:a", "flac", "-sample_fmt", "s32"]  # 24 bit; FLAC has no float
    if suffix == ".mp3":
        return ["-c:a", "libmp3lame", "-q:a", "2"]
    return ["-c:a", "pcm_s24le"]


def convert_command(program: str, wav: Path, out: Path) -> list[str]:
    """The float WAV from SuperCollider as `out` (by its suffix)."""
    return [program, "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav),
            *sound_codec(out.suffix), str(out)]  # fmt: skip


def mux_command(
    program: str, video: Path, sound: Path | None, offset: float, out: Path
) -> list[str]:
    """Picture and sound into one file. `offset`: seconds the sound started
    after the first frame (negative: before). The picture is not encoded again."""
    command = [program, "-hide_banner", "-loglevel", "error", "-y"]
    command += ["-i", str(video)]
    if sound is None:
        return [*command, "-c:v", "copy", "-avoid_negative_ts", "make_zero", str(out)]
    if offset >= 0:
        command += ["-itsoffset", f"{offset:.3f}", "-i", str(sound)]
    else:
        command += ["-ss", f"{-offset:.3f}", "-i", str(sound)]
    return [
        *command, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "256k", "-avoid_negative_ts", "make_zero", "-shortest",
        str(out),
    ]  # fmt: skip


def _lower_priority() -> None:  # pragma: no cover - runs in the child
    try:
        os.nice(10)  # the sound comes first
    except OSError:
        pass


def run(command: list[str], timeout: float = 600) -> str:
    """A finishing step (convert, mux); "" or what went wrong."""
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False,
            preexec_fn=_lower_priority if os.name == "posix" else None,  # noqa: PLW1509
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    return "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1]


class Grab:
    """ffmpeg grabbing a window, until `stop`."""

    def __init__(self, command: list[str]) -> None:
        self.command = command
        self.process: subprocess.Popen | None = None
        self.error = ""

    def start(self) -> bool:
        try:
            self.process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                preexec_fn=_lower_priority if os.name == "posix" else None,  # noqa: PLW1509
            )
        except OSError as exc:
            self.error = str(exc)
            return False
        return True

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def stop(self) -> None:
        """Let ffmpeg finish the file ("q"); kill it if it will not."""
        process = self.process
        if process is None:
            return
        try:
            _out, err = process.communicate(b"q", timeout=STOP_SECONDS)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            process.kill()
            _out, err = process.communicate()
        if process.returncode not in (0, 255) and not self.error:
            text = (err or b"").decode(errors="replace").strip().splitlines()
            self.error = text[-1] if text else f"ffmpeg ended with {process.returncode}"


def wait_for(path: Path, seconds: float = 5.0, step: float = 0.1) -> bool:
    """A file another process writes: there and no longer growing."""
    end, size = time.monotonic() + seconds, -1
    while time.monotonic() < end:
        if path.exists():
            now = path.stat().st_size
            if now == size and now > 44:
                return True
            size = now
        time.sleep(step)
    return path.exists() and path.stat().st_size > 44


def finish(
    program: str | None,
    wav: Path | None,
    sound_out: Path | None,
    video: Path | None,
    video_out: Path | None,
    sound_started: float | None,
    report: Callable[[str], None],
) -> None:
    """After a recording, in a thread: the sound converted, picture and sound
    laid together; temporary files removed; `report` says what came out."""
    sound_ok = wav is not None and wait_for(wav)
    if wav is not None and not sound_ok:
        report(f"recording: no sound file ({wav.name}); is sclang running?")
    if video is not None and video_out is not None and program:
        start = first_frame_time(program, video)
        offset = (sound_started - start) if (sound_started and start) else 0.0
        error = run(mux_command(program, video, wav if sound_ok else None, offset, video_out))
        if error:
            report(f"recording: video: {error}; the parts stay in {video.parent}")
            return
        video.unlink(missing_ok=True)
        if sound_ok and wav is not None and sound_out is None:
            wav.unlink(missing_ok=True)  # it is in the video now
        try:
            video.parent.rmdir()  # the folder of the parts, once empty
        except OSError:
            pass
        report(f"recording: {video_out}")
    if sound_ok and wav is not None and sound_out is not None:
        if sound_out.suffix != ".wav" or sound_out != wav:
            if not program:
                report(f"recording: {wav} (no ffmpeg to make {sound_out.suffix[1:]})")
                return
            error = run(convert_command(program, wav, sound_out))
            if error:
                report(f"recording: {wav} ({error})")
                return
            wav.unlink(missing_ok=True)
        report(f"recording: {sound_out}")


def finish_later(*args, **kwargs) -> threading.Thread:
    thread = threading.Thread(
        target=finish, args=args, kwargs=kwargs, name="ide-recording", daemon=True
    )
    thread.start()
    return thread
