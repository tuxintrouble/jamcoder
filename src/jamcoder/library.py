"""Data behind the browsers and the window: waveforms, favourites, presets,
keyboard, and the settings file (no Tk)."""

from __future__ import annotations

import json
import os
import re
import sys
import wave
from array import array
from pathlib import Path

from . import documents, paths

MAX_FRAMES = 2_000_000  # read at most this much of a long file
_STATEMENT = re.compile(r"\s*\w+\s*>>\s*(\w+)\s*(\(.*\))\s*\Z", re.DOTALL)
BLACK_KEYS = {1, 3, 6, 8, 10}


def config_dir() -> Path:
    return paths.user_dir("config")


_peaks: dict[tuple, tuple[list[float], float] | None] = {}


def peaks(path: str | Path, bins: int = 200) -> tuple[list[float], float] | None:
    """(peak per bin 0..1, duration in seconds) of a PCM wav file, else None.
    Remembered until the file changes."""
    try:
        stat = os.stat(path)
        key = (str(path), bins, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    if key not in _peaks:
        if len(_peaks) > 500:
            _peaks.clear()
        _peaks[key] = _read_peaks(path, bins)
    return _peaks[key]


def _read_peaks(path: str | Path, bins: int) -> tuple[list[float], float] | None:
    try:
        with wave.open(str(path), "rb") as audio:
            width, channels = audio.getsampwidth(), audio.getnchannels()
            frames, rate = audio.getnframes(), audio.getframerate()
            data = audio.readframes(min(frames, MAX_FRAMES))
    except (OSError, EOFError, wave.Error):
        return None
    if not frames or not rate or width not in (1, 2, 3, 4):
        return None
    if width == 3:  # 24 bit: keep the two high bytes of every sample
        data = data[: len(data) - len(data) % 3]
        high = bytearray(len(data) // 3 * 2)
        high[0::2], high[1::2] = data[1::3], data[2::3]
        data, width = bytes(high), 2
    samples = array({1: "B", 2: "h", 4: "i"}[width])
    samples.frombytes(data[: len(data) - len(data) % samples.itemsize])
    samples = samples[::channels] if channels > 1 else samples  # the first channel
    if sys.byteorder == "big":
        samples.byteswap()
    full = float({1: 128, 2: 32768, 4: 2147483648}[width])
    offset = 128 if width == 1 else 0
    per_bin = max(1, len(samples) // bins)
    step = max(1, per_bin // 64)  # look at a sample of each bin, enough for a picture
    out = []
    for start in range(0, len(samples), per_bin):
        chunk = samples[start : start + per_bin : step]
        out.append(min(1.0, max(abs(v - offset) for v in chunk) / full) if chunk else 0.0)
        if len(out) == bins:
            break
    return out, frames / rate


def duration_text(seconds: float | None) -> str:
    return "" if seconds is None else f"{seconds:.2f} s"


def filter_samples(samples: dict, query: str, only: set[str] | None = None) -> list[tuple]:
    """[(char, description, number of files)] matching the search, sorted.

    The query matches the character itself or part of its description.
    `only` limits the result to characters that have a favourite.
    """
    query = query.strip()
    out = []
    for char, entry in samples.items():
        description = entry.get("description", "")
        if only is not None and char not in only:
            continue
        if query and query != char and query.lower() not in description.lower():
            continue
        out.append((char, description, len(entry.get("files") or [])))
    return sorted(out, key=lambda row: (row[0].lower(), row[0].isupper()))


class Favorites:
    """Favourite samples as "char:index", kept in a small JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.error = ""  # why the last change could not be stored
        try:
            self.items = set(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            self.items = set()

    def has(self, char: str, index: int) -> bool:
        return f"{char}:{index}" in self.items

    def chars(self) -> set[str]:
        return {item.split(":")[0] for item in self.items}

    def toggle(self, char: str, index: int) -> bool:
        self.items ^= {f"{char}:{index}"}
        try:
            documents.write_file(self.path, json.dumps(sorted(self.items)))
            self.error = ""
        except OSError as exc:
            self.error = str(exc.strerror or exc)  # the star shows, but is not kept
        return self.has(char, index)


def preset_from_statement(statement: str) -> tuple[str, str] | None:
    """("pads", "([0, 2], dur=4)") from `p1 >> pads([0, 2], dur=4)`."""
    match = _STATEMENT.match(statement)
    return (match.group(1), match.group(2)) if match else None


def save_preset(directory: Path, synth: str, name: str, body: str) -> Path:
    name = re.sub(r"[^\w-]+", "_", name.strip()) or "default"
    path = Path(directory) / synth / f"{name}.py"
    documents.write_file(path, body + "\n")
    return path


def load_presets(directory: Path) -> dict[str, dict[str, str]]:
    """{synth: {name: "(args…)"}}"""
    out: dict[str, dict[str, str]] = {}
    try:
        folders = sorted(p for p in Path(directory).iterdir() if p.is_dir())
    except OSError:
        return out
    for folder in folders:
        for path in sorted(folder.glob("*.py")):
            try:
                out.setdefault(folder.name, {})[path.stem] = path.read_text(
                    encoding="utf-8"
                ).strip()
            except (OSError, UnicodeDecodeError):
                continue
    return out


def piano_keys(octaves: int = 1) -> list[tuple[int, bool, float]]:
    """(semitone, is black, x in white-key widths) for drawing a keyboard."""
    keys, white = [], 0
    for semitone in range(12 * octaves + 1):
        black = semitone % 12 in BLACK_KEYS
        keys.append((semitone, black, white - 0.3 if black else float(white)))
        white += not black
    return keys


def insert_sample(line: str, col: int, char: str, index: int) -> tuple[str, int]:
    """The line with the sample character put in at `col`, and the new column.

    Inside a play string only the character goes in. A `sample=` argument is
    added when the index is not 0 and the line's play call has none yet.
    """
    line = line[:col] + char + line[col:]
    if index and "play(" in line and "sample=" not in line:
        close = line.rfind(")")
        if close > col:
            line = f"{line[:close]}, sample={index}{line[close:]}"
    return line, col + 1


def load_settings(directory: Path) -> dict:
    """The IDE's own settings; a missing file counts as empty. A broken one
    is kept as settings.json.bad, or the next save would wipe it for good."""
    path = Path(directory) / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except OSError:
        return {}
    except ValueError:
        try:
            os.replace(path, path.with_name("settings.json.bad"))
        except OSError:
            pass
        return {}
    return data


def save_settings(directory: Path, settings: dict) -> None:
    documents.write_file(Path(directory) / "settings.json", json.dumps(settings, indent=2) + "\n")
