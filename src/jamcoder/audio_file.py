"""A sound file's length and the outline of its waveform, for the sample
editor and the looper. WAV is read here (PCM 8 to 32 bit, float 32 and
64); anything else (FLAC, AIFF, MP3, OGG) through ffmpeg, if it is there.

The outline is `BUCKETS` pairs (lowest, highest), in -1..1, over the whole
file; `peaks(first, last, columns)` gives a stretch of it for a canvas."""

from __future__ import annotations

import struct
import subprocess
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path

BUCKETS = 16384  # pairs over the whole file: finer than any window is wide
MAX_VALUES = 4_000_000  # samples looked at, at most (long files: every n-th)
FFMPEG_RATE = 8000  # Hz: plenty for an outline
FFMPEG_SECONDS = 20.0


@dataclass(frozen=True)
class Sound:
    path: str
    seconds: float
    rate: int
    channels: int
    lows: tuple[float, ...]
    highs: tuple[float, ...]

    def peaks(self, first: float, last: float, columns: int) -> list[tuple[float, float]]:
        """(low, high) for each of `columns` between the fractions `first`
        and `last` (0..1) of the file."""
        count = len(self.lows)
        if not count or columns < 1 or last <= first:
            return []
        out = []
        for column in range(columns):
            a = first + (last - first) * column / columns
            b = first + (last - first) * (column + 1) / columns
            i, j = int(a * count), max(int(a * count) + 1, int(b * count))
            i, j = min(i, count - 1), min(j, count)
            out.append((min(self.lows[i:j]), max(self.highs[i:j])))
        return out


class SoundError(Exception):
    pass


def outline(values, bucket_count: int = BUCKETS) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """(lows, highs) of `values` (floats in -1..1) in up to `bucket_count` buckets."""
    total = len(values)
    if total == 0:
        return (), ()
    buckets = min(bucket_count, total)
    lows, highs = [], []
    for k in range(buckets):
        part = values[
            k * total // buckets : max((k + 1) * total // buckets, k * total // buckets + 1)
        ]
        lows.append(min(part))
        highs.append(max(part))
    return tuple(lows), tuple(highs)


def read(path: str | Path, ffmpeg: str | None = None) -> Sound:
    """The sound of `path`; SoundError if it cannot be read."""
    path = Path(path)
    try:
        if path.suffix.lower() in (".wav", ".wave"):
            return _wav(path)
    except SoundError:
        if not ffmpeg:
            raise
    if not ffmpeg:
        raise SoundError(f"{path.name}: needs ffmpeg")
    return _decoded(path, ffmpeg)


# --- WAV -----------------------------------------------------------------------------


def _chunks(data: bytes):
    at = 12
    while at + 8 <= len(data):
        name, size = data[at : at + 4], struct.unpack("<I", data[at + 4 : at + 8])[0]
        yield name, at + 8, size
        at += 8 + size + (size & 1)


