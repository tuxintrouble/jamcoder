"""Text positions between Python and a Tk text widget.

Python counts characters, and so does Tk in "+Nc". A column in "line.col"
is something else: Tcl 8.6 counts a character beyond the BMP (an emoji) as
two there. So no column from Python goes into "line.col" and none from Tk
is used to cut a Python string; everything goes through `at` and `position`.
"""

from __future__ import annotations


def at(line: int, col: int) -> str:
    """The Tk index of a line (from 1) and a column in characters."""
    return f"{line}.0+{col}c"


def offset(pos: int) -> str:
    """The Tk index of a character offset from the start of the text."""
    return f"1.0+{pos}c"


def position(text, index: str) -> tuple[int, int]:
    """(line, column in characters) of a Tk index in the widget `text`."""
    line, col = text.index(index).split(".")
    if col != "0":
        col = len(text.get(f"{line}.0", index))
    return int(line), int(col)
