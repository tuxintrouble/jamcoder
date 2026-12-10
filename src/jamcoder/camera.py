"""A camera picture for the projection (F5): in an area or as the wallpaper.
A video file takes the camera's place the same way (`Feed` with a path):
played at its own pace, in a loop or once, then its last picture stays.

OpenCV (the extra "camera": opencv-python-headless) reads the camera in a
thread of its own. That thread also does everything that costs: it turns the
picture, cuts and scales it to the size it is shown in, tints it and dims it.
The GUI thread only puts the finished pixels into a Tk image (Tk objects
live there only): with Pillow that is about 5 ms for 1280x720, without it Tk
reads PPM, about four times slower.

To spare the machine the camera is open only while a picture is shown, at
the smallest size that covers it, and at most `fps` pictures a second are
decoded; the camera's own pace is kept with `grab()`, which does not decode,
so a picture is never old. OpenCV works in one thread: its worker threads
spin between steps this small and cost several times the work itself.

Without OpenCV, or without a camera, the area says so and nothing else
changes. The pure parts here (sizes, cutting, tint tables, the device list)
need neither Tk nor OpenCV and are tested on their own.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FITS = ("cover", "contain")  # fill the place (cutting the edges), or show it whole
ROTATIONS = (0, 90, 180, 270)  # clockwise
CAPTURE_SIZES = ((320, 240), (640, 480), (1280, 720), (1920, 1080))
FPS_MIN, FPS_MAX, FPS_DEFAULT = 1, 30, 15
ZOOM_MIN, ZOOM_MAX = 100, 400
RETRY_SECONDS = 3.0  # a camera that is missing or gone is looked for again after this


def opencv():
    """cv2, or None if the extra "camera" is not installed."""
    try:
        import cv2
    except ImportError:
        return None
    return cv2


@dataclass(frozen=True)
class View:
    """How the picture should look where it is shown."""

    size: tuple[int, int]  # the place on the screen, in pixels
    rotate: int = 0
    mirror: bool = False
    fit: str = "cover"
    zoom: int = 100  # per cent; above 100 cuts into the middle
    tint: str = ""  # "#rrggbb": the picture in shades of this colour; "" = its own colours
    dim: int = 0  # per cent towards black, so text on it stays readable


def turned(size: tuple[int, int], rotate: int) -> tuple[int, int]:
    """The size after turning by `rotate` degrees."""
    return (size[1], size[0]) if rotate in (90, 270) else size


def capture_size(view: View) -> tuple[int, int]:
    """The smallest of CAPTURE_SIZES that covers the place (after turning
    and zooming); the largest if none does. Fewer pixels: less to read."""
    need_w, need_h = (side * max(view.zoom, ZOOM_MIN) / 100 for side in view.size)
    for size in CAPTURE_SIZES:
        width, height = turned(size, view.rotate)
        if width >= need_w and height >= need_h:
            return size
    return CAPTURE_SIZES[-1]


def cut(
    source: tuple[int, int], target: tuple[int, int], fit: str, zoom: int
) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    """((x, y, w, h) to cut from the source, (w, h) to scale that to)."""
    sw, sh = max(1, source[0]), max(1, source[1])
    tw, th = max(1, target[0]), max(1, target[1])
    zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom)) / 100
    if fit == "contain":
        scale = min(tw / sw, th / sh) * zoom
        out = (min(tw, round(sw * scale)), min(th, round(sh * scale)))
    else:
        scale = max(tw / sw, th / sh) * zoom
        out = (tw, th)
    width = max(1, min(sw, round(out[0] / scale)))
    height = max(1, min(sh, round(out[1] / scale)))
    box = ((sw - width) // 2, (sh - height) // 2, width, height)
    return box, (max(1, out[0]), max(1, out[1]))


def tint_tables(colour: str, dim: int) -> tuple[list[int], list[int], list[int]]:
    """For each of red, green and blue: grey level 0..255 -> value. Black
    stays black, white becomes the colour; `dim` darkens it all."""
    keep = 1 - max(0, min(95, dim)) / 100
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = ([round(level * c * keep) for level in range(256)] for c in channels)
    return red, green, blue


def ppm(width: int, height: int, rgb: bytes) -> bytes:
    """Pixels as a binary PPM, which Tk reads without Pillow."""
    return b"P6 %d %d 255\n" % (width, height) + rgb


def devices() -> list[tuple[int, str]]:
    """(index, name) of the cameras. Linux knows their names; elsewhere
    OpenCV can only count, so the first few numbers are offered."""
    root = Path("/sys/class/video4linux")
    if sys.platform.startswith("linux") and root.is_dir():
        found = []
        for entry in sorted(root.glob("video*"), key=lambda p: int(p.name[5:] or 0)):
            try:
                if (entry / "index").read_text().strip() != "0":
                    continue  # the second node of a camera carries metadata, no picture
                name = (entry / "name").read_text().strip()
            except (OSError, ValueError):
                continue
            found.append((int(entry.name[5:]), name or f"camera {entry.name[5:]}"))
        return found
    return [(index, f"camera {index + 1}") for index in range(3)]


def render(cv2: Any, frame: Any, view: View, tables: tuple | None) -> tuple[tuple[int, int], bytes]:
    """A camera frame (BGR, as OpenCV reads it) as RGB pixels for the view."""
    if view.rotate == 90:
        frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    elif view.rotate == 180:
        frame = cv2.rotate(frame, cv2.ROTATE_180)
    elif view.rotate == 270:
        frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if view.mirror:
        frame = cv2.flip(frame, 1)
    height, width = frame.shape[:2]
    (x, y, w, h), out = cut((width, height), view.size, view.fit, view.zoom)
    part = frame[y : y + h, x : x + w]
    shrink = out[0] < w
    part = cv2.resize(part, out, interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
    if tables is not None:  # tint (and dim) in one pass over a grey picture
        grey = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY)
        part = cv2.merge([cv2.LUT(grey, table) for table in tables])  # already R, G, B
    else:
        if view.dim:
            part = cv2.convertScaleAbs(part, alpha=1 - min(95, view.dim) / 100)
        part = cv2.cvtColor(part, cv2.COLOR_BGR2RGB)
    return out, part.tobytes()


VIDEO_FILES = "*.mp4 *.mkv *.webm *.mov *.avi *.m4v *.gif"


def frame_shown(at: float, next_show: float, fps: int) -> tuple[bool, float]:
    """Is the frame at `at` seconds shown, and when is the next one due?
    At most `fps` a second, spread evenly over the video's own frames."""
    if at + 1e-6 < next_show:
        return False, next_show
    step = 1 / max(FPS_MIN, fps)
    following = next_show + step
    return True, following if following > at else at + step  # after a jump: from here


