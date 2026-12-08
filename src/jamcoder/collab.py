"""Shared editing without the network part (no Tk, unit-tested).

Edits are `Change`s in character offsets. `Authors` remembers who typed
which character, for the author colours. The sync itself (pycrdt, which
counts in UTF-8 bytes) plugs in on top of this, through `shared.SharedText`.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import NamedTuple

LOCAL = 0  # author id of the person at this keyboard
CHUNK = 1024  # characters `diff` compares at once
PEER_COLOURS = ("#f0a020", "#61afef", "#98c379", "#e06c75", "#c678dd", "#56b6c2")


class Change(NamedTuple):
    pos: int  # character offset from the start of the text
    removed: int  # characters taken out at `pos`
    inserted: str  # text put in at `pos` afterwards


def diff(old: str, new: str) -> Change | None:
    """The one edit that turns `old` into `new` (None if they are equal).

    Common start and end are kept, so a keystroke gives a one-character
    change even in a long text. Equal stretches are skipped a chunk at a
    time: that is what makes it fast in a long text.
    """
    if old == new:
        return None
    limit = min(len(old), len(new))
    start = 0
    while start + CHUNK <= limit and old[start : start + CHUNK] == new[start : start + CHUNK]:
        start += CHUNK
    while start < limit and old[start] == new[start]:
        start += 1
    rest = limit - start
    end = 0
    while end + CHUNK <= rest and (
        old[len(old) - end - CHUNK : len(old) - end] == new[len(new) - end - CHUNK : len(new) - end]
    ):
        end += CHUNK
    while end < rest and old[-1 - end] == new[-1 - end]:
        end += 1
    return Change(start, len(old) - start - end, new[start : len(new) - end])


def apply(text: str, change: Change) -> str:
    return text[: change.pos] + change.inserted + text[change.pos + change.removed :]


def moved(pos: int, change: Change) -> int:
    """Where offset `pos` (a cursor) is after `change`."""
    if pos <= change.pos:
        return pos
    if pos <= change.pos + change.removed:
        return change.pos + len(change.inserted)
    return pos + len(change.inserted) - change.removed


def colour_for(author: int) -> str:
    return PEER_COLOURS[author % len(PEER_COLOURS)]


@dataclass
class Authors:
    """Who wrote each character. None = unknown (loaded from a file)."""

    ids: list[int | None] = field(default_factory=list)

    def reset(self, length: int, author: int | None = None) -> None:
        self.ids = [author] * length

    def change(self, change: Change, author: int | None) -> None:
        self.ids[change.pos : change.pos + change.removed] = [author] * len(change.inserted)

    def fill(self, length: int, runs, default: int | None = None) -> None:
        """Take over who wrote what from `runs()` of someone else's copy;
        the rest is `default`. Runs that do not fit are left out."""
        self.ids = [default] * length
        for run in runs or []:
            try:
                start, end, author = (int(part) for part in run)
            except (TypeError, ValueError):
                continue
            if 0 <= start < end <= length:
                self.ids[start:end] = [author] * (end - start)

    def runs(self) -> list[tuple[int, int, int]]:
        """[(start, end, author)] for every stretch with a known author."""
        out: list[tuple[int, int, int]] = []
        start = 0
        for i in range(1, len(self.ids) + 1):
            if i == len(self.ids) or self.ids[i] != self.ids[start]:
                if self.ids[start] is not None:
                    out.append((start, i, self.ids[start]))
                start = i
        return out


@dataclass(frozen=True)
class Peer:
    author: int
    name: str
    cursor: int  # character offset
    selection: tuple[int, int] | None = None  # (start, end) offsets, if anything is selected
    short: str = ""  # the tag at the cursor; see shorts()

    @property
    def colour(self) -> str:
        return colour_for(self.author)

    def moved(self, change: Change) -> Peer:
        """The same peer after an edit: cursor and selection shift with the text."""
        selection = self.selection
        if selection is not None:
            start, end = moved(selection[0], change), moved(selection[1], change)
            selection = (start, end) if end > start else None
        return replace(self, cursor=moved(self.cursor, change), selection=selection)


def shorts(names: list[str], size: int = 2) -> list[str]:
    """A short tag per name, all different: "Ada" -> "Ad", "Bob" and "Bea" ->
    "Bo" and "Be"; longer where two would be alike ("Seb", "Sebastian")."""
    out: list[str] = []
    for name in names:
        clean = "".join(c for c in name if c.isalnum()) or "?"
        tag = clean[:size].capitalize()
        length = size
        while tag in out and length < len(clean):
            length += 1
            tag = clean[:length].capitalize()
        number = 2
        while tag in out:  # the same name twice
            tag = f"{clean[:size].capitalize()}{number}"
            number += 1
        out.append(tag)
    return out
