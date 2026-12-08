"""The on-screen keyboard without Tk: which computer key plays which note,
where the keys are drawn, and note names.

The computer keys lie like a piano, as in most music programs: the middle
letter row is white keys (A S D F …), the row above it black keys (W E T …).
Z and Y both play G#, so QWERTZ and QWERTY keyboards work alike.
"""

from __future__ import annotations

from .library import piano_keys

FIRST, LAST = 36, 96  # C2 to C7: a 61-key keyboard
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


def note_name(note: int) -> str:
    """60 -> "C4" (the octave as in Renardo and most programs: C4 is MIDI 60)."""
    return f"{NAMES[note % 12]}{note // 12 - 1}"


def note_for(keysym: str, octave: int) -> int | None:
    """The MIDI note a computer key plays with C of `octave` at its A key."""
    offset = COMPUTER_KEYS.get(keysym.lower() if len(keysym) == 1 else keysym)
    return None if offset is None else 12 * (octave + 1) + offset


def clamp_octave(octave: int) -> int:
    """The playing octave stays inside the drawn keyboard."""
    return max(FIRST // 12 - 1, min(LAST // 12 - 2, octave))


def layout(first: int = FIRST, last: int = LAST) -> list[tuple[int, bool, float]]:
    """(MIDI note, is black, x in white-key widths from the left) of every key."""
    if first % 12:
        raise ValueError("the keyboard starts at a C")
    octaves = (last - first) // 12
    keys = [(first + s, black, x) for s, black, x in piano_keys(octaves)]
    return [k for k in keys if k[0] <= last]


def labels(octave: int) -> dict[int, str]:
    """Which note shows which computer key (the first of Z and Y)."""
    out: dict[int, str] = {}
    for keysym, offset in COMPUTER_KEYS.items():
        note = 12 * (octave + 1) + offset
        if note not in out and keysym not in ("y", "semicolon"):
            out[note] = "Ö" if keysym == "odiaeresis" else keysym.upper()
    return out
