"""Indentation for the editor, without Tk."""

from __future__ import annotations

import re

WIDTH = 4
_STRINGS = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'")


def _code(text: str) -> str:
    """The line without strings and comment."""
    return _STRINGS.sub('""', text).split("#")[0].rstrip()


def after_return(before: str) -> str:
    """The indentation of the line that Return starts; `before` is the line
    up to the cursor.

    The new line keeps the indentation; it goes one step in after a `:` and
    while a bracket is still open on this line. From a line of blanks it goes
    back to the margin: an empty line ends a block."""
    if not before.strip():
        return ""
    indent = before[: len(before) - len(before.lstrip())]
    code = _code(before)
    opened = sum(code.count(c) for c in "([{") - sum(code.count(c) for c in ")]}")
    tabs = "\t" in indent  # a file indented with tabs keeps its tabs
    if code.endswith(":") or opened > 0:
        return indent + ("\t" if tabs else " " * WIDTH)
    if opened < 0:  # the bracket of an earlier line was closed
        if tabs:
            return indent[:-1]
        return indent[:-WIDTH] if len(indent) >= WIDTH else ""
    return indent


def backspace(before: str) -> int:
    """How many characters Backspace removes: in the indentation back to the
    previous step, otherwise one."""
    if before and not before.strip(" "):
        return (len(before) - 1) % WIDTH + 1
    return 1


def shift_lines(lines: list[str], out: bool = False) -> list[str]:
    """Ctrl+I: one step in; Ctrl+Shift+I (`out`): one step out. Empty lines
    stay empty; a file indented with tabs gets tabs; out takes away what is
    there, up to one step."""
    tabs = any(line.startswith("\t") for line in lines)
    result = []
    for line in lines:
        if not line.strip():
            result.append(line)
        elif not out:
            result.append(("\t" if tabs else " " * WIDTH) + line)
        elif line.startswith("\t"):
            result.append(line[1:])
        else:
            blanks = len(line) - len(line.lstrip(" "))
            result.append(line[min(blanks, WIDTH) :])
    return result


def toggle_comments(lines: list[str]) -> tuple[list[str], bool]:
    """Ctrl+/: if every line with code is a comment already, the `#` goes
    (with one blank after it); else every such line gets "# " at the
    smallest indentation among them, as in VS Code. Empty lines stay.
    Returns the lines and whether they are comments now."""
    code = [line for line in lines if line.strip()]
    if not code:
        return list(lines), False
    if all(line.lstrip().startswith("#") for line in code):
        out = []
        for line in lines:
            body = line.lstrip()
            if body.startswith("#"):
                cut = 2 if body.startswith("# ") else 1
                line = line[: len(line) - len(body)] + body[cut:]
            out.append(line)
        return out, False
    column = min(len(line) - len(line.lstrip()) for line in code)
    return [line[:column] + "# " + line[column:] if line.strip() else line for line in lines], True
