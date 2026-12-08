"""The shared text of a session: a pycrdt Y.Text behind character offsets.

Y.Text counts in UTF-8 bytes, the editor in characters; this class converts
both ways. It is used from the GUI thread only. `pycrdt` is optional: check
`AVAILABLE` before making a SharedText.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable

from .collab import Change, apply

AVAILABLE = False
Doc = Text = None


def available() -> bool:
    """Try (again) to load pycrdt: it may have been installed while the IDE runs."""
    global AVAILABLE, Doc, Text
    if not AVAILABLE:
        try:
            from pycrdt import Doc, Text

            AVAILABLE = True
        except ImportError:  # the IDE works without collaboration
            importlib.invalidate_caches()
    return AVAILABLE


available()


def _bytes(text: str, chars: int) -> int:
    return len(text[:chars].encode("utf-8"))


def changes_from_delta(delta: list[dict], text: str) -> list[Change]:
    """A Y.Text delta (byte counts) as changes in characters of `text`.

    Applied in order; every position already counts the changes before it.
    """
    out: list[Change] = []
    data = text.encode("utf-8")
    pos = 0  # bytes into `data`, which follows the changes made so far
    for step in delta:
        if "retain" in step:
            pos += int(step["retain"])
        elif "insert" in step:
            inserted = str(step["insert"])
            out.append(Change(len(data[:pos].decode("utf-8")), 0, inserted))
            raw = inserted.encode("utf-8")
            data = data[:pos] + raw + data[pos:]
            pos += len(raw)
        elif "delete" in step:
            end = pos + int(step["delete"])
            removed = len(data[pos:end].decode("utf-8"))
            out.append(Change(len(data[:pos].decode("utf-8")), removed, ""))
            data = data[:pos] + data[end:]
    return out


class SharedText:
    def __init__(
        self,
        on_remote: Callable[[list[Change]], None] | None = None,
        on_update: Callable[[bytes], None] | None = None,
    ) -> None:
        """`on_remote(changes)`: someone else edited. `on_update(data)`: an
        edit made here, ready to send to the others."""
        self.on_remote = on_remote
        self.on_update = on_update
        self.value = ""  # the text, always equal to str(self.text)
        self._local = False  # True while an edit made here is being committed
        self.doc = Doc()
        self.text = self.doc.get("text", type=Text)
        self._keep = (self.text.observe(self._text_changed), self.doc.observe(self._committed))

    def _text_changed(self, event) -> None:
        if self._local:
            return
        changes = changes_from_delta(event.delta, self.value)
        for change in changes:
            self.value = apply(self.value, change)
        if changes and self.on_remote is not None:
            self.on_remote(changes)

    def _committed(self, event) -> None:
        if self._local and self.on_update is not None:
            self.on_update(event.update)

    def local(self, change: Change) -> None:
        """An edit made in this editor."""
        start = _bytes(self.value, change.pos)
        end = _bytes(self.value, change.pos + change.removed)
        self.value = apply(self.value, change)
        self._local = True
        try:  # the observers run when the transaction ends
            with self.doc.transaction():
                if end > start:
                    del self.text[start:end]
                if change.inserted:
                    self.text.insert(start, change.inserted)
        finally:
            self._local = False

    def apply(self, update: bytes) -> None:
        """An update from someone else, or the whole state when joining."""
        self.doc.apply_update(update)

    def state(self) -> bytes:
        """Everything, for someone who joins."""
        return self.doc.get_update()
