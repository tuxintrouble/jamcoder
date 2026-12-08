"""View > OSC stream (Shift+F4): what Renardo sends to SuperCollider, as text;
docked at the right or the bottom (View > Arrange) or in a window.

Every line is one OSC message: when it was sent, how far ahead of the sound
(the clock plans notes `latency` seconds early), and the message itself, e.g.
`/s_new pluck 1001 0 1 freq 261.6 …`. The backend only sends the stream while
it is shown; the filter keeps the lines that contain a word.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .theme import FONT_FAMILY, UI_FONT_SIZE

MAX_LINES = 3000  # the oldest go first


def format_item(item: dict, wanted: str = "") -> list[str]:
    """The lines of one sent packet ("12:34:56.789  +0.250  /s_new …"), only
    those that contain `wanted` (any case)."""
    sent = float(item.get("t") or 0)
    clock = time.strftime("%H:%M:%S", time.localtime(sent)) + f".{int(sent % 1 * 1000):03d}"
    ahead = item.get("ahead")
    lead = f"+{ahead:.3f}" if isinstance(ahead, (int, float)) else "      "
    wanted = wanted.lower()
    return [
        f"{clock}  {lead}  {line}"
        for line in item.get("lines") or ()
        if not wanted or wanted in line.lower()
    ]


def format_payload(payload: dict, wanted: str = "") -> list[str]:
    lines = [line for item in payload.get("items") or () for line in format_item(item, wanted)]
    dropped = int(payload.get("dropped") or 0)
    if dropped:
        lines.append(f"… {dropped} more not shown (too many at once)")
    return lines


class OscView(ttk.Frame):
    """The stream with its filter, pause and clear: in a window of its own
    (OscWindow) or docked at the right or the bottom of the main window."""

    def __init__(self, parent: tk.Misc, theme: dict) -> None:
        super().__init__(parent, style="Panel.TFrame")
        self.theme = theme
        self.paused = tk.BooleanVar(value=False)
        self.wanted = tk.StringVar(value="")
        self.count = tk.StringVar(value="")
        self._lines = 0
        self._seen = 0

        bar = ttk.Frame(self, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="OSC").pack(side=tk.LEFT, padx=(0, 10))
        self.entry = ttk.Entry(bar, textvariable=self.wanted, width=10)
        self.entry.pack(side=tk.LEFT, padx=(0, 10))
        ttk.Checkbutton(bar, text="pause", variable=self.paused).pack(side=tk.LEFT)
        ttk.Button(bar, text="clear", style="Small.TButton", command=self.clear).pack(
            side=tk.LEFT, padx=(10, 0)
        )
        ttk.Label(bar, textvariable=self.count).pack(side=tk.RIGHT)  # messages so far

        self.text = text = tk.Text(
            self,
            bg=theme["bg"],
            fg=theme["fg"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
            borderwidth=0,
            highlightthickness=0,
            padx=8,
            pady=4,
            width=20,
            height=4,
            wrap="none",
            state="disabled",
            selectbackground=theme["select"],
            inactiveselectbackground=theme["select"],
            exportselection=False,
        )
        scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        text.pack(fill=tk.BOTH, expand=True)
        text.tag_configure("time", foreground=theme["muted"])
        text.bind("<Button-1>", lambda e: text.focus_set(), add=True)

    def add(self, payload: dict) -> None:
        """New messages from the backend; while paused they are counted only."""
        items = payload.get("items") or ()
        self._seen += sum(len(i.get("lines") or ()) for i in items)
        self.count.set(str(self._seen))
        if self.paused.get():
            return
        lines = format_payload(payload, self.wanted.get().strip())
        if not lines:
            return
        text = self.text
        at_end = text.yview()[1] >= 0.999  # keep following, unless scrolled back
        text.configure(state="normal")
        for line in lines:
            text.insert("end", line[:22], "time")
            text.insert("end", line[22:] + "\n")
        self._lines += len(lines)
        if self._lines > MAX_LINES:
            text.delete("1.0", f"{self._lines - MAX_LINES + 1}.0")
            self._lines = MAX_LINES
        text.configure(state="disabled")
        if at_end:
            text.see("end")

    def lines(self) -> list[str]:
        return self.text.get("1.0", "end-1c").splitlines()

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self._lines = self._seen = 0
        self.count.set("")


class OscWindow:
    """The OSC stream in a window of its own."""

    def __init__(self, parent: tk.Misc, theme: dict, on_close: Callable[[], None]) -> None:
        self.on_close = on_close
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("OSC stream – JamCoder")
        window.geometry("900x420")
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.view = OscView(window, theme)
        self.view.pack(fill=tk.BOTH, expand=True)
        window.bind("<Escape>", lambda e: self.close())
        self.view.entry.focus_set()

    def __getattr__(self, name):  # add(), lines(), wanted, paused … are the view's
        return getattr(self.view, name)

    def close(self) -> None:
        try:
            self.window.destroy()
        finally:
            self.on_close()
