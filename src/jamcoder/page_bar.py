"""The pages of the player view and of the controls: `◀ 2 / 3 ▶  ○ ● ○`.

One page is shown at a time. A dot per page, the shown one filled; the page
a device works has a dot in the device's colour, and when the screen shows
another one, `→ 2` goes there. With *add* (the controls) a `+` makes a new
page. Hidden while there is one page and nothing to add.

Turning here moves only the screen; the device keeps its page (only the
device moves itself, and the screen with it)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .view_style import HALF


def dots(shown: int, count: int, device: int | None) -> list[tuple[str, bool]]:
    """Per page (its sign, is it the device's): ● shown, ○ not."""
    return [("●" if n == shown else "○", n == device) for n in range(count)]


class PageBar(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        font,
        on_turn: Callable[[int], None],
        on_go: Callable[[int], None],
        on_add: Callable[[], None] | None = None,
    ) -> None:
        """`on_turn(step)` ◀ ▶ and the wheel; `on_go(page)` a dot or `→ n`
        (0-based); `on_add` the `+`, None for none."""
        super().__init__(parent, bg=theme["panel"])
        self.theme, self.font = theme, font
        self.on_turn, self.on_go, self.on_add = on_turn, on_go, on_add
        self.shown, self.count, self.device = 0, 1, None
        self.colour = theme["note"]
        self.go = self._button("", lambda: self.device is not None and self.on_go(self.device))
        self.left = self._button("◀", lambda: self.on_turn(-1))
        self.label = tk.Label(self, text="", font=font, bg=theme["panel"], fg=theme["fg"])
        self.right = self._button("▶", lambda: self.on_turn(1))
        self.dot_frame = tk.Frame(self, bg=theme["panel"])
        self.add = self._button("+ page", lambda: self.on_add and self.on_add())
        self.dot_labels: list[tk.Label] = []

    def _button(self, text: str, command: Callable[[], None]) -> tk.Label:
        button = tk.Label(self, text=text, font=self.font, bg=self.theme["bg"],
                          fg=self.theme["fg"], cursor="hand2", padx=4)  # fmt: skip
        button.bind("<Button-1>", lambda e: command())
        return button

    def wheel(self, widget: tk.Misc) -> None:
        """The mouse wheel over `widget` turns the pages."""
        widget.bind("<Button-4>", lambda e: self.on_turn(-1), add="+")
        widget.bind("<Button-5>", lambda e: self.on_turn(1), add="+")
        widget.bind("<MouseWheel>", lambda e: self.on_turn(-1 if e.delta > 0 else 1), add="+")

    def show(self, shown: int, count: int, device: int | None = None, colour: str = "") -> None:
        """Page `shown` of `count` on screen; `device` the page a device works
        (None: no device here), in its `colour`."""
        self.shown, self.count, self.device = shown, max(1, count), device
        self.colour = colour or self.theme["note"]
        for widget in self.winfo_children():
            widget.pack_forget()
        many = self.count > 1
        if device is not None and device != shown:
            self.go.configure(text=f"→ {device + 1}", fg=self.colour)
            self.go.pack(side="left", padx=(0, HALF))
        if many:
            self.left.pack(side="left")
            self.label.configure(text=f"{shown + 1} / {self.count}")
            self.label.pack(side="left", padx=HALF)
            self.right.pack(side="left")
            self._dots()
            self.dot_frame.pack(side="left", padx=(HALF, 0))
        if self.on_add is not None:
            self.add.pack(side="left", padx=(HALF, 0))

    def _dots(self) -> None:
        for label in self.dot_labels:
            label.destroy()
        self.dot_labels = []
        for number, (sign, devices) in enumerate(dots(self.shown, self.count, self.device)):
            label = tk.Label(self.dot_frame, text=sign, font=self.font, bg=self.theme["panel"],
                             fg=self.colour if devices else self.theme["fg"],
                             cursor="hand2", padx=1)  # fmt: skip
            label.bind("<Button-1>", lambda e, n=number: self.on_go(n))
            label.pack(side="left")
            self.dot_labels.append(label)
