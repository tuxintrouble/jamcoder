"""Tools > Bounce… (also in the right-click menu): the players of the line,
the selection or the block at the cursor into a sample, in a window.

Tick the players, choose the length (in beats; a length in which they come
round is set when the agent knows one), where the file goes (a folder of the
JamCoder pack such as `loops`, a play character such as `x`, or a whole
path) and its name. *bounce* starts it: a bar shows it counting in to its
bar, recording and writing. *cancel* stops a bounce under way (no file is
written) or closes the window. Done, the window says how the file plays.

The window only asks and shows: `bouncing.py` has the logic, the agent
records (`bounce.py` there)."""

from __future__ import annotations

import os
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import bouncing
from .theme import UI_FONT_FAMILY, UI_FONT_SIZE
from .widgets import Tooltip, escape_closes

TICK_MS = 100  # the progress bar while it counts in and records
PLAN_MS = 250  # typing rests this long before the agent is asked again
BAR_W, BAR_H = 360, 10
DESTINATION_TIP = "a folder of the JamCoder pack (loops), a play character (x, -) or a whole path"


class BounceWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        players: list[str],
        ask_plan: Callable[[dict, Callable[[dict], None]], None],
        start: Callable[[dict, Callable[[dict], None]], None],
        cancel: Callable[[], None],
        beat_now: Callable[[], float],
        on_close: Callable[[], None],
        path: str = "loops",
        choose_file: Callable[[str, str], str] | None = None,
        free_player: Callable[[], str] | None = None,
    ) -> None:
        """`ask_plan(how, reply)` and `start(how, reply)` ask the agent (`how`:
        players, dur, filename, path); `cancel()` stops a bounce under way;
        `beat_now()` the beat heard, for the progress; `choose_file(folder,
        name)` the desktop's save dialog ("" if cancelled)."""
        self.theme, self.ask_plan, self.start_cb, self.cancel_cb = theme, ask_plan, start, cancel
        self.beat_now, self.on_close, self.choose_file = beat_now, on_close, choose_file
        self.free_player = free_player
        self.state = "ready"  # ready, running (waiting for the agent's events), done
        self.job: dict = {}  # the bounce under way: start, beats
        self._plan_job: str | None = None
        self._tick_job: str | None = None
        self._dur_touched = False
        self._name_touched = False
        self.plan: dict = {}
        font = (UI_FONT_FAMILY, UI_FONT_SIZE)

        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Bounce – JamCoder")
        window.resizable(True, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        escape_closes(window, self.close)

        body = ttk.Frame(window, style="Panel.TFrame", padding=(10, 8))
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="players").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 6))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.grid(row=0, column=1, sticky="w", pady=(0, 6))
        self.chosen: dict[str, tk.BooleanVar] = {}
        self.checks: dict[str, ttk.Checkbutton] = {}
        for name in players:
            var = tk.BooleanVar(value=True)
            check = ttk.Checkbutton(row, text=name, variable=var, command=self._changed)
            check.pack(side=tk.LEFT, padx=(0, 10))
            self.chosen[name], self.checks[name] = var, check

        ttk.Label(body, text="from").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=(0, 6))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.grid(row=1, column=1, sticky="w", pady=(0, 6))
        self.copy = tk.BooleanVar(value=False)
        for value, text, tip in (
            (False, "as they sound", "players that play as you hear them now, knobs and all"),
            (True, "as written", "each player's line as the text has it, from a copy nobody hears"),
        ):
            choice = ttk.Radiobutton(row, text=text, value=value, variable=self.copy)
            choice.pack(side=tk.LEFT, padx=(0, 10))
            Tooltip(choice, tip, theme, font)

        ttk.Label(body, text="length").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=(0, 6))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.grid(row=2, column=1, sticky="we", pady=(0, 6))
        self.dur = tk.StringVar(value="8")
        self.dur_box = ttk.Combobox(row, textvariable=self.dur, width=5,
                                    values=[str(4 * n) for n in bouncing.BAR_CHOICES])  # fmt: skip
        self.dur_box.pack(side=tk.LEFT)
        self.dur_box.bind("<<ComboboxSelected>>", lambda e: self._dur_given())
        self.dur_box.bind("<KeyRelease>", lambda e: self._dur_given())
        ttk.Label(row, text="beats").pack(side=tk.LEFT, padx=(4, 10))
        self.hint = tk.StringVar(value="")
        self.hint_label = ttk.Label(row, textvariable=self.hint, style="Muted.TLabel")
        self.hint_label.pack(side=tk.LEFT)

        ttk.Label(body, text="to").grid(row=3, column=0, sticky="w", padx=(0, 10), pady=(0, 6))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.grid(row=3, column=1, sticky="we", pady=(0, 6))
        self.path = tk.StringVar(value=path)
        to = ttk.Combobox(row, textvariable=self.path, width=12, values=list(bouncing.DESTINATIONS))
        to.pack(side=tk.LEFT)
        to.bind("<<ComboboxSelected>>", lambda e: self._changed())
        to.bind("<KeyRelease>", lambda e: self._changed())
        Tooltip(to, DESTINATION_TIP, theme, font)
        ttk.Label(row, text="name").pack(side=tk.LEFT, padx=(12, 4))
        self.name = tk.StringVar(value=bouncing.suggested_name(players))
        self.name_entry = ttk.Entry(row, textvariable=self.name, width=22)
        self.name_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.name_entry.bind("<KeyRelease>", lambda e: self._name_given())
        ttk.Label(row, text=".wav", style="Muted.TLabel").pack(side=tk.LEFT, padx=(2, 0))
        if choose_file is not None:
            save_as = ttk.Button(row, text="save as…", style="Small.TButton", command=self._save_as)
            save_as.pack(side=tk.LEFT, padx=(8, 0))
            Tooltip(save_as, "any folder, with the desktop's dialog", theme, font)

        self.target = tk.StringVar(value="")
        self.target_label = tk.Label(body, textvariable=self.target, bg=theme["panel"],
                                     fg=theme["muted"], font=font, anchor="w")  # fmt: skip
        self.target_label.grid(row=4, column=0, columnspan=2, sticky="we", pady=(0, 8))

        self.bar = tk.Canvas(body, width=BAR_W, height=BAR_H, bg=theme["bg"],
                             highlightthickness=0)  # fmt: skip
        self.bar.grid(row=5, column=0, columnspan=2, sticky="we")
        self.bar.bind("<Configure>", lambda e: self._draw())
        self.fraction = 0.0
        self.said = tk.StringVar(value="")
        self.said_label = tk.Label(body, textvariable=self.said, bg=theme["panel"],
                                   fg=theme["muted"], font=font, anchor="w")  # fmt: skip
        self.said_label.grid(row=6, column=0, columnspan=2, sticky="we", pady=(4, 0))

        foot = ttk.Frame(window, style="Panel.TFrame", padding=(10, 0, 10, 8))
        foot.pack(side=tk.TOP, fill=tk.X)
        self.go_button = ttk.Button(foot, text="bounce", style="Accent.TButton",
                                    command=self.go)  # fmt: skip
        self.go_button.pack(side=tk.RIGHT)
        Tooltip(self.go_button, "Ctrl+Enter", theme, font)
        self.cancel_button = ttk.Button(foot, text="cancel", command=self.cancel)
        self.cancel_button.pack(side=tk.RIGHT, padx=(0, 6))
        self.copy_button = ttk.Button(foot, text="copy line", style="Small.TButton",
                                      command=self._copy)  # fmt: skip
        Tooltip(self.copy_button, "the line that plays the file, to paste", theme, font)
        window.bind("<Control-Return>", lambda e: self.go() or "break")
        if not players:
            self.said.set("no player here: put the cursor on a player line or a block")
        self._changed()
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")

    # --- what is chosen -----------------------------------------------------------

    def players(self) -> list[str]:
        return [name for name, var in self.chosen.items() if var.get()]

    def beats(self) -> float:
        try:
            value = float(self.dur.get().replace(",", "."))
        except ValueError:
            return 0.0
        return value if 0 < value <= 256 else 0.0

    def how(self) -> dict:
        return {
            "players": self.players(),
            "dur": self.beats(),
            "filename": bouncing.clean_name(self.name.get()),
            "path": self.path.get().strip(),
            "copy": bool(self.copy.get()),
        }

    def _dur_given(self) -> None:
        self._dur_touched = True
        self._changed()

    def _name_given(self) -> None:
        self._name_touched = True
        self._changed()

    def _save_as(self) -> None:
        """A folder and a name of one's own: the path becomes the whole folder."""
        target = str(self.plan.get("target") or "")
        folder = os.path.dirname(target) if target else ""
        chosen = self.choose_file(folder, bouncing.clean_name(self.name.get()) + ".wav")
        if not chosen:
            return
        self.path.set(os.path.dirname(chosen))
        self.name.set(bouncing.clean_name(os.path.basename(chosen)))
        self._name_touched = True
        self._changed()

    def _changed(self) -> None:
        """Ask the agent again once the typing rests."""
        if not self._name_touched:
            self.name.set(bouncing.suggested_name(self.players()))
        if self._plan_job is not None:
            self.window.after_cancel(self._plan_job)
        self._plan_job = self.window.after(PLAN_MS, self._ask)
        self._buttons()

    def _ask(self) -> None:
        self._plan_job = None
        if self.state != "running":
            self.ask_plan(self.how(), self.show_plan)

    def show_plan(self, plan: dict) -> None:
        """The agent's answer: who plays, a length that fits, the file."""
        if not self._alive() or self.state == "running":
            return
        if plan.get("error"):
            self.said.set(str(plan["error"]))
            return
        self.plan = plan
        for item in plan.get("players") or []:
            check = self.checks.get(item.get("name"))
            if check is not None:  # one that does not play is bounced from a copy nobody hears
                quiet = "" if item.get("playing") else " (not playing: bounced unheard)"
                check.configure(text=f"{item['name']}{quiet}")
        fits = plan.get("fits")
        if fits and not self._dur_touched and self.beats() != fits:
            self.dur.set(f"{fits:g}")
            self._changed()  # the hint for this length
            return
        bar = float(plan.get("bar") or 4)
        length = bouncing.length_text(self.beats(), bar) if self.beats() else "a length in beats"
        hint = plan.get("hint") or ("loops seamlessly" if fits else "")
        self.hint.set(" · ".join(t for t in (length, hint) if t))
        target = str(plan.get("target") or "")
        replaced = bool(plan.get("exists")) and self.state != "done"  # not the one just made
        self.target.set(f"→ {target}" + ("   (there is one: it is replaced)" if replaced else ""))
        self.target_label.configure(fg=self.theme["warn"] if replaced else self.theme["muted"])
        if plan.get("busy") and self.state == "ready":
            self.said.set("a bounce is under way: one at a time")
        self._buttons()

    def _buttons(self) -> None:
        ready = self.state != "running" and bool(self.players()) and self.beats() > 0
        again = "bounce again" if self.state == "done" else "bounce"
        self.go_button.configure(state="normal" if ready else "disabled", text=again)
        cancel = {"running": "stop", "done": "close"}.get(self.state, "cancel")
        self.cancel_button.configure(text=cancel)

    # --- the bounce ---------------------------------------------------------------

    def go(self) -> None:
        if self.state == "running" or not self.players() or self.beats() <= 0:
            return
        self.state = "running"
        self.copy_button.pack_forget()
        self.fraction = 0.0
        self._draw()
        self.said.set("asking SuperCollider…")
        self._buttons()
        self.start_cb(self.how(), self._started)

    def _started(self, reply: dict) -> None:
        if not self._alive():
            return
        if reply.get("error"):
            self.state = "ready"
            self.said.set(str(reply["error"]))
            self._buttons()

    def event(self, payload: dict) -> None:
        """A `bounce` event from the agent."""
        if not self._alive():
            return
        state = payload.get("state")
        if state == "waiting":
            self.state = "running"
            self.job = {"start": float(payload.get("start") or 0),
                        "beats": float(payload.get("beats") or 0)}  # fmt: skip
            self._tick()
        elif state in ("done", "silent", "failed", "cancelled"):
            self._stop_ticking()
            self.state = "done" if state == "done" else "ready"
            self.fraction = 1.0 if state == "done" else 0.0
            self._draw()
            if state == "done":
                seconds = float(payload.get("seconds") or 0)
                self.said.set(f"saved ({seconds:.1f} s) · plays as {self.play_line()}")
                self.copy_button.pack(side=tk.LEFT)
            elif state == "silent":
                self.said.set("nothing played: no file written")
            elif state == "failed":
                self.said.set(str(payload.get("reason") or "failed"))
            else:
                self.said.set("cancelled: no file written")
            self._buttons()
            if state == "done":
                self._ask()  # the file is there now

    def play_line(self) -> str:
        """`l1 >> loop(…)`, with a player the text does not use yet."""
        line = bouncing.play_line(self.path.get(), bouncing.clean_name(self.name.get()),
                                  self.beats())  # fmt: skip
        player = self.free_player() if self.free_player is not None else ""
        return f"{player} >> {line}" if player else line

    def _copy(self) -> None:
        self.window.clipboard_clear()
        self.window.clipboard_append(self.play_line())
        self.said.set(f"copied: {self.play_line()}")

    def _tick(self) -> None:
        self._stop_ticking()
        if self.state != "running" or not self.job:
            return
        self.fraction, text = bouncing.progress(
            "waiting", self.job["start"], self.job["beats"], self.beat_now()
        )
        self.said.set(text)
        self._draw()
        self._tick_job = self.window.after(TICK_MS, self._tick)

    def _stop_ticking(self) -> None:
        if self._tick_job is not None:
            self.window.after_cancel(self._tick_job)
            self._tick_job = None

    def _draw(self) -> None:
        canvas = self.bar
        canvas.delete("all")
        width = max(1, canvas.winfo_width())
        if self.fraction > 0:
            colour = self.theme["ok"] if self.state == "done" else self.theme["select"]
            canvas.create_rectangle(0, 0, width * min(1.0, self.fraction), BAR_H,
                                    fill=colour, width=0)  # fmt: skip

    # --- the end ------------------------------------------------------------------

    def cancel(self) -> None:
        """A bounce under way stops (no file); else the window closes."""
        if self.state == "running":
            self.cancel_cb()
            self.said.set("stopping…")
            return
        self.close()

    def _alive(self) -> bool:
        try:
            return bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def close(self) -> None:
        """Closed while it records, the bounce goes on: the status line says when it is done."""
        self._stop_ticking()
        if self._plan_job is not None:
            self.window.after_cancel(self._plan_job)
            self._plan_job = None
        if self._alive():
            self.window.destroy()
        self.on_close()
