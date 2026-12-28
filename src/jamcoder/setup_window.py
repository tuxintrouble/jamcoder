"""Help > Check setup: the list of setup_check in a window, each missing
part with its button; what a fix does scrolls by underneath. The checks and
fixes run in a thread, their results come back through a queue."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import setup_check
from .theme import UI_FONT_FAMILY, UI_FONT_SIZE

POLL_MS = 60
MARKS = {"ok": "✓", "missing": "✗", "optional": "–"}


class SetupDialog:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        restart: Callable[[], None] | None = None,
        at_start: tk.BooleanVar | None = None,
        sclang: str = "",
        checks: Callable[[], list] | None = None,
        fix: Callable[[str, Callable[[str], None]], bool] | None = None,
    ) -> None:
        self.theme = theme
        self.restart = restart
        self.sclang = sclang
        self._checks = checks or (lambda: setup_check.checks(wanted_sclang=self.sclang))
        self._fix = fix or setup_check.fix
        self.found: list[setup_check.Check] = []
        self.busy = False
        self.fixed = False  # something changed: the engine should start again
        self._queue: queue.Queue = queue.Queue()
        self.window = window = tk.Toplevel(parent, bg=theme["panel"], padx=20, pady=16)
        window.title("Check setup – JamCoder")
        window.transient(parent)
        ttk.Label(window, text="What JamCoder needs to make sound", style="Heading.TLabel").pack(
            anchor="w"
        )
        self.rows = ttk.Frame(window, style="Panel.TFrame")
        self.rows.pack(fill=tk.X, pady=(10, 8))
        self.log = tk.Text(
            window, height=8, width=78, bg=theme["bg"], fg=theme["muted"], bd=0,
            highlightthickness=0, padx=8, pady=6, font=(UI_FONT_FAMILY, UI_FONT_SIZE), wrap="word",
        )  # fmt: skip
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.configure(state="disabled")
        bottom = ttk.Frame(window, style="Panel.TFrame")
        bottom.pack(fill=tk.X, pady=(12, 0))
        if at_start is not None:
            ttk.Checkbutton(bottom, variable=at_start, text="check at start").pack(side=tk.LEFT)
        ttk.Button(bottom, text="close", style="Accent.TButton", command=self.close).pack(
            side=tk.RIGHT
        )
        self.restart_button = ttk.Button(bottom, text="restart engine", command=self._restart)
        self.again = ttk.Button(bottom, text="check again", command=self.check)
        self.again.pack(side=tk.RIGHT, padx=(0, 8))
        window.bind("<Escape>", lambda e: self.close())
        self._poll()
        self.check()

    # --- threads --------------------------------------------------------------------

    def _work(self, job: Callable[[], object], done: Callable[[object], None]) -> None:
        self.busy = True
        self.again.state(["disabled"])

        def run() -> None:
            try:
                result = job()
            except Exception as exc:  # shown, the window stays usable
                self._queue.put(("say", f"{exc!r}"))
                result = None
            self._queue.put(("done", (done, result)))

        threading.Thread(target=run, name="setup-check", daemon=True).start()

    def _poll(self) -> None:
        try:
            while True:
                kind, value = self._queue.get_nowait()
                if kind == "say":
                    self._say(value)
                else:
                    done, result = value
                    self.busy = False
                    self.again.state(["!disabled"])
                    done(result)
        except queue.Empty:
            pass
        try:
            self.window.after(POLL_MS, self._poll)
        except tk.TclError:
            pass  # closed

    # --- what it shows --------------------------------------------------------------

    def check(self) -> None:
        if not self.busy:
            self._say("checking…")
            self._work(self._checks, self._show)

    def _show(self, found) -> None:
        self.found = list(found or [])
        for child in self.rows.winfo_children():
            child.destroy()
        theme = self.theme
        for row, item in enumerate(self.found):
            state = "ok" if item.ok else ("optional" if item.optional else "missing")
            colour = {"ok": theme["ok"], "missing": theme["error"], "optional": theme["muted"]}
            tk.Label(
                self.rows, text=MARKS[state], fg=colour[state], bg=theme["panel"],
                font=(UI_FONT_FAMILY, UI_FONT_SIZE, "bold"),
            ).grid(row=row * 2, column=0, sticky="nw", padx=(0, 8))  # fmt: skip
            ttk.Label(self.rows, text=item.label, style="Heading.TLabel").grid(
                row=row * 2, column=1, sticky="w", padx=(0, 14)
            )
            ttk.Label(self.rows, text=item.detail, wraplength=380).grid(
                row=row * 2, column=2, sticky="w"
            )
            if not item.ok and item.fix:
                ttk.Button(
                    self.rows, text=item.fix, command=lambda key=item.key: self.put_right(key)
                ).grid(row=row * 2, column=3, sticky="e", padx=(10, 0))
            if not item.ok and item.hint:
                ttk.Label(self.rows, text=item.hint, style="Muted.TLabel", wraplength=480).grid(
                    row=row * 2 + 1, column=1, columnspan=3, sticky="w", pady=(0, 4)
                )
        missing = [c.label for c in self.found if not c.ok and not c.optional]
        self._say("all there" if not missing else "missing: " + ", ".join(missing))

    def put_right(self, key: str) -> None:
        if self.busy:
            return
        label = next((c.label for c in self.found if c.key == key), key)
        self._say(f"{label}…")

        def job() -> bool:
            return self._fix(key, lambda text: self._queue.put(("say", text)))

        def done(ok) -> None:
            self._say(f"{label}: {'done' if ok else 'did not work, see above'}")
            if ok:
                self.fixed = True
                if self.restart is not None and not self.restart_button.winfo_ismapped():
                    self.restart_button.pack(side=tk.RIGHT, padx=(0, 8))
            self.check()

        self._work(job, done)

    def _say(self, text: str) -> None:
        try:
            self.log.configure(state="normal")
            self.log.insert("end", text + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        except tk.TclError:
            pass

    def log_text(self) -> str:
        return self.log.get("1.0", "end-1c")

    def _restart(self) -> None:
        if self.restart is not None:
            self.restart()
            self._say("engine restarting")

    def close(self) -> None:
        try:
            self.window.destroy()
        except tk.TclError:
            pass
