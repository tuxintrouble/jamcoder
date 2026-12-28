"""Tools > Recording (Shift+F12 opens and closes it): the session
recording in one window. Sound, or video of the projection, ● rec and
■ stop, how long it runs, and where the file goes: a folder and a name
(empty: date and time).

The window only shows and asks; `recorder.Recorder` records. Closed, the
recording runs on; the status bar shows it with its own ■ stop."""

from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import capture
from .theme import FONT_FAMILY
from .widgets import escape_closes

TICK_MS = 250


def clean_name(text: str) -> str:
    """A file name as typed, without folders and its extension: "" for none."""
    name = text.strip().replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\.(flac|wav|mp3|mp4|mkv)$", "", name, flags=re.IGNORECASE)
    return re.sub(r"[^\w\- .]", "_", name).strip(" .")


def clock(seconds: float) -> str:
    """0:05, 12:30, 1:02:05."""
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class RecordWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        values: dict,
        state: Callable[[], tuple[str | None, float, str]],
        on_start: Callable[[str, str], None],
        on_stop: Callable[[], None],
        on_change: Callable[[dict], None],
        choose_folder: Callable[[str], str],
        on_close: Callable[[], None],
    ) -> None:
        """`values`: record_folder, record_format and record_kind; `state()`:
        (what records or None, seconds it runs, the last file kept);
        `on_start(kind, name)`; `on_change(values)` when a setting changed."""
        self.theme, self.state = theme, state
        self.on_start, self.on_stop, self.on_change = on_start, on_stop, on_change
        self.choose_folder, self.on_close = choose_folder, on_close
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Recording – JamCoder")
        window.resizable(True, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        escape_closes(window, self.close)  # Esc closes, as every tool window
        self.kind = tk.StringVar(value=values.get("record_kind") or "sound")
        self.folder = tk.StringVar(value=str(values.get("record_folder") or ""))
        self.format = tk.StringVar(value=values.get("record_format") or "flac")
        self.name = tk.StringVar(value="")
        self.time_text = tk.StringVar(value="0:00")
        self.note = tk.StringVar(value="")
        self._job: str | None = None

        top = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        top.pack(side=tk.TOP, fill=tk.X)
        self.rec_button = ttk.Button(top, text="● rec", style="Small.TButton", command=self.rec)
        self.rec_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(top, text="■ stop", style="Small.TButton",
                                      command=self.stop)  # fmt: skip
        self.stop_button.pack(side=tk.LEFT, padx=(6, 12))
        self.time_label = tk.Label(top, textvariable=self.time_text, bg=theme["panel"],
                                   fg=theme["muted"], font=(FONT_FAMILY, 18, "bold"),
                                   width=8, anchor="w")  # fmt: skip
        self.time_label.pack(side=tk.LEFT, padx=(0, 12))
        for kind, label in (("sound", "sound"), ("video", "video")):
            ttk.Radiobutton(top, text=label, value=kind, variable=self.kind,
                            command=self._changed).pack(side=tk.LEFT, padx=(0, 8))  # fmt: skip

        where = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        where.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(where, text="folder").pack(side=tk.LEFT)
        folder = ttk.Entry(where, textvariable=self.folder, width=34)
        folder.pack(side=tk.LEFT, padx=(4, 4), fill=tk.X, expand=True)
        folder.bind("<FocusOut>", lambda e: self._changed())
        folder.bind("<Return>", lambda e: self._changed())
        ttk.Button(where, text="choose…", style="Small.TButton", command=self._choose).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Label(where, text="name").pack(side=tk.LEFT)
        self.name_entry = ttk.Entry(where, textvariable=self.name, width=18)
        self.name_entry.pack(side=tk.LEFT, padx=(4, 4))
        self.format_box = ttk.Combobox(where, textvariable=self.format, width=5,
                                       state="readonly", values=list(capture.FORMATS))  # fmt: skip
        self.format_box.pack(side=tk.LEFT)
        self.format_box.bind("<<ComboboxSelected>>", lambda e: self._changed())

        foot = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        foot.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(foot, textvariable=self.note, style="Muted.TLabel").pack(side=tk.LEFT)
        # no Ctrl+Enter: it runs a block elsewhere, a window on top must not record by it
        self.update()

    def values(self) -> dict:
        return {
            "record_kind": self.kind.get(),
            "record_folder": self.folder.get().strip(),
            "record_format": self.format.get(),
        }

    def _changed(self) -> None:
        self.on_change(self.values())
        self.update()

    def _choose(self) -> None:
        chosen = self.choose_folder(self.folder.get())
        if chosen:
            self.folder.set(chosen)
            self._changed()

    def rec(self) -> None:
        if self.state()[0] is None:
            self.on_start(self.kind.get(), clean_name(self.name.get()))
            self.update()

    def stop(self) -> None:
        if self.state()[0] is not None:
            self.on_stop()
            self.name.set("")  # the next one gets its own
            self.update()

    def update(self) -> None:
        """The buttons, the time and the note as the recorder is now."""
        if self._job is not None:
            self.window.after_cancel(self._job)
            self._job = None
        kind, seconds, last = self.state()
        running = kind is not None
        self.rec_button.state(["disabled"] if running else ["!disabled"])
        self.stop_button.state(["!disabled"] if running else ["disabled"])
        self.time_text.set(("● " if running else "") + clock(seconds if running else 0))
        self.time_label.configure(fg=self.theme["error"] if running else self.theme["muted"])
        self.format_box.state(
            ["disabled"] if running or self.kind.get() == "video" else ["!disabled"]
        )
        if running:
            self.note.set(f"recording {kind} · closing this window does not stop it")
            self._job = self.window.after(TICK_MS, self.update)
        else:
            folder = capture.folder(self.folder.get())
            ending = "mp4" if self.kind.get() == "video" else self.format.get()
            name = clean_name(self.name.get()) or "date-time"
            text = f"→ {folder}/{name}.{ending}"
            self.note.set(f"{text}   ·   last: {last}" if last else text)

    def close(self) -> None:
        if self._job is not None:
            self.window.after_cancel(self._job)
        self.window.destroy()
        self.on_close()
