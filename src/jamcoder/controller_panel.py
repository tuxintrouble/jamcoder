"""Controller panel: mirrors the nanoKONTROL2 that lives in the runtime.

The panel owns no controller state: it draws what a `controller` event says
and hands every input back through two callbacks; the next event shows the
result. (What it keeps is its own: the widgets and what is being dragged.)
"""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable

from .popups import place_popup
from .theme import DARK, FONT_FAMILY

STRIPS = 8
KNOB_SIZE = 40
FADER_W, FADER_H = 28, 104
WHEEL_STEP = 0.02
TOOLTIP_MS = 500

LEFT_BUTTONS = [
    ("TRACK", [("◀", "track_prev", 3), ("▶", "track_next", 3)]),
    (
        "CYCLE  MARKER",
        [("CYCLE", "cycle", 6), ("SET", "marker_set", 4), ("◀", "marker_prev", 2)]
        + [("▶", "marker_next", 2)],
    ),
    (
        "TRANSPORT",
        [("◀◀", "rew", 3), ("▶▶", "ff", 3), ("■", "stop", 3), ("▶", "play", 3), ("●", "rec", 3)],
    ),
]
FIXED_HELP = {
    "cycle": "mixer / parameter",
    "track_prev": "prev bank / page",
    "track_next": "next bank / page",
    "s": "stop / start",
    "m": "mute",
    "r": "stop / start at bar",
}
STATEFUL = ("s", "m", "r")  # LEDs follow the controller, not the mouse
CUSTOM_COLUMNS = 12  # controls of a group in one row; more go on in the next


# --- pure helpers (unit-tested) -------------------------------------------------


def clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def mode_text(state: dict) -> str:
    """ "MIXER  Bk1/4" or "PARAMETER  Pg2/4"."""
    pages = state.get("pages", 4)
    if state.get("mode") == "param":
        return f"PARAMETER  Pg{state.get('page', 1)}/{pages}"
    return f"MIXER  Bk{state.get('bank', 1)}/{pages}"


def device_text(state: dict) -> str:
    device = state.get("device") or "controller"
    return f"{device}: {'connected' if state.get('connected') else 'on-screen only'}"


def strip_title(strip: dict) -> str:
    return f"Ch{strip.get('channel', '?')} {strip.get('player') or ''}".strip()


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

    def __init__(self, parent: tk.Misc, on_change, theme: dict) -> None:
        canvas = tk.Canvas(
            parent,
            width=FADER_W,
            height=FADER_H,
            bg=theme["panel"],
            highlightthickness=0,
            cursor="hand2",
        )
        x = FADER_W / 2
        canvas.create_line(x, 10, x, FADER_H - 10, fill=theme["bg"], width=6)
        self.fill = canvas.create_line(x, FADER_H - 10, x, FADER_H - 10, width=2)
        self.thumb = canvas.create_rectangle(3, 0, FADER_W - 3, 14, outline=theme["gutter"])
        super().__init__(canvas, on_change, theme)
        self._draw()

    def _draw(self) -> None:
        x, y = FADER_W / 2, fader_y(self.value)
        self.canvas.coords(self.thumb, 3, y - 7, FADER_W - 3, y + 7)
        self.canvas.coords(self.fill, x, FADER_H - 10, x, y)
        self.canvas.itemconfigure(
            self.thumb, fill=self.theme["gutter"] if self.dim else self.theme["fg"]
        )
        self.canvas.itemconfigure(
            self.fill, fill=self.theme["knob_dim"] if self.dim else self.theme["knob"]
        )

    def _press(self, event) -> None:
        self.dragging = True
        self.set(fader_value(event.y))

    def _drag(self, event) -> None:
        self.set(fader_value(event.y))


class Tooltip:
    """Short help text shown when the mouse rests on a widget."""

    def __init__(self, widget: tk.Misc, text: Callable[[], str], theme: dict, font) -> None:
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
            tip, text=text, bg=self.theme["select"], fg=self.theme["fg"], font=self.font, padx=4
        ).pack()
        place_popup(tip, x, top + self.widget.winfo_height() + 4, top)

    def hide(self, event=None) -> None:
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


