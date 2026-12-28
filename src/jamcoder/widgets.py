"""The controls on screen the views share: a knob, a fader, a tooltip and
the ring a control shows under the pointer."""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable

from .popups import place_popup
from .theme import UI_FONT_FAMILY, UI_FONT_SIZE, blend

KNOB_SIZE = 40
FADER_W, FADER_H = 28, 104
WHEEL_STEP = 0.02
TOOLTIP_MS = 500


def focused(widget: tk.Misc) -> tk.Misc | None:
    """What has the keyboard focus, or None. Tk's `focus_get` fails with a
    KeyError while the focus is in a widget Tk made itself, like the open
    list of a combobox: then it is the combobox, the nearest one Python knows."""
    try:
        name = str(widget.tk.call("focus"))
    except tk.TclError:
        return None
    while name and name != "none":
        try:
            return widget.nametowidget(name)
        except KeyError:
            name = name.rpartition(".")[0]
    return None


# --- pure helpers (unit-tested) -------------------------------------------------


def clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def knob_point(value: float | None, size: int = KNOB_SIZE) -> tuple[float, float]:
    """End of the needle: 0 = lower left, 0.5 = top, 1 = lower right."""
    angle = math.radians(225 - 270 * (0.5 if value is None else value))
    radius = size / 2 - 8
    return size / 2 + radius * math.cos(angle), size / 2 - radius * math.sin(angle)


def fader_y(value: float | None, height: int = FADER_H) -> float:
    return (height - 10) - (value or 0.0) * (height - 20)


def fader_value(y: float, height: int = FADER_H) -> float:
    return clamp(((height - 10) - y) / (height - 20))


# --- widgets ---------------------------------------------------------------------


class _Control:
    """Common part of knob and fader: a canvas that reports 0..1."""

    def __init__(self, canvas: tk.Canvas, on_change: Callable[[float], None], theme: dict):
        self.canvas = canvas
        self.on_change = on_change
        self.theme = theme
        self.value: float | None = None
        self.untouched = False
        self.dragging = False
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._drag)
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Button-4>", lambda e: self._step(WHEEL_STEP))
        canvas.bind("<Button-5>", lambda e: self._step(-WHEEL_STEP))
        canvas.bind(
            "<MouseWheel>", lambda e: self._step(WHEEL_STEP if e.delta > 0 else -WHEEL_STEP)
        )

    def show(self, value: float | None, untouched: bool = False) -> None:
        if self.dragging or (value == self.value and untouched == self.untouched):
            return
        self.value, self.untouched = value, untouched
        self._draw()

    def set(self, value: float) -> None:
        self.value, self.untouched = clamp(value), False
        self._draw()
        self.on_change(self.value)

    def _step(self, delta: float) -> None:
        self.set((self.rest if self.value is None else self.value) + delta)

    def _release(self, event) -> None:
        self.dragging = False

    @property
    def dim(self) -> bool:
        return self.value is None or self.untouched


class Knob(_Control):
    rest = 0.5

    def __init__(self, parent: tk.Misc, on_change, theme: dict) -> None:
        s = KNOB_SIZE
        canvas = tk.Canvas(
            parent,
            width=s,
            height=s,
            bg=theme["panel"],
            highlightthickness=0,
            cursor="sb_v_double_arrow",
        )
        canvas.create_oval(4, 4, s - 4, s - 4, fill=theme["bg"], outline=theme["gutter"], width=2)
        self.arc = canvas.create_arc(2, 2, s - 2, s - 2, start=225, extent=0, style="arc", width=3)
        self.needle = canvas.create_line(s / 2, s / 2, s / 2, 8, width=2)
        self._start = (0, 0.5)
        super().__init__(canvas, on_change, theme)
        self._draw()

    def _draw(self) -> None:
        s = KNOB_SIZE
        self.canvas.coords(self.needle, s / 2, s / 2, *knob_point(self.value))
        self.canvas.itemconfigure(
            self.needle, fill=self.theme["gutter"] if self.dim else self.theme["fg"]
        )
        self.canvas.itemconfigure(
            self.arc,
            extent=0 if self.value is None else -270 * self.value,
            outline=self.theme["knob_dim"] if self.dim else self.theme["knob"],
        )

    def _press(self, event) -> None:
        self.dragging = True
        self._start = (event.y, self.rest if self.value is None else self.value)

    def _drag(self, event) -> None:
        y0, v0 = self._start
        self.set(v0 + (y0 - event.y) / 150.0)


