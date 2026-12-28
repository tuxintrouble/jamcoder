"""Tools > Circle of fifths: keys to hear and to choose, and how Renardo's
degrees become notes in them. The logic is in `fifths`; this is the thin
Tk layer: the ring (outer: major keys, inner: their relative minor), a
plain keyboard under it, the scale's chords, and *apply* for all players
or the line at the cursor."""

from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from collections.abc import Callable
from tkinter import ttk

from . import fifths, piano
from . import theme as themes
from .colour_math import luminance
from .combo_jump import TypeJump
from .theme import FONT_FAMILY, blend
from .widgets import Tooltip

RING_OUT, RING_MID, RING_IN = 150, 108, 72  # radii of the ring, in pixels at 100 %
KEY_W, KEY_H = 32, 100  # a white key of the plain keyboard
FIRST, LAST = 60, 84  # two octaves from C4 (degree 0 with oct=5 and root C)
NOTE_MS, RUN_MS, CHORD_MS = 180, 200, 700  # a note of a run: how long, how far apart; a chord
OUT_OF_SCALE = 0.6  # how far a note outside the scale fades into the panel
MINOR = "minor"
# the root field: each key as it is usually written
ROOTS = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
MAJOR = "major"


def fitting(text: str, size: int, width: int, style: str) -> tuple:
    """The font for `text` at `size`, smaller until it fits `width` (down to 7)."""
    weight = "bold" if style == "bold" else "normal"
    while (
        size > 7 and tkfont.Font(family=FONT_FAMILY, size=size, weight=weight).measure(text) > width
    ):
        size -= 1
    return (FONT_FAMILY, size, style)


def _plain(event, command, *args) -> str | None:
    """A key of the window's own: not with Ctrl or Alt (Ctrl+R, Ctrl+P are the
    app's, unless it is Ctrl+Enter), and not Space on a focused button, which
    presses that button (it would take the key twice)."""
    state = event.state if isinstance(event.state, int) else 0
    if state & 0x8 or (state & 0x4 and event.keysym != "Return"):
        return None
    if event.keysym == "space" and _is_button(event.widget):
        return None
    command(*args)
    return "break"


def _is_button(widget) -> bool:
    try:
        return widget.winfo_class() in ("TButton", "TRadiobutton", "TCheckbutton", "Button")
    except (AttributeError, tk.TclError):
        return False


