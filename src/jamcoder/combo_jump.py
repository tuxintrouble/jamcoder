"""Type to jump in a read-only combobox: a letter picks the next entry that
starts with it, a few letters typed quickly the first that starts with them.

Works on the closed box (with the focus) and in its open list. `match` is the
logic, without Tk."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable, Sequence
from tkinter import ttk

PAUSE = 0.8  # seconds between letters that still count as one word


def step(values: Sequence[str], current: str, direction: int) -> str | None:
    """The entry after `current` (direction 1) or before it (-1), round the
    end. An unknown `current` starts at the first or the last entry."""
    if not values:
        return None
    if current in values:
        return values[(list(values).index(current) + direction) % len(values)]
    return values[0] if direction > 0 else values[-1]


def match(values: Sequence[str], current: int, typed: str) -> int | None:
    """The entry `typed` means, seen from `current` (-1: none chosen).

    The same letter again goes on to the next entry with it, round the list;
    a longer word stays on the current entry while that still fits."""
    typed = typed.lower()
    if not typed or not values:
        return None
    names = [str(v).lower() for v in values]
    count = len(names)
    if len(set(typed)) == 1:  # "p", "pp", "ppp": the next one with p
        letter = typed[0]
        for step in range(1, count + 1):
            index = (current + step) % count
            if names[index].startswith(letter):
                return index
        return None
    start = max(current, 0)
    for step in range(count):
        index = (start + step) % count
        if names[index].startswith(typed):
            return index
    return None


class TypeJump:
    """Attach to a read-only combobox. `picked(value)` is called when a
    letter chooses an entry on the closed box; in the open list a letter only
    moves the highlight, and Enter or a click chooses, as usual."""

    def __init__(self, box: ttk.Combobox, picked: Callable[[str], None] | None = None) -> None:
        self.box, self.picked = box, picked
        self._typed, self._at = "", 0.0
        box.bind("<KeyPress>", self._on_box, add=True)
        try:  # the open list: a listbox Tk makes, Python has no widget for it
            self.listbox = box.tk.eval(f"ttk::combobox::PopdownWindow {box}") + ".f.l"
        except tk.TclError:
            self.listbox = ""
            return
        script = box.register(self._on_list) + " %A"
        box.tk.call("bind", self.listbox, "<KeyPress>", "+" + script)

    def _find(self, values: list[str], current: int, char: str) -> int | None:
        """The entry for the letters typed so far; a letter that fits none
        with them starts a new word."""
        now = time.monotonic()
        word = self._typed + char if now - self._at < PAUSE else char
        self._at = now
        index = match(values, current, word)
        if index is None and word != char:
            word, index = char, match(values, current, char)
        self._typed = word
        return index

    @staticmethod
    def _letter(char: str) -> bool:
        return len(char) == 1 and (char.isalnum() or char in "_-#")

    def _on_box(self, event) -> str | None:
        if not self._letter(event.char) or event.state & 0x4:  # Ctrl+… stays a shortcut
            return None
        values = list(self.box.cget("values"))
        index = self._find([str(v) for v in values], self.box.current(), event.char)
        if index is not None:
            self.box.current(index)
            if self.picked is not None:
                self.picked(str(values[index]))
        return "break"  # a letter here is not a note or a shortcut of the window

    def _on_list(self, char: str) -> None:
        """A letter in the open list: move the highlight there."""
        if not self._letter(char):
            return
        call, lb = self.box.tk.call, self.listbox
        split = self.box.tk.splitlist
        chosen = split(call(lb, "curselection"))
        current = int(chosen[0]) if chosen else -1
        values = [str(v) for v in split(call(lb, "get", 0, "end"))]
        index = self._find(values, current, char)
        if index is None:
            return
        call(lb, "selection", "clear", 0, "end")
        call(lb, "selection", "set", index)
        call(lb, "activate", index)
        call(lb, "see", index)
