"""The part of an editor tab for a session: edits from the others, who
wrote what, and where the others' cursors are."""

from __future__ import annotations

import tkinter as tk

from . import collab
from .theme import FONT_FAMILY, blend
from .tkindex import offset

CLIP_MARK = "clip:"  # a Tk mark per player: the block it ran last
STARTED_MARK = "started:"  # … and the line its notes light up in


class SharedPart:
    """Mixed into `EditorTab`; uses its text widget and `collab` state."""

    # --- shared editing -------------------------------------------------------------

    def offset(self, index: str = "insert") -> int:
        """Character offset of a Tk index from the start of the text."""
        return len(self.text.get("1.0", index))

    def apply_remote(self, changes: list[collab.Change], author: int) -> None:
        """Edits made by someone else: they go in without coming back out
        through `on_edit`, and the own cursor stays where it was in the text."""
        self.flush_local()
        self.text.edit_separator()
        for change in changes:
            start = offset(change.pos)
            if change.removed:
                self.text.delete(start, offset(change.pos + change.removed))
            if change.inserted:
                self.text.insert(start, change.inserted)
            self._shadow = collab.apply(self._shadow, change)
            self.authors.change(change, author)
            self._moved_by(change, author)
        self.text.edit_separator()
        self._cursor_moved()

    def run_marks(self) -> dict:
        """What running has left in the text, by line number: the host tells
        its guests, whose code runs there (see set_run_marks)."""
        text = self.text

        def spans(tag: str) -> list[list[int]]:
            """(first line, the line after the last) of each range."""
            at = [tuple(map(int, str(i).split("."))) for i in text.tag_ranges(tag)]
            return [[a, b + bool(col)] for (a, _), (b, col) in zip(at[::2], at[1::2], strict=True)]

        out = {"clips": {}, "started": {}}
        for mark in text.mark_names():
            for kind, prefix in (("clips", CLIP_MARK), ("started", STARTED_MARK)):
                if mark.startswith(prefix):
                    out[kind][mark[len(prefix) :]] = int(text.index(mark).split(".")[0])
        out["errors"] = [first for first, _ in spans("error")]
        return {**out, "pending": spans("pending")}

    def set_run_marks(self, marks: dict) -> None:
        """Show the host's `run_marks` here in place of what was there."""
        text = self.text
        for kind, prefix in (("clips", CLIP_MARK), ("started", STARTED_MARK)):
            lines = marks.get(kind) or {}
            for mark in text.mark_names():
                if mark.startswith(prefix) and mark[len(prefix) :] not in lines:
                    text.mark_unset(mark)
            for name, line in lines.items():
                text.mark_set(prefix + str(name), f"{int(line)}.0")
        text.tag_remove("error", "1.0", "end")
        for line in marks.get("errors") or []:
            self.mark_error(int(line), see=False)
        text.tag_remove("pending", "1.0", "end")
        for first, last in marks.get("pending") or []:
            text.tag_add("pending", f"{int(first)}.0", f"{int(last)}.0")

    def _moved_by(self, change: collab.Change, author: int | None) -> None:
        for number, (peer, label) in list(self.peers.items()):
            self.peers[number] = (peer.moved(change), label)
        self.last_edit = change.pos + len(change.inserted)
        self.edits += 1
        self._starts = None
        if self.show_authors:
            self._place_peers()

    @property
    def follow_line(self) -> int:
        """The line an audience should see: in a session where the newest
        edit was made, else where the cursor is."""
        if self.show_authors and self.last_edit is not None:
            return int(self.text.index(offset(self.last_edit)).split(".")[0])
        return self.cursor_line

    def line_author(self, line: int) -> int | None:
        """Who wrote most of a line (None: nobody known)."""
        if self._starts is None:  # where each line starts, until the next edit
            self._starts = [0]
            for row in self._shadow.split("\n"):
                self._starts.append(self._starts[-1] + len(row) + 1)
        if not 1 <= line < len(self._starts):
            return None
        ids = self.authors.ids[self._starts[line - 1] : self._starts[line] - 1]
        ids = [a for a in ids if a is not None]
        return max(set(ids), key=ids.count) if ids else None

    def set_show_authors(self, on: bool) -> None:
        """In a session: who wrote what is kept (for the projection), the tab
        says it is shared (top right); the text keeps its own background."""
        if on and not self.show_authors:  # nobody kept track until now
            self._shadow, self._starts = self.get_text(), None
            if len(self.authors.ids) != len(self._shadow):
                self.authors.reset(len(self._shadow))
        self.show_authors = on
        self._show_badge()
        self._place_peers()

    def _show_badge(self) -> None:
        """ "● session · Ada, Bo" at the top right while the tab is shared."""
        if not self.show_authors:
            if self._badge is not None:
                self._badge.destroy()
                self._badge = None
            return
        if self._badge is None:
            self._badge = tk.Label(
                self.text,
                bg=self.theme["panel"],
                fg=self.theme["ok"],
                font=(FONT_FAMILY, max(7, self.font[1] - 3)),
                padx=6,
                pady=1,
            )
            self._badge.place(relx=1.0, x=-8, y=4, anchor="ne")
        names = ", ".join(peer.name for peer, _ in self.peers.values())
        self._badge.configure(text=f"● session · {names}" if names else "● session")

    def set_peers(self, peers: list[collab.Peer]) -> None:
        """A short tag at each other person's cursor, and what they have
        selected in a pale version of their colour."""
        for author in set(self.peers) - {p.author for p in peers}:
            self.peers.pop(author)[1].destroy()
            self.text.tag_delete(f"peer_sel{author}")
        for peer in peers:
            label = self.peers[peer.author][1] if peer.author in self.peers else None
            if label is None:
                label = tk.Label(
                    self.text,
                    bg=peer.colour,
                    fg=self.theme["panel"],
                    font=(FONT_FAMILY, max(7, self.font[1] - 4), "bold"),
                    padx=2,
                    pady=0,
                    borderwidth=0,
                )
                tag = f"peer_sel{peer.author}"
                self.text.tag_configure(tag, background=blend(peer.colour, self.theme["bg"], 0.7))
                self.text.tag_lower(tag, "sel")
            label.configure(text=peer.short or peer.name)
            self.peers[peer.author] = (peer, label)
        self._show_badge()
        self._place_peers()

    def _place_peers(self) -> None:
        for peer, label in self.peers.values():
            tag = f"peer_sel{peer.author}"
            self.text.tag_remove(tag, "1.0", "end")
            if peer.selection is not None:
                self.text.tag_add(tag, offset(peer.selection[0]), offset(peer.selection[1]))
            box = self.text.bbox(offset(peer.cursor))
            if box is None:  # scrolled out of view
                label.place_forget()
            else:  # at the cursor, just above its line: it never hides what is typed
                label.place(x=box[0], y=max(0, box[1] - label.winfo_reqheight() + 3))