class FifthsWindow:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_close: Callable[[], None],
        apply: Callable[[str, float, str, bool], None],
        play: Callable[[int, int, bool], None] | None = None,
        insert: Callable[[str], None] | None = None,
        scales: dict[str, list] | None = None,
        prefs: dict | None = None,
        set_prefs: Callable[[dict], None] | None = None,
    ) -> None:
        """`apply(scale, root, "all" or "line", keep_notes)`; `play(note,
        velocity, on)` a note at once (None: nothing to play on);
        `insert(code)` a chord's degrees at the cursor."""
        prefs = prefs or {}
        self.theme, self.on_close, self.apply_cb = theme, on_close, apply
        self.play, self.insert, self.set_prefs = play, insert, set_prefs
        self.scales: dict[str, list] = dict(scales or {})
        self.scales.setdefault(MAJOR, list(piano.MAJOR))
        self.scales.setdefault(MINOR, [0, 2, 3, 5, 7, 8, 10])
        self.scale_name = tk.StringVar(value=MAJOR)
        self.steps: tuple[float, ...] = piano.MAJOR
        self.root: float = 0
        self.target = tk.StringVar(value="line" if prefs.get("target") == "line" else "all")
        self.keep = tk.StringVar(value="notes" if prefs.get("keep") == "notes" else "degrees")
        self.message = tk.StringVar()
        self.hover: int | None = None  # the pitch class under the mouse, on the ring or a key
        self._renardo: tuple | None = None
        self._applied: tuple | None = None  # the key last applied, to warn about shape
        self._jobs: list[str] = []
        self._sounding: set[int] = set()

        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Circle of fifths – JamCoder")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        font = (FONT_FAMILY, themes.UI_FONT_SIZE)

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="scale").pack(side=tk.LEFT)
        self.scale_box = ttk.Combobox(
            bar,
            textvariable=self.scale_name,
            values=sorted(self.scales),
            width=16,
            state="readonly",
        )
        self.scale_box.pack(side=tk.LEFT, padx=(6, 14))
        self.scale_box.bind("<<ComboboxSelected>>", lambda e: self._scale_chosen())
        TypeJump(self.scale_box, lambda value: self._scale_chosen())
        ttk.Label(bar, text="root").pack(side=tk.LEFT)
        self.root_text = tk.StringVar(value="C")
        self.root_box = ttk.Combobox(
            bar, textvariable=self.root_text, values=ROOTS, width=4, state="readonly"
        )
        self.root_box.pack(side=tk.LEFT, padx=(6, 0))
        self.root_box.bind("<<ComboboxSelected>>", lambda e: self._root_chosen())
        TypeJump(self.root_box, lambda value: self._root_chosen())

        size = themes.px(2 * RING_OUT + 16)
        self.ring = tk.Canvas(
            window, width=size, height=size, bg=theme["panel"], highlightthickness=0, takefocus=True
        )
        self.ring.pack(padx=8)
        self.ring.bind("<Motion>", self._ring_motion)
        self.ring.bind("<Leave>", lambda e: self._hover(None))
        self.ring.tag_bind("major", "<Button-1>", lambda e: self._ring_click(e, minor=False))
        self.ring.tag_bind("minor", "<Button-1>", lambda e: self._ring_click(e, minor=True))
        Tooltip(
            self.ring,
            "outer: root · inner: minor · numbers: degrees as in the code (from 0)"
            " · ←→ fifth · R relative · P parallel · space: hear · Enter apply",
            theme, font,
        )  # fmt: skip

        self.chord_row = ttk.Frame(window, style="Panel.TFrame", padding=(8, 2))
        self.chord_row.pack(side=tk.TOP)
        self.chord_buttons: list[ttk.Button] = []

        whites = sum(1 for _, black, _ in self._layout() if not black)
        self.keys = tk.Canvas(
            window, width=whites * themes.px(KEY_W) + 2, height=themes.px(KEY_H) + 2,
            bg=theme["panel"], highlightthickness=0,
        )  # fmt: skip
        self.keys.pack(padx=8, pady=(6, 4))
        self.keys.tag_bind("key", "<Button-1>", self._key_click)
        self.keys.bind("<Motion>", self._key_motion)
        self.keys.bind("<Leave>", lambda e: self._hover(None))
        Tooltip(self.keys, "the numbers: degrees as in the code (from 0)", theme, font)

        row = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
        row.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(row, text="apply to").pack(side=tk.LEFT, padx=(0, 6))
        for value, text in (("line", "this line"), ("all", "all players")):  # as in Try synths
            ttk.Radiobutton(
                row, text=text, value=value, variable=self.target,
                style="Switch.Toolbutton", command=self._target_chosen,
            ).pack(side=tk.LEFT)  # fmt: skip
        ttk.Label(row, text="keep").pack(side=tk.LEFT, padx=(14, 6))
        self.keep_buttons = []
        for value in ("degrees", "notes"):
            button = ttk.Radiobutton(
                row, text=value, value=value, variable=self.keep,
                style="Switch.Toolbutton", command=self._remember,
            )  # fmt: skip
            button.pack(side=tk.LEFT)
            self.keep_buttons.append(button)
        Tooltip(self.keep_buttons[0], "the degrees stay: the line moves into the key", theme, font)
        Tooltip(
            self.keep_buttons[1], "the line sounds as before: its degrees written anew", theme, font
        )
        apply_button = ttk.Button(row, text="apply", style="Small.TButton", command=self.apply)
        apply_button.pack(side=tk.RIGHT)
        Tooltip(apply_button, "Ctrl+Enter or Enter · at the next bar", theme, font)
        ttk.Label(
            window, textvariable=self.message, style="Muted.TLabel", padding=(8, 0, 8, 6)
        ).pack(side=tk.TOP, anchor="w")

        for sequence, command in (
            ("<Left>", lambda: self.turn(-1)),
            ("<Right>", lambda: self.turn(1)),
            ("<KeyPress-r>", self.to_relative),
            ("<KeyPress-R>", self.to_relative),  # Caps Lock or Shift
            ("<KeyPress-p>", self.to_parallel),
            ("<KeyPress-P>", self.to_parallel),
            ("<space>", self.hear_scale),
            ("<Return>", self.apply),
            ("<Control-Return>", self.apply),  # as in the other editors
            ("<Escape>", self.close),
        ):
            window.bind(sequence, lambda e, c=command: _plain(e, c))
        for number in range(1, 8):
            window.bind(
                f"<KeyPress-{number}>", lambda e, n=number: _plain(e, self._chord_key, n - 1)
            )
        self._draw_ring()
        self._draw_keys()
        self._target_chosen(save=False)
        self._refresh()
        self.ring.focus_set()

    # --- state -------------------------------------------------------------------

    def show_scale(self, clock: dict) -> None:
        """A `clock` event: Renardo's Scale.default and Root.default, shown
        when they change; a key chosen here holds until then."""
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
        try:
            self.root = float(root or 0)
        except (TypeError, ValueError):
            self.root = 0.0
        self.steps = piano.usable_steps(steps)
        self._refresh()

    def set_scales(self, scales: dict[str, list]) -> None:
        self.scales.update(scales)
        self.scale_box.configure(values=sorted(self.scales))

    def set_key(self, scale: str | None, root: float | None, hear: bool = False) -> None:
        if scale is not None and scale in self.scales:
            self.scale_name.set(scale)
            self.steps = piano.usable_steps(self.scales[scale])
        if root is not None:
            self.root = root % 12
        self._refresh()
        if hear:
            self.hear_scale()

    def _scale_chosen(self) -> None:
        self.set_key(self.scale_name.get(), None, hear=True)
        self.ring.focus_set()

    def _root_chosen(self) -> None:
        text = self.root_text.get()
        for names in (fifths.NAMES, fifths.FLATS):
            if text in names:
                self.set_key(None, float(names.index(text)), hear=True)
                break
        self.ring.focus_set()

    def _target_chosen(self, save: bool = True) -> None:
        state = "!disabled" if self.target.get() == "line" else "disabled"
        for button in self.keep_buttons:
            button.state([state])
        if save:
            self._remember()
            self.ring.focus_set()

    def _remember(self) -> None:
        if self.set_prefs is not None:
            self.set_prefs({"target": self.target.get(), "keep": self.keep.get()})

    def turn(self, by: int) -> None:
        """A fifth up (1) or down (-1), the scale kept."""
        self.set_key(None, fifths.step(self.root, by), hear=True)

    def to_relative(self) -> None:
        """Major <-> its relative minor (C major <-> A minor)."""
        if self.scale_name.get() == MINOR:
            self.set_key(MAJOR, fifths.relative(self.root, minor=True), hear=True)
        else:
            self.set_key(MINOR, fifths.relative(self.root, minor=False), hear=True)

    def to_parallel(self) -> None:
        """Major <-> minor on the same root (C major <-> C minor)."""
        self.set_key(MAJOR if self.scale_name.get() == MINOR else MINOR, None, hear=True)

    def apply(self) -> None:
        scale = self.scale_name.get()
        if scale not in self.scales:
            self.message.set("choose a named scale first")
            return
        line = self.target.get() == "line"
        self.apply_cb(
            scale, self.root, "line" if line else "all", line and self.keep.get() == "notes"
        )

    def say(self, text: str) -> None:
        self.message.set(text)

    # --- hearing -----------------------------------------------------------------

    def _later(self, ms: int, action: Callable[[], None]) -> None:
        self._jobs.append(self.window.after(ms, action))

    def _silence(self) -> None:
        """What still waits to sound left out, what sounds let go."""
        for job in self._jobs:
            self.window.after_cancel(job)
        self._jobs.clear()
        if self.play is not None:
            for note in self._sounding:
                self.play(note, 0, False)
        self._sounding.clear()

    def _on(self, note: int, on: bool) -> None:
        (self._sounding.add if on else self._sounding.discard)(note)
        if self.play is not None:
            self.play(note, 90 if on else 0, on)

    def _notes(self, notes: list[int], at: int, length: int) -> None:
        if self.play is None:
            return
        for note in notes:
            self._later(at, lambda n=note: self._on(n, True))
            self._later(at + length, lambda n=note: self._on(n, False))

    def hear_scale(self) -> None:
        """The scale up one octave from its root."""
        self._silence()
        for k, note in enumerate(fifths.scale_run(self.steps, self.root)):
            self._notes([note], k * RUN_MS, NOTE_MS)

    def hear(self, notes: list[int], length: int = NOTE_MS) -> None:
        self._notes(notes, 0, length)

    # --- the ring ----------------------------------------------------------------

    @staticmethod
    def _angle(index: float) -> float:
        """Radians of a place on the ring: 0 (C) at the top, clockwise."""
        return math.radians(90 - 30 * index)

    def _point(self, index: float, radius: float) -> tuple[float, float]:
        centre = themes.px(RING_OUT + 8)
        a = self._angle(index)
        return centre + themes.px(radius) * math.cos(a), centre - themes.px(radius) * math.sin(a)

    def _segment(self, index: int, inner: float, outer: float) -> list[float]:
        points: list[float] = []
        for k in range(7):
            points.extend(self._point(index - 0.5 + k / 6, outer))
        for k in range(7):
            points.extend(self._point(index + 0.5 - k / 6, inner))
        return points

    def _draw_ring(self) -> None:
        ring, theme = self.ring, self.theme
        for index in range(12):
            for kind, inner, outer in (("major", RING_MID, RING_OUT), ("minor", RING_IN, RING_MID)):
                ring.create_polygon(
                    self._segment(index, inner, outer),
                    outline=theme["panel"], width=2,
                    tags=(kind, f"{kind}:{index}", "segment"),
                )  # fmt: skip
            x, y = self._point(index, (RING_MID + RING_OUT) / 2)
            ring.create_text(x, y, tags=(f"label:{index}",), state="disabled")
            x, y = self._point(index, (RING_IN + RING_MID) / 2)
            minor = fifths.MINOR_NAMES[index]
            ring.create_text(
                x, y, text=minor, font=(FONT_FAMILY, 9), tags=(f"minor_label:{index}",),
                state="disabled",
            )  # fmt: skip
        centre = themes.px(RING_OUT + 8)
        r = themes.px(RING_IN) - 3
        ring.create_oval(centre - r, centre - r, centre + r, centre + r, outline="", tags=("mood",))
        ring.create_text(centre, centre - 8, tags=("key",), font=(FONT_FAMILY, 13, "bold"))
        ring.create_text(
            centre, centre + 6, tags=("info",), anchor="n", font=(FONT_FAMILY, 9, "italic")
        )

    def _paint_ring(self) -> None:
        ring, theme = self.ring, self.theme
        held = fifths.pitch_classes(self.steps, self.root)
        root = int(self.root) % 12 if self.root == int(self.root) else None
        minor_key = self.scale_name.get() == MINOR
        white, black = themes.keys(theme)
        faded = blend(theme["muted"], theme["panel"], OUT_OF_SCALE)
        for index, pitch in enumerate(fifths.RING):
            inside = pitch in held
            if pitch == root:  # the key chosen: blue, as every choice
                fill, text = theme["select"], theme["fg"]
            elif inside:
                fill, text = blend(white, theme["panel"], 0.15), black
            else:
                fill, text = faded, theme["muted"]
            if pitch == self.hover:
                fill = blend(fill, theme["select"], 0.5)
            ring.itemconfigure(f"major:{index}", fill=fill)
            note = fifths.ring_name(pitch, self.steps, self.root)
            degree = fifths.degree_label(pitch, self.steps, self.root)
            label = f"{note}\n{degree}"
            bold = "bold" if inside else "normal"
            ring.itemconfigure(
                f"label:{index}", text=label, fill=text, font=(FONT_FAMILY, 10, bold),
                justify="center",
            )  # fmt: skip
            minor_root = (pitch + fifths.RELATIVE_MINOR) % 12
            here = minor_key and minor_root == root
            inner = blend(theme["panel"], theme["muted"], 0.25)
            if not minor_key and pitch == root:  # the major key's relative minor
                inner = blend(inner, theme["select"], 0.5)
            ring.itemconfigure(f"minor:{index}", fill=theme["select"] if here else inner)
            ring.itemconfigure(f"minor_label:{index}", fill=theme["fg"] if here else theme["muted"])
        key = f"{fifths.name(self.root, self.steps)} {self.scale_name.get()}"
        tint = self._mood_colour()
        ring.itemconfigure("mood", fill=tint)
        dark_tint = luminance(tint) < 0.25
        light, dark = themes.keys(theme)
        room = 2 * themes.px(RING_IN) - 20  # the width of the middle, a little inside
        ring.itemconfigure(
            "key", text=key, fill=light if dark_tint else dark, font=fitting(key, 13, room, "bold")
        )
        count = len(self.steps)
        shape = "" if fifths.is_arc(self.steps, self.root) else "\nnot side by side"
        words = (fifths.mood(self.scale_name.get()) or f"{count} notes") + shape
        ring.itemconfigure(
            "info", text=words, fill=blend(light if dark_tint else dark, tint, 0.25),
            font=fitting(max(words.split("\n"), key=len), 9, room, "italic"), justify="center",
        )  # fmt: skip

    def _mood_colour(self) -> str:
        """The middle of the ring in the scale's colour (fifths.mood_colour)."""
        return fifths.mood_colour(self.steps, self.scale_name.get()) or self.theme["panel"]

    def _ring_index(self, event) -> tuple[int, bool] | None:
        centre = themes.px(RING_OUT + 8)
        dx, dy = event.x - centre, centre - event.y
        if not themes.px(RING_IN) <= math.hypot(dx, dy) <= themes.px(RING_OUT):
            return None
        degrees = (90 - math.degrees(math.atan2(dy, dx))) % 360
        return int(((degrees + 15) % 360) // 30), math.hypot(dx, dy) < themes.px(RING_MID)

    def _ring_motion(self, event) -> None:
        found = self._ring_index(event)
        if found is None:
            self._hover(None)
            return
        index, minor = found
        pitch = fifths.RING[index]
        self._hover((pitch + fifths.RELATIVE_MINOR) % 12 if minor else pitch)

    def _ring_click(self, event, minor: bool) -> None:
        found = self._ring_index(event)
        if found is None:
            return
        pitch = fifths.RING[found[0]]
        if minor:
            self.set_key(MINOR, (pitch + fifths.RELATIVE_MINOR) % 12, hear=True)
        else:
            scale = MAJOR if self.scale_name.get() == MINOR else None
            self.set_key(scale, pitch, hear=True)
        self.ring.focus_set()

    # --- the keys ----------------------------------------------------------------

    @staticmethod
    def _layout() -> list[tuple[int, bool, float]]:
        return [k for k in piano.layout(FIRST, LAST) if k[0] < LAST]

    def _draw_keys(self) -> None:
        keys, theme = self.keys, self.theme
        w, h = themes.px(KEY_W), themes.px(KEY_H)
        for black_pass in (False, True):
            for note, black, x in self._layout():
                if black != black_pass:
                    continue
                width, height = (w * 0.6, h * 0.62) if black else (w, h)
                keys.create_rectangle(
                    1 + x * w, 1, 1 + x * w + width, 1 + height,
                    outline=theme["scroll"], tags=("key", f"note:{note}"),
                )  # fmt: skip
                keys.create_text(
                    1 + x * w + width / 2, height - (16 if black else 18), tags=(f"text:{note}",),
                    font=(FONT_FAMILY, 8), state="disabled",
                )  # fmt: skip

    def _paint_keys(self) -> None:
        keys, theme = self.keys, self.theme
        white, black = themes.keys(theme)
        flat = fifths.flats(self.steps, self.root)
        for note, is_black, _ in self._layout():
            inside = piano.in_scale(note, self.steps, self.root)
            root = piano.is_root(note, self.steps, self.root)
            if root:
                fill = theme["select"]
            elif is_black:
                fill = blend(black, white, 0.35) if inside else black
            else:
                fill = white if inside else themes.faded_white(theme, 0.55)
            if note % 12 == self.hover:
                fill = blend(fill, theme["select"], 0.6)
            keys.itemconfigure(f"note:{note}", fill=fill)
            text = ""
            if inside:
                name = fifths.spell(note, flat)
                degree = piano.degree(note, self.steps, self.root)
                text = f"{name}\n{degree}"
            colour = black if (root or not is_black) else white
            keys.itemconfigure(f"text:{note}", text=text, fill=colour, justify="center")

    def _key_note(self, event) -> int | None:
        for item in reversed(self.keys.find_overlapping(event.x, event.y, event.x, event.y)):
            for tag in self.keys.gettags(item):
                if tag.startswith("note:"):
                    return int(tag[5:])
        return None

    def _key_click(self, event) -> None:
        note = self._key_note(event)
        if note is not None:
            self.hear([note])

    def _key_motion(self, event) -> None:
        note = self._key_note(event)
        self._hover(None if note is None else note % 12)

    # --- chords ------------------------------------------------------------------

    def _draw_chords(self) -> None:
        for button in self.chord_buttons:
            button.destroy()
        self.chord_buttons.clear()
        self._chords = fifths.chords(self.steps, self.root)
        for k, chord in enumerate(self._chords):
            button = ttk.Button(
                self.chord_row, text=f"{chord.numeral}\n{chord.name}", width=6,
                style="Small.TButton", command=lambda c=chord: self._chord_play(c),
            )  # fmt: skip
            button.pack(side=tk.LEFT, padx=1)
            button.bind("<Shift-Button-1>", lambda e, c=chord: self._chord_insert(c) or "break")
            button.bind("<Enter>", lambda e, c=chord: self._hover_chord(c))
            button.bind("<Leave>", lambda e: self._hover(None))
            Tooltip(button, f"{k + 1} · {chord.code()} · shift+click: into the code",
                    self.theme, (FONT_FAMILY, themes.UI_FONT_SIZE))  # fmt: skip
            self.chord_buttons.append(button)
        if not self._chords:
            label = ttk.Label(self.chord_row, text="chords: only for scales of seven notes",
                              style="Muted.TLabel")  # fmt: skip
            label.pack()
            self.chord_buttons.append(label)

    def _chord_play(self, chord: fifths.Chord) -> None:
        self.hear(fifths.midi_notes(chord.degrees, self.steps, self.root), CHORD_MS)
        self.ring.focus_set()

    def _chord_insert(self, chord: fifths.Chord) -> None:
        if self.insert is not None:
            self.insert(chord.code())

    def _chord_key(self, k: int) -> str:
        if k < len(getattr(self, "_chords", [])):
            self._chord_play(self._chords[k])
        return "break"

    def _hover_chord(self, chord: fifths.Chord) -> None:
        notes = fifths.midi_notes(chord.degrees, self.steps, self.root)
        self.hover = None
        self._paint_ring()
        self._paint_keys()
        for note in notes:
            for each in (note, note + 12, note - 12):
                if FIRST <= each < LAST:
                    self.keys.itemconfigure(f"note:{each}", fill=self.theme["select"])

    # --- painting ----------------------------------------------------------------

    def _hover(self, pitch: int | None) -> None:
        if pitch != self.hover:
            self.hover = pitch
            self._paint_ring()
            self._paint_keys()

    def _refresh(self) -> None:
        self.root_text.set(fifths.name(self.root, self.steps))
        self._paint_ring()
        self._paint_keys()
        self._draw_chords()

    def close(self) -> None:
        self._silence()
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        self.on_close()
