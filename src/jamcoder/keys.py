"""Key bindings: a command that always swallows its key, and the letters
that open menus and pick their entries (Alt+F, then N …)."""

from __future__ import annotations

import re
from collections.abc import Callable

_LETTER = re.compile(r"<((?:(?:Control|Alt|Shift|Lock)-)*)(?:Key-)?([A-Za-z])>")


def caps_safe(sequence: str) -> list[str]:
    """The Tk sequences for a Ctrl or Alt key with a letter, Caps Lock or not.
    With Caps Lock Tk sees the capital, so `<Control-K>` (meant: Ctrl+Shift+K)
    also took Ctrl+K: a capital means Shift, said so; a small letter gets its
    Caps Lock twin. Other sequences stay as they are."""
    found = _LETTER.fullmatch(sequence)
    if found is None:
        return [sequence]
    mods = [m for m in found.group(1).split("-") if m]
    letter = found.group(2)
    if "Lock" in mods or not ({"Control", "Alt"} & set(mods)):
        return [sequence]
    plain = [m for m in mods if m != "Shift"]
    if letter.isupper() or "Shift" in mods:  # Ctrl+Shift+K: with Caps Lock it is a "k"
        shift = "-".join([*plain, "Shift"])
        return [f"<{shift}-{letter.upper()}>", f"<{shift}-Lock-{letter.lower()}>"]
    mods_text = "-".join(plain)
    return [f"<{mods_text}-{letter}>", f"<{mods_text}-Lock-{letter.upper()}>"]


def breaking(command: Callable, *args) -> Callable:
    """A Tk event handler that runs `command(*args)` and stops Tk's own
    binding for the key, whatever the command returns."""

    def run(event=None) -> str:
        command(*args)
        return "break"

    return run


def underlines(labels: list[str | None], avoid: str = "") -> list[int]:
    """For each label the index of the letter to underline: the first letter
    of a word that no label before has taken, else any free letter, else -1.
    None (a separator) gives -1 and takes nothing. Letters in `avoid` are
    never taken (Alt+letter is another command's)."""
    taken: set[str] = set(avoid.lower())
    out = []
    for label in labels:
        index = -1
        if label:
            starts = [
                i for i, c in enumerate(label) if c.isalnum() and (i == 0 or label[i - 1] == " ")
            ]
            rest = [i for i, c in enumerate(label) if c.isalnum() and i not in starts]
            for i in starts + rest:
                if label[i].lower() not in taken:
                    index = i
                    taken.add(label[i].lower())
                    break
        out.append(index)
    return out