class Feed:
    """One camera or video file, read in a thread while a picture is wanted.

    `set_view()` says how the picture should look (any thread); `latest()`
    gives the newest picture as (serial, size, RGB bytes) or None; `stop()`
    ends the thread, which also lets go of the camera."""

    def __init__(
        self,
        device: int | str,
        view: View,
        fps: int = FPS_DEFAULT,
        opener: Callable[[int | str], Any] | None = None,
        cv2: Any = None,
        loop: bool = True,
    ) -> None:
        self.video = device if isinstance(device, str) else ""  # a file instead of a camera
        self.device = 0 if self.video else int(device)
        self.source: int | str = self.video or self.device
        self.loop = loop
        self.ended = False  # a video played once has reached its end
        self.cv2 = cv2 if cv2 is not None else opencv()
        self._opener = opener
        self._lock = threading.Lock()
        self._view, self._fps = view, fps
        self._tables: tuple | None = None
        self._tables_for: tuple | None = None
        self._latest: tuple[int, tuple[int, int], bytes] | None = None
        self._serial = 0
        self.error = "" if self.cv2 is not None else "camera: needs OpenCV (the extra camera)"
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.cv2 is None or self._running:
            return
        try:  # OpenCV's own worker threads spin between the small steps here:
            self.cv2.setNumThreads(1)  # one thread, measured 15 % of a core instead of 76 %
        except Exception:  # noqa: S110  (a stand-in without it)
            pass
        self._running = True
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Let go of the camera; the thread ends after its current frame."""
        self._running = False

    def set_view(self, view: View, fps: int = FPS_DEFAULT) -> None:
        with self._lock:
            self._view, self._fps = view, max(FPS_MIN, min(FPS_MAX, int(fps)))

    def latest(self) -> tuple[int, tuple[int, int], bytes] | None:
        with self._lock:
            return self._latest

    # --- the camera thread ----------------------------------------------------------

    def _open(self):
        if self._opener is not None:
            return self._opener(self.source)
        cv2 = self.cv2
        if self.video:
            return cv2.VideoCapture(self.video)
        # DirectShow opens in a moment on Windows; the default (MSMF) takes seconds
        api = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        return cv2.VideoCapture(self.device, api)

    def _size(self, capture, size: tuple[int, int]) -> None:
        cv2 = self.cv2
        try:
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # the newest picture, not a queue
        except Exception:  # noqa: S110  (a camera that keeps its own size is fine)
            pass

    def _run(self) -> None:
        while self._running:
            capture = None
            try:
                capture = self._open()
                if capture is None or not capture.isOpened():
                    self.error = f"{self._name()}: not found"
                    self._sleep(RETRY_SECONDS)
                    continue
                self.error = ""
                if self.video:
                    self._play(capture)
                else:
                    self._read(capture)
                while self._running and self.ended:  # played once: the last picture stays
                    self._sleep(RETRY_SECONDS)
            except Exception as exc:  # a camera pulled out: look for it again later
                self.error = f"{self._name()}: {exc}"
                self._sleep(RETRY_SECONDS)
            finally:
                if capture is not None:
                    try:
                        capture.release()  # here, in the thread that opened it
                    except Exception:  # noqa: S110  (it is gone either way)
                        pass

    def _read(self, capture) -> None:
        asked: tuple[int, int] | None = None
        due = 0.0
        while self._running:
            with self._lock:
                view, fps = self._view, self._fps
            wanted = capture_size(view)
            if wanted != asked:
                asked = wanted
                self._size(capture, wanted)
            if not capture.grab():  # the camera's pace, without decoding
                self.error = f"camera {self.device + 1}: no picture"
                return  # opened again after a pause
            now = time.monotonic()
            if now < due:
                continue
            due = now + 1 / fps
            ok, frame = capture.retrieve()
            if not ok or frame is None:
                continue
            size, rgb = render(self.cv2, frame, view, self._tint(view))
            with self._lock:
                self._serial += 1
                self._latest = (self._serial, size, rgb)

    def _name(self) -> str:
        return f"video {Path(self.video).name}" if self.video else f"camera {self.device + 1}"

    def _play(self, capture) -> None:
        """A video at its own pace: every frame is read (that is the time
        line), only those due under the `fps` limit are converted and shown."""
        cv2 = self.cv2
        native = capture.get(cv2.CAP_PROP_FPS) or 25.0
        native = native if 1 <= native <= 240 else 25.0
        start, index, shown, next_show = time.monotonic(), 0, False, 0.0
        while self._running:
            with self._lock:
                view, fps = self._view, self._fps
            due = start + index / native
            wait = due - time.monotonic()
            if wait > 0:
                time.sleep(min(wait, 0.1))
                continue
            if not capture.grab():
                if not shown:
                    self.error = f"{self._name()}: no picture"
                    self.ended = True
                    return
                if not self.loop:
                    self.ended = True
                    return
                capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                start, index, next_show = time.monotonic(), 0, 0.0
                continue
            index += 1
            show, next_show = frame_shown((index - 1) / native, next_show, fps)
            if not show:
                continue
            if time.monotonic() - due > 0.5:  # far behind (a slow machine): skip ahead
                continue
            ok, frame = capture.retrieve()
            if not ok or frame is None:
                continue
            shown = True
            size, rgb = render(cv2, frame, view, self._tint(view))
            with self._lock:
                self._serial += 1
                self._latest = (self._serial, size, rgb)

    def _tint(self, view: View):
        key = (view.tint, view.dim)
        if not view.tint:
            return None
        if key != self._tables_for:
            import numpy

            self._tables_for = key
            self._tables = tuple(
                numpy.array(table, dtype=numpy.uint8) for table in tint_tables(view.tint, view.dim)
            )
        return self._tables

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while self._running and time.monotonic() < end:
            time.sleep(0.1)
