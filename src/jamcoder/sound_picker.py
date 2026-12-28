"""Code > Try synths (Ctrl+Alt+H): a list of synths and presets for the player
line at the cursor. Moving through it plays each on the player at once;
Enter keeps the one chosen, Esc (or closing it) brings the old sound back.
The rows and what to play come from the app (app_audition, audition.py)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .highlight import START, tokenize_line
from .popups import _listbox, _select, _selected
from .theme import FONT_FAMILY, UI_FONT_SIZE

WIDTH = 76  # characters: name, role and most of the summary

Value = tuple[str, str | None]  # (synth, preset or None)


class SoundPicker:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        title: str,
        rows: Callable[[str, set[str]], list[tuple[str, Value]]],
        hear: Callable[[Value], None],
        keep: Callable[[Value, bool], None],
        cancel: Callable[[], None],
        preview: Callable[[Value], str],
        lines: int = 1,
        player: str = "",
    ) -> None:
        """`rows(query, open synths)`; `hear(value)` when one is chosen;
        `keep(value, all lines)`; `cancel()`; `lines`: how many lines the
        player has (more than one: a choice of this line or all)."""
        self.rows_of, self.hear, self.keep_cb, self.cancel_cb = rows, hear, keep, cancel
        self.preview = preview
        self.open: set[str] = set()
        self.shown: list[tuple[str, Value]] = []
        self.done = False
        font = (FONT_FAMILY, UI_FONT_SIZE + 1)
        self.window = window = tk.Toplevel(parent, bg=theme["panel"], padx=8, pady=8)
        window.title(title)
        window.transient(parent)
        self.query = tk.StringVar()
        self.entry = tk.Entry(
            window, textvariable=self.query, bg=theme["bg"], fg=theme["fg"],
            insertbackground=theme["fg"], font=font, borderwidth=0, highlightthickness=1,
            highlightbackground=theme["scroll"], highlightcolor=theme["select"], width=WIDTH,
        )  # fmt: skip
        self.entry.pack(fill=tk.X, pady=(0, 6), ipady=3)
        self.box = _listbox(window, theme, font, height=14, width=WIDTH)
        self.box.pack(fill=tk.BOTH, expand=True)
        self.code = tk.Text(
            window, height=3, width=WIDTH, bg=theme["bg"], fg=theme["fg"], font=font,
            borderwidth=0, highlightthickness=0, padx=6, pady=4, wrap="none",
            takefocus=False, cursor="arrow",
        )  # fmt: skip
        for tag, colour in theme.get("syntax", {}).items():
            self.code.tag_configure(tag, foreground=colour)
        self.code.pack(fill=tk.X, pady=(6, 0))
        self.all_lines = tk.BooleanVar(value=False)
        if lines > 1:
            row = tk.Frame(window, bg=theme["panel"])
            row.pack(fill=tk.X, pady=(6, 0))
            ttk.Label(row, text="apply to").pack(side=tk.LEFT, padx=(0, 6))
            for value, text in ((False, "this line"), (True, f"all {player} lines ({lines})")):
                ttk.Radiobutton(  # the switch of the circle of fifths, this line first
                    row, text=text, value=value, variable=self.all_lines,
                    style="Switch.Toolbutton", takefocus=False,
                ).pack(side=tk.LEFT)  # fmt: skip
        tab = " · Tab this line / all" if lines > 1 else ""
        tk.Label(
            window, text=f"↑↓ hear · → presets · Enter keep · Esc back{tab}", bg=theme["panel"],
            fg=theme["muted"], font=font, anchor="w",
        ).pack(fill=tk.X, pady=(6, 0))  # fmt: skip

        self.query.trace_add("write", lambda *a: self.refresh())
        for widget in (self.entry, self.box):
            widget.bind("<Down>", lambda e: self.move(1))
            widget.bind("<Up>", lambda e: self.move(-1))
            widget.bind("<Next>", lambda e: self.move(10))
            widget.bind("<Prior>", lambda e: self.move(-10))
            widget.bind("<Return>", lambda e: self.keep())
            widget.bind("<Escape>", lambda e: self.cancel())
        if lines > 1:  # the switch by key, too
            for widget in (self.entry, self.box):
                widget.bind(
                    "<Tab>", lambda e: self.all_lines.set(not self.all_lines.get()) or "break"
                )
        self.entry.bind("<Right>", self._right)
        self.entry.bind("<Left>", self._left)
        self.box.bind("<Right>", self._right)
        self.box.bind("<Left>", self._left)
        self.box.bind("<<ListboxSelect>>", lambda e: self._chosen())
        self.box.bind("<Double-Button-1>", lambda e: self.keep())
        window.protocol("WM_DELETE_WINDOW", self.cancel)
        self.refresh(hear=False)
        parent.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - window.winfo_reqwidth()) // 2)
        window.geometry(f"+{x}+{parent.winfo_rooty() + 60}")
        window.lift()
        self.entry.focus_force()

    # --- the list ------------------------------------------------------------------

    def value(self) -> Value | None:
        row = _selected(self.box)
        return self.shown[row][1] if row is not None and self.shown else None

    def refresh(self, hear: bool = True, keep: Value | None = None) -> None:
        """The list anew (search, presets opened); the entry chosen stays if
        it is still there."""
        keep = keep or self.value()
        self.shown = self.rows_of(self.query.get(), self.open)
        self.box.delete(0, "end")
        self.box.insert("end", *[label for label, _ in self.shown])
        values = [v for _, v in self.shown]
        _select(self.box, values.index(keep) if keep in values else 0)
        self._show(hear and self.value() != keep)

    def move(self, step: int) -> str:
        if self.shown:
            _select(self.box, (_selected(self.box) or 0) + step)
            self._show(True)
        return "break"

    def _chosen(self) -> None:
        self._show(True)

    def _right(self, event) -> str | None:
        """→ opens the presets of the synth chosen (in the field: only at its end)."""
        if event.widget is self.entry and self.entry.index("insert") < len(self.query.get()):
            return None
        value = self.value()
        if value is None or value[0] in self.open:
            return "break"
        self.open.add(value[0])
        self.refresh(hear=False, keep=value)
        return "break"

    def _left(self, event) -> str | None:
        """← closes the presets again and goes back to their synth."""
        if event.widget is self.entry and self.entry.index("insert") > 0:
            return None
        value = self.value()
        if value is None or value[0] not in self.open:
            return "break"
        self.open.discard(value[0])
        self.refresh(hear=value[1] is not None, keep=(value[0], None))
        return "break"

    def _show(self, hear: bool) -> None:
        value = self.value()
        text = self.preview(value) if value is not None else ""
        self.code.configure(state="normal")
        self.code.delete("1.0", "end")
        self.code.insert("1.0", text)
        state = START
        for number, line in enumerate(text.split("\n"), 1):
            tokens, state = tokenize_line(line, state)
            for token in tokens:
                self.code.tag_add(token.tag, f"{number}.{token.start}", f"{number}.{token.end}")
        self.code.configure(state="disabled")
        if hear and value is not None:
            self.hear(value)

    # --- the end -------------------------------------------------------------------

    def keep(self) -> str:
        value = self.value()
        if value is not None and not self.done:
            self.done = True
            self._close()
            self.keep_cb(value, self.all_lines.get())
        return "break"

    def cancel(self) -> str:
        if not self.done:
            self.done = True
            self._close()
            self.cancel_cb()
        return "break"

    def _close(self) -> None:
        try:
            self.window.destroy()
        except tk.TclError:
            pass
