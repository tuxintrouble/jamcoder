"""Tools > Looper (Shift+F11): live looping with the audio input.

Before a take the input's level shows, with its gain and whether it is
heard (live monitor); with effects in *fx* ("lpf=800, room=0.4") it is
heard through them, and they go into the take's code. The take itself is
recorded as it comes. A take: a length in bars, or *free* (from the next bar
until ■ stop); ● rec arms it (the count-in clicks if wanted), ■ stop ends it
at the next bar, ✕ throws it away. In its last bar its player goes into the
editor and runs (app_looper.py); afterwards its waveform shows here, over
the bars, so a take that came early or late is seen at once."""

from __future__ import annotations

import ast
import math
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from .audio_file import Sound
from .theme import FONT_FAMILY, UI_FONT_FAMILY, blend
from .widgets import CueSwitch, Tooltip, escape_closes

LENGTHS = ("free", "1", "2", "4", "8", "16")  # bars
GAIN_DB = (-24.0, 24.0)
METER_W, METER_H = 180, 12
WAVE_H = 96
WIDTH = 640


def fx_problem(text: str) -> str:
    """What is wrong with the effects as code ("" if nothing):
    keywords only, as after a synth's notes: `lpf=800, room=0.4`."""
    text = text.strip()
    if not text:
        return ""
    try:
        call = ast.parse(f"f({text})", mode="eval").body
    except SyntaxError:
        return "fx: not code, e.g. lpf=800, room=0.4"
    if not isinstance(call, ast.Call) or call.args or any(k.arg is None for k in call.keywords):
        return "fx: name=value only, e.g. lpf=800"
    return ""


def db_text(db: float) -> str:
    return f"{db:+.0f} dB"


def meter_x(value: float, width: int = METER_W) -> float:
    """Where a level (0..1, amplitude) sits on the meter: 60 dB over its width."""
    if value <= 0:
        return 0.0
    return max(0.0, min(1.0, (20 * math.log10(value) + 60) / 60)) * width


class LooperWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        values: dict,
        on_input: Callable[[dict], None],
        on_rec: Callable[[], None],
        on_stop: Callable[[], None],
        on_cancel: Callable[[], None],
        on_edit: Callable[[], None],
        on_close: Callable[[], None],
        cue: Callable[[], None] | None = None,
    ) -> None:
        """`values`: the settings loop_* (bars 0: free), shown and changed here.
        `cue()`: the input's monitor to the headphones or back to the hall."""
        self.theme, self.on_input = theme, on_input
        self.on_rec, self.on_stop, self.on_cancel = on_rec, on_stop, on_cancel
        self.on_edit, self.on_close = on_edit, on_close
        self.sound: Sound | None = None
        self.take: dict | None = None
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Looper – JamCoder")
        window.resizable(True, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        escape_closes(window, self.close)  # Esc closes, as every tool window
        bars = int(values.get("loop_bars", 4))
        self.length = tk.StringVar(value="free" if bars == 0 else str(bars))
        self.channel = tk.StringVar(value=str(values.get("loop_channel", 1)))
        self.stereo = tk.BooleanVar(value=bool(values.get("loop_stereo", False)))
        self.click = tk.BooleanVar(value=bool(values.get("loop_click", True)))
        self.offset = tk.StringVar(value=str(values.get("loop_offset", 0)))
        self.gain = tk.DoubleVar(value=float(values.get("loop_gain", 0.0)))
        self.monitor = tk.BooleanVar(value=bool(values.get("loop_monitor", False)))
        self.fx = tk.StringVar(value=str(values.get("loop_fx", "")))
        self.gain_text = tk.StringVar(value=db_text(self.gain.get()))
        self.state_text = tk.StringVar(value="ready")
        self.code_text = tk.StringVar(value="")

        top = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        top.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(top, text="input").pack(side=tk.LEFT)
        channel = ttk.Combobox(top, textvariable=self.channel, width=3, state="readonly",
                               values=[str(n) for n in range(1, 9)])  # fmt: skip
        channel.pack(side=tk.LEFT, padx=(4, 6))
        channel.bind("<<ComboboxSelected>>", lambda e: self._input_changed())
        ttk.Checkbutton(top, text="stereo", variable=self.stereo,
                        command=self._input_changed).pack(side=tk.LEFT, padx=(0, 12))  # fmt: skip
        ttk.Label(top, text="gain").pack(side=tk.LEFT)
        self.gain_scale = ttk.Scale(top, from_=GAIN_DB[0], to=GAIN_DB[1], variable=self.gain,
                                    length=140, command=lambda v: self._gain_moved())  # fmt: skip
        self.gain_scale.pack(side=tk.LEFT, padx=4)
        self.gain_scale.bind("<Double-Button-1>", lambda e: self._gain_reset())
        ttk.Label(top, textvariable=self.gain_text, width=7).pack(side=tk.LEFT)
        self.meter = tk.Canvas(top, width=METER_W, height=METER_H, bg=theme["bg"],
                               highlightthickness=0)  # fmt: skip
        self.meter.pack(side=tk.LEFT, padx=(4, 12))
        ttk.Checkbutton(top, text="live monitor", variable=self.monitor,
                        command=self._input_changed).pack(side=tk.LEFT)  # fmt: skip
        self.cue_switch = CueSwitch(top, theme, cue) if cue is not None else None
        if self.cue_switch is not None:  # the monitor heard in the hall or the headphones
            self.cue_switch.pack(side=tk.LEFT, padx=(8, 0))

        effects = ttk.Frame(window, style="Panel.TFrame", padding=(8, 2))
        effects.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(effects, text="fx").pack(side=tk.LEFT)
        self.fx_entry = ttk.Entry(effects, textvariable=self.fx, width=40)
        self.fx_entry.pack(side=tk.LEFT, padx=(4, 8))
        self.fx_entry.bind("<Return>", lambda e: self._input_changed())
        self.fx_entry.bind("<FocusOut>", lambda e: self._input_changed())
        # says only what is wrong; what the field does is its tooltip
        self.fx_note = ttk.Label(effects, style="Muted.TLabel", text="")
        self.fx_note.pack(side=tk.LEFT)
        Tooltip(self.fx_entry, "heard live, then in the loop's code", theme, (UI_FONT_FAMILY, 9))

        row = ttk.Frame(window, style="Panel.TFrame", padding=(8, 2))
        row.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(row, text="length").pack(side=tk.LEFT)
        ttk.Combobox(row, textvariable=self.length, width=5, state="readonly",
                     values=LENGTHS).pack(side=tk.LEFT, padx=(4, 2))  # fmt: skip
        ttk.Label(row, text="bars").pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(row, text="count-in", variable=self.click).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(row, text="later by").pack(side=tk.LEFT)
        ttk.Entry(row, textvariable=self.offset, width=4).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="ms").pack(side=tk.LEFT, padx=(0, 12))
        self.rec_button = ttk.Button(row, text="● rec", style="Small.TButton", command=on_rec)
        self.stop_button = ttk.Button(row, text="■ stop", style="Small.TButton", command=on_stop)
        self.cancel_button = ttk.Button(
            row, text="✕ cancel", style="Small.TButton", command=on_cancel
        )
        for button in (self.rec_button, self.stop_button, self.cancel_button):
            button.pack(side=tk.LEFT, padx=(0, 4))
        ttk.Label(row, textvariable=self.state_text).pack(side=tk.LEFT, padx=(8, 0))

        self.canvas = tk.Canvas(window, width=WIDTH, height=WAVE_H, bg=theme["bg"],
                                highlightthickness=0)  # fmt: skip
        self.canvas.pack(side=tk.TOP, fill=tk.X, expand=True, padx=8, pady=(6, 0))
        self.canvas.bind("<Configure>", lambda e: self.draw())
        foot = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
        foot.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(foot, textvariable=self.code_text, style="Muted.TLabel").pack(side=tk.LEFT)
        self.edit_button = ttk.Button(foot, text="edit", style="Small.TButton", command=on_edit)
        self.edit_button.pack(side=tk.RIGHT)
        self.show_state("")
        self.show_level(0.0, 0.0)

    # --- what it holds ---

    def values(self) -> dict:
        """The settings as chosen here."""
        try:
            offset = max(0, min(500, int(float(self.offset.get() or 0))))
        except ValueError:
            offset = 0
        length = self.length.get()
        return {
            "loop_bars": 0 if length == "free" else int(length),
            "loop_channel": int(self.channel.get() or 1),
            "loop_stereo": bool(self.stereo.get()),
            "loop_click": bool(self.click.get()),
            "loop_offset": offset,
            "loop_gain": round(float(self.gain.get()), 1),
            "loop_monitor": bool(self.monitor.get()),
            "loop_fx": self.fx.get().strip(),
        }

    def effects(self) -> str:
        """The effects as code, "" when there are none or they are wrong."""
        text = self.fx.get().strip()
        return "" if fx_problem(text) else text

    def _input_changed(self) -> None:
        problem = fx_problem(self.fx.get())
        self.fx_note.configure(text=problem or "")
        self.on_input(self.values())

    def _gain_moved(self) -> None:
        self.gain_text.set(db_text(self.gain.get()))
        self.on_input(self.values())

    def _gain_reset(self) -> None:
        self.gain.set(0.0)
        self._gain_moved()

    # --- what it shows ---

    def show_level(self, peak: float, rms: float) -> None:
        """The input's level (0..1): the loudness as a bar, the peak as a
        line, red near the top."""
        meter, theme = self.meter, self.theme
        meter.delete("all")
        for db in (-48, -24, -12, -6, 0):  # marks
            x = meter_x(10 ** (db / 20))
            meter.create_line(x, 0, x, METER_H, fill=theme["gutter"])
        hot = peak >= 0.98
        colour = theme["error"] if hot else (theme["warn"] if peak >= 0.5 else theme["ok"])
        meter.create_rectangle(0, 2, meter_x(rms), METER_H - 2, fill=colour, width=0)
        x = meter_x(peak)
        meter.create_line(x, 0, x, METER_H, fill=theme["error"] if hot else theme["fg"], width=2)

    def show_state(self, state: str, text: str = "") -> None:
        """`state`: "" (ready), armed, recording, last_bar; the buttons follow."""
        busy = state in ("armed", "recording", "last_bar")
        self.rec_button.state(["disabled"] if busy else ["!disabled"])
        self.stop_button.state(["!disabled"] if state in ("armed", "recording") else ["disabled"])
        self.cancel_button.state(["!disabled"] if state in ("armed", "recording") else ["disabled"])
        self.state_text.set(text or ("ready" if not busy else state))

    def show_take(self, take: dict, sound: Sound | None = None) -> None:
        """The last take: {sample, beats, bar, code}; its waveform once read."""
        self.take, self.sound = take, sound
        self.code_text.set(take.get("code", ""))
        self.edit_button.state(["!disabled"] if take.get("code") else ["disabled"])
        self.draw()

    def draw(self) -> None:
        canvas, theme = self.canvas, self.theme
        canvas.delete("all")
        take, sound = self.take, self.sound
        if not take or sound is None:
            canvas.create_text(8, WAVE_H / 2, anchor="w", fill=theme["muted"],
                               text="the last take shows here",
                               font=(UI_FONT_FAMILY, 9))  # fmt: skip
            return
        width = max(1, canvas.winfo_width())
        beats, bar = float(take.get("beats") or 1), float(take.get("bar") or 4)
        middle = WAVE_H / 2
        beat = 0.0
        while beat <= beats + 1e-9:
            x = beat / beats * width
            whole = abs(beat / bar - round(beat / bar)) < 1e-6
            canvas.create_line(x, 0, x, WAVE_H, fill=theme["scroll"] if whole else theme["gutter"])
            if whole:
                label = str(round(beat / bar) + 1)
                canvas.create_text(x + 3, 2, anchor="nw", fill=theme["muted"], text=label,
                                   font=(FONT_FAMILY, 8))  # fmt: skip
            beat += 1.0
        colour = blend(theme["fg"], theme["note"], 0.3)
        for column, (low, high) in enumerate(sound.peaks(0.0, 1.0, width)):
            canvas.create_line(column, middle - high * middle, column,
                               middle - low * middle + 1, fill=colour)  # fmt: skip

    def close(self) -> None:
        self.window.destroy()
        self.on_close()
