"""The visuals' model (no Tk). A punchcard shows the notes a player really
sent, a spectrum how it sounds, a level how loud: on a page of 8 beats (or of
as many as its comment says) that is written over and over. A scope shows the
wave itself, two periods of the sound now.

The agent says with every note what went to SuperCollider for it (`beat`,
`parts`, `file` of the `notes` event), so random values, vars and `every`
show as they sound. A note stays for one page: a round that fits into it
stands still, anything else changes as it is heard.

A comment in the code says where a card stands and what it shows:

    # [punchcard p1]
    # [spectrum p1 16]                  16 beats
    # [punchcard spectrum d1 b1]        both, for two players
    # [level d1]   # [scope b1]
    # [level drums]                     a Group's players together
    d1 >> play("x-o-")  # [punchcard]   the player of the line
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from .launcher import VISUALS as KINDS
from .launcher import comment_start, groups

SOUND = ("spectrum", "scope", "level")  # measured, for those shown
SPAN = 8  # beats on a page, when nothing says otherwise
SPANS = (1, 64)
LOWEST_RANGE = 7.0  # semitones the rows cover at least: two notes are no canyon
MAX_LENGTH = 64.0


@dataclass(frozen=True)
class Mark:
    beat: float  # Renardo's clock
    length: float  # beats
    what: object  # a MIDI note, a play string's character, or (second, rate) of a file


_VIEW = re.compile(rf"\[\s*((?:{'|'.join(KINDS)})\b[^\]\n]*)\]")
_PLAYER = re.compile(r"[A-Za-z_]\w*\Z")


@dataclass(frozen=True)
class View:
    """A `# [punchcard …]` comment, or of another kind: the cards that stand below its line."""

    line: int  # 1-based
    players: tuple[str, ...]  # none: the player of the line
    kinds: tuple[str, ...]
    span: int = SPAN


def views(text: str) -> list[View]:
    """The view comments, in the order of their lines."""
    out = []
    for number, line in enumerate(text.split("\n"), 1):
        if not any(kind in line for kind in KINDS) or (at := comment_start(line)) is None:
            continue
        found = _VIEW.match(line[at + 1 :].lstrip())
        if found is None:
            continue
        players, kinds, span = [], [], SPAN
        for word in found.group(1).replace(",", " ").split():
            if word.isdecimal():
                span = max(SPANS[0], min(SPANS[1], int(word)))
            elif word in KINDS:
                kinds += [word] if word not in kinds else []
            elif _PLAYER.match(word) and word not in players:
                players.append(word)
        out.append(View(number, tuple(players), tuple(kinds), span))
    return out


def members(text: str) -> dict[str, tuple[str, ...]]:
    """{group: its players} of the text's `drums = Group(d1, d2)` lines; a
    group in a group: that one's players."""
    found = {name: inside for name, (_line, inside, _marked) in groups(text).items()}

    def players(name: str) -> tuple[str, ...]:
        out, seen, todo = [], set(), [name]
        while todo:
            name = todo.pop()
            if name in seen:  # named twice, or a circle
                continue
            seen.add(name)
            if name in found:
                todo += reversed(found[name])
            elif _PLAYER.match(name):
                out.append(name)
        return tuple(out)

    return {name: players(name) for name in found}


@dataclass(frozen=True)
class Piece:
    """The part of a mark on one page: x from `left` to `right` in beats;
    `skip`: beats of the mark before it."""

    left: float
    right: float
    skip: float


def marks_of(item: dict) -> list[Mark]:
    """The marks of one note event (none: silent, or an agent that does not say)."""
    if item.get("beat") is None:
        return []
    beat = float(item["beat"])
    out = []
    for at, length, what in item.get("parts") or []:
        what = tuple(what) if isinstance(what, list) else what
        out.append(Mark(beat + float(at), max(0.0, min(MAX_LENGTH, float(length))), what))
    return out


