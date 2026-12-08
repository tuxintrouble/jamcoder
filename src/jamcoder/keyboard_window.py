"""Tools > Keyboard: a piano on screen, played with the mouse or the computer
keys while it has the focus, at once (not on the clock).

Keys pressed on a MIDI keyboard light up here too: the runtime reports them
in its `keyboard` events. Which computer key plays which note is in `piano`.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import piano
from .library import BLACK_KEYS
from .recording import GRIDS
from .theme import FONT_FAMILY

KEY_W, KEY_H = 22, 112  # a white key, in pixels
RELEASE_MS = 30  # a key up this soon followed by a key down is the key repeat


class KeyboardWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        play: Callable[[int, int, bool], None],
        choose_synth: Callable[[str], None],
        synths: list[str],
        on_close: Callable[[], None],
        record: Callable[[], None] | None = None,
    ) -> None:
        self.theme, self.play, self.choose_synth = theme, play, choose_synth
        self.on_close, self.record = on_close, record
        self.grid = tk.StringVar(value="1/4")
        self.click = tk.BooleanVar(value=True)
        self.rec_text = tk.StringVar(value="● rec")
        self.rec_state = tk.StringVar(value="space: record")
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Keyboard – JamCoder")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.octave = 4
        self.synth = tk.StringVar(value="pluck")
        self.velocity = tk.IntVar(value=100)
        self.octave_text = tk.StringVar()
        self.device = tk.StringVar(value="on-screen only")
        self.mine: set[int] = set()  # held here (mouse, computer keys)
        self.remote: set[int] = set()  # held on the MIDI keyboard
        self._keys_down: dict[str, int] = {}  # keysym -> the note it started
        self._releasing: dict[str, str] = {}  # keysym -> after job
        self._mouse_note: int | None = None

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="synth").pack(side=tk.LEFT)
        self.synth_box = ttk.Combobox(
            bar, textvariable=self.synth, values=synths, width=14, state="readonly"
        )
        self.synth_box.pack(side=tk.LEFT, padx=(6, 14))
        self.synth_box.bind("<<ComboboxSelected>>", self._synth_chosen)
        ttk.Label(bar, textvariable=self.octave_text).pack(side=tk.LEFT)
        ttk.Label(bar, text="velocity").pack(side=tk.LEFT, padx=(14, 6))
        ttk.Scale(bar, from_=1, to=127, variable=self.velocity, length=120).pack(side=tk.LEFT)
        ttk.Label(bar, textvariable=self.device).pack(side=tk.RIGHT)
        if record is not None:
            rec = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
            rec.pack(side=tk.TOP, fill=tk.X)
            self.rec_button = ttk.Button(
                rec, textvariable=self.rec_text, style="Small.TButton", command=self._record
            )
            self.rec_button.pack(side=tk.LEFT)
            ttk.Label(rec, text="grid").pack(side=tk.LEFT, padx=(14, 6))
            grids = ttk.Combobox(
                rec, textvariable=self.grid, values=list(GRIDS), width=5, state="readonly"
            )
            grids.pack(side=tk.LEFT)
            grids.bind("<<ComboboxSelected>>", lambda e: self.canvas.focus_set())
            ttk.Checkbutton(
                rec,
                text="click",
                variable=self.click,
                command=lambda: self.canvas.focus_set(),
                takefocus=False,
            ).pack(side=tk.LEFT, padx=(14, 0))
            ttk.Label(rec, textvariable=self.rec_state).pack(side=tk.LEFT, padx=(14, 0))

        keys = piano.layout()
        whites = sum(1 for _, black, _ in keys if not black)
        self.canvas = canvas = tk.Canvas(
            window,
            width=whites * KEY_W + 2,
            height=KEY_H + 2,
            bg=theme["panel"],
            highlightthickness=0,
            takefocus=True,
        )
        canvas.pack(padx=8, pady=(0, 8))
        self._items: dict[int, int] = {}
        for black_pass in (False, True):  # black keys on top
            for note, black, x in keys:
                if black != black_pass:
                    continue
                width, height = (KEY_W * 0.6, KEY_H * 0.62) if black else (KEY_W, KEY_H)
                self._items[note] = canvas.create_rectangle(
                    1 + x * KEY_W,
                    1,
                    1 + x * KEY_W + width,
                    1 + height,
                    fill=self._colour(note),
                    outline=theme["scroll"],
                    tags=("key", f"note:{note}"),
                )
        canvas.tag_bind("key", "<ButtonPress-1>", self._mouse_down)
        canvas.bind("<ButtonRelease-1>", self._mouse_up)
        window.bind("<KeyPress-space>", lambda e: self._record() or "break")
        window.bind("<KeyPress>", self._key_down)
        window.bind("<KeyRelease>", self._key_up)
        window.bind("<Escape>", lambda e: self.close())
        self._show_octave()
        canvas.focus_set()

    # --- drawing -----------------------------------------------------------------

    def _colour(self, note: int) -> str:
        if note in self.mine or note in self.remote:
            return self.theme["knob"]
        return self.theme["bg"] if note % 12 in BLACK_KEYS else self.theme["fg"]

    def _paint(self, note: int) -> None:
        item = self._items.get(note)
        if item is not None:
            self.canvas.itemconfigure(item, fill=self._colour(note))

    def _show_octave(self) -> None:
        self.octave_text.set(f"keys at {piano.note_name(12 * (self.octave + 1))}  (← →)")
        canvas, theme = self.canvas, self.theme
        canvas.delete("label")
        for note, letter in piano.labels(self.octave).items():
            box = canvas.coords(self._items[note]) if note in self._items else None
            if not box:
                continue
            black = note % 12 in BLACK_KEYS
            canvas.create_text(
                (box[0] + box[2]) / 2,
                box[3] - 10,
                text=letter,
                font=(FONT_FAMILY, 8),
                fill=theme["fg"] if black else theme["bg"],
                tags="label",
            )

    def show_state(self, state: dict) -> None:
        """A `keyboard` event: keys held on the MIDI keyboard, synth and port."""
        before, self.remote = self.remote, set(state.get("pressed") or ())
        for note in before ^ self.remote:
            self._paint(note)
        synth = str(state.get("synth") or "")
        if synth and self.window.focus_get() is not self.synth_box:
            self.synth.set(synth)
        port = str(state.get("port") or "")
        self.device.set(port.split(":")[0] if state.get("connected") and port else "on-screen only")
        if "recording" in state:
            self.show_recording(str(state.get("recording") or ""), int(state.get("recorded") or 0))

    def show_recording(self, recording: str, notes: int = 0) -> None:
        """ "" (not recording), "armed" (the count-in) or "on"."""
        if recording == "armed":
            self.rec_text.set("■ stop")
            self.rec_state.set("count-in: from the next bar")
        elif recording == "on":
            self.rec_text.set("■ stop")
            self.rec_state.set(f"recording · {notes} notes")
        else:
            self.rec_text.set("● rec")
            self.rec_state.set("space: record")

    def _record(self) -> None:
        if self.record is not None:
            self.record()
        self.canvas.focus_set()

    # --- playing -----------------------------------------------------------------

    def _note(self, note: int, on: bool) -> None:
        if on:
            self.mine.add(note)
        else:
            self.mine.discard(note)
        self._paint(note)
        self.play(note, int(self.velocity.get()), on)

    def _key_down(self, event) -> str | None:
        keysym = event.keysym
        if keysym in piano.OCTAVE_KEYS:
            self.octave = piano.clamp_octave(self.octave + piano.OCTAVE_KEYS[keysym])
            self._show_octave()
            return "break"
        job = self._releasing.pop(keysym, None)
        if job is not None:  # the key repeat: it was never let go
            self.window.after_cancel(job)
            return "break"
        if keysym in self._keys_down:
            return "break"
        note = piano.note_for(keysym, self.octave)
        if note is None:
            return None
        self._keys_down[keysym] = note
        self._note(note, True)
        return "break"

    def _key_up(self, event) -> None:
        keysym = event.keysym
        if keysym in self._keys_down and keysym not in self._releasing:
            self._releasing[keysym] = self.window.after(RELEASE_MS, lambda: self._release(keysym))

    def _release(self, keysym: str) -> None:
        self._releasing.pop(keysym, None)
        note = self._keys_down.pop(keysym, None)
        if note is not None:
            self._note(note, False)

    def _mouse_down(self, event) -> None:
        self.canvas.focus_set()
        item = self.canvas.find_withtag("current")
        tags = self.canvas.gettags(item[0]) if item else ()
        note = next((int(t[5:]) for t in tags if t.startswith("note:")), None)
        if note is not None:
            self._mouse_note = note
            self._note(note, True)

    def _mouse_up(self, event) -> None:
        note, self._mouse_note = self._mouse_note, None
        if note is not None:
            self._note(note, False)

    def _synth_chosen(self, event=None) -> None:
        self.choose_synth(self.synth.get())
        self.canvas.focus_set()  # the letters play again, not pick a synth

    def close(self) -> None:
        """Let go of everything still held, then go."""
        for job in self._releasing.values():
            self.window.after_cancel(job)
        for note in sorted(self.mine):
            self.play(note, 0, False)
        self.mine.clear()
        try:
            self.window.destroy()
        finally:
            self.on_close()
