"""Note lists being typed (no Tk): while the cursor is in one,
`p1 >> pluck([0, `, the editor draws each note's height at its number
(popups.NoteHeights). Here: is the cursor in the note list of a melodic
player, which notes stand there so far (in their order), which belong to an
open chord `(…)`, the number being typed, the line's `oct=`, `scale=` and
`root=`, and where in the text each number of the list is (`spots`).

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


@dataclass(frozen=True)
class Spot:
    """A number of the list, by its place in before + after."""

    start: int
    end: int
    degree: Fraction
    chord: tuple[int, int] | None = None  # the `(…)` it is in, from bracket to bracket


@dataclass(frozen=True)
class Argument:
    """The note argument of a player call the cursor is in, by its place in
    before + after: `P[0, 2, 4] + [0, 1]`."""

    start: int
    end: int
    base: tuple[int, int] | None  # its first list, brackets included: the notes typed
    items: tuple[tuple[int, int], ...]  # the elements of that list
    pure: bool  # the argument is that list and nothing else

    def code(self, text: str) -> str:
        return text[self.start : self.end].strip()


def _skip_string(text: str, i: int) -> int:
    """The place after the string that starts at `i` (or the end)."""
    quote, i = text[i], i + 1
    while i < len(text) and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return i + 1


def _closing(text: str, i: int, end: int) -> int:
    """The place after the bracket that closes the one at `i`, else `end`."""
    depth = 0
    while i < end:
        char = text[i]
        if char in "'\"":
            i = _skip_string(text, i)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return end


def argument(before: str, after: str = "") -> Argument | None:
    """The note argument of a melodic player the cursor is in, whatever it
    holds; None elsewhere."""
    calls = list(_CALL.finditer(before))
    if not calls or calls[-1].group(2) in SKIP_SYNTHS:
        return None
    text, start = before + after, calls[-1].end()
    i, depth = start, 0
    while i < len(text):
        char = text[i]
        if char in "'\"":
            i = _skip_string(text, i)
            continue
        if depth == 0 and char in ",)":
            break
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "=" and depth == 0 and text[i + 1 : i + 2] != "=":
            return None  # `pluck(dur=…`: a keyword, not the notes
        i += 1
    if not start <= len(before) <= i:
        return None  # the cursor is past the notes
    opened = text.find("[", start, i)
    if opened < 0:
        return None
    base = (opened, _closing(text, opened, i))
    items = _items(text, *base)
    whole = text[start:i].strip()
    listed = text[base[0] : base[1]]
    return Argument(start, i, base, items, whole in (listed, "P" + listed))


def _items(text: str, opened: int, close: int) -> tuple[tuple[int, int], ...]:
    """The elements of the list from `opened` (its `[`) to `close`, blanks
    left out at both ends."""
    out, depth, first = [], 0, opened + 1
    inner_end = close - 1 if text[close - 1 : close] == "]" else close
    for k in range(opened + 1, inner_end + 1):
        char = text[k] if k < inner_end else ","
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            piece = text[first:k]
            if piece.strip():
                lead = len(piece) - len(piece.lstrip())
                out.append((first + lead, first + len(piece.rstrip())))
            first = k + 1
    return tuple(out)


def numbers(text: str, start: int, end: int) -> list[Spot]:
    """The numbers between `start` and `end` (a list), each with the chord
    `(…)` it is in."""
    stack: list[int] = []
    chords: list[tuple[int, int]] = []
    calls: list[tuple[int, int]] = []  # `var([5])`: no notes of the list
    i = start
    while i < end:
        if text[i] == "(" and (text[i - 1].isalnum() or text[i - 1] == "_"):
            close = _closing(text, i, end)
            calls.append((i, close))
            i = close
            continue
        if text[i] in OPENERS:
            stack.append(i)
        elif text[i] in ")]" and stack:
            opened = stack.pop()
            if text[opened] == "(":
                chords.append((opened, i + 1))
        i += 1
    chords += [(opened, end) for opened in stack if text[opened] == "("]  # not closed yet
    out = []
    for match in _NUMBER.finditer(text, start, end):
        before = text[match.start() - 1]
        if before.isalpha() or before == "_" or any(a < match.start() < b for a, b in calls):
            continue  # a name such as p1, or inside a call
        degree = number(match.group())
        if degree is not None:
            around = [c for c in chords if c[0] < match.start() < c[1]]
            out.append(Spot(match.start(), match.end(), degree, max(around, default=None)))
    return out


def spots(before: str, after: str = "") -> list[Spot]:
    """Every note of the list the cursor is in, also those behind it; []
    when it is in none."""
    found = argument(before, after)
    if found is None or found.base is None:
        return []
    return numbers(before + after, *found.base)


def scale_name(before: str, after: str = "") -> str | None:
    """The `scale=Scale.name` of the player statement at the cursor."""
    calls = list(_CALL.finditer(before))
    whole = before[calls[-1].start() :] + after if calls else after
    found = re.search(r"\bscale\s*=\s*Scale\.(\w+)", whole)
    return found.group(1) if found else None


def statement_after(text_after: str) -> str:
    """The rest of the statement after the cursor: up to a blank line."""
    out = []
    for line in text_after.split("\n")[:20]:
        if out and not line.strip():
            break
        out.append(line)
    return "\n".join(out)
