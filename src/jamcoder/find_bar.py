"""The find bar under an editor tab: Ctrl+F finds, Ctrl+R also replaces.

Typing marks every match and moves to the next one from the cursor; Enter
goes on, Shift+Enter goes back, Escape closes and the text has the keyboard
again. The logic is in `finding`; this is only the Tk part.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from . import finding
from .theme import UI_FONT_FAMILY, UI_FONT_SIZE
from .tkindex import offset
from .widgets import Tooltip

if TYPE_CHECKING:
    from .editor import EditorTab


SHIFT, ALT = 0x1, 0x8  # X's modifier bits (Alt is Mod1)


def only(event, shift: bool, action) -> str | None:
    """`action` for Ctrl+letter just as bound: with Alt, or with Shift when
    none was asked for, the key is another one and goes on."""
    state = int(getattr(event, "state", 0) or 0)
    if state & ALT or bool(state & SHIFT) != shift:
        return None
    action()
    return "break"


class FindBar:
    def __init__(self, tab: EditorTab) -> None:
        self.tab = tab
        text = tab.text
        self.frame = frame = ttk.Frame(tab, style="Panel.TFrame", padding=(8, 4))
        self.query = tk.StringVar(value="")
        self.new = tk.StringVar(value="")
        self.case = tk.BooleanVar(value=False)
        self.word = tk.BooleanVar(value=False)
        self.count = tk.StringVar(value="")
        self.found: list[tuple[int, int]] = []
        self.current: int | None = None

        self.entry = ttk.Entry(frame, textvariable=self.query, width=28)
        ttk.Label(frame, text="find").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.entry.grid(row=0, column=1, sticky="w")
        ttk.Button(
            frame, text="↑", width=2, style="Small.TButton", command=lambda: self.go(-1)
        ).grid(row=0, column=2)
        ttk.Button(
            frame, text="↓", width=2, style="Small.TButton", command=lambda: self.go(1)
        ).grid(row=0, column=3)
        ttk.Checkbutton(frame, text="Aa", variable=self.case, command=self.update).grid(
            row=0, column=4, padx=(8, 0)
        )
        word = ttk.Checkbutton(frame, text="word", variable=self.word, command=self.update)
        word.grid(row=0, column=5, padx=(8, 0))
        Tooltip(word, lambda: "whole word: d1, not d12", tab.theme, (UI_FONT_FAMILY, UI_FONT_SIZE))
        ttk.Label(frame, textvariable=self.count, width=10).grid(row=0, column=6, padx=8)
        ttk.Button(frame, text="×", width=2, style="Small.TButton", command=self.close).grid(
            row=0, column=7
        )
        self.replace_label = ttk.Label(frame, text="replace")
        self.replace_entry = ttk.Entry(frame, textvariable=self.new, width=28)
        self.replace_one = ttk.Button(
            frame, text="replace", style="Small.TButton", command=self.replace
        )
        self.replace_every = ttk.Button(
            frame, text="all", style="Small.TButton", command=self.replace_all
        )

        text.tag_configure("found", background=tab.theme["note"], foreground=tab.theme["fg"])
        text.tag_lower("found", "sel")
        for widget in (self.entry, self.replace_entry):
            widget.bind("<Return>", lambda e: self.go(1) or "break")
            widget.bind("<KP_Enter>", lambda e: self.go(1) or "break")
            widget.bind("<Shift-Return>", lambda e: self.go(-1) or "break")
            widget.bind("<Escape>", lambda e: self.close() or "break")
            # the menu's keys, which live on the editor's text, here too; with
            # Alt (Ctrl+Alt+F: fifths) or an unasked Shift (Ctrl+Shift+R) they
            # go on to the window's
            for key, step in (("<Control-g>", 1), ("<Control-Shift-G>", -1),
                              ("<Control-Lock-G>", 1), ("<Control-Shift-Lock-g>", -1)):  # fmt: skip
                widget.bind(key, lambda e, step=step: only(e, step < 0, lambda: self.go(step)))
            for key in ("<Control-r>", "<Control-Lock-R>"):
                widget.bind(key, lambda e: only(e, False, lambda: self.show(replace=True)))
            for key in ("<Control-f>", "<Control-Lock-F>"):
                widget.bind(key, lambda e: only(e, False, lambda: self.show(replace=False)))
        self.replace_entry.unbind("<Return>")
        self.replace_entry.bind("<Return>", lambda e: self.replace() or "break")
        self.query.trace_add("write", lambda *args: self.update(jump=True))

    def _matches(self) -> list[tuple[int, int]]:
        return finding.matches(
            self.tab.get_text(), self.query.get(), self.case.get(), self.word.get()
        )

    @property
    def shown(self) -> bool:
        return bool(self.frame.winfo_ismapped())

    def show(self, replace: bool = False) -> None:
        """Open the bar; a selection on one line becomes the query."""
        text = self.tab.text
        if text.tag_ranges("sel"):
            chosen = text.get("sel.first", "sel.last")
            if chosen and "\n" not in chosen:
                self.query.set(chosen)
        widgets = (self.replace_label, self.replace_entry, self.replace_one, self.replace_every)
        for column, widget in enumerate(widgets):
            if replace:
                widget.grid(
                    row=1, column=column if column < 2 else column + 1, sticky="w", pady=(4, 0)
                )
            else:
                widget.grid_remove()
        if not self.shown:
            self.frame.pack(side=tk.BOTTOM, fill=tk.X, before=self.tab.gutter)
        self.entry.focus_set()
        self.entry.select_range(0, "end")
        self.update()

    def close(self) -> None:
        self.tab.text.tag_remove("found", "1.0", "end")
        self.frame.pack_forget()
        self.tab.text.focus_set()

    def update(self, jump: bool = False) -> None:
        """Mark every match again (the text may have changed); with `jump`
        the next match from the cursor is chosen as one types."""
        text = self.tab.text
        self.found = self._matches()
        text.tag_remove("found", "1.0", "end")
        for start, end in self.found:
            text.tag_add("found", offset(start), offset(end))
        self.current = None
        if jump and self.found:
            self.go(1, from_start_of_selection=True)
        else:
            self.count.set(finding.count_text(self.found, None) if self.query.get() else "")

    def go(self, direction: int, from_start_of_selection: bool = False) -> int | None:
        """Select the next (1) or previous (-1) match and show it."""
        self.found = self._matches()
        text = self.tab.text
        anchor = "sel.first" if from_start_of_selection and text.tag_ranges("sel") else "insert"
        if direction < 0 and text.tag_ranges("sel"):
            anchor = "sel.first"
        cursor = len(text.get("1.0", anchor))
        if direction > 0 and not from_start_of_selection and text.tag_ranges("sel"):
            cursor = len(text.get("1.0", "sel.first")) + 1  # past the match that is selected
        index = finding.pick(self.found, cursor, direction)
        self.current = index
        self.count.set(finding.count_text(self.found, index) if self.query.get() else "")
        if index is None:
            return None
        start, end = self.found[index]
        text.tag_remove("sel", "1.0", "end")
        text.tag_add("sel", offset(start), offset(end))
        text.mark_set("insert", offset(end))
        text.see(offset(start))
        return index

    def replace(self) -> None:
        """Replace the selected match, then go to the next one."""
        text = self.tab.text
        if self.current is not None and text.tag_ranges("sel"):
            start, end = self.found[self.current]
            if text.get("sel.first", "sel.last") == self.tab.get_text()[start:end]:
                self.tab._replace(offset(start), offset(end), self.new.get())
                text.mark_set("insert", offset(start + len(self.new.get())))
                text.tag_remove("sel", "1.0", "end")
        self.update()
        self.go(1)

    def replace_all(self) -> int:
        """Every match at once, as one undo step; how many."""
        self.found = self._matches()
        count = len(self.found)
        if count:
            self.tab.replace_ranges(self.found, self.new.get())
        self.update()
        self.count.set(f"{count} replaced")
        return count
