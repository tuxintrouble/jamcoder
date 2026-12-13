"""Pure text helpers for finding code blocks (no Tk, unit-tested)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Block:
    first_line: int  # 1-based, inclusive
    last_line: int  # 1-based, inclusive
    code: str


def _is_blank(line: str) -> bool:
    return line.strip() == ""


def find_block(text: str, cursor_line: int) -> Block | None:
    """Return the block around `cursor_line` (1-based).

    A block is a run of non-blank lines, like in Pulsardo and the FoxDot editor.
    Returns None if the cursor is on a blank line.
    """
    lines = text.split("\n")
    idx = cursor_line - 1
    if idx < 0 or idx >= len(lines) or _is_blank(lines[idx]):
        return None
    start = idx
    while start > 0 and not _is_blank(lines[start - 1]):
        start -= 1
    end = idx
    while end + 1 < len(lines) and not _is_blank(lines[end + 1]):
        end += 1
    return Block(start + 1, end + 1, "\n".join(lines[start : end + 1]))


def block_starts(text: str) -> list[int]:
    """The first line (1-based) of every block."""
    lines = text.split("\n")
    return [
        n + 1
        for n, line in enumerate(lines)
        if not _is_blank(line) and (n == 0 or _is_blank(lines[n - 1]))
    ]


def neighbour_block(text: str, cursor_line: int, direction: int) -> int | None:
    """The first line of the next block (`direction` 1) or of the one before
    (-1); from inside a block, back goes to its own start first."""
    starts = block_starts(text)
    if direction > 0:
        return next((line for line in starts if line > cursor_line), None)
    return next((line for line in reversed(starts) if line < cursor_line), None)


def line_at(text: str, cursor_line: int) -> Block | None:
    """Return the single line at `cursor_line` as a Block (None if blank)."""
    lines = text.split("\n")
    idx = cursor_line - 1
    if idx < 0 or idx >= len(lines) or _is_blank(lines[idx]):
        return None
    return Block(cursor_line, cursor_line, lines[idx])


def whole(text: str, cursor_line: int) -> Block | None:
    """All of the text as one Block (None if it is blank): Run all."""
    lines = text.rstrip("\n").split("\n")
    if all(_is_blank(line) for line in lines):
        return None
    return Block(1, len(lines), "\n".join(lines))
