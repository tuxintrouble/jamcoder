"""The on-screen keyboard without Tk: which computer key plays which note,
where the keys are drawn, and note names.

The computer keys lie like a piano, as in most music programs: the middle
letter row is white keys (A S D F …), the row above it black keys (W E T …).
On X11 (Linux) a key counts by where it lies (its keycode), as in DAWs: the
key right of L plays the same note on QWERTZ, QWERTY or AZERTY, and the
label shows the letter it typed when pressed. Elsewhere it counts by its
letter: Z and Y both play G#, so QWERTZ and QWERTY keyboards work alike.
"""

from __future__ import annotations

import math
import os

from .library import piano_keys

FIRST, LAST = 36, 96  # C2 to C7: a 61-key keyboard, as shown at octave 4
SPAN = LAST - FIRST  # the keys shown move along with the playing octave
LOWEST, HIGHEST = 0, 7  # playing octaves: the computer keys stay inside MIDI 0–127
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# keysym -> semitones above the C of the playing octave
COMPUTER_KEYS = {
    "a": 0,
    "w": 1,
    "s": 2,
    "e": 3,
    "d": 4,
    "f": 5,
    "t": 6,
    "g": 7,
    "z": 8,
    "y": 8,
    "h": 9,
    "u": 10,
    "j": 11,
    "k": 12,
    "o": 13,
    "l": 14,
    "p": 15,
    "odiaeresis": 16,
    "semicolon": 16,
}
OCTAVE_KEYS = {"Left": -1, "Right": 1}
# X11 keycodes (Linux: evdev + 8) of the same keys, by where they lie on any layout
POSITIONS = {38: 0, 25: 1, 39: 2, 26: 3, 40: 4, 41: 5, 28: 6, 42: 7, 29: 8, 43: 9, 30: 10,
             44: 11, 45: 12, 32: 13, 46: 14, 33: 15, 47: 16}  # fmt: skip
# what those keys say, until a key pressed says what it types
LETTERS = {"qwertz": "AWSEDFTGZHUJKOLPÖ", "qwerty": "AWSEDFTGYHUJKOLP;"}
MAJOR = (0, 2, 4, 5, 7, 9, 11)
CHROMATIC = tuple(range(12))


def note_name(note: int) -> str:
    """60 -> "C4" (the octave as in Renardo and most programs: C4 is MIDI 60)."""
    return f"{NAMES[note % 12]}{note // 12 - 1}"


def usable_steps(steps) -> tuple[float, ...]:
    """A scale's semitones as Renardo reads them; chromatic where they are
    not a rising list from 0 within one octave."""
    try:
        out = tuple(float(s) for s in steps)
    except (TypeError, ValueError):
        return CHROMATIC
    ok = (
        out
        and out[0] == 0
        and out[-1] < 12
        and all(a < b for a, b in zip(out, out[1:], strict=False))
    )
    return out if ok else CHROMATIC


def _place(note: int, steps, root: float) -> tuple[int, float]:
    """(degree below the note, fraction of the way to the next degree), as
    Renardo's ScalePattern.get_midi_note counts with oct=5."""
    steps = usable_steps(steps)
    octave = math.floor((note - 60 - root) / 12)
    semitone = note - 60 - root - 12 * octave
    index = max(i for i, s in enumerate(steps) if s <= semitone + 1e-9)
    upper = steps[index + 1] if index + 1 < len(steps) else 12
    fraction = (semitone - steps[index]) / (upper - steps[index])
    if fraction < 1e-9:
        fraction = 0.0
    return len(steps) * octave + index, fraction


def degree(note: int, steps=MAJOR, root: float = 0) -> str:
    """What to write in Renardo for a MIDI note in a scale (oct=5): in C major
    60 -> "0", 62 -> "1", 72 -> "7". A note between two degrees is a fraction,
    as Renardo plays one: 61 -> "0.5"; in C minor E (64) is "2.5"."""
    whole, fraction = _place(note, steps, root)
    if not fraction:
        return str(whole)
    return f"{whole + fraction:.2f}".rstrip("0").rstrip(".")


def in_scale(note: int, steps=MAJOR, root: float = 0) -> bool:
    return not _place(note, steps, root)[1]


def is_root(note: int, steps=MAJOR, root: float = 0) -> bool:
    whole, fraction = _place(note, steps, root)
    return not fraction and whole % len(usable_steps(steps)) == 0


def root_name(root: float) -> str:
    """2 -> "D"; a root between the keys stays a number."""
    return NAMES[int(root) % 12] if root == int(root) else f"{root:g}"


# the character a key types, where its keysym is not known (some systems
# send "??" for a key outside ASCII, such as ö on a German layout)
CHAR_KEYS = {"ö": "odiaeresis", ";": "semicolon"}


def key_name(keysym: str, char: str = "") -> str:
    """The name a key goes by here: its keysym, or one from the character
    it types when the keysym is not one of the computer keys."""
    if keysym in COMPUTER_KEYS or keysym.lower() in COMPUTER_KEYS or keysym in OCTAVE_KEYS:
        return keysym
    return CHAR_KEYS.get((char or "").lower(), keysym)


def note_for(keysym: str, octave: int) -> int | None:
    """The MIDI note a computer key plays with C of `octave` at its A key."""
    offset = COMPUTER_KEYS.get(keysym.lower() if len(keysym) == 1 else keysym)
    return None if offset is None else 12 * (octave + 1) + offset


def clamp_octave(octave: int) -> int:
    """The playing octave stays where MIDI has notes for every computer key."""
    return max(LOWEST, min(HIGHEST, octave))


def first_shown(octave: int) -> int:
    """The lowest key drawn: two octaves below the C on the A key, so the
    computer keys lie in the middle; never below MIDI 0 or past 127."""
    return max(0, min(12 * (octave + 1) - 24, (127 - SPAN) // 12 * 12))


def layout(first: int = FIRST, last: int = LAST) -> list[tuple[int, bool, float]]:
    """(MIDI note, is black, x in white-key widths from the left) of every key."""
    if first % 12:
        raise ValueError("the keyboard starts at a C")
    octaves = (last - first) // 12
    keys = [(first + s, black, x) for s, black, x in piano_keys(octaves)]
    return [k for k in keys if k[0] <= last]


def default_letters(language: str | None = None) -> dict[int, str]:
    """The label of each key (semitones above the octave's C) before any
    was pressed: QWERTZ where German is spoken, else QWERTY."""
    if language is None:
        language = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    name = "qwertz" if language.lower()[:2] in ("de",) else "qwerty"
    return dict(enumerate(LETTERS[name]))


def labels(octave: int, letters: dict[int, str] | None = None) -> dict[int, str]:
    """Which note shows which computer key."""
    letters = letters if letters is not None else dict(enumerate(LETTERS["qwertz"]))
    return {12 * (octave + 1) + offset: text for offset, text in letters.items()}


def position(keycode: int | None) -> int | None:
    """Semitones above the octave's C of the key with this X11 keycode."""
    return POSITIONS.get(keycode) if keycode is not None else None


def learned(char: str) -> str | None:
    """The label a pressed key's character gives (None: nothing to show)."""
    char = (char or "").strip()
    return char.upper() if len(char) == 1 and char.isprintable() else None
