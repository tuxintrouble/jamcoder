"""The "+" of the player view and of the controls: a short list with a
search field, the cursor in it. Typing narrows it (`lp` → `lpf`, `lpr`;
`b1 lp` → `b1.lpf`), Enter takes the first (or the one chosen with ↑ ↓),
Esc or a click elsewhere closes it."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

ROWS = 12  # the list, at most this high


def matches(items: list[str], query: str) -> list[str]:
    """`items` that hold every word of `query`: those that begin with its
    first word first (in their order), then the others."""
    words = query.lower().replace(".", " ").split()
    if not words:
        return list(items)
    found = [i for i in items if all(w in i.lower() for w in words)]
    first = words[0]

    def begins(item: str) -> bool:
        return any(part.startswith(first) for part in item.lower().split("."))

    return [i for i in found if begins(i)] + [i for i in found if not begins(i)]


class Picker:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        font,
        items: list[str],
        on_pick: Callable[[str], None],
        at: tuple[int, int],
        title: str = "",
    ) -> None:
        """`items` to choose from, `at` (x, y) on the screen."""
        self.items, self.on_pick = items, on_pick
        self.window = window = tk.Toplevel(parent, bg=theme["fg"])
        window.overrideredirect(True)
        window.geometry(f"+{at[0]}+{at[1]}")
        inner = tk.Frame(window, bg=theme["panel"], padx=4, pady=4)
        inner.pack(padx=1, pady=1)
        if title:
            tk.Label(inner, text=title, font=font, bg=theme["panel"],
                     fg=theme["muted"]).pack(anchor="w")  # fmt: skip
        self.query = tk.StringVar(value="")
        self.entry = tk.Entry(inner, textvariable=self.query, font=font, width=22,
                              bg=theme["bg"], fg=theme["fg"], insertbackground=theme["fg"],
                              relief="flat")  # fmt: skip
        self.entry.pack(fill="x")
        self.list = tk.Listbox(inner, font=font, height=ROWS, bg=theme["bg"], fg=theme["fg"],
                               selectbackground=theme["select"], relief="flat",
                               highlightthickness=0, activestyle="none")  # fmt: skip
        self.list.pack(fill="both", pady=(4, 0))
        self.query.trace_add("write", lambda *a: self._fill())
        self.entry.bind("<Return>", lambda e: self.pick())
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        for widget in (self.entry, self.list):
            widget.bind("<Escape>", lambda e: self.close())
        self.list.bind("<Double-Button-1>", lambda e: self.pick())
        self.list.bind("<Return>", lambda e: self.pick())
        window.bind("<FocusOut>", lambda e: window.after(50, self._lost))
        self._fill()
        window.after_idle(self.entry.focus_force)

    def shown(self) -> list[str]:
        return list(self.list.get(0, "end"))

    def _fill(self) -> None:
        self.list.delete(0, "end")
        for item in matches(self.items, self.query.get()):
            self.list.insert("end", item)
        if self.list.size():
            self.list.selection_set(0)

    def _move(self, step: int) -> str:
        chosen = self.list.curselection()
        at = (chosen[0] if chosen else -1) + step
        if 0 <= at < self.list.size():
            self.list.selection_clear(0, "end")
            self.list.selection_set(at)
            self.list.see(at)
        return "break"

    def pick(self) -> None:
        chosen = self.list.curselection()
        if not chosen and self.list.size():
            chosen = (0,)
        if chosen:
            item = self.list.get(chosen[0])
            self.close()
            self.on_pick(item)

    def _lost(self) -> None:
        try:
            focus = self.window.focus_get()
        except (tk.TclError, KeyError):
            focus = None
        if focus is None or not str(focus).startswith(str(self.window)):
            self.close()

    def close(self) -> None:
        try:
            self.window.destroy()
        except tk.TclError:
            pass
