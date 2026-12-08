"""Bookmarks: lines to jump to, like in the Eric IDE (no Tk).

The editor keeps them as Tk marks, so they move with the text; this module
only decides where the next jump goes and how they are kept per file.
"""

from __future__ import annotations


def step(lines: list[int], current: int, direction: int) -> int | None:
    """The next bookmark after `current` (direction 1) or before it (-1),
    round to the other end; None without bookmarks."""
    if not lines:
        return None
    ordered = sorted(set(lines))
    if direction > 0:
        return next((line for line in ordered if line > current), ordered[0])
    return next((line for line in reversed(ordered) if line < current), ordered[-1])


def stored(settings: dict, path: str) -> list[int]:
    """The bookmarks kept for a file, as positive line numbers."""
    kept = settings.get("bookmarks")
    lines = kept.get(path) if isinstance(kept, dict) else None
    if not isinstance(lines, list):
        return []
    return sorted({int(n) for n in lines if isinstance(n, int) and n > 0})


def store(settings: dict, path: str, lines: list[int]) -> None:
    """Keep the bookmarks of a file; a file without any is forgotten."""
    kept = settings.get("bookmarks")
    kept = dict(kept) if isinstance(kept, dict) else {}
    if lines:
        kept[path] = sorted(set(lines))
    else:
        kept.pop(path, None)
    settings["bookmarks"] = kept
