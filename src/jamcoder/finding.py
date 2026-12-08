"""Find and replace in a text (no Tk). Positions are character offsets."""

from __future__ import annotations

import re


def matches(text: str, query: str, case: bool = False) -> list[tuple[int, int]]:
    """(start, end) of every place where `query` stands, not overlapping."""
    if not query:
        return []
    flags = 0 if case else re.IGNORECASE
    return [(m.start(), m.end()) for m in re.finditer(re.escape(query), text, flags)]


def pick(found: list[tuple[int, int]], cursor: int, direction: int) -> int | None:
    """Which match comes next from `cursor`: the first that starts at or after
    it (direction 1) or the last that starts before it (-1), round to the
    other end. None without matches."""
    if not found:
        return None
    if direction > 0:
        return next((i for i, (start, _) in enumerate(found) if start >= cursor), 0)
    return next((i for i in range(len(found) - 1, -1, -1) if found[i][0] < cursor), len(found) - 1)


def count_text(found: list[tuple[int, int]], current: int | None) -> str:
    """ "3/12", "12", or "no match"."""
    if not found:
        return "no match"
    return f"{current + 1}/{len(found)}" if current is not None else str(len(found))