class Fader(_Control):
    rest = 0.0

    def __init__(self, parent: tk.Misc, on_change, theme: dict, height: int = FADER_H) -> None:
        self.height = height  # the mixer's are longer, to be set finer
        canvas = tk.Canvas(
            parent,
            width=FADER_W,
            height=height,
            bg=theme["panel"],
            highlightthickness=0,
            cursor="hand2",
        )
        x = FADER_W / 2
        canvas.create_line(x, 10, x, height - 10, fill=theme["bg"], width=6)
        self.fill = canvas.create_line(x, height - 10, x, height - 10, width=2)
        self.thumb = canvas.create_rectangle(3, 0, FADER_W - 3, 14, outline=theme["gutter"])
        super().__init__(canvas, on_change, theme)
        self._draw()

    def _draw(self) -> None:
        x, y = FADER_W / 2, fader_y(self.value, self.height)
        self.canvas.coords(self.thumb, 3, y - 7, FADER_W - 3, y + 7)
        self.canvas.coords(self.fill, x, self.height - 10, x, y)
        self.canvas.itemconfigure(
            self.thumb, fill=self.theme["gutter"] if self.dim else self.theme["fg"]
        )
        self.canvas.itemconfigure(
            self.fill, fill=self.theme["knob_dim"] if self.dim else self.theme["knob"]
        )

    def _press(self, event) -> None:
        self.dragging = True
        self.set(fader_value(event.y, self.height))

    def _drag(self, event) -> None:
        self.set(fader_value(event.y, self.height))


def hover_ring(widget: tk.Widget, theme: dict, rest: str | None = None) -> None:
    """A 1-px ring that lights while the mouse is on a button (audit U25): the
    button's own colour stays the state's."""
    calm = rest or theme["panel"]
    lit = blend(calm, theme["fg"], 0.45)
    widget.configure(highlightthickness=1, highlightbackground=calm, highlightcolor=calm)
    widget.bind("<Enter>", lambda e: widget.configure(highlightbackground=lit), add="+")
    widget.bind("<Leave>", lambda e: widget.configure(highlightbackground=calm), add="+")


class Tooltip:
    """Short help text shown when the mouse rests on a widget."""

    def __init__(self, widget: tk.Misc, text: Callable[[], str] | str, theme: dict, font) -> None:
        """`text`: the help, or a function that says it when it is shown."""
        if isinstance(text, str):
            text = (lambda said: lambda: said)(text)
        self.widget, self.text, self.theme, self.font = widget, text, theme, font
        self.tip: tk.Toplevel | None = None
        self.job: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress-1>", self.hide, add="+")

    def _schedule(self, event=None) -> None:
        self.hide()
        self.job = self.widget.after(TOOLTIP_MS, self._show)

    def _show(self) -> None:
        self.job = None
        text = self.text()
        if not text:
            return
        x = self.widget.winfo_rootx()
        top = self.widget.winfo_rooty()
        self.tip = tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tk.Label(
            tip,
            text=text,
            bg=self.theme["select"],
            fg=self.theme["fg"],
            font=self.font,
            padx=4,
            justify="left",
        ).pack()
        place_popup(tip, x, top + self.widget.winfo_height() + 4, top)

    def hide(self, event=None) -> None:
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


EMACS_LETTERS = "kdthbf"
FIELD_CLASSES = frozenset({"Entry", "TEntry", "TCombobox", "Spinbox", "TSpinbox"})
DISCARD_MS = 3000  # how long a first Esc waits for the second


def escape_closes(
    window: tk.Toplevel,
    close: Callable[[], None],
    dirty: Callable[[], bool] = lambda: False,
    tell: Callable[[str], None] | None = None,
    back_to: tk.Misc | None = None,
) -> None:
    """Esc in a tool window, the same everywhere: in a field it goes back to
    `back_to` (the grid); with changes not applied (`dirty`) the first Esc
    says so in `tell` and a second one discards; else it closes."""
    armed: list[str] = []

    def disarm() -> None:
        armed.clear()

    def escape(event) -> str:
        try:
            in_field = event.widget.winfo_class() in FIELD_CLASSES
        except (AttributeError, tk.TclError):
            in_field = False
        if in_field and back_to is not None:
            back_to.focus_set()
            return "break"
        if dirty() and not armed and tell is not None:
            tell("not applied · Esc again: discard")
            armed.append(window.after(DISCARD_MS, disarm))
            return "break"
        for job in armed:
            window.after_cancel(job)
        armed.clear()
        close()
        return "break"

    window.bind("<Escape>", escape)


def entry_keys(root: tk.Misc) -> None:
    """Fields (fx, search …) as elsewhere: Ctrl+A chooses all of it (Tk's
    X11 default goes to the start), Ctrl+End and Ctrl+Home to the end and
    the start; before the app's own keys, which then do not reach the editor.
    Tk's Emacs keys do nothing."""

    def select_all(event) -> str | None:
        if int(getattr(event, "state", 0) or 0) & 0x8:  # Ctrl+Alt+A: the sequence view
            return None
        event.widget.selection_range(0, "end")
        event.widget.icursor("end")
        return "break"

    def move(event, where) -> str:
        event.widget.selection_clear()
        event.widget.icursor(where)
        return "break"

    for cls in ("Entry", "TEntry", "TCombobox", "Spinbox", "TSpinbox"):
        root.bind_class(cls, "<Control-a>", select_all)
        root.bind_class(cls, "<Control-End>", lambda e: move(e, "end"))
        root.bind_class(cls, "<Control-Home>", lambda e: move(e, 0))
        # Tk's Emacs keys (Ctrl+K kills to the end, Ctrl+D deletes, Ctrl+T swaps,
        # Ctrl+H, Ctrl+B, Ctrl+F) mean other things in the editor: here nothing
        for letter in EMACS_LETTERS:
            root.bind_class(cls, f"<Control-{letter}>", "")


