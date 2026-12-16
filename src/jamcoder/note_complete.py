"""Note completion (no Tk): where a note value is typed, `p1 >> pluck([0, `,
a small keyboard opens beside the cursor (popups.NoteKeys). Here: is the
cursor in the note list of a melodic player, which notes stand there so
far (in their order), which belong to an open chord `(…)`, the number
being typed, and the line's `oct=`, `scale=` and `root=`.

It is a note list while the first argument of the call holds nothing but
numbers, commas, blanks and brackets (also `P[…]`). A letter (`var(`), a
`=` or a comma after the list closes it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

from .piano_edit import SKIP_SYNTHS

_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*>>\s*([A-Za-z_]\w*)\s*\(")
_ALLOWED = re.compile(r"[\s\d.,\-\[\]()/]*")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:/\d+)?")
_TYPED = re.compile(r"-?[\d./]*\Z")
OPENERS = {"[": "]", "(": ")"}


@dataclass
class Notes:
    used: list[Fraction] = field(default_factory=list)  # the list's notes so far, in order
    chord: list[Fraction] = field(default_factory=list)  # those of the open `(…)`
    typed: str = ""  # the number being typed at the cursor
    octave: int | None = None  # oct=, scale=, root= of the line
    scale: str | None = None
    root: float | None = None


def number(text: str) -> Fraction | None:
    try:
        if "/" in text:
            a, b = text.split("/", 1)
            return Fraction(a) / Fraction(b)
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None


def context(before: str, after: str = "") -> Notes | None:
    """The notes at the cursor, or None when no note value is expected.
    `before`: the code up to the cursor (a few lines are enough), `after`:
    the rest of the statement (for oct=, scale=, root=)."""
    calls = list(_CALL.finditer(before))
    if not calls:
        return None
    call = calls[-1]
    if call.group(2) in SKIP_SYNTHS:
        return None
    arg = before[call.end() :]
    if not _ALLOWED.fullmatch(arg.replace("P[", "[")):
        return None
    stack: list[tuple[str, int]] = []
    for i, char in enumerate(arg):
        if char in OPENERS:
            stack.append((char, i))
        elif char in ")]":
            if not stack:
                return None  # the call is closed
            stack.pop()
        elif char == "," and not stack:
            return None  # past the notes: the next argument
    if not stack:
        return None  # `pluck(`: the list is not open yet
    typed = _TYPED.search(arg).group()
    body = arg[: len(arg) - len(typed)]
    used = [n for t in _NUMBER.findall(body) if (n := number(t)) is not None]
    chord: list[Fraction] = []
    if stack[-1][0] == "(":
        inner = body[stack[-1][1] + 1 :]
        chord = [n for t in _NUMBER.findall(inner) if (n := number(t)) is not None]
    whole = before[call.start() :] + after
    found = Notes(used, chord, typed)
    if m := re.search(r"\boct\s*=\s*(-?\d+)\b", whole):
        found.octave = int(m.group(1))
    if m := re.search(r"\bscale\s*=\s*Scale\.(\w+)", whole):
        found.scale = m.group(1)
    if m := re.search(r"\broot\s*=\s*(-?\d+(?:\.\d+)?)", whole):
        found.root = float(m.group(1))
    return found


def statement_after(text_after: str) -> str:
    """The rest of the statement after the cursor: up to a blank line."""
    out = []
    for line in text_after.split("\n")[:20]:
        if out and not line.strip():
            break
        out.append(line)
    return "\n".join(out)
