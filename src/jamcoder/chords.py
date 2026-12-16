"""Chord names in a note list (no Tk): `:Am7` + Tab becomes the degrees
`(5, 7, 9, 11)` that sound A C E G in the line's scale and root. A tone
outside the scale becomes a degree between two (Renardo plays it there)."""

from __future__ import annotations

import re
from fractions import Fraction

from . import piano_edit as pe

LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
QUALITIES = {
    "": (0, 4, 7),
    "maj": (0, 4, 7),
    "m": (0, 3, 7),
    "6": (0, 4, 7, 9),
    "m6": (0, 3, 7, 9),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "m7b5": (0, 3, 6, 10),
    "9": (0, 4, 7, 10, 14),
    "maj9": (0, 4, 7, 11, 14),
    "m9": (0, 3, 7, 10, 14),
    "add9": (0, 4, 7, 14),
    "dim": (0, 3, 6),
    "dim7": (0, 3, 6, 9),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
}
_QUALITY = "|".join(re.escape(q) for q in sorted(QUALITIES, key=len, reverse=True) if q)
CHORD = re.compile(rf"(?<![\w:]):([A-G])([#b]?)({_QUALITY})?\Z")


def semitones(letter: str, accidental: str = "", quality: str = "") -> list[int]:
    """Above C: `A`, ``, `m7` -> [9, 12, 16, 19]."""
    base = LETTERS[letter] + {"#": 1, "b": -1}.get(accidental, 0)
    return [base + step for step in QUALITIES[quality]]


def degrees(name: str, steps: list, root: float = 0) -> list[Fraction] | None:
    """`:Am7` (or `Am7`) as degrees of the scale `steps` from `root`."""
    found = CHORD.search(name if name.startswith(":") else ":" + name)
    if found is None or not steps:
        return None
    tones = semitones(found.group(1), found.group(2), found.group(3) or "")
    lowest = (tones[0] - round(root)) % 12  # the chord's root within the first octave
    return [pe.degree_at(lowest + tone - tones[0], steps) for tone in tones]


def text(name: str, steps: list, root: float = 0) -> str | None:
    """`(5, 7, 9, 11)`, as Renardo writes notes at once."""
    found = degrees(name, steps, root)
    return pe.chord_text(found) if found else None
