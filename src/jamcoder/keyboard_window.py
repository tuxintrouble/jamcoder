"""Tools > Keyboard: a piano on screen, played with the mouse or the computer
keys while it has the focus, at once (not on the clock).

A held key shows its number as Renardo plays it (C4 = 0, see
`piano.degree`). Keys pressed on a MIDI keyboard light up here too: the runtime reports them
in its `keyboard` events. Which computer key plays which note is in `piano`.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from jamcoder_agent.controllers.arpeggio import PATTERNS, RATES, VELOCITIES

from . import menu_guard, piano, sounds
from . import theme as themes
from .combo_jump import TypeJump
from .library import BLACK_KEYS
from .looper_window import fx_problem
from .recording import GRIDS
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE, blend
from .widgets import CueSwitch, Tooltip, focused

KEY_W, KEY_H = 22, 112  # a white key, in pixels
RELEASE_MS = 30  # a key up this soon followed by a key down is the key repeat
OUT_OF_SCALE = 0.55  # how far a white key outside the scale fades into the background
IN_SCALE_BLACK = 0.35  # how much lighter a black key in the scale is


TEXT_FIELDS = frozenset({"Entry", "TEntry", "Text", "Spinbox", "TSpinbox"})


CONTROL, ALT = 0x4, 0x8  # X's modifier bits (Alt is Mod1)


def in_field(event) -> bool:
    """The key goes to a text field (such as *fx*)."""
    try:
        return event.widget.winfo_class() in TEXT_FIELDS
    except (AttributeError, tk.TclError):
        return False


def typing(event) -> bool:
    """The key goes to a text field, or comes with Ctrl or Alt (Ctrl+S saves,
    Ctrl+Enter runs): it plays no note, records nothing. Letting a key go
    asks `in_field` only: a note held while Ctrl goes down still ends."""
    if isinstance(getattr(event, "state", None), int) and event.state & (CONTROL | ALT):
        return True
    return in_field(event)


BAR_CHOICES = ("free", "1", "2", "4", "8")  # a take's length
CLICKS = ("count-in", "through", "off")  # a take's click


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
        scales: dict[str, list] | None = None,
        set_hold: Callable[[bool], None] | None = None,
        dock: tk.Misc | None = None,
        arp: Callable[[dict], None] | None = None,
        arp_code: Callable[[], None] | None = None,
        arp_learn: Callable[[str, bool], None] | None = None,
        arp_prefs: dict | None = None,
        set_fx: Callable[[str], None] | None = None,
        fx: str = "",
        regrid: Callable[[str], None] | None = None,
        trim: bool = True,
        set_trim: Callable[[bool], None] | None = None,
        then: dict | None = None,
        set_then: Callable[[str, bool], None] | None = None,
        bars: str = "free",
        set_bars: Callable[[str], None] | None = None,
        click: str = "count-in",
        set_click: Callable[[str], None] | None = None,
        cue: Callable[[], None] | None = None,
        presets: Callable[[str], dict] | None = None,
        chord: Callable[[], None] | None = None,
        heard: Callable[[str, str], str] | None = None,
    ) -> None:
        """`dock`: a pane of the main window to sit in; without one it gets a
        window of its own. `arp(settings)`: the arpeggiator's settings changed
        (all of them, with the window's own "to_code" and "record");
        `arp_code()`: the arpeggio into the editor; `arp_learn("rate" or
        "gate", True)`: a knob moves it, False: none does. `set_fx(code)`:
        the live effects ("lpf=800, room=0.4"), heard at once and written
        into what is recorded or put in the code. `heard(synth, fx)`: fx
        without what `synth` does not hear, for another synth."""
        self.heard = heard
        self.arp, self.arp_code, self.arp_learn = arp, arp_code, arp_learn
        self.theme, self.play, self.choose_synth = theme, play, choose_synth
        self.on_close, self.record, self.set_hold = on_close, record, set_hold
        self.length = tk.StringVar(value="key")  # key: as long as held; fixed: the synth's sus
        self.grid = tk.StringVar(value="off")  # as played; quantized on purpose afterwards
        self.click = tk.StringVar(value=click)  # count-in, through (the whole take) or off
        self.trim = tk.BooleanVar(value=trim)  # empty bars at the start and end left out
        # after a take: "loop" plays it on at once, "roll" opens it in the piano roll
        self.then = {name: tk.BooleanVar(value=bool((then or {}).get(name)))
                     for name in ("loop", "roll")}  # fmt: skip
        self.set_then = set_then
        self.bars = tk.StringVar(value=bars)  # a take's length: free, or it stops by itself
        self.set_bars = set_bars
        self.set_click = set_click
        self.rec_text = tk.StringVar(value="● rec")
        self.rec_state = tk.StringVar(value="space: record")
        self.docked = dock is not None
        if self.docked:
            self.window = window = tk.Frame(dock, bg=theme["panel"])
        else:
            self.window = window = tk.Toplevel(parent, bg=theme["panel"])
            window.title("Keyboard – JamCoder")
            window.resizable(False, False)
            window.protocol("WM_DELETE_WINDOW", self.close)
        self.octave = 4
        self.synth = tk.StringVar(value="pluck")
        self.velocity = tk.IntVar(value=100)
        self.octave_text = tk.StringVar()
        self.mine: set[int] = set()  # held here (mouse, computer keys)
        self.remote: set[int] = set()  # held on the MIDI keyboard
        self._keys_down: dict[str, int] = {}  # key name -> the note it started
        # keys by where they lie (X11 keycodes), labelled with what they type
        self.positional = window.tk.call("tk", "windowingsystem") == "x11"
        self.letters = piano.default_letters()
        self._releasing: dict[str, str] = {}  # keysym -> after job
        self._mouse_note: int | None = None
        # The scale the numbers count in: Renardo's Scale.default and
        # Root.default, until one is chosen here; a change in Renardo wins again.
        self.scales: dict[str, list] = dict(scales or {"major": list(piano.MAJOR)})
        self.steps: tuple[float, ...] = piano.MAJOR
        self.key_root: float = 0
        self.scale_name = tk.StringVar(value="major")
        self.root_text = tk.StringVar(value="C")
        self._renardo: tuple | None = None  # the scale Renardo reported last

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="synth").pack(side=tk.LEFT)
        self.synth_box = ttk.Combobox(
            bar, textvariable=self.synth, values=synths, width=14, state="readonly"
        )
        self.synth_box.pack(side=tk.LEFT, padx=(6, 4 if presets is not None else 14))
        self.synth_box.bind("<<ComboboxSelected>>", self._synth_chosen)
        # a letter jumps to the synths with it; on the closed box it plays no note
        TypeJump(self.synth_box, self.choose_synth)
        Tooltip(self.synth_box, lambda: "+− preset, then synth", theme, (FONT_FAMILY, UI_FONT_SIZE))
        self.presets = presets
        self.preset = tk.StringVar(value="")
        self._fx_base: str | None = None  # fx before the presets stepped through
        if presets is not None and set_fx is not None:  # beside the synth: its sounds, into fx
            self.preset_box = ttk.Combobox(
                bar, textvariable=self.preset, width=9, state="readonly",
                postcommand=self._preset_names,
            )  # fmt: skip
            self.preset_box.pack(side=tk.LEFT, padx=(0, 14), after=self.synth_box)
            named = ttk.Label(bar, text="preset")  # named as the synth is
            named.pack(side=tk.LEFT, padx=(6, 6), before=self.preset_box)
            self.preset_box.bind("<<ComboboxSelected>>", self._preset_chosen)
            Tooltip(self.preset_box, lambda: "preset: into fx · +− next, last", theme,
                    (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
        ttk.Label(bar, text="velocity").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Scale(bar, from_=1, to=127, variable=self.velocity, length=110).pack(side=tk.LEFT)
        # the second row: how the keys play (where, how long, in which scale)
        play_row = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        play_row.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(play_row, textvariable=self.octave_text).pack(side=tk.LEFT)
        if set_hold is not None:
            ttk.Label(play_row, text="length").pack(side=tk.LEFT, padx=(14, 6))
            self.length_box = ttk.Combobox(
                play_row, textvariable=self.length, values=("key", "controls"), width=8,
                state="readonly",
            )  # fmt: skip
            self.length_box.pack(side=tk.LEFT)
            self.length_box.bind("<<ComboboxSelected>>", self._length_chosen)
        # main / cue: what is played heard in the hall or in the headphones only
        self.cue_switch = CueSwitch(bar, theme, cue) if cue is not None else None
        if self.cue_switch is not None:
            self.cue_switch.pack(side=tk.LEFT, padx=(14, 0))
        prefs = dict(arp_prefs or {})
        self.arp_on = tk.BooleanVar(value=False)
        self.arp_pattern = tk.StringVar(value=prefs.get("pattern", "up"))
        self.arp_rate = tk.StringVar(value=prefs.get("rate", "1/16"))
        self.arp_octaves = tk.StringVar(value=str(prefs.get("octaves", 1)))
        self.arp_gate = tk.DoubleVar(value=float(prefs.get("gate", 0.5)))
        self.arp_swing = tk.DoubleVar(value=float(prefs.get("swing", 0.0)))
        self.arp_velocity = tk.StringVar(value=prefs.get("velocity", "played"))
        self.arp_latch = tk.BooleanVar(value=bool(prefs.get("latch", False)))
        # what "→ code" does: a player takes over, or the line only goes in
        self.arp_to_code = tk.StringVar(value=prefs.get("to_code", "take over"))
        # what a recording of the arpeggio becomes: its notes, or short
        self.arp_record = tk.StringVar(value=prefs.get("record", "notes"))
        self.arp_sources: dict[str, str] = {}
        if self.docked:  # no window to close: a × of its own (Escape and F9 too)
            close = tk.Label(
                bar, text="×", bg=theme["panel"], fg=theme["muted"], cursor="hand2", padx=6
            )
            close.pack(side=tk.RIGHT)
            close.bind("<Button-1>", lambda e: self.close())
        # docked, with no view open: the view tabs (the app fills it)
        self.view_bar = tk.Frame(bar, bg=theme["panel"]) if self.docked else None
        if self.view_bar is not None:
            self.view_bar.pack(side=tk.RIGHT)
        ttk.Label(play_row, text="scale").pack(side=tk.LEFT, padx=(14, 6))
        self.scale_box = ttk.Combobox(
            play_row, textvariable=self.scale_name, values=sorted(self.scales), width=14
        )
        self.scale_box.configure(state="readonly")
        self.scale_box.pack(side=tk.LEFT)
        self.scale_box.bind("<<ComboboxSelected>>", self._scale_chosen)
        ttk.Label(play_row, text="root").pack(side=tk.LEFT, padx=(14, 6))
        self.root_box = ttk.Combobox(
            play_row, textvariable=self.root_text, values=piano.NAMES, width=3, state="readonly"
        )
        self.root_box.pack(side=tk.LEFT)
        self.root_box.bind("<<ComboboxSelected>>", self._root_chosen)
        TypeJump(self.scale_box, lambda value: self._scale_chosen(focus=False))
        TypeJump(self.root_box, lambda value: self._root_chosen(focus=False))
        # the third row: recording, the arpeggiator, into the code
        rec = ttk.Frame(window, style="Panel.TFrame", padding=(8, 0, 8, 6))
        rec.pack(side=tk.TOP, fill=tk.X)
        self.set_fx = set_fx
        found = sounds.keywords(fx)
        if found and sounds.FIRST in found:  # a drum pattern that got in: no effect
            fx = ", ".join(f"{k}={v}" for k, v in found.items() if k != sounds.FIRST)
        self.fx = tk.StringVar(value=fx)
        if set_fx is not None:  # as the looper's: heard live, then in the code
            # under the keys, the whole width: effects are long
            fx_row = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6, 8, 6))
            fx_row.pack(side=tk.BOTTOM, fill=tk.X)
            self.fx_label = tk.Label(fx_row, text="fx", bg=theme["panel"], fg=theme["fg"],
                                     font=(FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            self.fx_label.pack(side=tk.LEFT, padx=(0, 6))
            self.fx_entry = ttk.Entry(fx_row, textvariable=self.fx, width=10)
            self.fx_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self.fx_entry.bind("<Return>", lambda e: self._fx_typed(back=True))
            self.fx_entry.bind("<FocusOut>", lambda e: self._fx_typed())
            self._fx_sent = fx.strip()
            Tooltip(self.fx_entry, self._fx_help, theme, (FONT_FAMILY, UI_FONT_SIZE))
        if record is not None:
            self.rec_button = ttk.Button(
                rec, textvariable=self.rec_text, style="Small.TButton", command=self._record
            )
            self.rec_button.pack(side=tk.LEFT)
            ttk.Label(rec, text="grid").pack(side=tk.LEFT, padx=(14, 6))
            grids = ttk.Combobox(
                rec, textvariable=self.grid, values=list(GRIDS), width=5, state="readonly"
            )
            grids.pack(side=tk.LEFT)
            grids.bind("<<ComboboxSelected>>", lambda e: self._grid_chosen())
            self.regrid = regrid
            Tooltip(grids, lambda: "quantize · after a take: rewrites it", theme,
                    (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            ttk.Label(rec, text="bars").pack(side=tk.LEFT, padx=(14, 6))
            lengths = ttk.Combobox(rec, textvariable=self.bars, values=list(BAR_CHOICES),
                                   width=4, state="readonly")  # fmt: skip
            lengths.pack(side=tk.LEFT)
            lengths.bind("<<ComboboxSelected>>", lambda e: self._bars_chosen())
            Tooltip(lengths, lambda: "free: until stopped · 1–8: stops by itself after them",
                    theme, (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            ttk.Label(rec, text="click").pack(side=tk.LEFT, padx=(14, 6))
            clicks = ttk.Combobox(rec, textvariable=self.click, values=list(CLICKS), width=8,
                                  state="readonly")  # fmt: skip
            clicks.pack(side=tk.LEFT)
            clicks.bind("<<ComboboxSelected>>", lambda e: self._click_chosen())
            Tooltip(clicks, lambda: "count-in: until the take · through: all along · off",
                    theme, (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            self.set_trim = set_trim
            trims = ttk.Checkbutton(
                rec, text="trim", variable=self.trim, command=self._trim_toggled, takefocus=False
            )
            trims.pack(side=tk.LEFT, padx=(14, 0))
            Tooltip(trims, lambda: "leave out empty bars · after a take: rewrites it",
                    theme, (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
            tips = {"loop": "after a take: it plays on as a loop at once",
                    "roll": "after a take: open it in the piano roll"}  # fmt: skip
            for name, var in self.then.items():
                box = ttk.Checkbutton(rec, text=name, variable=var, takefocus=False,
                                      command=lambda n=name: self._then_toggled(n))  # fmt: skip
                box.pack(side=tk.LEFT, padx=(14, 0))
                Tooltip(box, tips[name], theme, (FONT_FAMILY, UI_FONT_SIZE))
            if arp is not None:
                ttk.Checkbutton(
                    rec,
                    text="arp",
                    variable=self.arp_on,
                    command=self._arp_toggled,
                    takefocus=False,
                ).pack(side=tk.LEFT, padx=(14, 0))
            ttk.Label(rec, textvariable=self.rec_state).pack(side=tk.LEFT, padx=(14, 0))
        self.chord = chord
        if chord is not None:  # the keys held: a chord in the code (Enter)
            chord_button = ttk.Button(rec, text="chord → code", style="Small.TButton",
                                      command=self._chord, takefocus=False)  # fmt: skip
            chord_button.pack(side=tk.RIGHT, padx=(14, 0))
            Tooltip(chord_button, "Enter: the keys held, a chord in the code", theme,
                    (FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip

        self.arp_row: ttk.Frame | None = None
        if arp is not None:
            self._build_arp_row()

        whites = sum(1 for _, black, _ in piano.layout() if not black)
        self.canvas = canvas = tk.Canvas(
            window,
            width=whites * KEY_W + 2,
            height=KEY_H + 2,
            bg=theme["panel"],
            highlightthickness=0,
            takefocus=True,
        )
        canvas.pack(padx=8, pady=(0, 2))
        self._items: dict[int, int] = {}
        self._first: int | None = None  # the lowest key drawn
        canvas.tag_bind("key", "<ButtonPress-1>", self._mouse_down)
        canvas.bind("<ButtonRelease-1>", self._mouse_up)
        # docked, the keys go to the piano only while it has the focus (a
        # click on it): the editor's letters stay letters
        keys = canvas if self.docked else window
        keys.bind("<KeyPress-space>", lambda e: None if typing(e) else self._record() or "break")
        keys.bind("<KeyPress>", lambda e: None if typing(e) else self._key_down(e))
        keys.bind("<KeyRelease>", lambda e: None if in_field(e) else self._key_up(e))
        keys.bind("<Escape>", self._escape)
        keys.bind("<Return>", lambda e: None if typing(e) else self._chord() or "break")
        self._show_octave()
        self._stepping_keys()
        canvas.focus_set()

    # --- drawing -----------------------------------------------------------------

    def _colour(self, note: int) -> str:
        theme = self.theme
        if note in self.mine or note in self.remote:
            return theme["knob"]
        inside = piano.in_scale(note, self.steps, self.key_root)
        white, black = themes.keys(theme)
        if note % 12 in BLACK_KEYS:  # dark on dark would not show a fade
            return blend(black, white, IN_SCALE_BLACK) if inside else black
        return white if inside else themes.faded_white(theme, OUT_OF_SCALE)

    def _paint(self, note: int) -> None:
        """The key's colour, and while it is held its Renardo degree on it."""
        item = self._items.get(note)
        if item is None:
            return
        canvas = self.canvas
        canvas.itemconfigure(item, fill=self._colour(note))
        canvas.delete(f"degree:{note}")
        if note in self.mine or note in self.remote:
            x0, y0, x1, y1 = canvas.coords(item)
            black = note % 12 in BLACK_KEYS
            canvas.create_text(
                (x0 + x1) / 2,
                y0 + 12 if black else y1 - 28,  # clear of the computer-key letter
                text=piano.degree(note, self.steps, self.key_root),
                font=(FONT_FAMILY, 8, "bold"),
                fill=self.theme["bg"],
                tags=("degree", f"degree:{note}"),
                state="disabled",  # clicks go through to the key
            )

    def _draw_keys(self) -> None:
        """The keys around the playing octave; drawn again when it moves."""
        first = piano.first_shown(self.octave)
        if first == self._first:
            return
        self._first, canvas = first, self.canvas
        canvas.delete("key", "degree")
        self._items.clear()
        keys = piano.layout(first, first + piano.SPAN)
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
                    outline=self.theme["scroll"],
                    tags=("key", f"note:{note}"),
                )
        self._paint_all()

    def _paint_all(self) -> None:
        """Every key again, and a mark on the top of each root."""
        canvas = self.canvas
        canvas.delete("root")
        for note, item in self._items.items():
            self._paint(note)
            if piano.is_root(note, self.steps, self.key_root):
                x0, y0, x1, _ = canvas.coords(item)
                middle = (x0 + x1) / 2
                canvas.create_rectangle(
                    middle - 4,
                    y0 + 2,
                    middle + 4,
                    y0 + 5,
                    fill=self.theme["knob"],
                    outline="",
                    tags="root",
                    state="disabled",
                )

    def show_scale(self, clock: dict) -> None:
        """A `clock` event: Renardo's Scale.default and Root.default. Shown
        when they change; a choice made here holds until then."""
        if "scale_steps" not in clock:
            return
        reported = (str(clock.get("scale") or ""), tuple(clock["scale_steps"]), clock.get("root"))
        if reported == self._renardo:
            return
        self._renardo = reported
        name, steps, root = reported
        if name and name not in self.scales:
            self.scales[name] = list(steps)
            self.scale_box.configure(values=sorted(self.scales))
        self.scale_name.set(name or "custom")
        self.root_text.set(piano.root_name(float(root or 0)))
        self._set_scale(steps, float(root or 0))

    def set_scales(self, scales: dict[str, list]) -> None:
        """All of Renardo's scales, for the list."""
        self.scales.update(scales)
        self.scale_box.configure(values=sorted(self.scales))

    def _set_scale(self, steps, root: float) -> None:
        self.steps, self.key_root = piano.usable_steps(steps), root
        self._paint_all()

    def _scale_chosen(self, event=None, focus: bool = True) -> None:
        steps = self.scales.get(self.scale_name.get())
        if steps is not None:
            self._set_scale(steps, self.key_root)
        if focus:
            self.canvas.focus_set()

    def _root_chosen(self, event=None, focus: bool = True) -> None:
        self._set_scale(self.steps, float(piano.NAMES.index(self.root_text.get())))
        if focus:
            self.canvas.focus_set()

    def _show_octave(self) -> None:
        self.octave_text.set(f"keys at {piano.note_name(12 * (self.octave + 1))}  (← →)")
        self._draw_keys()
        canvas, theme = self.canvas, self.theme
        canvas.delete("label")
        for note, letter in piano.labels(self.octave, self.letters).items():
            box = canvas.coords(self._items[note]) if note in self._items else None
            if not box:
                continue
            black = note % 12 in BLACK_KEYS
            canvas.create_text(
                (box[0] + box[2]) / 2,
                box[3] - 10,
                text=letter,
                font=(FONT_FAMILY, 8),
                fill=themes.keys(theme)[0 if black else 1],
                tags="label",
            )

    def show_state(self, state: dict) -> None:
        """A `keyboard` event: keys held on the MIDI keyboard, synth and port."""
        before, self.remote = self.remote, set(state.get("pressed") or ())
        for note in before ^ self.remote:
            self._paint(note)
        focus = focused(self.window)
        if "hold" in state and focus is not getattr(self, "length_box", None):
            self.length.set("key" if state.get("hold") else "controls")
        synth = str(state.get("synth") or "")
        if synth and focus is not self.synth_box:
            self.synth.set(synth)
        if "recording" in state:
            self.show_recording(str(state.get("recording") or ""), int(state.get("recorded") or 0))
        if isinstance(state.get("arp"), dict) and self.arp_row is not None:
            self.show_arp(state["arp"])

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

    # --- the arpeggiator ---------------------------------------------------------

    def _chord(self) -> None:
        if self.chord is not None:
            self.chord()

    def _escape(self, event) -> str:
        """In a text field: back to the piano; else the keyboard closes."""
        if typing(event):
            self.canvas.focus_set()
        else:
            self.close()
        return "break"

    def _click_chosen(self) -> None:
        if self.set_click is not None:
            self.set_click(self.click.get())
        self.canvas.focus_set()

    def _bars_chosen(self) -> None:
        if self.set_bars is not None:
            self.set_bars(self.bars.get())
        self.canvas.focus_set()

    def _then_toggled(self, name: str) -> None:
        if self.set_then is not None:
            self.set_then(name, self.then[name].get())
        self.canvas.focus_set()

    def _trim_toggled(self) -> None:
        if self.set_trim is not None:
            self.set_trim(self.trim.get())
        self.canvas.focus_set()

    def _grid_chosen(self) -> None:
        if self.regrid is not None:
            self.regrid(self.grid.get())
        self.canvas.focus_set()

    def effects(self) -> str:
        """The live effects as code, "" when there are none or they are wrong."""
        text = self.fx.get().strip()
        return "" if fx_problem(text) else text

    def _fx_help(self) -> str:
        return fx_problem(self.fx.get()) or "heard live, then in the recorded code"

    def _fx_typed(self, back: bool = False) -> None:
        if self.fx.get().strip() != getattr(self, "_fx_sent", ""):
            self._fx_base = None  # typed: the presets go onto this
            self.preset.set("")
        self._fx_changed(back)

    def _fx_changed(self, back: bool = False) -> None:
        text = self.fx.get().strip()
        problem = fx_problem(text)
        self.fx_label.configure(fg=self.theme["error" if problem else "fg"])
        if not problem and text != self._fx_sent and self.set_fx is not None:
            self._fx_sent = text
            self.set_fx(text)
        if back:
            self.canvas.focus_set()

    def _build_arp_row(self) -> None:
        """One row between the buttons and the keys, there while it is on."""
        theme = self.theme
        row = self.arp_row = ttk.Frame(self.window, style="Panel.TFrame", padding=(8, 0, 8, 6))

        def box(var: tk.StringVar, values, width: int) -> ttk.Combobox:
            widget = ttk.Combobox(row, textvariable=var, values=list(values), width=width,
                                  state="readonly")  # fmt: skip
            widget.bind("<<ComboboxSelected>>", lambda e: self._arp_changed())
            return widget

        def label(text: str, left: int = 10) -> None:
            ttk.Label(row, text=text).pack(side=tk.LEFT, padx=(left, 4))

        self.arp_pattern_box = box(self.arp_pattern, PATTERNS, 8)
        self.arp_pattern_box.configure(height=len(PATTERNS))  # all in sight, no scrolling
        self.arp_pattern_box.pack(side=tk.LEFT)
        label("step")
        self.arp_rate_box = box(self.arp_rate, RATES, 5)
        self.arp_rate_box.pack(side=tk.LEFT)
        label("oct")
        box(self.arp_octaves, ("1", "2", "3", "4"), 2).pack(side=tk.LEFT)
        self.arp_scales: dict[str, ttk.Scale] = {}
        for name, var, low in (("gate", self.arp_gate, 0.05), ("swing", self.arp_swing, 0.0)):
            label(name)
            scale = ttk.Scale(row, from_=low, to=1.0, variable=var, length=64,
                              command=lambda value: self._arp_changed())  # fmt: skip
            scale.pack(side=tk.LEFT)
            self.arp_scales[name] = scale
        label("vel")
        box(self.arp_velocity, VELOCITIES, 6).pack(side=tk.LEFT)
        ttk.Checkbutton(
            row, text="latch", variable=self.arp_latch, command=self._arp_changed, takefocus=False
        ).pack(side=tk.LEFT, padx=(10, 0))
        if self.arp_code is not None:
            ttk.Button(row, text="→ code", style="Small.TButton", command=self._arp_code).pack(
                side=tk.RIGHT
            )
        more = ttk.Menubutton(row, text="⋯", style="Small.TButton", takefocus=False)
        more.pack(side=tk.RIGHT, padx=(12, 6))
        # no Tab stop: in this window keys play and Space records
        Tooltip(more, "arpeggio: what → code does, recordings, knobs", theme,
                (UI_FONT_FAMILY, UI_FONT_SIZE))  # fmt: skip
        self.arp_menu = menu = tk.Menu(more, tearoff=False, bg=theme["panel"], fg=theme["fg"])
        more.configure(menu=menu)
        menu.add_command(label="→ code:", state="disabled")
        for value in ("take over", "only insert"):
            menu.add_radiobutton(label=f"  {value}", value=value, variable=self.arp_to_code,
                                 command=self._arp_changed)  # fmt: skip
        menu.add_command(label="a recording:", state="disabled")
        for value, text in (("notes", "its notes"), ("short", "short, with repeats")):
            menu.add_radiobutton(label=f"  {text}", value=value, variable=self.arp_record,
                                 command=self._arp_changed)  # fmt: skip
        if self.arp_learn is not None:
            menu.add_separator()
            for name in ("step", "gate"):
                key = "rate" if name == "step" else name
                menu.add_command(label=f"learn a knob for {name}",
                                 command=lambda key=key: self._learn(key, True))  # fmt: skip
                menu.add_command(label=f"forget the knob for {name}",
                                 command=lambda key=key: self._learn(key, False))  # fmt: skip
            for widget, key in ((self.arp_rate_box, "rate"), (self.arp_scales["gate"], "gate")):
                widget.bind("<Button-3>", lambda e, key=key: self._learn_menu(e, key))

    def _learn_menu(self, event, key: str) -> None:
        menu = tk.Menu(self.window, tearoff=False, bg=self.theme["panel"], fg=self.theme["fg"])
        source = self.arp_sources.get(key)
        menu.add_command(label="learn a knob", command=lambda: self._learn(key, True))
        menu.add_command(label=f"forget {source}" if source else "forget",
                         command=lambda: self._learn(key, False),
                         state="normal" if source else "disabled")  # fmt: skip
        menu_guard.popup(menu, event.x_root, event.y_root)

    def _learn(self, key: str, on: bool) -> None:
        if self.arp_learn is not None:
            self.arp_learn(key, on)
        self.canvas.focus_set()

    def arp_settings(self) -> dict:
        """What the window says, to send and to keep."""
        return {
            "on": bool(self.arp_on.get()),
            "pattern": self.arp_pattern.get(),
            "rate": self.arp_rate.get(),
            "octaves": int(self.arp_octaves.get() or 1),
            "gate": round(float(self.arp_gate.get()), 2),
            "swing": round(float(self.arp_swing.get()), 2),
            "velocity": self.arp_velocity.get(),
            "latch": bool(self.arp_latch.get()),
            "to_code": self.arp_to_code.get(),
            "record": self.arp_record.get(),
        }

    def _arp_toggled(self) -> None:
        self._show_arp_row()
        self._arp_changed()

    def toggle_arp(self) -> None:
        """Alt+F9."""
        self.arp_on.set(not self.arp_on.get())
        self._arp_toggled()

    def _show_arp_row(self) -> None:
        row = self.arp_row
        if row is None:
            return
        if self.arp_on.get() and not row.winfo_manager():
            row.pack(side=tk.TOP, fill=tk.X, before=self.canvas)
        elif not self.arp_on.get() and row.winfo_manager():
            row.pack_forget()

    def _arp_changed(self) -> None:
        if self.arp is not None:
            self.arp(self.arp_settings())
        self.canvas.focus_set()

    def _arp_code(self) -> None:
        if self.arp_code is not None:
            self.arp_code()
        self.canvas.focus_set()

    def show_arp(self, arp: dict) -> None:
        """The runtime's arpeggiator: a knob may have moved the step or the gate."""
        focus = focused(self.window)
        for key, var in (("pattern", self.arp_pattern), ("rate", self.arp_rate),
                         ("velocity", self.arp_velocity)):  # fmt: skip
            if key in arp and focus is not getattr(self, f"arp_{key}_box", None):
                var.set(str(arp[key]))
        if "octaves" in arp:
            self.arp_octaves.set(str(arp["octaves"]))
        for key, var in (("gate", self.arp_gate), ("swing", self.arp_swing)):
            if key in arp and focus is not self.arp_scales.get(key):
                var.set(float(arp[key]))
        if "latch" in arp:
            self.arp_latch.set(bool(arp["latch"]))
        if "on" in arp and bool(arp["on"]) != self.arp_on.get():
            self.arp_on.set(bool(arp["on"]))
            self._show_arp_row()
        self.arp_sources = dict(arp.get("sources") or {})

    # --- playing -----------------------------------------------------------------

    def _note(self, note: int, on: bool) -> None:
        if on:
            self.mine.add(note)
        else:
            self.mine.discard(note)
        self._paint(note)
        self.play(note, int(self.velocity.get()), on)

    def _key(self, event) -> tuple[str, int | None]:
        """(a name for the key, semitones above the octave's C or None).
        On X11 by where the key lies; its character becomes its label."""
        offset = piano.position(getattr(event, "keycode", None)) if self.positional else None
        if offset is not None:
            letter = piano.learned(getattr(event, "char", ""))
            shifted = int(getattr(event, "state", 0) or 0) & 0x1  # Shift types another
            if letter and not shifted and self.letters.get(offset) != letter:
                self.letters[offset] = letter
                self._show_octave()
            return f"#{event.keycode}", offset
        keysym = piano.key_name(event.keysym, getattr(event, "char", ""))
        note = piano.note_for(keysym, -1)  # the offset itself
        return keysym, note

    def _key_down(self, event) -> str | None:
        if event.keysym in piano.OCTAVE_KEYS:
            keysym = event.keysym
            self.octave = piano.clamp_octave(self.octave + piano.OCTAVE_KEYS[keysym])
            self._show_octave()
            return "break"
        keysym, offset = self._key(event)
        job = self._releasing.pop(keysym, None)
        if job is not None:  # the key repeat: it was never let go
            self.window.after_cancel(job)
            return "break"
        if keysym in self._keys_down:
            return "break"
        if offset is None:
            return None
        note = 12 * (self.octave + 1) + offset
        self._keys_down[keysym] = note
        self._note(note, True)
        return "break"

    def _key_up(self, event) -> None:
        keysym, _ = self._key(event)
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

    def _length_chosen(self, event=None) -> None:
        if self.set_hold is not None:
            self.set_hold(self.length.get() == "key")
        self.canvas.focus_set()

    def _preset_names(self) -> None:
        names = list(self.presets(self.synth.get())) if self.presets else []
        self.preset_box.configure(values=names or ["(none yet)"])

    def _preset_chosen(self, event=None, back: bool = True) -> None:
        """A preset's values into fx (not its oct: the keys play where they
        are); the other values there stay. Presets one after another each
        go onto the fx from before the first, not onto each other."""
        sound = (self.presets(self.synth.get()) if self.presets else {}).get(self.preset.get())
        if sound:
            if self._fx_base is None:
                self._fx_base = self.fx.get()
            # not its oct (the keys play where they are), not a pattern
            merged = sounds.merged(self._fx_base, sound, drop=("oct", sounds.FIRST))
            self.fx.set(self._heard(merged))
            self._fx_changed()
        if back:
            self.canvas.focus_set()

    def choose(self, synth: str, preset: str | None = None) -> None:
        """Play this synth, with this preset's sound (the synth browser's
        "→ keyboard")."""
        self.synth.set(synth)
        self._synth_chosen(back=False)
        if preset:
            self._preset_names()
            self.preset.set(preset)
            self._preset_chosen(back=False)
        self.canvas.focus_set()

    def _synth_chosen(self, event=None, back: bool = True) -> None:
        self.choose_synth(self.synth.get())
        self.preset.set("")  # the presets are the synth's
        self._fx_base = None
        self.keep_heard()
        if back:
            self.canvas.focus_set()  # the letters play again, not pick a synth

    def _heard(self, text: str) -> str:
        return self.heard(self.synth.get(), text) if self.heard is not None else text

    def keep_heard(self) -> None:
        """Another synth: out of fx what it does not hear (another synth's own
        arguments, a preset's); the effects stay."""
        text = self.fx.get()
        kept = self._heard(text)
        if kept != text:
            self.fx.set(kept)
            self._fx_changed()

    def _step_synth(self, step: int) -> str:
        """+ / - in the synth or preset box: the next or the last synth."""
        names = list(self.synth_box.cget("values"))
        if names:
            at = names.index(self.synth.get()) if self.synth.get() in names else -step
            self.synth.set(names[(at + step) % len(names)])
            self._synth_chosen(back=False)
        return "break"

    def _step_preset(self, step: int) -> str:
        """+ / -: the next or the last preset; past the list's end the next
        synth, at its first (-: the synth before, at its last); a synth
        without presets is chosen alone."""
        if not self.presets:
            return "break"
        # drum patterns and effects are presets too, but of no synth to play
        synths = [s for s in self.synth_box.cget("values")
                  if s not in sounds.PATTERN_SYNTHS and s != sounds.EFFECTS]  # fmt: skip
        synth = self.synth.get()
        names = list(self.presets(synth))
        at = names.index(self.preset.get()) if self.preset.get() in names else None
        if at is None:  # none chosen yet: the first (Up: the last)
            at = -1 if step > 0 else len(names)
        if 0 <= at + step < len(names):
            self.preset.set(names[at + step])
            self._preset_chosen(back=False)
            return "break"
        if not synths:
            return "break"
        here = synths.index(synth) if synth in synths else 0
        other = synths[(here + step) % len(synths)]  # on to the next synth
        found = list(self.presets(other))
        base = self._fx_base  # the presets keep going onto the fx from before
        if other != synth:
            self.synth.set(other)
            self._synth_chosen(back=False)
        self._fx_base = base
        if found:  # its first preset (Up: its last)
            self.preset.set(found[0] if step > 0 else found[-1])
            self._preset_chosen(back=False)
        elif base is not None:  # none: the synth alone, with the fx from before
            self.fx.set(self._heard(base))
            self._fx_changed()
        return "break"

    def _stepping_keys(self) -> None:
        """+ and - anywhere in the window (not while typing in a field): the
        next or the last preset, on into the next synth; without presets the
        synths. A tag of its own on every widget, so the keys reach it docked
        too, where the window is a frame."""
        tag = f"jcstep{id(self)}"
        for keys, step in ((("plus", "KP_Add"), 1), (("minus", "KP_Subtract"), -1)):
            for key in keys:
                self.window.bind_class(tag, f"<KeyPress-{key}>",
                                       lambda e, s=step: self._plus_minus(e, s))  # fmt: skip
        todo = [self.window]
        while todo:
            widget = todo.pop()
            tags = widget.bindtags()
            if tag not in tags:
                widget.bindtags((tags[0], tag, *tags[1:]))
            todo.extend(widget.winfo_children())

    def _plus_minus(self, event, step: int) -> str | None:
        if typing(event):
            return None
        if self.presets is not None and self.set_fx is not None:
            return self._step_preset(step)
        return self._step_synth(step)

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