def pieces(mark: Mark, span: float = SPAN) -> list[Piece]:
    """Where it stands on the page: in two pieces if it goes over the edge;
    one longer than the page fills it once."""
    left = mark.beat % span
    length = min(mark.length, span)
    first = Piece(left, min(span, left + length), 0.0)
    rest = left + length - span
    return [first] if rest <= 1e-6 else [first, Piece(0.0, rest, span - left)]


class Page:
    """The marks of one player line, and the rows they stand in."""

    def __init__(self, span: float = SPAN) -> None:
        self.span = span  # beats
        self.marks: deque[Mark] = deque()
        self.file = ""  # of a loop
        self.drums: list[str] = []  # the characters heard, the first at the bottom
        self.low = self.high = 0.0

    def add(self, item: dict) -> tuple[list[Mark], bool]:
        """The new marks, and whether the rows changed (all is to be drawn)."""
        new = marks_of(item)
        rows = (len(self.drums), self.low, self.high, self.file)
        self.file = str(item.get("file") or self.file)
        for mark in new:
            if isinstance(mark.what, str):
                if mark.what not in self.drums:
                    self.drums.append(mark.what)
            elif isinstance(mark.what, (int, float)):
                first = self.low == self.high == 0.0
                self.low = mark.what if first else min(self.low, mark.what)
                self.high = mark.what if first else max(self.high, mark.what)
            self.marks.append(mark)
        return new, rows != (len(self.drums), self.low, self.high, self.file)

    def drop(self, now: float, fixed: bool = False) -> list[Mark]:
        """What the playhead has reached again, taken off the page; with a
        `fixed` one what has left it at the left. Also what is far ahead: from
        before the clock was set back."""
        gone, stay = [], deque()
        for m in self.marks:
            left = m.beat + (m.length if fixed else 0) <= now - self.span
            (gone if left or m.beat > now + self.span else stay).append(m)
        if gone:
            self.marks = stay
        return gone

    def row(self, what) -> tuple[float, float]:
        """(middle, height) of its row, as parts of the card, from the bottom."""
        if isinstance(what, str):
            count = max(3, len(self.drums))
            place = self.drums.index(what) + (count - len(self.drums)) / 2
            return (place + 0.5) / count, 1 / count
        size = max(LOWEST_RANGE, self.high - self.low) + 1
        middle = (self.low + self.high) / 2
        return 0.5 + (float(what) - middle) / size, 1 / size


class Beats:
    """The beat that is heard now, from the notes as they come: an event may
    come a little late (they are sent in packets), never early."""

    def __init__(self) -> None:
        self.bpm = 120.0
        self._zero: float | None = None  # the time of beat 0 at this tempo

    def heard(self, beat: float, now: float, bpm: float) -> None:
        per = 60.0 / bpm
        zero = now - beat * per
        if self._zero is None or bpm != self.bpm or not -0.25 < zero - self._zero < 0.25:
            self._zero = zero  # the first, another tempo, or the clock jumped
        else:
            # the earliest counts, but let it creep: clocks drift
            self._zero = min(zero, self._zero + 0.0005)
        self.bpm = bpm

    def now(self, now: float) -> float | None:
        return None if self._zero is None else (now - self._zero) * self.bpm / 60.0


def wave(sound, second: float, rate: float, seconds: float, columns: int) -> list:
    """(low, high) per column of `seconds` of playing the file from `second`
    at `rate` (below 0: backwards; 0: all of it, stretched), round and round
    as Renardo's `loop` does."""
    if not sound.seconds or columns < 1:
        return []
    if rate == 0:
        return sound.peaks(0.0, 1.0, columns)
    out = []
    step = seconds * rate / columns / sound.seconds
    place = second / sound.seconds
    for _ in range(columns):
        a = min(place, place + step) % 1.0
        out.extend(sound.peaks(a, min(1.0, a + max(abs(step), 1e-6)), 1))
        place += step
    return out
