"""Key bindings: a command that always swallows its key, and the letters
that open menus and pick their entries (Alt+F, then N …)."""

from __future__ import annotations

from collections.abc import Callable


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