def _wav(path: Path) -> Sound:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SoundError(f"{path.name}: {exc.strerror or exc}") from exc
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise SoundError(f"{path.name}: no WAV file")
    fmt = body = None
    for name, start, size in _chunks(data):
        if name == b"fmt ":
            fmt = data[start : start + size]
        elif name == b"data":
            body = (start, min(size, len(data) - start))
    if fmt is None or body is None or len(fmt) < 16:
        raise SoundError(f"{path.name}: no sound in it")
    tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE and len(fmt) >= 26:  # WAVE_FORMAT_EXTENSIBLE: the real one follows
        tag = struct.unpack("<H", fmt[24:26])[0]
    width = bits // 8
    if channels < 1 or width < 1 or rate < 1:
        raise SoundError(f"{path.name}: odd format")
    start, size = body
    frames = size // (width * channels)
    seconds = frames / rate
    step = max(1, frames * channels // MAX_VALUES) * channels  # whole frames, all channels
    values = _values(data[start : start + frames * width * channels], tag, width, step, channels)
    if values is None:
        raise SoundError(f"{path.name}: {bits}-bit format {tag} not read")
    lows, highs = outline(values)
    return Sound(str(path), seconds, rate, channels, lows, highs)


def _values(raw: bytes, tag: int, width: int, step: int, channels: int) -> list[float] | None:
    """Every `step`-th frame's samples (all channels) as floats."""
    if tag == 3 and width in (4, 8):
        found = array("f" if width == 4 else "d")
        scale = 1.0
    elif tag == 1 and width == 1:
        found, scale = array("B"), 128.0
    elif tag == 1 and width == 2:
        found, scale = array("h"), 32768.0
    elif tag == 1 and width == 3:  # the top byte of each sample is enough to draw it
        top = array("b", raw[2::3])
        return _picked([v / 128.0 for v in top], step, channels)
    elif tag == 1 and width == 4:
        found, scale = array("i"), 2147483648.0
    else:
        return None
    found.frombytes(raw[: len(raw) - len(raw) % width])
    if sys.byteorder == "big":
        found.byteswap()
    if width == 1:
        return _picked([(v - 128) / scale for v in found], step, channels)
    return _picked([v / scale for v in found], step, channels)


def _picked(values: list[float], step: int, channels: int) -> list[float]:
    if step <= channels:
        return values
    out = []
    for at in range(0, len(values) - channels + 1, step):
        out.extend(values[at : at + channels])
    return out


# --- through ffmpeg ------------------------------------------------------------------


def _decoded(path: Path, ffmpeg: str) -> Sound:
    command = [ffmpeg, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1",
               "-ar", str(FFMPEG_RATE), "-"]  # fmt: skip
    try:
        done = subprocess.run(command, capture_output=True, timeout=FFMPEG_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SoundError(f"{path.name}: ffmpeg: {exc}") from exc
    if done.returncode != 0 or not done.stdout:
        text = done.stderr.decode(errors="replace").strip().splitlines()
        raise SoundError(f"{path.name}: {text[-1] if text else 'not read'}")
    samples = array("h")
    samples.frombytes(done.stdout[: len(done.stdout) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    seconds = len(samples) / FFMPEG_RATE
    step = max(1, len(samples) // MAX_VALUES)
    lows, highs = outline([v / 32768.0 for v in samples[::step]])
    return Sound(str(path), seconds, FFMPEG_RATE, 1, lows, highs)


# --- the samples themselves: a cut saved as a file -------------------------------------


@dataclass(frozen=True)
class Pcm:
    """A sound's frames as they are in the file: `tag` 1 (integer) or 3
    (float), `width` bytes a sample, interleaved channels."""

    rate: int
    channels: int
    width: int
    tag: int
    data: bytes

    @property
    def frames(self) -> int:
        return len(self.data) // (self.width * self.channels)

    def piece(self, first: int, count: int) -> bytes:
        """`count` frames from frame `first`, silence where the file is not."""
        size = self.width * self.channels
        silence = (b"\x80" if self.tag == 1 and self.width == 1 else b"\0") * size
        out = bytearray()
        if first < 0:
            out += silence * min(count, -first)
            count -= min(count, -first)
            first = 0
        have = self.data[first * size : (first + count) * size]
        out += have
        out += silence * (count - len(have) // size)
        return bytes(out)

    def silence(self, count: int) -> bytes:
        return self.piece(self.frames, count)


def pcm(path: str | Path, ffmpeg: str | None = None) -> Pcm:
    """All of `path`'s frames (WAV as it is, anything else 24-bit through ffmpeg)."""
    path = Path(path)
    if path.suffix.lower() in (".wav", ".wave"):
        try:
            return _wav_pcm(path.read_bytes(), path.name)
        except (OSError, SoundError):
            if not ffmpeg:
                raise SoundError(f"{path.name}: not read") from None
    if not ffmpeg:
        raise SoundError(f"{path.name}: needs ffmpeg")
    command = [ffmpeg, "-v", "error", "-i", str(path), "-f", "wav", "-c:a", "pcm_s24le", "-"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SoundError(f"{path.name}: ffmpeg: {exc}") from exc
    if done.returncode != 0 or not done.stdout:
        raise SoundError(f"{path.name}: ffmpeg could not read it")
    return _wav_pcm(done.stdout, path.name)


def _wav_pcm(data: bytes, name: str) -> Pcm:
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise SoundError(f"{name}: no WAV file")
    fmt = body = None
    for chunk, start, size in _chunks(data):
        if chunk == b"fmt ":
            fmt = data[start : start + size]
        elif chunk == b"data":
            # ffmpeg on a pipe cannot say how long: its size is 0 or too big
            body = data[start : start + size] if 0 < size <= len(data) - start else data[start:]
    if fmt is None or body is None or len(fmt) < 16:
        raise SoundError(f"{name}: no sound in it")
    tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack("<H", fmt[24:26])[0]
    if tag not in (1, 3) or channels < 1 or bits % 8 or rate < 1:
        raise SoundError(f"{name}: format {tag} not read")
    width = bits // 8
    whole = len(body) - len(body) % (width * channels)
    return Pcm(rate, channels, width, tag, body[:whole])


def render(sound: Pcm, parts: list[tuple]) -> bytes:
    """The frames of `parts` one after another: (from second, seconds[,
    backwards]); None as the start: silence."""
    out = bytearray()
    at = 0.0  # where the next part begins in the result: no rounding drift
    for start, seconds, *back in parts:
        first, last = round(at * sound.rate), round((at + seconds) * sound.rate)
        count = last - first
        if start is None:
            out += sound.silence(count)
        else:
            piece = sound.piece(round(start * sound.rate), count)
            out += _reversed(piece, sound.width * sound.channels) if any(back) else piece
        at += seconds
    return bytes(out)


def _reversed(data: bytes, size: int) -> bytes:
    """Frames of `size` bytes, the last first."""
    return b"".join(data[i : i + size] for i in range(len(data) - size, -1, -size))


def write_wav(path: str | Path, sound: Pcm, data: bytes) -> None:
    """A WAV file of `data` in `sound`'s format."""
    block = sound.width * sound.channels
    pad = len(data) & 1
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data) + pad, b"WAVE", b"fmt ", 16, sound.tag,
        sound.channels, sound.rate, sound.rate * block, block, sound.width * 8, b"data", len(data),
    )  # fmt: skip
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + data + b"\0" * pad)
