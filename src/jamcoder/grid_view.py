"""A pad controller on screen, inside the controller panel (F6): its pads
with the launcher's clips, its track buttons below or above, its scene
buttons on the right, shift and its faders, as its `layout` says (the APC
mini mk2's by default). It mirrors the agent's GridController (`controller`
events) and the IDE's launcher grid (`show_grid`); presses and faders go
back through the panel's callbacks, as from the device.

Shift+click on a pad or button is shift held on the device; the on-screen
SHIFT button holds it until it is clicked again.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

BLINK_MS = 250
PAD_CHARS = 9

# the launcher's colour names (launcher.COLOURS) on screen
COLOURS = {
    "red": "#e0533d",
    "orange": "#f0a030",
    "yellow": "#e8d44d",
    "green": "#5cc96b",
    "cyan": "#4dc8d8",
    "blue": "#4d8ef0",
    "purple": "#a06ae0",
    "pink": "#e06ab4",
    "white": "#d8d8d8",
}
DEFAULT_COLOUR = "green"


def mix(colour: str, back: str, amount: float) -> str:
    """`amount` of `colour` over `back`, both #rrggbb."""
    a = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(back[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(
        f"{round(x * amount + y * (1 - amount)):02x}" for x, y in zip(a, b, strict=True)
    )


def pad_look(state: str, colour: str, back: str, error: str, phase: bool) -> tuple[str, str]:
    """(background, text colour) of a pad, as on the device: its colour lit
    while it plays, at 75 % while only some of its players play, half bright
    when it just sits there, blinking while it waits for the bar or stops.
    `phase`: the blink's half."""
    tint = COLOURS.get(colour) or COLOURS[DEFAULT_COLOUR]
    if state == "error":
        return error, "#000000"
    if state == "playing":
        return tint, "#000000"
    if state == "partly":
        return mix(tint, back, 0.75), "#000000"
    if state == "starting":
        return (tint if phase else mix(tint, back, 0.25)), "#000000"
    if state == "stopping":
        return (mix(tint, back, 0.55) if phase else back), "#000000"
    if state == "clip":
        return mix(tint, back, 0.45), "#000000"
    return back, "#606060"


APC_LAYOUT = {  # a controller event without `layout` (an older agent)
    "columns": 8,
    "rows": 8,
    "tracks": 8,
    "tracks_at": "bottom",
    "scenes": 8,
    "shift": True,
    "faders": 9,
    "master": True,
}


def layout_of(state: dict) -> dict:
    """The device's size and buttons, sane whatever the agent sent."""
    raw = state.get("layout") or {}
    out = dict(APC_LAYOUT)
    for key in ("columns", "rows", "tracks", "scenes", "faders"):
        try:
            out[key] = max(0, min(16, int(raw.get(key, out[key]))))
        except (TypeError, ValueError):
            pass
    out["columns"], out["rows"] = max(1, out["columns"]), max(1, out["rows"])
    out["tracks"] = min(out["tracks"], out["columns"])
    out["scenes"] = min(out["scenes"], out["rows"])
    out["tracks_at"] = "top" if raw.get("tracks_at") == "top" else "bottom"
    out["shift"] = bool(raw.get("shift", out["shift"]))
    out["master"] = bool(raw.get("master", out["master"])) and out["faders"] > 0
    return out


def page_text(page: tuple[int, int], columns: int, rows: int) -> str:
    """ " · columns 9-16" and the like, for a page other than the first."""
    parts = []
    if page[0]:
        parts.append(f"columns {page[0] * columns + 1}-{(page[0] + 1) * columns}")
    if page[1]:
        parts.append(f"rows {page[1] * rows + 1}-{(page[1] + 1) * rows}")
    return "".join(f" · {part}" for part in parts)


class GridView(tk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        on_button: Callable[[str, bool], None],
        on_control: Callable[[str, int, float], None],
        fader_class,
        font,
        faders_right: bool = True,
        layout: dict | None = None,
    ) -> None:
        """`layout`: the device's (`layout_of`), the APC mini's by default.
        `faders_right`: docked, the faders stand right of the pads, so the
        panel stays low; in a window they are below, as on the device."""
        super().__init__(parent, bg=theme["panel"])
        self.layout = layout = layout or dict(APC_LAYOUT)
        self.columns, self.rows = columns, rows = layout["columns"], layout["rows"]
        self.theme = theme
        self.on_button = on_button
        self.on_control = on_control
        self.font = font
        self.pads: dict[tuple[int, int], tk.Label] = {}
        self.heads: list[tk.Label] = []
        self.faders = []
        self.page = (0, 0)  # the page of columns and rows shown, as on the device
        self._full: tuple[list, list] = ([], [])  # the whole grid the launcher sent
        self.cells: dict[tuple[int, int], tuple[str, str, str]] = {}  # state, colour, label
        self.shift_held = False
        self.phase = True
        self._blink_job = None
        self._shown: dict = {}
        back = theme["panel"]
        top = layout["tracks_at"] == "top"
        first = 3 if top else 2  # the grid row of pad row 1
        buttons = 2 if top else rows + 2  # the grid row of the track buttons

        self.device = tk.Label(self, bg=back, fg=theme["muted"], font=font, anchor="w")
        self.device.grid(row=0, column=0, columnspan=columns + 1, sticky="w")
        for c in range(1, columns + 1):
            head = tk.Label(self, bg=back, fg=theme["fg"], font=font, width=PAD_CHARS)
            head.grid(row=1, column=c - 1)
            self.heads.append(head)
        for r in range(1, rows + 1):
            for c in range(1, columns + 1):
                pad = self._key(f"pad {c} {r}", "", PAD_CHARS)
                pad.grid(row=first + r - 1, column=c - 1, padx=1, pady=1, sticky="nsew")
                self.pads[(c, r)] = pad
        for r in range(1, layout["scenes"] + 1):
            scene = self._key(f"scene {r}", "▶", 3)
            scene.grid(row=first + r - 1, column=columns, padx=(6, 0), pady=1)
        for c in range(1, layout["tracks"] + 1):
            track = self._key(f"track {c}", "■", PAD_CHARS)
            gap = (1, 4) if top else (4, 1)
            track.grid(row=buttons, column=c - 1, padx=1, pady=gap, sticky="ew")
        self.shift = None
        if layout["shift"]:
            self.shift = self._key("shift", "SHIFT", 5, toggle=True)
            if layout["scenes"] < rows:  # where a scene button would be
                self.shift.grid(row=first + layout["scenes"], column=columns, padx=(6, 0))
            else:
                self.shift.grid(row=buttons, column=columns, padx=(6, 0), pady=(4, 1))
        self.fader_names: list[tk.Label] = []
        count = layout["faders"]
        if faders_right and count:
            strip = tk.Frame(self, bg=back)
            strip.grid(row=1, column=columns + 1, rowspan=rows + 2, sticky="n", padx=(16, 0))
        for n in range(1, count + 1):
            if faders_right:
                parent, column, row, top_gap = strip, n - 1, 0, 18
            else:  # below the pads: fader n under column n, the rest under the scenes
                parent, column, row, top_gap = self, min(n - 1, columns), rows + 3, 8
            fader = fader_class(parent, lambda v, n=n: self.on_control("fader", n, v), theme)
            fader.canvas.grid(row=row, column=column, padx=1, pady=(top_gap, 0))
            name = tk.Label(parent, bg=back, fg=theme["muted"], font=font, width=4)
            name.grid(row=row + 1, column=column)
            master = layout["master"] and n == count
            name.configure(text="all" if master else str(n))
            self.faders.append(fader)
            self.fader_names.append(name)

    def _key(self, name: str, text: str, width: int, toggle: bool = False) -> tk.Label:
        key = tk.Label(
            self,
            text=text,
            width=width,
            bg=self.theme["led_off"],
            fg=self.theme["fg"],
            font=self.font,
            relief="raised",
            bd=1,
            cursor="hand2",
            pady=2,
        )
        if toggle:
            key.bind("<ButtonPress-1>", lambda e: self._shift_toggle())
        else:
            key.bind("<ButtonPress-1>", lambda e: self._press(name, True, e))
            key.bind("<ButtonRelease-1>", lambda e: self._press(name, False, e))
        return key

    # --- input ------------------------------------------------------------------------

    def _press(self, name: str, pressed: bool, event=None) -> None:
        with_shift = bool(event is not None and event.state & 0x1) and not self.shift_held
        if with_shift and pressed:
            self.on_button("shift", True)
        self.on_button(name, pressed)
        if with_shift and pressed:
            self.on_button("shift", False)

    def _shift_toggle(self) -> None:
        self.shift_held = not self.shift_held
        self.on_button("shift", self.shift_held)

    # --- display ----------------------------------------------------------------------

    def show(self, state: dict, device_text: str) -> None:
        """A `controller` event of kind grid."""
        raw = state.get("page")  # a grid's [columns, rows]; the nanoKONTROL2's is a number
        ok = isinstance(raw, (list, tuple)) and len(raw) == 2
        page = (int(raw[0]), int(raw[1])) if ok else (0, 0)
        if page != self.page:  # shift with an arrow on the device (or here)
            self.page = page
            self.show_grid(*self._full)
        self.device.configure(text=device_text + page_text(page, self.columns, self.rows))
        for fader, value in zip(self.faders, state.get("faders") or [], strict=False):
            fader.show(value)
        if self.shift is not None:
            shift = bool(state.get("shift"))
            self.shift.configure(bg=self.theme["led_on" if shift else "led_off"])

    def show_grid(self, columns: list[str], lights: list) -> None:
        """The launcher's grid: [column, row, state, colour, label] per pad;
        shown is the page the device shows (`page` of its state)."""
        self._full = (list(columns), list(lights))
        left, top = self.page[0] * self.columns, self.page[1] * self.rows
        for c, head in enumerate(self.heads, start=1):
            at = left + c
            name = columns[at - 1] if at <= len(columns) else ""
            text = name if name or at > len(columns) else "code"
            head.configure(text="" if name == "-" else text)  # "-": launcher.GAP
            if c <= len(self.fader_names) and not (
                self.layout["master"] and c == len(self.fader_names)
            ):
                label = name if name not in ("", "-") else str(at)
                self.fader_names[c - 1].configure(text=label[:5])
        self.cells = {
            (int(c) - left, int(r) - top): (str(s), str(k or ""), str(label or ""))
            for c, r, s, k, label in lights
            if 0 < int(c) - left <= self.columns and 0 < int(r) - top <= self.rows
        }
        self._paint()
        blinking = any(s in ("starting", "stopping") for s, _k, _l in self.cells.values())
        if blinking and self._blink_job is None:
            self._blink_job = self.after(BLINK_MS, self._blink)

    def _blink(self) -> None:
        self._blink_job = None
        if not self.winfo_exists():
            return
        self.phase = not self.phase
        self._paint()
        if any(s in ("starting", "stopping") for s, _k, _l in self.cells.values()):
            self._blink_job = self.after(BLINK_MS, self._blink)
        else:
            self.phase = True

    def _paint(self) -> None:
        theme = self.theme
        for place, pad in self.pads.items():
            state, colour, label = self.cells.get(place, ("off", "", ""))
            bg, fg = pad_look(state, colour, theme["led_off"], theme["error"], self.phase)
            options = {"bg": bg, "fg": fg, "text": label[:PAD_CHARS]}
            if self._shown.get(place) != options:
                self._shown[place] = options
                pad.configure(**options)
