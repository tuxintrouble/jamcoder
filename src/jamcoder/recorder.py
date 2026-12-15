"""Recording sound or video: start, stop, show the time (Tk side); the
window is record_window.py (File > Recording…, Shift+F12).

What is heard is written by the sound server (`Backend.record`); the video
is the projection window, grabbed by ffmpeg (`capture`). Everything after
the stop (converting, laying sound under the picture) runs in a thread and
reports in the log, so the IDE never waits for it.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from . import capture

TICK_MS = 500  # the time in the status bar
PARTS = ".parts"  # picture and sound of a video while it is recorded


def elapsed(seconds: float) -> str:
    """The stop button's text: ■ stop  ● rec 1:05 (1:02:05 after an hour)."""
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    clock = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    return f"■ stop   ● rec {clock}"


def names(
    folder: Path, sound_format: str, now: float | None = None, stem: str = ""
) -> tuple[Path, Path, str]:
    """(the WAV the server writes, the sound file to keep, the stem for a
    video), none of which is there yet; `stem` the name asked for (else
    date and time), with -2, -3 … if taken."""
    stem = stem or capture.stamp(now)
    n = 1
    while True:
        base = stem if n == 1 else f"{stem}-{n}"
        wav, kept = folder / f"{base}.wav", folder / f"{base}.{sound_format}"
        if not any(p.exists() for p in (wav, kept, folder / f"{base}.mp4")):
            return wav, kept, base
        n += 1


class Recorder:
    """At most one recording at a time: "sound", or "video" (with sound if
    the backend can)."""

    def __init__(self, app) -> None:
        self.app = app
        self.kind: str | None = None
        self.started = 0.0
        self.wav: Path | None = None
        self.sound_out: Path | None = None
        self.video: Path | None = None
        self.video_out: Path | None = None
        self.sound_time: float | None = None
        self.grab: capture.Grab | None = None
        self.program: str | None = None
        self.last_thread = None  # the finishing step of the last recording (tests)
        self.last: Path | None = None  # the file the last recording keeps

    def start(self, kind: str, name: str = "") -> bool:
        """`name`: the file's (without extension), else date and time."""
        app = self.app
        settings = app.settings
        folder = capture.folder(str(settings.get("record_folder") or ""))
        sound_format = settings.get("record_format") or "flac"
        if sound_format not in capture.FORMATS:
            sound_format = "flac"
        self.program = capture.ffmpeg()
        can_sound = app.backend.capabilities.record
        if kind == "sound" and not can_sound:
            app.say("recording: not with this backend", error=True)
            return False
        if kind == "video":
            if not self.program:
                app.say("recording: video needs ffmpeg", error=True)
                return False
            if not capture.can_grab():
                app.say("recording: no video on this system yet", error=True)
                return False
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            app.say(f"recording: {exc}", error=True)
            return False
        wav, kept, base = names(folder, sound_format, stem=name)
        if sound_format != "wav" and not self.program:
            kept = wav  # nothing to convert with: the WAV stays
        self.wav = self.sound_out = self.video = self.video_out = None
        self.sound_time = None
        if kind == "video" and not self._start_grab(folder, base):
            return False
        if kind == "video":  # the parts, out of sight; only the video is kept
            wav, kept = self.video.parent / wav.name, None
        if can_sound:
            self.wav, self.sound_out = wav, kept
            app.backend.record(str(wav), self._sound_started)
        self.kind, self.started = kind, time.monotonic()
        app.log(f"recording: {kind} started\n")
        app.say(f"recording {kind} · ■ stop ends it (bottom left, or in the window)")
        self._tick()
        return True

    def stop(self) -> None:
        if self.kind is None:
            return
        kind, self.kind = self.kind, None
        if self.wav is not None:
            self.app.backend.record("")
        grab, self.grab = self.grab, None
        self.last = self.video_out if kind == "video" else self.sound_out
        args = (self.program, self.wav, self.sound_out, self.video, self.video_out, self.sound_time)

        def report(text: str) -> None:
            self.app.post("call", {"fn": self.app.log, "arg": text + "\n"})

        def finish() -> None:
            if grab is not None:
                grab.stop()
                if grab.error:
                    report(f"recording: ffmpeg: {grab.error}")
            capture.finish(*args, report)

        self.last_thread = threading.Thread(target=finish, name="ide-recording", daemon=True)
        self.last_thread.start()
        self._show("")
        self.app.say(f"recording: {kind} stopped, finishing …")

    def wait(self, seconds: float = 30.0) -> None:
        """Until the last recording is finished (on quit)."""
        if self.last_thread is not None:
            self.last_thread.join(seconds)

    # --- inside ----------------------------------------------------------------------

    def _start_grab(self, folder: Path, base: str) -> bool:
        app = self.app
        if app.projection is None:
            app.toggle_projection()
        window = app.projection.window
        window.update_idletasks()
        parts = folder / PARTS
        try:
            parts.mkdir(exist_ok=True)
        except OSError as exc:
            app.say(f"recording: {exc}", error=True)
            return False
        self.video = capture.free_path(parts / f"{base}.mkv")
        self.video_out = folder / f"{base}.mp4"
        fps = int(app.settings.get("record_fps") or capture.DEFAULT_FPS)
        command = capture.grab_command(
            self.program, self.video, fps, window.winfo_id(), window.title()
        )
        grab = capture.Grab(command) if command else None
        if grab is None or not grab.start():
            app.say(f"recording: {grab.error if grab else 'no video here'}", error=True)
            self.video = self.video_out = None
            return False
        self.grab = grab
        return True

    def _sound_started(self, reply: dict) -> None:
        if not reply.get("ok"):
            text = reply.get("message") or reply.get("error") or "failed"
            self.app.say(f"recording: sound: {text}", error=True)
            self.wav = self.sound_out = None
            if self.kind == "sound":
                self.kind = None
                self._show("")
            return
        self.sound_time = reply.get("time")

    def _tick(self) -> None:
        if self.kind is None:
            return
        if self.kind == "video" and (self.grab is None or not self.grab.running()):
            self.app.say("recording: the video stopped (projection closed?)", error=True)
            self.stop()
            return
        self._show(elapsed(time.monotonic() - self.started))
        try:
            self.app.root.after(TICK_MS, self._tick)
        except Exception:  # noqa: S110  (the window is gone)
            pass

    def show(self) -> None:
        """The stop button as it is now (also after the window was built anew)."""
        self._show(elapsed(time.monotonic() - self.started) if self.kind else "")

    def _show(self, text: str) -> None:
        shower = getattr(self.app, "show_recording", None)
        if shower is not None and hasattr(self.app, "rec_button"):
            shower(text)
        window = getattr(self.app, "record_window", None)
        if window is not None:
            window.update()  # stopped from the status bar: the window shows it