GRID_KINDS = ("grid", "apc_mini")  # pad controllers (launch_grid.py)


class ControllerPanel(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        on_control: Callable[[str, int, float], None],
        on_button: Callable[[str, bool], None],
        theme: dict = DARK,
        docked: bool = True,
    ) -> None:
        super().__init__(parent, bg=theme["panel"], padx=10, pady=6)
        self.docked = docked  # docked: low and wide; in a window as the device
        self.theme = theme
        self.on_control = on_control
        self.on_button = on_button
        self.state: dict = {}
        self.font = (FONT_FAMILY, 8)
        self.bold = (FONT_FAMILY, 9, "bold")
        self.buttons: dict[str, tk.Label] = {}
        self.strips: list[dict] = []
        self._lit: dict[str, bool] = {}
        self._labels: dict[str, dict] = {}  # options last given to each label
        self.custom: tk.Frame | None = None  # any other controller, see _show_custom
        self.apc = None  # a pad controller (grid_view.GridView), see show
        self._grid: tuple | None = None  # the launcher's grid, as shown last
        self._shape: tuple | None = None
        self._widgets: dict[tuple[str, int], dict] = {}
        self._build()

    # --- several devices -----------------------------------------------------------

    def set_tabs(self, names: list[str], current: str | None, on_select) -> None:
        """A tab per device docked here, the one shown lit; none for one."""
        key = (tuple(names), current)
        if key == self._tab_names:
            return
        self._tab_names = key
        for child in self.tabs.winfo_children():
            child.destroy()
        if len(names) < 2:
            self.tabs.grid_remove()
            return
        theme = self.theme
        for name in names:
            lit = name == current
            tab = tk.Label(
                self.tabs,
                text=name,
                bg=theme["led_on" if lit else "led_off"],
                fg="#000000" if lit else theme["fg"],
                font=self.font,
                padx=8,
                pady=1,
                cursor="hand2",
            )
            tab.pack(side=tk.LEFT, padx=(0, 4))
            tab.bind("<Button-1>", lambda e, name=name: on_select(name))
        self.tabs.grid(row=0, column=0, sticky="w", pady=(0, 6))

    # --- setup --------------------------------------------------------------------

    def _label(self, parent: tk.Misc, text: str = "", **options) -> tk.Label:
        options = {
            "bg": self.theme["panel"],
            "fg": self.theme["muted"],
            "font": self.font,
        } | options
        return tk.Label(parent, text=text, **options)

    def _button(self, parent: tk.Misc, text: str, name: str, width: int) -> tk.Label:
        button = tk.Label(
            parent,
            text=text,
            width=width,
            bg=self.theme["led_off"],
            fg=self.theme["fg"],
            font=self.font,
            relief="raised",
            bd=1,
            cursor="hand2",
            pady=1,
        )
        button.bind("<ButtonPress-1>", lambda e: self._press(name, True))
        button.bind("<ButtonRelease-1>", lambda e: self._press(name, False))
        self.buttons[name] = button
        Tooltip(button, lambda: self._help(name), self.theme, self.font)
        return button

    def _build(self) -> None:
        theme = self.theme
        # several devices docked: a tab per device above them (`set_tabs`)
        self.tabs = tk.Frame(self, bg=theme["panel"])
        self._tab_names: tuple = ()
        self.nano = tk.Frame(self, bg=theme["panel"])
        self.nano.grid(row=1, column=0, sticky="nw")
        left = tk.Frame(self.nano, bg=theme["panel"])
        left.grid(row=0, column=0, sticky="nw", padx=(0, 12))
        self.device = self._label(left, anchor="w", width=28)
        self.device.pack(anchor="w")
        self.mode = self._label(left, anchor="w", font=self.bold, fg=theme["fg"])
        self.mode.pack(anchor="w", pady=(0, 6))
        for title, items in LEFT_BUTTONS:
            self._label(left, title).pack(anchor="w")
            row = tk.Frame(left, bg=theme["panel"])
            row.pack(anchor="w", pady=(1, 5))
            for text, name, width in items:
                self._button(row, text, name, width).pack(side=tk.LEFT, padx=2)

        for i in range(STRIPS):
            n = i + 1
            frame = tk.Frame(self.nano, bg=theme["panel"], padx=2)
            frame.grid(row=0, column=n, sticky="n")
            head = self._label(frame, f"Ch{n}", font=self.bold, fg=theme["fg"], width=11)
            head.pack()
            knob = Knob(frame, lambda v, n=n: self.on_control("knob", n, v), theme)
            knob.canvas.pack(pady=(2, 0))
            knob_text = self._label(frame, width=15, height=2, wraplength=104)
            knob_text.pack()
            middle = tk.Frame(frame, bg=theme["panel"])
            middle.pack(pady=(2, 0))
            column = tk.Frame(middle, bg=theme["panel"])
            column.pack(side=tk.LEFT, padx=(0, 8), anchor="n")
            for letter in STATEFUL:
                self._button(column, letter.upper(), f"{letter}{n}", 2).pack(pady=4)
            fader = Fader(middle, lambda v, n=n: self.on_control("fader", n, v), theme)
            fader.canvas.pack(side=tk.LEFT)
            fader_text = self._label(frame, width=15, height=2, wraplength=104)
            fader_text.pack()
            self.strips.append(
                {"head": head, "knob": knob, "knob_text": knob_text}
                | {"fader": fader, "fader_text": fader_text}
            )

    # --- input --------------------------------------------------------------------

    def _help(self, name: str) -> str:
        if name in FIXED_HELP:
            return FIXED_HELP[name]
        if ":" in name:
            group, _, n = name.rpartition(":")
            for g in self.state.get("groups") or []:
                if g.get("name") == group and n.isdigit():
                    controls = g.get("controls") or []
                    return controls[int(n) - 1].get("text", "") if int(n) <= len(controls) else ""
            return ""
        if name[0] in STATEFUL and name[1:].isdigit():
            return FIXED_HELP[name[0]]
        return (self.state.get("buttons") or {}).get(name, "")

    def _stateful(self, name: str) -> bool:
        if ":" in name:  # a button of another controller: its LED says what it does
            return True
        return name == "cycle" or (name[0] in STATEFUL and name[1:].isdigit())

    def _press(self, name: str, pressed: bool) -> None:
        if not self._stateful(name):
            self._led(name, pressed)  # transport lights while held
        self.on_button(name, pressed)

    # --- display ------------------------------------------------------------------

    def _led(self, name: str, on: bool) -> None:
        if self._lit.get(name, False) != on:
            self._lit[name] = on
            self.buttons[name].configure(bg=self.theme["led_on" if on else "led_off"])

    def _set_label(self, widget: tk.Widget, **options) -> None:
        """configure() only when something changed: an event mostly moves one value."""
        key = str(widget)
        if self._labels.get(key) != options:
            self._labels[key] = options
            widget.configure(**options)

    def show(self, state: dict) -> None:
        """Draw a `controller` event."""
        if state.get("kind") in GRID_KINDS:
            self._show_apc(state)
            return
        if self.apc is not None:
            self.apc.destroy()
            self.apc = None
            self.nano.grid()
        if state.get("groups"):
            self._show_custom(state)
            return
        if self.custom is not None:
            self.custom.destroy()
            self.custom, self._shape = None, None
            self.nano.grid()
        theme = self.theme
        self.state = state
        param = state.get("mode") == "param"
        self._set_label(self.device, text=device_text(state))
        self._set_label(
            self.mode, text=mode_text(state), fg=theme["led_on"] if param else theme["fg"]
        )
        self._led("cycle", param)
        self._led("rec", bool(state.get("recording")))  # count-in or recording
        for i, strip in enumerate((state.get("strips") or [])[:STRIPS]):
            widgets = self.strips[i]
            self._set_label(widgets["head"], text=strip_title(strip))
            for kind in ("knob", "fader"):
                control = strip.get(kind) or {}
                widgets[kind].show(control.get("value"), bool(control.get("untouched")))
                self._set_label(
                    widgets[f"{kind}_text"],
                    text=control.get("text", ""),
                    fg=theme["fg"] if control.get("linked") else theme["muted"],
                )
            for letter in STATEFUL:
                self._led(f"{letter}{i + 1}", bool(strip.get(letter)))

    # --- a pad controller (APC mini, Launchpad, …): the launcher's grid ------------------

    def _show_apc(self, state: dict) -> None:
        from .grid_view import GridView, layout_of

        layout = layout_of(state)
        if self.apc is not None and self.apc.layout != layout:  # another device
            self.apc.destroy()
            self.apc = None
        if self.apc is None:
            self.nano.grid_remove()
            if self.custom is not None:
                self.custom.destroy()
                self.custom, self._shape = None, None
            self.apc = GridView(
                self,
                self.theme,
                self.on_button,
                self.on_control,
                Fader,
                self.font,
                self.docked,
                layout,
            )
            self.apc.grid(row=1, column=0, sticky="nw")
            if self._grid is not None:  # a new view: what the launcher sent last
                self.apc.show_grid(*self._grid)
        self.state = state
        self.apc.show(state, device_text(state))

    def show_grid(self, columns: list[str], lights: list) -> None:
        """The launcher's grid, for a controller that shows it."""
        self._grid = (columns, lights)
        if self.apc is not None:
            self.apc.show_grid(columns, lights)

    # --- any other controller (`groups`) -----------------------------------------------

    def _show_custom(self, state: dict) -> None:
        """A controller made in live code: a row for each group of knobs,
        faders or buttons, with what each one drives below it."""
        shape = custom_shape(state)
        if shape != self._shape:
            self._build_custom(state)
            self._shape = shape
        self.state = state
        self._set_label(self.custom_device, text=device_text(state))
        theme = self.theme
        for group in state.get("groups") or []:
            for n, control in enumerate(group.get("controls") or [], start=1):
                widgets = self._widgets.get((group["name"], n))
                if widgets is None:
                    continue
                text = control.get("text", "")
                fg = theme["fg"] if control.get("linked") else theme["muted"]
                if group.get("type") == "button":
                    name = f"{group['name']}:{n}"
                    self._led(name, bool(control.get("lit")))
                else:
                    widgets["control"].show(control.get("value"), bool(control.get("untouched")))
                self._set_label(widgets["text"], text=text, fg=fg)

    def _build_custom(self, state: dict) -> None:
        theme = self.theme
        self.nano.grid_remove()
        if self.custom is not None:
            self.custom.destroy()
        for name in [b for b in self.buttons if ":" in b]:
            del self.buttons[name]
            self._lit.pop(name, None)
        self._widgets = {}
        self.custom = frame = tk.Frame(self, bg=theme["panel"])
        frame.grid(row=1, column=0, sticky="nw")
        self.custom_device = self._label(frame, anchor="w")
        self.custom_device.grid(row=0, column=0, columnspan=CUSTOM_COLUMNS + 1, sticky="w")
        row = 1
        for group in state.get("groups") or []:
            name, kind = group["name"], group.get("type")
            self._label(frame, name, font=self.bold, fg=theme["fg"], anchor="nw").grid(
                row=row, column=0, sticky="nw", padx=(0, 10), pady=(6, 0)
            )
            for n, control in enumerate(group.get("controls") or [], start=1):
                r, c = divmod(n - 1, CUSTOM_COLUMNS)
                cell = tk.Frame(frame, bg=theme["panel"], padx=2)
                cell.grid(row=row + r, column=c + 1, sticky="n", pady=(6, 0))
                label = control.get("label") or str(n)
                if kind == "button":
                    self._button(cell, label, f"{name}:{n}", 4).pack()
                    widget = None
                else:
                    self._label(cell, label).pack()
                    make = Knob if kind == "knob" else Fader
                    widget = make(cell, lambda v, g=name, n=n: self.on_control(g, n, v), theme)
                    widget.canvas.pack()
                text = self._label(cell, width=11, height=2, wraplength=84)
                text.pack()
                self._widgets[(name, n)] = {"control": widget, "text": text}
            row += 1 + (len(group.get("controls") or []) - 1) // CUSTOM_COLUMNS


def custom_shape(state: dict) -> tuple:
    """What the custom view is built from: names, kinds and sizes of the groups."""
    return tuple(
        (g.get("name"), g.get("type"), len(g.get("controls") or []))
        for g in state.get("groups") or []
    )