class RowTip:
    """A tooltip for the rows of a Treeview: `text(row)` says it for the row
    under the pointer ("" for none); it follows the pointer from row to row."""

    def __init__(self, tree, text: Callable[[str], str], theme: dict, font) -> None:
        self.tree, self.text, self.theme, self.font = tree, text, theme, font
        self.row = ""
        self.tip: tk.Toplevel | None = None
        self.job: str | None = None
        tree.bind("<Motion>", self._moved, add="+")
        for sequence in ("<Leave>", "<ButtonPress>", "<KeyPress>", "<MouseWheel>"):
            tree.bind(sequence, self.hide, add="+")

    def _moved(self, event) -> None:
        row = self.tree.identify_row(event.y)
        if row == self.row:
            return
        self.hide()
        self.row = row
        if row:
            self.job = self.tree.after(TOOLTIP_MS, lambda: self._show(event.y))

    def _show(self, y: int) -> None:
        self.job = None
        if not self.tree.exists(self.row):
            return
        text = self.text(self.row)
        if not text:
            return
        box = self.tree.bbox(self.row) or (0, y, 0, 20)
        top = self.tree.winfo_rooty() + box[1]
        x = self.tree.winfo_rootx() + 40
        self.tip = tip = tk.Toplevel(self.tree)
        tip.wm_overrideredirect(True)
        tk.Label(tip, text=text, bg=self.theme["select"], fg=self.theme["fg"], font=self.font,
                 padx=4, justify="left", wraplength=640).pack()  # fmt: skip
        place_popup(tip, x, top + box[3] + 4, top)

    def hide(self, event=None) -> None:
        if event is not None and str(event.type) != "Motion":
            self.row = ""  # the next move over the same row shows it again
        if self.job is not None:
            self.tree.after_cancel(self.job)
            self.job = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


class CueSwitch:
    """A switch between the hall and the headphones: a speaker and a pair of
    headphones side by side, the one heard now lit (the headphones in the
    theme's cue colour). A click asks to switch (`toggle()`); `show(cued)`
    shows what the runtime says."""

    WIDTH, HEIGHT = 50, 22

    def __init__(self, parent: tk.Misc, theme: dict, toggle: Callable[[], None]) -> None:
        self.theme, self.toggle, self.cued = theme, toggle, False
        self.canvas = tk.Canvas(
            parent,
            width=self.WIDTH,
            height=self.HEIGHT,
            bg=theme["panel"],
            highlightthickness=0,
            cursor="hand2",
        )
        self.canvas.bind("<Button-1>", lambda e: self.toggle())
        Tooltip(
            self.canvas, lambda: "cue / main (headphones)", theme, (UI_FONT_FAMILY, UI_FONT_SIZE)
        )
        self._draw()

    def pack(self, **options) -> None:
        self.canvas.pack(**options)

    def show(self, cued: bool) -> None:
        if bool(cued) != self.cued:
            self.cued = bool(cued)
            self._draw()

    def _draw(self) -> None:
        c, theme = self.canvas, self.theme
        c.delete("all")
        half = self.WIDTH // 2
        lit = theme.get("cue", theme["select"]) if self.cued else theme["select"]
        left = 0 if not self.cued else half
        c.create_rectangle(left, 0, left + half, self.HEIGHT, fill=lit, outline="")
        c.create_rectangle(0, 0, self.WIDTH - 1, self.HEIGHT - 1, outline=theme["muted"])
        main = theme["fg"] if not self.cued else theme["muted"]
        cue = theme["fg"] if self.cued else theme["muted"]
        x, y = half // 2, self.HEIGHT // 2  # the speaker
        c.create_rectangle(x - 6, y - 3, x - 3, y + 3, fill=main, outline=main)
        c.create_polygon(x - 3, y - 3, x + 1, y - 6, x + 1, y + 6, x - 3, y + 3, fill=main)
        c.create_arc(x - 1, y - 4, x + 5, y + 4, start=-50, extent=100, style="arc", outline=main)
        c.create_arc(x - 1, y - 7, x + 8, y + 7, start=-50, extent=100, style="arc", outline=main)
        x = half + half // 2  # the headphones
        c.create_arc(x - 6, y - 7, x + 6, y + 6, start=0, extent=180, style="arc", outline=cue,
                     width=2)  # fmt: skip
        c.create_rectangle(x - 7, y, x - 4, y + 6, fill=cue, outline=cue)
        c.create_rectangle(x + 4, y, x + 7, y + 6, fill=cue, outline=cue)
