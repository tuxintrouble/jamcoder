"""Undo and redo for the editors of a line (piano roll, beat editor): copies
of what they edit, one per step. A drag with the mouse is one step: the
window records when the button comes up."""

from __future__ import annotations

import copy
from typing import Generic, TypeVar

T = TypeVar("T")

MAX_STEPS = 200


class History(Generic[T]):
    def __init__(self, state: T) -> None:
        self.reset(state)

    def reset(self, state: T) -> None:
        """A new start: nothing to undo or redo."""
        self._past: list[T] = [copy.deepcopy(state)]
        self._future: list[T] = []

    def record(self, state: T) -> bool:
        """`state` after a change; False if it is the same as the last one."""
        if state == self._past[-1]:
            return False
        self._past.append(copy.deepcopy(state))
        del self._past[:-MAX_STEPS]
        self._future.clear()
        return True

    def undo(self) -> T | None:
        """The state before the last step (a copy to edit), or None."""
        if len(self._past) < 2:
            return None
        self._future.append(self._past.pop())
        return copy.deepcopy(self._past[-1])

    def redo(self) -> T | None:
        if not self._future:
            return None
        self._past.append(self._future.pop())
        return copy.deepcopy(self._past[-1])
