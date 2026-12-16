"""Data behind the browsers and the window: waveforms, favourites,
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
    """[(key, description, number of files, own)] matching the search: the
    characters first, then the loop folders (keys ending in "/").

    The query matches the character itself, part of the description or of a
    file name (a bounced sample is found by its name). `only` limits the
    result to characters that have a favourite. `own`: there are samples of
    one's own in it (bounced, or from one's own folders).
    """
    query = query.strip()
    low = query.lower()
    out = []
    for char, entry in samples.items():
        description = entry.get("description", "")
        files = entry.get("files") or []
        if only is not None and char not in only:
            continue
        folder = char.endswith("/")
        if (
            query
            and query != char
            and low not in description.lower()
            and not (folder and low in char.lower())
            # a file's name: from two letters on (one letter is a character)
            and not (len(low) > 1 and any(low in str(f.get("name", "")).lower() for f in files))
        ):
            continue
        own = bool(entry.get("own")) or any(f.get("own") for f in files)
        out.append((char, description, len(files), own))
    return sorted(out, key=lambda row: (row[0].endswith("/"), row[0].lower(), row[0].isupper()))


def filter_names(rows: dict[str, str], query: str, only: set[str] | None = None) -> list[str]:
    """The names of `rows` (name -> text to search too) that match the
    search, case ignored; `only` limits them to these names (favourites)."""
    low = query.strip().lower()
    return [
        name
        for name, text in rows.items()
        if (only is None or name in only)
        and (not low or low in name.lower() or low in str(text).lower())
    ]


# The synth browser's groups: what a synth's info (synth_info.json) says
# not instruments to look for a sound among (the synth browser leaves them
# out): sample players (the samples tab, beats), the audio input, MIDI out,
# Renardo's video and visual senders, its demo synth
NOT_INSTRUMENTS = frozenset({
    "play", "play1", "play2", "loop", "stretch", "gsynth", "audioin", "MidiOut", "midi",
    "video", "vrender", "hydra", "mySynth",
})  # fmt: skip
SYNTH_GROUPS = {"name": "", "role": "role", "method": "method", "model": "like"}
OPEN_PRESETS = 8  # a synth with more presets shows them folded


def synth_summary(info: dict) -> str:
    """`Subtractive + Noise · like TB-303`, the kind of sound in a line."""
    kind = " + ".join(m for m in (info.get("method"), info.get("method2")) if m)
    like = info.get("like") or ""
    if like and info.get("certainty") == "vague":
        like += "?"
    return " · ".join(t for t in (kind, f"like {like}" if like else "") if t)


def synth_about(info: dict) -> str:
    """The tooltip's lines: how it is built, a note, what it needs."""
    lines = [info.get("build") or "", info.get("note") or ""]
    if info.get("plugins"):
        lines.append("needs sc3-plugins")
    return "\n".join(line for line in lines if line)


def synth_search(name: str, info: dict, args: str = "") -> str:
    """What a search looks through besides the name."""
    words = [info.get(k) or "" for k in ("role", "method", "method2", "like", "build", "note")]
    if info.get("plugins"):
        words.append("sc3-plugins")
    return " ".join([*words, *(info.get("keywords") or []), args])


def synth_group_of(info: dict, field: str) -> str:
    """The group a synth goes in; "~other" (last) when its info says nothing."""
    return str(info.get(field) or "") or "~other"


class Favorites:
    """Favourite samples as "char:index", and synths, effects and scales as
    "kind/name", kept in a small JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.error = ""  # why the last change could not be stored
        try:
            self.items = set(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            self.items = set()

    @staticmethod
    def _sample(char: str, index: int, pack: int = 0) -> str:
        """ "x:2", and "x:2@1" for one of sample pack 1."""
        return f"{char}:{index}" + (f"@{pack}" if pack else "")

    def has(self, char: str, index: int, pack: int = 0) -> bool:
        return self._sample(char, index, pack) in self.items

    def chars(self) -> set[str]:
        return {item.rsplit(":", 1)[0] for item in self.items if ":" in item}

    def names(self, kind: str) -> set[str]:
        """The favourite names of a kind ("synth", "effect", "scale")."""
        start = f"{kind}/"
        return {item[len(start) :] for item in self.items if item.startswith(start)}

    def has_name(self, kind: str, name: str) -> bool:
        return f"{kind}/{name}" in self.items

    def toggle_name(self, kind: str, name: str) -> bool:
        self._toggle(f"{kind}/{name}")
        return self.has_name(kind, name)

    def toggle(self, char: str, index: int, pack: int = 0) -> bool:
        self._toggle(self._sample(char, index, pack))
        return self.has(char, index, pack)

    def _toggle(self, item: str) -> None:
        self.items ^= {item}
        try:
            documents.write_file(self.path, json.dumps(sorted(self.items)))
            self.error = ""
        except OSError as exc:
            self.error = str(exc.strerror or exc)  # the star shows, but is not kept


def piano_keys(octaves: int = 1) -> list[tuple[int, bool, float]]:
    """(semitone, is black, x in white-key widths) for drawing a keyboard."""
    keys, white = [], 0
    for semitone in range(12 * octaves + 1):
        black = semitone % 12 in BLACK_KEYS
        keys.append((semitone, black, white - 0.3 if black else float(white)))
        white += not black
    return keys


def sample_number(index: int, pack: int = 0) -> str:
    """The browser's number of a sample: "2", or "1·0" for sample 0 of pack 1."""
    return f"{pack}·{index}" if pack else str(index)


def insert_sample(line: str, col: int, char: str, index: int, pack: int = 0) -> tuple[str, int]:
    """The line with the sample character put in at `col`, and the new column.

    Inside a play string only the character goes in. `spack=` (a sample pack
    other than Renardo's) and `sample=` (not 0) are added when the line's
    play call has none yet.
    """
    line = line[:col] + char + line[col:]
    if "play(" in line:
        close = line.rfind(")")
        extra = ""
        if pack and not re.search(r"\bspack\s*=", line):
            extra += f", spack={pack}"
        if index and not re.search(r"\bsample\s*=", line):
            extra += f", sample={index}"
        if extra and close > col:
            line = f"{line[:close]}{extra}{line[close:]}"
    return line, col + 1


def insert_loop(line: str, col: int, name: str, text: str = "") -> tuple[str, int]:
    """A loop sample at `col`: in an open loop("…") only its name, on an
    empty line a whole player (the first free of l1, l2 … in `text`), else
    the loop() call. And the new column."""
    if not line.strip():
        used = set(re.findall(r"^\s*(l\d+)\s*>>", text, re.MULTILINE))
        player = next(f"l{n}" for n in range(1, 1000) if f"l{n}" not in used)
        new = f'{player} >> loop("{name}", dur=4)'
        return new, len(new)
    call = re.search(r'loop\(\s*(["\'])([^"\']*)\1', line)
    if call is not None:  # the name in place of the one there
        start, end = call.span(2)
        return line[:start] + name + line[end:], start + len(name)
    text = f'loop("{name}", dur=4)'
    return line[:col] + text + line[col:], col + len(text)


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
