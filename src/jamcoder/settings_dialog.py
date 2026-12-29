"""Settings windows (Tools > Settings…, Tools > Projection settings…). Thin Tk
layer: they show the values and hand them back; the app applies and saves."""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from jamcoder_agent.controllers import roles

from . import camera, capture, dialogs, docking, panels, prompts, reveal, stage, track_colours
from . import player_params as pp
from .backends.base import Option, option_values
from .language import AUTO_CHARS, AUTO_CHOICES
from .projection import pillow
from .session import DEFAULT_PORT
from .theme import DARK, FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE, UI_SIZES
from .widgets import Tooltip

NOTE_RESULTS = ("layer", "behind")  # where what a pattern plays is shown

# windows that can stay above the main window: key -> label (App.ON_TOP_WINDOWS)
ON_TOP = {
    "keyboard": "keyboard",
    "looper": "looper",
    "sample": "sample editor",
    "beat": "beat editor",
    "piano": "piano roll",
    "fifths": "circle of fifths",
    "record": "recording",
    "bounce": "bounce",
    "browser": "browser",
    "osc": "OSC stream",
    "views": "views",
}
IDLE_LEVELS = ("dark", "dim", "medium", "bright")  # a waiting clip's pad (launch_grid.IDLE)
DEFAULTS = {
    "name": "",
    "bounce_path": "loops",  # where the bounce window puts the next file
    "session_ask": True,
    "session_port": DEFAULT_PORT,
    "complete_after": AUTO_CHARS,
    "comment_stops": True,
    "auto_pair": True,
    "note_heights": True,
    "note_result": "layer",
    "ui_size": 100,  # per cent
    "reopen_tabs": True,  # at the start, the files that were open at the end
    "ruler": 80,
    "autofold": False,  # lines past the ruler fold their arguments (a file's `# [autofold]` wins)
    "block_colours": True,
    "line_numbers": True,
    "params_on_new_lines": True,
    "pv_order": "split",
    "launcher_mode": "rerun",
    "launcher_follow": "cursor",
    "device_colours": "",  # `orange = nano, sky = apc`; else in the order they come
    "pad_idle": "dim",  # a pad whose clip does not play: dark, dim, medium, bright
    "mixer_layout": "grow",  # the mixer: a bank at a time, or every strip (grow)
    "mixer_step": "page",  # a device's bank buttons move a bank or a strip
    "launcher_step": "column",  # a pad device's arrows move a page or a column / row
    "player_layout": "grow",  # the player view: pages, or all side by side (grow)
    "player_step": "page",  # a device's page buttons there move a page or a column
    "controls_layout": "grow",  # the controls view: pages, or all side by side (grow)
    "controls_step": "page",  # a device's page buttons there move a page or a column
    "pv_fill": "rows",
    "pv_exclude": "dur, sus",
    "views_window": False,
    "on_top": [],  # keys of ON_TOP
    "new_file_header": "",
    "track_colours": track_colours.PRESETS,
    "record_folder": "",
    "record_format": "flac",
    "record_fps": capture.DEFAULT_FPS,
    "keep_runtime": False,
    "loop_bars": 4,
    "loop_channel": 1,
    "loop_stereo": False,
    "loop_click": True,
    "loop_offset": 0,
    "loop_gain": 0.0,
    "loop_monitor": False,
}
LOOP_BARS = (0, 1, 2, 4, 8, 16)  # 0: free, until stopped
REFRESH_MS = 700  # the runtime's answer about its MIDI ports is in by then
PICK_POLL_MS = 500  # how often a list being asked for is looked at
PICK_WAIT_MS = 30_000  # and for how long (sclang compiles its classes first)


SCREEN_MARGIN = 120  # pixels kept free above and below a tall form (panels, title bar)


def ui_size(value) -> int:
    """ "125 %", 125 or "125" as one of UI_SIZES; anything else 100."""
    try:
        number = int(str(value).replace("%", "").strip())
    except ValueError:
        return 100
    return number if number in UI_SIZES else 100


def cleaned(values: dict) -> dict:
    """What the dialog's fields mean; a bad port falls back to the default."""
    try:
        port = int(str(values.get("session_port")).strip())
        port = port if 1 <= port <= 65535 else DEFAULT_PORT
    except ValueError:
        port = DEFAULT_PORT
    return {
        "name": str(values.get("name") or "").strip()[:24],
        "session_ask": bool(values.get("session_ask", True)),
        "session_port": port,
        "theme": str(values.get("theme") or ""),
        "ui_size": ui_size(values.get("ui_size")),
        "reopen_tabs": bool(values.get("reopen_tabs", True)),
        "console_side": panels.console_side(values.get("console_side")),
        "complete_after": complete_after(values.get("complete_after")),
        "comment_stops": bool(values.get("comment_stops", True)),
        "auto_pair": bool(values.get("auto_pair", True)),
        "note_heights": bool(values.get("note_heights", True)),
        "note_result": (
            values["note_result"] if values.get("note_result") in NOTE_RESULTS else "layer"
        ),
        "ruler": ruler(values.get("ruler", 80)),
        "autofold": bool(values.get("autofold", False)),
        "block_colours": bool(values.get("block_colours", True)),
        "line_numbers": bool(values.get("line_numbers", True)),
        "params_on_new_lines": bool(values.get("params_on_new_lines", True)),
        "pv_order": values.get("pv_order") if values.get("pv_order") in pp.ORDERS else "split",
        "launcher_mode": values.get("launcher_mode")
        if values.get("launcher_mode") in PAD_TEXT
        else "rerun",
        "launcher_follow": "stage" if values.get("launcher_follow") == "stage" else "cursor",
        "device_colours": str(values.get("device_colours") or ""),
        "pad_idle": values.get("pad_idle") if values.get("pad_idle") in IDLE_LEVELS else "dim",
        "mixer_layout": "pages" if values.get("mixer_layout") == "pages" else "grow",
        "mixer_step": "column" if values.get("mixer_step") == "column" else "page",
        "launcher_step": "page" if values.get("launcher_step") == "page" else "column",
        "player_layout": "pages" if values.get("player_layout") == "pages" else "grow",
        "player_step": "column" if values.get("player_step") == "column" else "page",
        "controls_layout": "pages" if values.get("controls_layout") == "pages" else "grow",
        "controls_step": "column" if values.get("controls_step") == "column" else "page",
        "pv_fill": values.get("pv_fill") if values.get("pv_fill") in pp.FILLS else "rows",
        "pv_exclude": ", ".join(sorted(pp.exclude_names(values.get("pv_exclude", "dur, sus")))),
        "views_window": bool(values.get("views_window", False)),
        "on_top": on_top(values.get("on_top")),
        "new_file_header": str(values.get("new_file_header") or "").rstrip(),
        "track_colours": str(values.get("track_colours") or "").strip(),
        "record_folder": str(values.get("record_folder") or "").strip(),
        "record_format": fmt
        if (fmt := values.get("record_format")) in capture.FORMATS
        else DEFAULTS["record_format"],
        "record_fps": record_fps(values.get("record_fps")),
        "keep_runtime": bool(values.get("keep_runtime", False)),
        "loop_bars": bars if (bars := whole(values.get("loop_bars"), 4)) in LOOP_BARS else 4,
        "loop_channel": max(1, whole(values.get("loop_channel"), 1)),
        "loop_stereo": bool(values.get("loop_stereo", False)),
        "loop_click": bool(values.get("loop_click", True)),
        "loop_offset": min(500, max(0, whole(values.get("loop_offset"), 0))),
        "loop_gain": gain_db(values.get("loop_gain")),
        "loop_monitor": bool(values.get("loop_monitor", False)),
        "osc_side": panels.osc_side(values.get("osc_side")),
        **{
            f"auto_hide_{edge}": bool(values.get(f"auto_hide_{edge}", False))
            for edge in panels.EDGES
        },
    }


def on_top(value) -> list[str]:
    """The windows that stay on top, in the order of ON_TOP."""
    given = set(value) if isinstance(value, (list, tuple, set)) else set()
    return [key for key in ON_TOP if key in given]


def gain_db(value) -> float:
    try:
        return round(min(24.0, max(-24.0, float(value))), 1)
    except (TypeError, ValueError):
        return 0.0


def whole(value, default: int) -> int:
    try:
        return int(str(value).strip())
    except ValueError:
        return default


def record_fps(value) -> int:
    try:
        fps = int(str(value).strip())
    except ValueError:
        return capture.DEFAULT_FPS
    return fps if fps in capture.FPS_CHOICES else capture.DEFAULT_FPS


def complete_after(value) -> int:
    """Letters before completion opens by itself: 1-3, or 0 for "off"."""
    try:
        number = int(str(value).strip())
    except ValueError:
        return 0 if str(value).strip() == "off" else AUTO_CHARS
    return number if 0 <= number <= 3 else AUTO_CHARS


PAD_TEXT = {"rerun": "runs again", "toggle": "stops"}  # launcher.MODES
FOLLOW_TEXT = {"cursor": "goes to its block", "stage": "stays where it is"}
LAYOUT_TEXT = {"pages": "a page at a time", "grow": "all pages side by side"}
STEP_TEXT = {"page": "a page", "column": "a column"}
ORDER_TEXT = {"split": "synth below, effects above", "code": "mixed, as in code"}
FILL_TEXT = {"rows": "row by row", "columns": "column by column"}
RULER_CHOICES = ("off", "72", "80", "88", "100", "120")


def ruler(value) -> int:
    """The column of the line that marks the longest line; 0 for "off"."""
    try:
        number = int(str(value).strip())
    except ValueError:
        return 0 if str(value).strip() == "off" else 80
    return number if 20 <= number <= 400 else 0


def short_path(folder: str, most: int = 52) -> str:
    """~ for the home folder; a long path keeps its start and its end:
    ~/.local/share/…/sclang_code/scsynth."""
    home = str(Path.home())
    text = "~" + folder[len(home) :] if folder.startswith(home) else folder
    if len(text) <= most:
        return text
    sep = "\\" if "\\" in text and "/" not in text else "/"  # Windows keeps its own
    parts = text.split(sep)
    head, tail = parts[:3], parts[-2:]
    while len(sep.join([*head, "…", *tail])) > most and len(head) > 1:
        head = head[:-1]
    return sep.join([*head, "…", *tail])


MIN_WINDOW = 420  # a smaller main window does not shrink the form further


def fitted_height(
    content: int, screen: int, margin: int = SCREEN_MARGIN, window: int = 0, fixed: int = 0
) -> tuple[int, bool]:
    """How tall the form's view is, and whether it needs a scrollbar: the
    whole content while it fits, else the room there is. The room is the
    screen less a margin, and no more than the main window is tall (`window`):
    with several monitors Tk reports the height of all of them together, the
    main window is on one. `fixed` is what the form shows below the view."""
    room = screen - margin
    if window > 0:
        room = min(room, max(window, MIN_WINDOW))
    room = max(200, room - fixed)
    return (content, False) if content <= room else (room, True)


class _Form:
    """A window with labelled rows in two columns, under small headings.

    The rows live in `body`, on a canvas that scrolls when the form is taller
    than the screen. Widgets of a row must have `body` as their parent: Tk cuts
    a widget off at its parent's edges, not at those of the frame it is in."""

    def __init__(self, parent: tk.Misc, title: str, theme: dict) -> None:
        self.theme = theme
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title(title)
        window.transient(parent)
        window.resizable(False, False)
        self._parent = parent
        # the buttons: below the rows and always in view
        self._bar = ttk.Frame(window, style="Panel.TFrame", padding=(18, 0, 18, 14))
        self._bar.pack(side=tk.BOTTOM, fill=tk.X)
        self._canvas = canvas = tk.Canvas(window, bg=theme["panel"], highlightthickness=0, bd=0)
        self._scroll = ttk.Scrollbar(window, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=self._scroll.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.body = ttk.Frame(canvas, style="Panel.TFrame", padding=(18, 14))
        canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._fit, add=True)
        self._bar.bind("<Configure>", self._fit, add=True)  # the buttons take room
        for sequence, step in (
            ("<Button-4>", -3),
            ("<Button-5>", 3),
            ("<Prior>", -10),
            ("<Next>", 10),
        ):
            window.bind(sequence, lambda e, step=step: self.scroll(step), add=True)
        window.bind("<MouseWheel>", lambda e: self.scroll(-3 if e.delta > 0 else 3), add=True)
        window.bind("<FocusIn>", self._show_focus, add=True)
        self.scrolls = False
        self._moved = False  # scrolled by hand or to a field
        self._row = 0

    def _fit(self, event=None) -> None:
        """The view as tall as the rows, but never taller than the screen."""
        body = self.body
        width, content = body.winfo_reqwidth(), body.winfo_reqheight()
        screen = self.window.winfo_screenheight()
        try:
            main = self._parent.winfo_toplevel().winfo_height()
        except tk.TclError:
            main = 0
        fixed = self._bar.winfo_reqheight()
        height, self.scrolls = fitted_height(content, screen, SCREEN_MARGIN, main, fixed)
        self._canvas.configure(width=width, height=height, scrollregion=(0, 0, width, content))
        if self.scrolls:
            self._scroll.pack(side=tk.RIGHT, fill=tk.Y, before=self._canvas)
            if not self._moved:  # until someone scrolls, the top stays in view
                self._canvas.after_idle(self._to_top)
        else:
            self._scroll.pack_forget()
            self._canvas.yview_moveto(0)
        self.window.after_idle(self._on_screen)

    def _on_screen(self) -> None:
        """Up so far that the bottom (the buttons) is on the screen."""
        try:
            window = self.window
            window.update_idletasks()
            top, height = window.winfo_rooty(), window.winfo_height()
            over = top + height + SCREEN_MARGIN // 2 - window.winfo_screenheight()
            if over > 0 and height > 1:
                y = max(0, window.winfo_y() - over)
                window.geometry(f"+{window.winfo_x()}+{y}")
        except tk.TclError:
            pass

    def _to_top(self) -> None:
        """Back to the top, if what has the focus is in view from there (the
        view may have followed the focus while it was still small)."""
        try:
            widget = self.window.focus_get()
            bottom = 0
            if isinstance(widget, tk.Misc) and widget is not self.window:
                bottom = widget.winfo_rooty() - self.body.winfo_rooty() + widget.winfo_height()
            if not self._moved and bottom <= self._canvas.winfo_height():
                self._canvas.yview_moveto(0)
        except (tk.TclError, KeyError):
            pass

    def scroll(self, units: int) -> None:
        if self.scrolls:
            self._moved = True
            self._canvas.yview_scroll(units, "units")

    def _show_focus(self, event) -> None:
        """Tab to a field out of view: scroll it in."""
        widget = event.widget
        if not self.scrolls or not isinstance(widget, tk.Misc):
            return
        if not str(widget).startswith(f"{self.body}."):  # the window, the view, a button
            return
        try:
            top = widget.winfo_rooty() - self.body.winfo_rooty()
            bottom = top + widget.winfo_height()
        except tk.TclError:
            return
        content = max(1, self.body.winfo_reqheight())
        first, last = self._canvas.yview()
        if bottom > self._canvas.winfo_height():
            self._moved = True
        if top < first * content:
            self._canvas.yview_moveto(max(0.0, (top - 20) / content))
        elif bottom > last * content:
            view = (last - first) * content
            self._canvas.yview_moveto(max(0.0, (bottom + 20 - view) / content))

    _into: list | None = None  # while a group is built: its widgets

    @contextlib.contextmanager
    def group(self, name: str):
        """Rows built inside belong to the group `name`, shown and hidden together."""
        groups = self.__dict__.setdefault("groups", {})
        self._into = groups.setdefault(name, [])
        try:
            yield
        finally:
            self._into = None

    def show_group(self, name: str, shown: bool) -> None:
        for widget in getattr(self, "groups", {}).get(name, ()):
            if shown:
                widget.grid()
            else:
                widget.grid_remove()
        self.fit_page()

    def fit_page(self) -> None:
        """A form with pages: as tall as its tallest page, so that switching
        pages moves nothing (a window growing downwards may leave the screen);
        _fit keeps it within the screen, a taller page scrolls."""
        pages = getattr(self, "pages", None)
        if pages is None:
            return
        try:
            pages.update_idletasks()  # the pages' rows are placed: their heights are known
            tallest = max(pages.nametowidget(t).winfo_reqheight() for t in pages.tabs())
            pages.configure(height=tallest)
        except (tk.TclError, KeyError, ValueError):
            pass

    def _keep(self, *widgets) -> None:
        if self._into is not None:
            self._into.extend(widgets)

    def heading(self, text: str, tip: str = "") -> None:
        top = 0 if self._row == 0 else 14
        text = text[:1].upper() + text[1:]  # a title: capital first, the rest as it is
        label = ttk.Label(self.body, text=text, style="Heading.TLabel")
        label.grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(top, 4))
        if tip:
            Tooltip(label, tip, self.theme, (UI_FONT_FAMILY, UI_FONT_SIZE))
        self._keep(label)
        self._row += 1

    hint_tips = False  # hints as tooltips on the row, not as a line below it

    def row(self, label: str, widget: tk.Widget, hint: str = "", keep: bool = False) -> None:
        """A labelled row; its `hint` a line below, or a tooltip (`hint_tips`)
        unless `keep`: a hint one needs to read to fill the field in."""
        name = ttk.Label(self.body, text=label)
        name.grid(row=self._row, column=0, sticky="nw", pady=5)
        self._label_width = max(getattr(self, "_label_width", 0), name.winfo_reqwidth())
        widget.grid(row=self._row, column=1, sticky="w", padx=(16, 0), pady=3)
        self._keep(name, widget)
        self._row += 1
        if hint and self.hint_tips and not keep:
            font = (UI_FONT_FAMILY, UI_FONT_SIZE)
            Tooltip(name if label else widget, lambda: hint, self.theme, font)
        elif hint:
            self.note(hint, column=1)

    def note(self, text: str, column: int = 0) -> None:
        label = ttk.Label(self.body, text=text, style="Muted.TLabel")
        self._keep(label)
        label.grid(
            row=self._row,
            column=column,
            columnspan=2 - column,
            sticky="w",
            padx=(16 * column, 0),
            pady=(0, 4),
        )
        self._row += 1

    def frame(self) -> ttk.Frame:
        return ttk.Frame(self.body, style="Panel.TFrame")

    def line(self, *widgets: tk.Widget) -> tk.Misc:
        """Widgets of one frame side by side; returns the frame."""
        for widget in widgets:
            widget.pack(side=tk.LEFT, padx=(0, 6))
        return widgets[0].master

    def buttons(self, *pairs) -> None:
        for index, (text, command) in enumerate(pairs):  # the first, the main one, at the right
            style = "Accent.TButton" if index == 0 else "TButton"
            button = ttk.Button(self._bar, text=text, command=command, style=style)
            button.pack(side=tk.RIGHT, padx=(8, 0), pady=(10, 0))

    def close(self) -> None:
        self.window.destroy()

    def _page(self, name: str) -> ttk.Frame:
        """A page of the dialog; the rows that follow go onto it."""
        page = ttk.Frame(self.pages, style="Panel.TFrame", padding=(6, 12, 6, 6))
        self.pages.add(page, text=name[:1].upper() + name[1:])  # a title: capital first
        self.body, self._row = page, 0
        return page


LIVE_KEYS = ("console_side", "osc_side", "auto_hide_right", "auto_hide_bottom")


class RoleList:
    """What each MIDI input is for: a line per input, its kind to choose
    (keyboard, a device with a device file, or MIDI: its controls only in
    code) and, for a device, its modes to tick. At the end of each line the
    monitor: what the input sent last ("cc 74 = 64"). More than VISIBLE
    lines scroll in a list of their own: the page stays short."""

    VISIBLE = 6

    def __init__(self, form: _Form, parent, stored, ports) -> None:
        self.form = form
        self.frame = ttk.Frame(parent, style="Panel.TFrame")
        self._view = tk.Canvas(self.frame, bg=form.theme["panel"], highlightthickness=0, bd=0)
        self._scroll = ttk.Scrollbar(self.frame, orient=tk.VERTICAL, command=self._view.yview)
        self._view.configure(yscrollcommand=self._scroll.set)
        self._view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.lines = ttk.Frame(self._view, style="Panel.TFrame")
        self._view.create_window(0, 0, window=self.lines, anchor="nw")
        self.lines.bind("<Configure>", lambda e: self._fit(), add=True)
        self._tag = f"roles{id(self)}"  # the wheel over a line scrolls the list
        for sequence, step in (("<Button-4>", -1), ("<Button-5>", 1)):
            self.frame.bind_class(self._tag, sequence, lambda e, s=step: self._wheel(s))
        self.frame.bind_class(
            self._tag, "<MouseWheel>", lambda e: self._wheel(-1 if e.delta > 0 else 1)
        )
        self.roles: dict[str, tuple[tk.StringVar, dict[str, tk.BooleanVar]]] = {}
        self.sent: dict[str, tk.StringVar] = {}  # port key -> what it sent last
        self.fill(stored, ports)

    def _fit(self) -> None:
        """As tall as the lines, at most VISIBLE of them; then a scrollbar."""
        lines = self.lines
        width, height = lines.winfo_reqwidth(), lines.winfo_reqheight()
        count = max(1, len(self.roles))
        most = height if count <= self.VISIBLE else height * self.VISIBLE // count
        self._view.configure(width=width, height=most, scrollregion=(0, 0, width, height))
        if height > most:
            self._scroll.pack(side=tk.RIGHT, fill=tk.Y, before=self._view)
        else:
            self._scroll.pack_forget()
            self._view.yview_moveto(0)

    def _wheel(self, step: int) -> str | None:
        if not self._scroll.winfo_ismapped():
            return None  # the page scrolls
        self._view.yview_scroll(step, "units")
        return "break"

    def _tagged(self, widget: tk.Misc) -> None:
        widget.bindtags((self._tag, *widget.bindtags()))
        for child in widget.winfo_children():
            self._tagged(child)

    def heard(self, key: str, text: str) -> None:
        """The monitor: the input `key` sent this."""
        variable = self.sent.get(key)
        if variable is not None:
            variable.set(text)

    def fill(self, stored, ports) -> None:
        """(Again) a line per input; what was chosen here stays chosen."""
        chosen = {**roles.clean(stored), **self.get()}
        for child in self.lines.winfo_children():
            child.destroy()
        self.roles = {}
        lines = roles.rows(chosen, list(ports or ()))
        if not lines:
            ttk.Label(self.lines, text="no MIDI inputs seen yet", style="Muted.TLabel").grid(
                row=0, column=0, sticky="w"
            )
        for row, (key, name, role, connected, suggested) in enumerate(lines):
            kind = tk.StringVar(value=roles.label(roles.kind(role)))
            chosen = {m.lower() for m in roles.modes(role)}
            ticks = {m: tk.BooleanVar(value=m.lower() in chosen) for m in roles.MODES}
            self.roles[key] = (kind, ticks)
            ttk.Label(self.lines, text=name).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Combobox(
                self.lines,
                textvariable=kind,
                values=[roles.label(k) for k in roles.KINDS],
                state="readonly",
                width=11,
            ).grid(row=row, column=1, sticky="w", padx=(12, 8), pady=2)
            boxes = ttk.Frame(self.lines, style="Panel.TFrame")
            boxes.grid(row=row, column=2, sticky="w")
            for mode, variable in ticks.items():
                ttk.Checkbutton(boxes, text=mode.lower(), variable=variable).pack(
                    side="left", padx=(0, 6)
                )
            note = ttk.Label(self.lines, style="Muted.TLabel")
            note.grid(row=row, column=3, sticky="w")
            sent = self.sent.setdefault(key, tk.StringVar(value=""))
            ttk.Label(self.lines, textvariable=sent, width=18).grid(
                row=row, column=4, sticky="w", padx=(8, 0)
            )

            def show(
                *_, kind=kind, ticks=ticks, boxes=boxes, note=note, live=connected, hint=suggested
            ):
                found = roles.from_label(kind.get())
                if found == roles.DEVICE and not any(v.get() for v in ticks.values()):
                    ticks["Player"].set(True)  # a device is there for something
                if found == roles.DEVICE:
                    boxes.grid()
                else:
                    boxes.grid_remove()
                if hint and not found:  # not used yet: a click takes it
                    note.configure(text=f"looks like: {hint}", cursor="hand2")
                else:
                    note.configure(text="" if live else "not connected", cursor="")

            def take(_event, kind=kind, ticks=ticks, hint=suggested):
                if not hint:
                    return
                for mode, variable in ticks.items():
                    variable.set(mode in roles.modes(hint))
                kind.set(roles.label(roles.kind(hint)))

            note.bind("<Button-1>", take)
            kind.trace_add("write", show)
            show()
        self._tagged(self.lines)
        self._fit()

    def get(self) -> dict[str, str]:
        out = {}
        for key, (kind, ticks) in getattr(self, "roles", {}).items():
            found = roles.from_label(kind.get())
            if found == roles.DEVICE:
                found = roles.join(m for m, v in ticks.items() if v.get())
            if found:
                out[key] = found
        return out


class FolderList:
    """Folders in a list, with add and remove."""

    def __init__(self, form: _Form, parent, folders, title: str = "Sample folder") -> None:
        self.form, self.title = form, title
        theme = form.theme
        self.frame = ttk.Frame(parent, style="Panel.TFrame")
        self.box = tk.Listbox(
            self.frame,
            width=44,
            height=4,
            activestyle="none",
            bg=theme["bg"],
            fg=theme["fg"],
            selectbackground=theme["select"],
            selectforeground=theme["fg"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=theme["scroll"],
            highlightcolor=theme["knob"],
            exportselection=False,
        )
        buttons = ttk.Frame(self.frame, style="Panel.TFrame")
        ttk.Button(buttons, text="add", style="Small.TButton", command=self.choose).pack(fill=tk.X)
        ttk.Button(buttons, text="remove", style="Small.TButton", command=self.remove).pack(
            fill=tk.X, pady=(4, 0)
        )
        self.box.pack(side=tk.LEFT)
        buttons.pack(side=tk.LEFT, padx=(6, 0), anchor="n")
        self.box.bind("<Delete>", lambda e: self.remove())
        for folder in folders:
            self.add(folder)

    def get(self) -> list[str]:
        return list(self.box.get(0, "end"))

    def add(self, folder: str) -> None:
        folder = str(folder).strip()
        if folder and folder not in self.get():
            self.box.insert("end", folder)

    def choose(self) -> None:
        path = dialogs.open_directory(self.form.window, Path.home(), self.title)
        if path:
            self.add(str(path))

    def remove(self) -> None:
        for index in reversed(self.box.curselection()):
            self.box.delete(index)


class CodeField:
    """A few lines of code in a text box; get() as for a Tk variable."""

    def __init__(self, text: tk.Text, value: str) -> None:
        self.text = text
        text.insert("1.0", value)
        text.edit_reset()

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")


class SettingsDialog(_Form):
    """Pages by question: the editor, the engine, samples and recording,
    devices, sessions. Console, OSC stream and auto-hide apply at once
    (cancel puts them back); the rest with OK or apply, which leaves the
    window open."""

    hint_tips = True  # what a field does on hover; only colours say it below

    def __init__(
        self,
        parent: tk.Misc,
        settings: dict,
        themes: list[str],
        default_name: str,
        on_save: Callable[[dict], None],
        theme: dict = DARK,
        backend_name: str = "",
        options: list[Option] | None = None,
        on_live: Callable[[dict], None] | None = None,
        on_restart: Callable[[], None] | None = None,
        pack_folder: str = "",
        refresh_options: Callable[[], list[Option]] | None = None,
        monitor: Callable[[bool], None] | None = None,
        look: Callable[[], None] | None = None,
        folders: list[tuple[str, str]] | None = None,
    ) -> None:
        """`monitor(True)`: the MIDI inputs say what they send (`midi_heard`)
        while it is open; False when it closes. `folders`: (what, folder) of
        synth code to read, shown on the page engine."""
        super().__init__(parent, "Settings – JamCoder", theme)
        self.on_save = on_save
        self.on_live = on_live or (lambda values: None)
        self.on_restart = on_restart
        self.refresh_options = refresh_options
        self.look = look  # asks the backend for slow choices (audio devices)
        self._pick_boxes: dict[str, ttk.Combobox] = {}
        self._looked = False  # asked once on its own when the window opened
        self.backend_name, self.options = backend_name, list(options or [])
        self.folders = list(folders or [])
        given = {**DEFAULTS, **settings}
        current = {**given, **cleaned(given)}  # a value edited by hand opens, too
        self._themes = list(themes)
        self._header_text = str(current["new_file_header"])
        self._colour_text = str(current.get("track_colours") or "")
        hidden = panels.auto_hide_from(current)
        self.name = tk.StringVar(value=str(current.get("name") or default_name))
        self.ask_in = tk.BooleanVar(value=bool(current["session_ask"]))
        self.port = tk.StringVar(value=str(current["session_port"]))
        self.theme_name = tk.StringVar(value=str(current.get("theme") or themes[0]))
        self.ui_size = tk.StringVar(value=f"{ui_size(current.get('ui_size'))} %")
        self.console_side = tk.StringVar(value=panels.console_side(current.get("console_side")))
        self.osc_side = tk.StringVar(value=panels.osc_side(current.get("osc_side")))
        self.auto_hide = {edge: tk.BooleanVar(value=on) for edge, on in hidden.items()}
        after = complete_after(current.get("complete_after"))
        self.complete_after = tk.StringVar(value=str(after) if after else "off")
        self.reopen_tabs = tk.BooleanVar(value=bool(current["reopen_tabs"]))
        self.comment_stops = tk.BooleanVar(value=bool(current["comment_stops"]))
        self.auto_pair = tk.BooleanVar(value=bool(current["auto_pair"]))
        self.note_heights = tk.BooleanVar(value=bool(current["note_heights"]))
        self.note_result = tk.StringVar(value=current["note_result"])
        self.block_colours = tk.BooleanVar(value=bool(current["block_colours"]))
        self.line_numbers = tk.BooleanVar(value=bool(current["line_numbers"]))
        column = ruler(current.get("ruler", 80))
        self.ruler = tk.StringVar(value=str(column) if column else "off")
        self.autofold = tk.BooleanVar(value=bool(current.get("autofold", False)))
        self.params_lines = tk.BooleanVar(value=bool(current["params_on_new_lines"]))
        self.pv_order = tk.StringVar(value=ORDER_TEXT[current["pv_order"]])
        self.launcher_mode = tk.StringVar(value=PAD_TEXT[current["launcher_mode"]])
        self.launcher_follow = tk.StringVar(value=FOLLOW_TEXT[current["launcher_follow"]])
        self.device_colours = tk.StringVar(value=current["device_colours"])
        self.pad_idle = tk.StringVar(value=current["pad_idle"])
        self.mixer_layout = tk.StringVar(value=LAYOUT_TEXT[current["mixer_layout"]])
        self.mixer_step = tk.StringVar(value=STEP_TEXT[current["mixer_step"]])
        self.launcher_step = tk.StringVar(value=STEP_TEXT[current["launcher_step"]])
        self.player_layout = tk.StringVar(value=LAYOUT_TEXT[current["player_layout"]])
        self.player_step = tk.StringVar(value=STEP_TEXT[current["player_step"]])
        self.controls_layout = tk.StringVar(value=LAYOUT_TEXT[current["controls_layout"]])
        self.controls_step = tk.StringVar(value=STEP_TEXT[current["controls_step"]])
        self.pv_fill = tk.StringVar(value=FILL_TEXT[current["pv_fill"]])
        self.pv_exclude = tk.StringVar(value=str(current["pv_exclude"]))
        self.views_window = tk.BooleanVar(value=bool(current["views_window"]))
        chosen = on_top(current["on_top"])
        self.on_top = {key: tk.BooleanVar(value=key in chosen) for key in ON_TOP}
        self.keep_runtime = tk.BooleanVar(value=bool(current["keep_runtime"]))
        self.record_folder = tk.StringVar(value=str(current["record_folder"]))
        self.record_format = tk.StringVar(value=str(current["record_format"]))
        self.record_fps = tk.StringVar(value=str(current["record_fps"]))
        # the looper's (its window sets them): kept as they are
        self._loop_kept = {k: v for k, v in current.items() if k.startswith("loop_")}
        self.fields: dict[str, tk.Variable | FolderList | CodeField] = {}
        self._choice_boxes: dict[str, ttk.Combobox] = {}  # "choice" options, to fill again
        stored = option_values(self.options, settings.get(backend_name))
        docked = current.get("docked")
        self._docked_before = dict(docked) if isinstance(docked, dict) else {}
        self.panel_windows = {  # each kind of panel in a window of its own (docking.GROUPS)
            group: tk.BooleanVar(value=not docking.group_docked(group, self._docked_before))
            for group in docking.GROUPS
        }
        pages = {option.page for option in self.options}

        outer = self.body
        self.pages = ttk.Notebook(outer, style="Plain.TNotebook")
        self.pages.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self._general_page(self._page("general"))
        self._editor_page(self._page("editor"))
        self._colours_page(self._page("colours"))
        self._player_view_page(self._page("views"))
        engine = self._page("engine")
        self._engine_page(engine, stored)
        if "audio" in pages:
            self._audio_page(self._page("audio"), stored)
        self._sounds_page(self._page("samples & recording"), stored, pack_folder)
        if "devices" in pages:
            self._devices_page(self._page("devices"), stored)
        self._session_page(self._page("session"))
        for page in self.pages.winfo_children():  # the fields start at one place on every page
            page.columnconfigure(0, minsize=self._label_width)
        # as tall as the page shown, not as the tallest: no scrolling on a short one
        self.pages.bind("<<NotebookTabChanged>>", lambda e: self.fit_page(), add=True)
        self.body, self._row = outer, 1
        self._live_start = self.live_values()
        self._start_values = self._at_start_values()
        for variable in (self.console_side, self.osc_side, *self.auto_hide.values()):
            variable.trace_add("write", lambda *a: self.on_live(self.live_values()))
        self._show_restart()
        self.fit_page()
        if self.options and self.options[0].kind == "path" and "not found" in self.options[0].hint:
            self.pages.select(engine)  # the runtime is not found: where to say where it is
        # apply keeps the window open: a setting can be tried, and tried again
        self.buttons(("OK", self.save), ("apply", self.apply), ("cancel", self.cancel))
        self.window.bind("<Return>", self._return)
        self.window.bind("<Escape>", lambda e: self.cancel())
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        if monitor is not None:
            monitor(True)
            self.window.bind(
                "<Destroy>", lambda e: monitor(False) if e.widget is self.window else None, add=True
            )

    def midi_heard(self, payload: dict) -> None:
        """What a MIDI input sent last, beside its line on the page *devices*."""
        for field in self.fields.values():
            if isinstance(field, RoleList):
                field.heard(str(payload.get("port") or ""), str(payload.get("text") or ""))

    # --- pages -------------------------------------------------------------------

    def _general_page(self, page) -> None:
        """The application: how it looks, where its parts go."""
        self.heading("look")
        self.row(
            "theme",
            self._combo(page, self.theme_name, self._themes, 14),
            "on save: the window is built again · Tools › Theme… makes one",
        )
        self.row(
            "UI size",
            self._combo(page, self.ui_size, [f"{n} %" for n in UI_SIZES], 14),
            "the whole window; the code also with Ctrl +/−",
        )
        self.row(
            "at the start",
            ttk.Checkbutton(page, variable=self.reopen_tabs, text="reopen tabs"),
            "the files that were open when JamCoder closed",
        )
        self.heading("windows")
        self.row("console", self._combo(page, self.console_side, panels.SIDES, 14))
        self.row("OSC stream", self._combo(page, self.osc_side, panels.OSC_SIDES, 14))
        box = self.frame()
        self.row(
            "in a window",
            self.line(
                ttk.Checkbutton(box, variable=self.views_window, text="views"),
                *(
                    ttk.Checkbutton(box, variable=self.panel_windows[group], text=label)
                    for group, label in docking.GROUPS.items()
                ),
            ),
            "else docked; views: F6–F8",
        )
        box = self.frame()
        self.row(
            "auto-hide",
            self.line(
                ttk.Checkbutton(box, variable=self.auto_hide["right"], text="right"),
                ttk.Checkbutton(box, variable=self.auto_hide["bottom"], text="bottom"),
            ),
            "panels at that edge come up when the pointer rests there",
        )
        keys = list(ON_TOP)
        for first, (start, end) in enumerate(((0, 4), (4, len(keys)))):
            box = self.frame()
            self.row(
                "stay on top" if first == 0 else "",
                self.line(
                    *(
                        ttk.Checkbutton(box, variable=self.on_top[key], text=ON_TOP[key])
                        for key in keys[start:end]
                    )
                ),
                "these windows stay above the main window" if first == 0 else "",
            )

    def _editor_page(self, page) -> None:
        """Writing code."""
        self.heading("writing")
        self.row(
            "complete after",
            self._combo(page, self.complete_after, AUTO_CHOICES, 6),
            "letters typed before the list opens by itself (Ctrl+Space always)",
        )
        aids = ttk.Frame(page, style="Panel.TFrame")
        ttk.Checkbutton(aids, variable=self.auto_pair, text="brackets in pairs").pack(side="left")
        ttk.Checkbutton(aids, variable=self.note_heights, text="note heights").pack(
            side="left", padx=(16, 0)
        )
        ttk.Label(aids, text="line length").pack(side="left", padx=(16, 6))
        self._combo(aids, self.ruler, RULER_CHOICES, 6).pack(side="left")
        ttk.Checkbutton(aids, variable=self.autofold, text="fold longer lines").pack(
            side="left", padx=(16, 0)
        )
        self.row(
            "typing",
            aids,
            "( [ { \" ' come with their partner; each note's height while a list is typed;"
            " a thin line after so many characters; a line past it gets its arguments one"
            " a line when you leave it (Ctrl+J; # [autofold] / # [autofold off] in a file win from"
            " their line down)",
        )
        self.row(
            "pattern result",
            self._combo(page, self.note_result, NOTE_RESULTS, 8),
            "what P[0, 2, 4] + [0, 1] plays: over the notes typed, or behind the line",
        )
        box = self.frame()
        self.row(
            "left of the code",
            self.line(
                ttk.Checkbutton(box, variable=self.line_numbers, text="line numbers"),
                ttk.Checkbutton(box, variable=self.block_colours, text="block colours"),
            ),
            "the blocks: a thin line in their tracks' colours (page colours)",
        )
        self.row(
            "comment out",
            ttk.Checkbutton(page, variable=self.comment_stops, text="stops the players"),
            "Ctrl+/ on lines that play; off: only the text changes",
        )
        self.header = self._text(page, 44, 4)
        self.header.insert("1.0", self._header_text)
        self.row(  # an empty field says nothing: what goes in it stays in sight
            "new file",
            self.header,
            "starts every new file; {date} {time} {name} {title}",
            keep=True,
        )

    def _player_view_page(self, page) -> None:
        """Which parameters get controls, in which order (player_params.arrange);
        how the controls view shows its pages."""
        self.heading("player")
        self.row(
            "order",
            self._combo(page, self.pv_order, ORDER_TEXT.values(), 28),
            "what the code names, in its order; new ones go to the end",
        )
        self.row(
            "as in code",
            self._combo(page, self.pv_fill, FILL_TEXT.values(), 28),
            "mixed: the row of knobs first, or knob and fader of each column",
        )
        self.row(
            "never",
            ttk.Entry(page, textvariable=self.pv_exclude, width=28),
            "parameters that get no control, e.g. dur, sus",
        )
        self.row(
            "new parameters",
            ttk.Checkbutton(page, variable=self.params_lines, text="on a line of their own"),
            "what + parameter adds to a line; off: at its end",
        )
        self.heading(
            "pages",
            "one page or all side by side (a frame shows what a device reaches);"
            " a device's ◀ ▶ turn a page or a column",
        )
        for name, layout, step in (
            # in the order of their keys: F6, F7, Shift+F7, F8
            ("mixer", self.mixer_layout, self.mixer_step),
            ("player", self.player_layout, self.player_step),
            ("controls", self.controls_layout, self.controls_step),
            ("launcher", None, self.launcher_step),
        ):
            pair = ttk.Frame(page)
            if layout is not None:
                self._combo(pair, layout, LAYOUT_TEXT.values(), 20).pack(side="left")
            else:  # it always grows: shown as the others, not to be chosen
                self._launcher_grows = tk.StringVar(value=LAYOUT_TEXT["grow"])
                box = self._combo(pair, self._launcher_grows, [LAYOUT_TEXT["grow"]], 20)
                box.configure(state="disabled")
                box.pack(side="left")
            self._combo(pair, step, STEP_TEXT.values(), 9).pack(side="left", padx=(8, 0))
            self.row(name, pair)
        # the launcher's pads, by mouse or device (a device's own lights: Devices)
        self.heading("launcher")
        self.row(
            "a playing pad",
            self._combo(page, self.launcher_mode, PAD_TEXT.values(), 24),
            "pressed again; Shift does the other; a pad still waiting for the bar: Shift cancels",
        )
        self.row(
            "the editor",
            self._combo(page, self.launcher_follow, FOLLOW_TEXT.values(), 24),
            "when a pad runs a block",
        )

    def _colours_page(self, page) -> None:
        """The tracks' colours: rules by name, the palette to choose from."""
        self.heading("tracks")
        self.colour_rules = self._text(page, 60, 9)
        self.colour_rules.insert("1.0", self._colour_text)
        self.row(
            "rules",
            self.colour_rules,
            'cyan = ["d*", "bd"]: a colour a line; the others get a free one',
            keep=True,
        )
        self.colour_problem = tk.Label(
            page,
            text="",
            bg=self.theme["panel"],
            fg=self.theme["error"],
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
        )
        self.row("", self.colour_problem)

        def presets() -> None:  # Cancel brings the old rules back
            self.colour_rules.delete("1.0", "end")
            self.colour_rules.insert("1.0", track_colours.PRESETS)
            self._check_colours()

        self.row(
            "",
            ttk.Button(page, text="load presets", command=presets),
            "drums green, loops blue, pads orange, leads magenta, bass yellow, effects white",
            keep=True,
        )
        self.colour_rules.bind("<KeyRelease>", lambda e: self._check_colours(), add=True)
        self._check_colours()
        swatches = ttk.Frame(page, style="Panel.TFrame")
        for number, (name, colour) in enumerate(track_colours.SCREEN.items()):
            tk.Label(
                swatches,
                text=name,
                bg=self.theme["panel"],
                fg=colour,
                font=(UI_FONT_FAMILY, UI_FONT_SIZE),
            ).grid(row=number // 7, column=number % 7, sticky="w", padx=(0, 10))
        self.row("colours", swatches, "on screen and on grid controllers", keep=True)

    def _check_colours(self) -> None:
        bad = track_colours.bad_lines(self.colour_rules.get("1.0", "end-1c"))
        lines = ", ".join(map(str, bad[:5]))
        self.colour_problem.configure(text=f"line {lines}: no colour = [names]" if bad else "")

    def _engine_page(self, page, stored: dict) -> None:
        if self.backend_name:
            self.heading(self.backend_name)
        for option in self.options:
            if option.page == "engine":
                self._option(option, stored[option.key])
        self.row(
            "on quit",
            ttk.Checkbutton(page, variable=self.keep_runtime, text="keep it running"),
            "the music goes on; the next start connects again",
        )
        if self.folders:
            self.heading("synths to read")
            for what, folder in self.folders:
                box = self.frame()
                self.row(
                    what,
                    self.line(
                        ttk.Button(box, text="open", style="Small.TButton",
                                   command=lambda f=folder: self._open_folder(f)),
                        self._path_label(box, folder),
                    ),
                )  # fmt: skip
        advanced = [o for o in self.options if o.page == "advanced"]
        if advanced:
            self.heading("advanced")
            for option in advanced:
                self._option(option, stored[option.key])
        self._restart_row(page)

    def _path_label(self, parent, folder: str) -> ttk.Label:
        """The folder, its middle left out when long; whole in the tooltip."""
        label = ttk.Label(parent, text=short_path(folder), style="Muted.TLabel")
        Tooltip(label, lambda: folder, self.theme, (UI_FONT_FAMILY, UI_FONT_SIZE))
        return label

    def _open_folder(self, folder: str) -> None:
        """In the file manager; one's own synth folder is made if not there yet."""
        try:
            Path(folder).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        reveal.show(folder)

    def _audio_page(self, page, stored: dict) -> None:
        """The sound card, and the headphones for cueing."""
        card = [o for o in self.options if o.page == "audio" and not o.key.startswith("cue_")]
        if card:
            self.heading("sound card")
        for option in card:
            self._option(option, stored[option.key])
        self.heading("cue")
        for option in self.options:
            if option.page == "audio" and option.key.startswith("cue_"):
                self._option(option, stored[option.key])
        self._restart_row(page, [o for o in self.options if o.page == "audio"])

    def _restart_row(self, page, options: list[Option] | None = None) -> None:
        """The note on what needs a restart, and its button while one is due."""
        options = self.options if options is None else options
        if self.on_restart is not None and any(o.at_start for o in options):
            self.note("* applies when it starts again")
            with self.group("restart"):
                self.row(
                    "",
                    ttk.Button(page, text="restart now", command=self.restart),
                    "saves, then starts it again; the music stops",
                )

    def _sounds_page(self, page, stored: dict, pack_folder: str) -> None:
        samples = [o for o in self.options if o.page == "samples"]
        if samples or pack_folder:
            self.heading("samples")
        for option in samples:
            self._option(option, stored[option.key])
        if pack_folder:
            self.row(
                "JamCoder pack",
                ttk.Label(page, text=pack_folder),
                "bounce() saves here; JAMCODER_SAMPLES sets another",
            )
        self.heading("recording")
        box = self.frame()
        self.row(
            "folder",
            self.line(
                ttk.Entry(box, textvariable=self.record_folder, width=30),
                ttk.Button(box, text="choose…", style="Small.TButton", command=self._record_folder),
            ),
            f"empty: {capture.folder()}",
        )
        box = self.frame()
        self.row(
            "sound as",
            self.line(
                self._combo(box, self.record_format, capture.FORMATS, 6),
                ttk.Label(box, text="video fps"),
                self._combo(box, self.record_fps, [str(f) for f in capture.FPS_CHOICES], 4),
            ),
            "flac and mp3 need ffmpeg, as video does",
        )

    def _devices_page(self, page, stored: dict) -> None:
        self.heading("MIDI")
        for option in self.options:
            if option.page == "devices":
                self._option(option, stored[option.key])
        if self.refresh_options is not None:
            self.row(
                "",
                ttk.Button(page, text="look again", style="Small.TButton", command=self.refresh),
                "for a device plugged in now",
            )
        self.row(
            "colours",
            ttk.Entry(page, textvariable=self.device_colours, width=36),
            "orange = nano, sky = apc; else orange, sky, magenta … as they come",
            keep=True,
        )
        self.heading("launcher")
        self.row(
            "a waiting clip",
            self._combo(page, self.pad_idle, IDLE_LEVELS, 24),
            "how bright its pad is on the device (playing: full)",
        )

    def _session_page(self, page) -> None:
        self.heading("playing together")
        self.row("name", ttk.Entry(page, textvariable=self.name, width=24))
        self.row("port", ttk.Entry(page, textvariable=self.port, width=8))
        self.row(
            "guests",
            ttk.Checkbutton(page, variable=self.ask_in, text="ask before one joins"),
            "a guest runs Python on this computer with your rights",
        )

    # --- rows --------------------------------------------------------------------

    def _text(self, parent, width: int, height: int) -> tk.Text:
        return tk.Text(
            parent,
            width=width,
            height=height,
            wrap="none",
            undo=True,
            bg=self.theme["bg"],
            fg=self.theme["fg"],
            insertbackground=self.theme["fg"],
            selectbackground=self.theme["select"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=self.theme["scroll"],
            highlightcolor=self.theme["knob"],
            padx=6,
            pady=4,
        )

    def _option(self, option: Option, value) -> None:
        page = self.body
        label = f"{option.label} *" if option.at_start and self.on_restart else option.label
        if option.kind == "bool":
            variable = tk.BooleanVar(value=bool(value))
            self.fields[option.key] = variable
            self.row(label, ttk.Checkbutton(page, variable=variable, text=option.hint))
        elif option.kind == "folders":
            folders = FolderList(self, page, value)
            self.fields[option.key] = folders
            self.row(label, folders.frame, option.hint)
        elif option.kind == "roles":
            field = RoleList(self, page, value, option.choices)
            self.fields[option.key] = field
            self.row(label, field.frame, option.hint)
        elif option.kind == "choice":
            variable = tk.StringVar(value=str(value or option.default))
            self.fields[option.key] = variable
            box = self._combo(page, variable, option.choices, 36)
            self._choice_boxes[option.key] = box
            self.row(label, box, option.hint)
        elif option.kind == "pick":
            variable = tk.StringVar(value=str(value))
            self.fields[option.key] = variable
            box = self.frame()
            combo = ttk.Combobox(
                box, textvariable=variable, values=list(option.choices), width=36,
                font=(UI_FONT_FAMILY, UI_FONT_SIZE),
            )  # fmt: skip
            self._pick_boxes[option.key] = combo
            widget = self.line(
                combo,
                ttk.Button(box, text="list", style="Small.TButton", command=self.look_again),
            )
            self.row(label, widget, option.hint)
            if not option.choices and not self._looked:
                self._looked = True
                self.window.after_idle(self.look_again)
        elif option.kind == "code":
            field = CodeField(self._text(page, 44, 5), str(value))
            self.fields[option.key] = field
            self.row(label, field.text, option.hint)
            if option.at_start and self.on_restart is not None:
                field.text.bind("<KeyRelease>", lambda e: self._show_restart(), add=True)
        else:
            variable = tk.StringVar(value=str(value))
            self.fields[option.key] = variable
            if option.kind == "path":
                box = self.frame()
                widget = self.line(
                    ttk.Entry(box, textvariable=variable, width=36),
                    ttk.Button(
                        box,
                        text="open",
                        style="Small.TButton",
                        command=lambda: self.pick_path(variable),
                    ),
                )
            else:
                widget = ttk.Entry(page, textvariable=variable, width=36)
            self.row(label, widget, option.hint)
        if option.at_start and self.on_restart is not None:
            variable = self.fields[option.key]
            if isinstance(variable, tk.Variable):
                variable.trace_add("write", lambda *a: self._show_restart())

    def look_again(self) -> None:
        """Ask the backend for its audio devices; they come within seconds:
        the lists are filled as they come in."""
        if self.look is None or self.refresh_options is None:
            return
        self.look()
        self._fill_picks(PICK_WAIT_MS)

    def _fill_picks(self, left: int) -> None:
        try:
            fresh = {o.key: o for o in self.refresh_options()}
            filled = False
            for key, box in self._pick_boxes.items():
                if key in fresh:
                    box.configure(values=list(fresh[key].choices))
                    filled |= bool(fresh[key].choices)
            if not filled and left > 0:
                self.window.after(PICK_POLL_MS, self._fill_picks, left - PICK_POLL_MS)
        except tk.TclError:
            pass  # closed meanwhile

    def refresh(self) -> None:
        """Ask the runtime for its MIDI ports again; the answer comes a moment later."""
        if self.refresh_options is None:
            return
        self.refresh_options()

        def show() -> None:
            try:
                fresh = {o.key: o for o in self.refresh_options()}
                for key, field in self.fields.items():
                    if isinstance(field, RoleList) and key in fresh:
                        field.fill({}, fresh[key].choices)
                for key, box in self._choice_boxes.items():
                    if key in fresh:
                        box.configure(values=fresh[key].choices)
                self.fit_page()  # more MIDI inputs, more lines
            except tk.TclError:
                pass  # closed meanwhile

        self.window.after(REFRESH_MS, show)

    # --- values ------------------------------------------------------------------

    def live_values(self) -> dict:
        return {
            "console_side": self.console_side.get(),
            "osc_side": self.osc_side.get(),
            **{f"auto_hide_{edge}": var.get() for edge, var in self.auto_hide.items()},
        }

    def _at_start_values(self) -> dict:
        return {
            o.key: self.fields[o.key].get()
            for o in self.options
            if o.at_start and o.key in self.fields
        }

    def changed_at_start(self) -> bool:
        return self._at_start_values() != getattr(self, "_start_values", None)

    def _show_restart(self) -> None:
        if self.on_restart is not None and hasattr(self, "_start_values"):
            self.show_group("restart", self.changed_at_start())

    def _return(self, event) -> None:
        if not isinstance(event.widget, (tk.Text, tk.Listbox)):  # a new line, a list
            self.save()

    def pick_path(self, variable: tk.StringVar) -> None:
        current = Path(variable.get().strip() or Path.home()).expanduser()
        path = dialogs.open_file(self.window, current.parent if current.is_file() else current)
        if path:
            variable.set(path)

    def values(self) -> dict:
        values = cleaned(
            {
                "name": self.name.get(),
                "session_ask": self.ask_in.get(),
                "session_port": self.port.get(),
                "theme": self.theme_name.get(),
                "ui_size": self.ui_size.get(),
                "reopen_tabs": self.reopen_tabs.get(),
                "complete_after": self.complete_after.get(),
                "comment_stops": self.comment_stops.get(),
                "auto_pair": self.auto_pair.get(),
                "note_heights": self.note_heights.get(),
                "note_result": self.note_result.get(),
                "block_colours": self.block_colours.get(),
                "line_numbers": self.line_numbers.get(),
                "ruler": ruler(self.ruler.get()),
                "autofold": self.autofold.get(),
                "params_on_new_lines": self.params_lines.get(),
                "pv_order": next(k for k, v in ORDER_TEXT.items() if v == self.pv_order.get()),
                "launcher_mode": next(
                    k for k, v in PAD_TEXT.items() if v == self.launcher_mode.get()
                ),
                "device_colours": self.device_colours.get().strip(),
                "pad_idle": self.pad_idle.get(),
                "mixer_layout": next(
                    k for k, v in LAYOUT_TEXT.items() if v == self.mixer_layout.get()
                ),
                "mixer_step": next(k for k, v in STEP_TEXT.items() if v == self.mixer_step.get()),
                "launcher_step": next(
                    k for k, v in STEP_TEXT.items() if v == self.launcher_step.get()
                ),
                "player_layout": next(
                    k for k, v in LAYOUT_TEXT.items() if v == self.player_layout.get()
                ),
                "player_step": next(k for k, v in STEP_TEXT.items() if v == self.player_step.get()),
                "controls_layout": next(
                    k for k, v in LAYOUT_TEXT.items() if v == self.controls_layout.get()
                ),
                "controls_step": next(
                    k for k, v in STEP_TEXT.items() if v == self.controls_step.get()
                ),
                "launcher_follow": next(
                    k for k, v in FOLLOW_TEXT.items() if v == self.launcher_follow.get()
                ),
                "pv_fill": next(k for k, v in FILL_TEXT.items() if v == self.pv_fill.get()),
                "pv_exclude": self.pv_exclude.get(),
                "views_window": self.views_window.get(),
                "on_top": [key for key, var in self.on_top.items() if var.get()],
                "keep_runtime": self.keep_runtime.get(),
                "new_file_header": self.header.get("1.0", "end-1c"),
                "track_colours": self.colour_rules.get("1.0", "end-1c"),
                "record_folder": self.record_folder.get(),
                "record_format": self.record_format.get(),
                "record_fps": self.record_fps.get(),
                **self._loop_kept,
                **self.live_values(),
            }
        )
        if self.options:
            raw = {key: field.get() for key, field in self.fields.items()}
            values[self.backend_name] = option_values(self.options, raw)
        chosen = {group: not var.get() for group, var in self.panel_windows.items()}
        docked = docking.with_groups(self._docked_before, chosen)
        if docked != self._docked_before:
            values["docked"] = docked
        return values

    def _combo(self, parent, variable, values, width: int) -> ttk.Combobox:
        return ttk.Combobox(
            parent, textvariable=variable, values=list(values), state="readonly", width=width
        )

    def _record_folder(self) -> None:
        chosen = dialogs.open_directory(self.window, self.record_folder.get() or None, "Recordings")
        if chosen:
            self.record_folder.set(str(chosen))

    def save(self) -> None:
        values = self.values()
        self.close()
        self.on_save(values)

    def apply(self) -> None:
        """Save and use, the window stays open; cancel then keeps what was applied."""
        self.on_save(self.values())
        self._live_start = self.live_values()

    def restart(self) -> None:
        """Save, then start the runtime again."""
        self.save()
        if self.on_restart is not None:
            self.on_restart()

    def cancel(self) -> None:
        """Close without saving; what applied at once goes back."""
        if self.live_values() != self._live_start:
            self.on_live(self._live_start)
        self.close()


DEFAULT_PAPER, OWN_PICTURE, SLIDESHOW = "default", "own picture", "slideshow"
CAMERA_VIDEO = "camera / video"
PAPER_CHOICES = (
    DEFAULT_PAPER, *stage.WALLPAPERS, OWN_PICTURE, SLIDESHOW, CAMERA_VIDEO, stage.NO_IMAGE,
)  # fmt: skip


SPLIT_CHOICES = ("even", "25", "33", "40", "60", "67", "75")


def split_text(share: int) -> str:
    return str(share) if share else "even"


def split_value(text: str) -> int:
    """What is in a share field: "even", "33", "33 %"; anything else: even."""
    return stage.split_share(str(text).replace("%", "").strip() or 0)


def paper_choice(image: str) -> str:
    """What the wallpaper list shows for a Look.image."""
    if not image:
        return DEFAULT_PAPER
    if image == stage.NO_IMAGE:
        return stage.NO_IMAGE
    if image.startswith(stage.SLIDES):
        return SLIDESHOW
    if image == stage.CAMERA:
        return CAMERA_VIDEO
    name = image[len(stage.OURS) :] if image.startswith(stage.OURS) else ""
    return name if name in stage.WALLPAPERS else OWN_PICTURE


def paper_value(choice: str) -> str:
    """The Look.image for a choice in the list (not for an own picture)."""
    if choice == DEFAULT_PAPER:
        return ""
    if choice == stage.NO_IMAGE:
        return stage.NO_IMAGE
    if choice == CAMERA_VIDEO:
        return stage.CAMERA
    return stage.OURS + choice


IMAGE_HINT = {
    True: "any size, JPEG too",
    False: "PNG or GIF (more with Pillow)",
}
IMAGE_FILES = {True: "*.png *.jpg *.jpeg *.gif *.webp *.bmp", False: "*.png *.gif"}


CURRENT_TAB = "current tab"  # a code area that shows whatever tab is open


class ProjectionDialog(_Form):
    """How the projection looks: a saved look to pick on top, then five pages:
    layout, panels, background, camera / video and text. Every change shows at
    once in an open projection window and is saved; nothing to confirm."""

    def __init__(
        self,
        parent: tk.Misc,
        look: stage.Look,
        on_change: Callable[[stage.Look], None],
        theme: dict = DARK,
        tabs: Callable[[], list[str]] | None = None,
        presets: dict | None = None,
        save_presets: Callable[[dict], None] | None = None,
        theme_names: list[str] | None = None,
    ) -> None:
        super().__init__(parent, "Projection – JamCoder", theme)
        self.theme_names = list(theme_names or [])
        self.look_theme = tk.StringVar(value=look.theme)  # self.theme is the dialog's own
        self.on_change = on_change
        self.tabs = tabs or (lambda: [])  # names of the open tabs, for the code areas
        self._code_tabs = list(look.code_tabs)  # per code area; "" = the current tab
        self.presets = dict(presets) if isinstance(presets, dict) else {}  # name -> look
        self._save_presets = save_presets or (lambda presets: None)
        self._quiet = False  # while a preset fills in every field: one change at the end
        self.text = tk.StringVar(value=look.text)
        self.text_colour = tk.StringVar(value=look.text_colour)
        self.cycle_seconds = tk.StringVar(value=f"{look.cycle_seconds:g}")
        self.panels = tk.StringVar(value=stage.format_layout(look.panels))
        self.area_markdown = tk.StringVar(value=look.area_markdown)
        self._shape = look.panels  # the layout as it is set now
        self.area_image = tk.StringVar(value=look.area_image)
        self.panel_opacity = tk.IntVar(value=look.panel_opacity)
        self.panel_radius = tk.IntVar(value=look.panel_radius)
        self.panel_blur = tk.IntVar(value=look.panel_blur)
        self.panel_style = tk.StringVar(value=look.panel_style)
        self.image = tk.StringVar(value=look.image)
        self.opacity = tk.IntVar(value=look.opacity)
        self.image_dim = tk.IntVar(value=look.image_dim)
        self.notes = tk.BooleanVar(value=look.notes)
        self.cursor = tk.BooleanVar(value=look.cursor)
        self.follow_launch = tk.BooleanVar(value=look.follow_launch)
        self.follow_controls = tk.BooleanVar(value=look.follow_controls)
        self.clock = tk.BooleanVar(value=look.clock)
        self.note_colour = tk.StringVar(value=look.note_colour)
        self.font = tk.StringVar(value=look.font)
        self.font_size = tk.StringVar(value=str(look.font_size or ""))
        self.long_lines = tk.StringVar(value=look.long_lines)
        self._cameras = camera.devices()
        self.camera_device = tk.StringVar(value=self._device_name(look.camera_device))
        self.camera_rotate = tk.StringVar(value=str(look.camera_rotate))
        self.camera_mirror = tk.BooleanVar(value=look.camera_mirror)
        self.camera_fit = tk.StringVar(value=look.camera_fit)
        self.camera_zoom = tk.IntVar(value=look.camera_zoom)
        self.camera_tint = tk.StringVar(value=look.camera_tint)
        self.camera_dim = tk.IntVar(value=look.camera_dim)
        self.camera_fps = tk.StringVar(value=str(look.camera_fps))
        self.logo = tk.StringVar(value=look.logo)
        self.area_fit = tk.StringVar(value=look.area_fit)
        self.split_across = tk.StringVar(value=split_text(look.split_across))
        self.split_down = tk.StringVar(value=split_text(look.split_down))
        self.logo_size = tk.IntVar(value=look.logo_size)
        self.logo_front = tk.BooleanVar(value=look.logo_front)
        self.slide_bars = tk.IntVar(value=look.slide_bars)
        self.slide_fade = tk.StringVar(value=f"{look.slide_fade:g}")
        self.camera_video = tk.StringVar(value=look.camera_video)
        self.camera_loop = tk.BooleanVar(value=look.camera_loop)

        outer = self.body
        # first what is used most: a look saved before, all of it at once
        self.preset = tk.StringVar(value="")
        box = self.frame()
        self.preset_box = self._choice(box, self.preset, sorted(self.presets), width=20)
        self.preset_box.bind("<<ComboboxSelected>>", lambda e: self.load_preset(self.preset.get()))
        self.row(
            "saved look",
            self.line(
                self.preset_box,
                ttk.Button(box, text="save…", style="Small.TButton", command=self.ask_preset),
                ttk.Button(box, text="delete", style="Small.TButton", command=self.delete_preset),
            ),
            "pick one to load it · save keeps all pages under a name",
        )
        self.pages = ttk.Notebook(outer, style="Plain.TNotebook")  # tabs without a close button
        self.pages.grid(row=self._row, column=0, columnspan=2, sticky="nsew", pady=(10, 0))
        after = self._row + 1
        self._layout_page(self._page("layout"))
        self._panels_page(self._page("panels"))
        self._background_page(self._page("background"))
        self._camera_page(self._page("camera / video"))
        self._text_page(self._page("text"))
        self._show_choices()
        self.pages.bind("<<NotebookTabChanged>>", lambda e: self.fit_page(), add=True)
        self.fit_page()
        self.body, self._row = outer, after
        self.note("in the projection window: m code / picture · f or F11 full screen · + - size")
        variables = [
            self.text, self.text_colour, self.cycle_seconds,
            self.panels, self.area_markdown, self.area_image, self.panel_opacity,
            self.panel_radius, self.panel_blur, self.panel_style, self.image, self.opacity,
            self.image_dim, self.notes, self.clock, self.note_colour, self.font, self.font_size,
            self.long_lines, self.camera_device, self.camera_rotate, self.camera_mirror,
            self.camera_fit, self.camera_zoom, self.camera_tint, self.camera_dim, self.camera_fps,
            self.camera_video, self.camera_loop, self.slide_bars, self.slide_fade,
            self.logo, self.area_fit, self.logo_size, self.logo_front, self.cursor,
            self.split_across, self.split_down, self.look_theme,
        ]  # fmt: skip
        for variable in variables:
            variable.trace_add("write", lambda *args: self._changed())
        self.panels.trace_add("write", lambda *args: self._layout_typed())
        self.window.bind("<Escape>", lambda e: self.close())

    def _choice(self, parent, variable: tk.StringVar, values, width: int = 10) -> ttk.Combobox:
        return ttk.Combobox(
            parent, textvariable=variable, values=list(values), state="readonly", width=width
        )

    # --- pages -------------------------------------------------------------------

    def _layout_page(self, page) -> None:
        theme = self.theme
        top = self.frame()
        gallery = ttk.Frame(top, style="Panel.TFrame")
        gallery.pack(side="left", anchor="n")
        for i, (name, shape) in enumerate(stage.LAYOUT_PRESETS.items()):
            canvas = self._picture(gallery, shape, 48, 30, numbers=False)
            canvas.configure(cursor="hand2")
            canvas.bind("<Button-1>", lambda e, shape=shape: self._choose_shape(shape))
            canvas.grid(row=i // 4, column=i % 4, padx=(0, 6), pady=(0, 6))
            Tooltip(canvas, lambda name=name: name, theme, (UI_FONT_FAMILY, 9))
        # the layout as set, beside the gallery: one look from choice to result
        self._preview = tk.Frame(top, bg=theme["panel"])
        self._preview.pack(side="left", anchor="n", padx=(18, 0))
        self.row("layout", top, "click one · an empty area shows no panel")
        self._slots = ttk.Frame(page, style="Panel.TFrame")
        self._slots.grid(row=self._row, column=1, sticky="w", padx=(16, 0))
        self._row += 1
        self._slot_vars: list[tk.StringVar] = []
        self.note(
            "what each area shows, and from where · in a session everyone gets a code area",
            column=1,
        )
        with self.group("split_across"):
            self.row("first column", self._split_box(page, self.split_across), "% of the width")
        with self.group("split_down"):
            self.row("first row", self._split_box(page, self.split_down), "% of the height")
        self._show_shape()

    def _panels_page(self, page) -> None:
        """How the panels look over the wallpaper, and the window itself."""
        self.row(
            "style",
            self._choice(page, self.panel_style, stage.PANEL_STYLES),
            "dots: a dot pattern over the picture",
        )
        self.row(
            "opacity",
            self.percent_scale(self.panel_opacity, 0, 100),
            "how much the panels cover the wallpaper",
        )
        self.row("corners", self.percent_scale(self.panel_radius, 0, 60, unit="px"))
        blur = "frosted glass behind the panels" if pillow() is not None else "needs Pillow"
        self.row("blur", self.percent_scale(self.panel_blur, 0, 30, unit="px"), blur)
        self.row(
            "pictures",
            self._choice(page, self.area_fit, camera.FITS),
            "image areas · cover: fills the panel · contain: the whole picture"
            + ("" if pillow() is not None else " (cover needs Pillow)"),
        )
        self.row(
            "window",
            self.percent_scale(self.opacity, 20, 100),
            "opacity of the whole projection window; needs a compositor",
        )

    def _split_box(self, parent, variable: tk.StringVar) -> ttk.Combobox:
        """A share in per cent: picked or typed; "even" splits evenly."""
        variable.trace_add("write", lambda *a: self._draw_preview())
        return ttk.Combobox(parent, textvariable=variable, values=SPLIT_CHOICES, width=8)

    def _draw_preview(self) -> None:
        """The layout as set, its areas numbered, in the shares set."""
        if not hasattr(self, "_preview"):
            return
        for child in self._preview.winfo_children():
            child.destroy()
        splits = (split_value(self.split_across.get()), split_value(self.split_down.get()))
        self._picture(self._preview, self._shape, 220, 120, numbers=True, splits=splits).pack()

    def _picture(
        self, parent, shape, width: int, height: int, numbers: bool, splits=(0, 0)
    ) -> tk.Canvas:
        """A small drawing of a layout; with `numbers` each area is numbered."""
        theme = self.theme
        canvas = tk.Canvas(parent, width=width, height=height, bg=theme["bg"], highlightthickness=0)
        boxes = stage.layout_boxes(shape, width, height, *splits)
        for n, (kind, (x, y, w, h)) in enumerate(boxes, 1):
            empty = numbers and kind == "empty"
            canvas.create_rectangle(
                x, y, x + w, y + h, fill=theme["bg"] if empty else theme["scroll"],
                outline=theme["scroll"], dash=(2, 2) if empty else (),
            )  # fmt: skip
            if numbers:
                canvas.create_text(x + w / 2, y + h / 2, text=f"{n} {kind}",
                                   fill=theme["fg"], font=(FONT_FAMILY, 8))  # fmt: skip
        return canvas

    def _choose_shape(self, shape) -> None:
        """A layout from the gallery: what the areas showed goes along, in order."""
        kinds = [k for k in stage.leaves(self._shape) if k != "empty"]
        self.panels.set(stage.format_layout(stage.with_kinds(shape, kinds)))

    def _layout_typed(self) -> None:
        """The list changed (typed, picked, or set from the area choices)."""
        layout = stage.parse_layout(self.panels.get())
        if layout is not None and layout != self._shape:
            self._shape = layout
            self._show_shape()
        if hasattr(self, "paper"):
            self._show_choices()

    def _show_shape(self) -> None:
        """The layout drawn with its numbered areas; per area its kind and,
        beside it, where its content comes from."""
        for child in self._slots.winfo_children():
            child.destroy()
        self.code_tab_vars: list[tk.StringVar] = []
        self._draw_preview()
        across, down = stage.split_directions(self._shape)
        self.show_group("split_across", across)
        self.show_group("split_down", down)
        self._slot_vars = []
        code = 0  # code areas so far
        cameras = 0
        for n, kind in enumerate(stage.leaves(self._shape), 1):
            variable = tk.StringVar(value=kind)
            ttk.Label(self._slots, text=str(n), width=3).grid(row=n, column=0, sticky="w")
            self._choice(self._slots, variable, stage.AREA_KINDS).grid(
                row=n, column=1, sticky="w", pady=2
            )
            variable.trace_add("write", lambda *args: self._slot_chosen())
            self._slot_vars.append(variable)
            source = None
            if kind == "code":
                source = self._tab_choice(code)
                code += 1
            elif kind in ("markdown", "image"):
                source = self._file_choice(kind)
            elif kind == "camera":
                cameras += 1
                source = ttk.Label(
                    self._slots, style="Muted.TLabel", text=self._camera_note(cameras == 1)
                )
            if source is not None:
                source.grid(row=n, column=2, sticky="w", padx=(6, 0), pady=2)

    def _camera_note(self, first: bool) -> str:
        if not first:
            return "the camera shows in one area only"
        if self.image.get() == stage.CAMERA:
            return "is the wallpaper now (background page)"
        return "set on the camera / video page"

    def _file_choice(self, kind: str) -> ttk.Frame:
        """The file a markdown or image area shows (one for all areas of the kind)."""
        variable = self.area_markdown if kind == "markdown" else self.area_image
        box = ttk.Frame(self._slots, style="Panel.TFrame")
        entry = ttk.Entry(box, textvariable=variable, width=20)
        if kind == "markdown":
            command = lambda: self.pick_file(variable, "Markdown", "*.md *.txt")  # noqa: E731
            return self.line(
                entry, ttk.Button(box, text="open", style="Small.TButton", command=command)
            )
        Tooltip(
            entry, lambda: "a picture, or a folder: a slideshow", self.theme, (UI_FONT_FAMILY, 9)
        )
        return self.line(
            entry,
            ttk.Button(
                box, text="open", style="Small.TButton",
                command=lambda: self.pick_image(variable, "Area image"),
            ),
            ttk.Button(
                box, text="folder", style="Small.TButton",
                command=lambda: self._pick_folder(variable, "Slide folder"),
            ),
        )  # fmt: skip

    def _pick_folder(self, variable: tk.StringVar, title: str) -> None:
        given = variable.get().strip()
        folder = dialogs.open_directory(self.window, given if Path(given).is_dir() else None, title)
        if folder:
            variable.set(folder)

    def _tab_choice(self, index: int) -> ttk.Combobox:
        """Which tab a code area shows: the current one, or one by name."""
        while len(self._code_tabs) <= index:
            self._code_tabs.append("")
        variable = tk.StringVar(value=self._code_tabs[index] or CURRENT_TAB)
        box = self._choice(self._slots, variable, [CURRENT_TAB], width=16)
        box.configure(postcommand=lambda: box.configure(values=[CURRENT_TAB, *self.tabs()]))

        def chosen(*args) -> None:
            name = variable.get()
            self._code_tabs[index] = "" if name == CURRENT_TAB else name
            self._changed()

        variable.trace_add("write", chosen)
        self.code_tab_vars.append(variable)
        return box

    def _changed(self) -> None:
        if not self._quiet:
            self.on_change(self.look())

    # --- saved looks ---------------------------------------------------------------

    def save_preset(self, name: str) -> None:
        """Keep the look as it is now under `name` (again: replaced)."""
        name = name.strip()
        if not name:
            return
        self.presets[name] = self.look().as_dict()
        self._save_presets(dict(self.presets))
        self.preset_box.configure(values=sorted(self.presets))
        self.preset.set(name)

    def ask_preset(self) -> None:
        name = prompts.ask_text(
            self.window, "Save look", "name", self.theme, initial=self.preset.get(), ok="save"
        )
        if name:
            self.save_preset(name)

    def delete_preset(self) -> None:
        if self.presets.pop(self.preset.get(), None) is not None:
            self._save_presets(dict(self.presets))
            self.preset_box.configure(values=sorted(self.presets))
            self.preset.set("")

    def load_preset(self, name: str) -> None:
        """Every field from a saved look, then one change for the projection."""
        if name not in self.presets:
            return
        look = stage.look_from(self.presets[name])
        self._quiet = True
        try:
            for field, value in look.as_dict().items():
                variable = getattr(self, field, None)
                if field == "panels":
                    self._shape = look.panels
                    self.panels.set(stage.format_layout(look.panels))
                elif field == "camera_device":
                    self.camera_device.set(self._device_name(value))
                elif field == "font_size":
                    self.font_size.set(str(value or ""))
                elif field == "theme":
                    self.look_theme.set(value)
                elif isinstance(variable, tk.Variable):
                    variable.set(f"{value:g}" if isinstance(value, float) else value)
            self._code_tabs = list(look.code_tabs)
            self._show_shape()
        finally:
            self._quiet = False
        self.on_change(self.look())

    def _slot_chosen(self) -> None:
        kinds = [variable.get() for variable in self._slot_vars]
        self.panels.set(stage.format_layout(stage.with_kinds(self._shape, kinds)))

    def _text_page(self, page) -> None:
        families = sorted({f for f in tkfont.families(page) if not f.startswith("@")})
        self.row(
            "theme",
            self._choice(page, self.look_theme, ["", *self.theme_names], width=24),
            "empty: the editor's · Tools › Theme… makes one",
        )
        self.row(
            "font",
            ttk.Combobox(page, textvariable=self.font, values=["", *families], width=24),
            "empty: the editor's",
        )
        self.row(
            "size (px)",
            ttk.Spinbox(page, textvariable=self.font_size, from_=0, to=400, increment=2, width=6),
            "empty: fits the lines (+ -) · also log and OSC",
        )
        self.row(
            "long lines",
            self._choice(page, self.long_lines, stage.LONG_LINES),
            "shrink: smaller until it fits · cut: at the edge · fold: on in the next row",
        )
        self.row(
            "colours",
            self._choice(page, self.text, stage.TEXT_MODES),
            "syntax: as in the editor · mono: one colour · cycle: round the colour wheel",
        )
        with self.group("mono"):
            box = self.frame()
            self.row(
                "colour",
                self.line(
                    ttk.Entry(box, textvariable=self.text_colour, width=10),
                    ttk.Button(box, text="pick", style="Small.TButton", command=self.pick_colour),
                ),
                "empty: the theme's",
            )
        with self.group("cycle"):
            self.row(
                "once round",
                ttk.Entry(page, textvariable=self.cycle_seconds, width=6),
                "seconds",
            )
        self.row("notes", ttk.Checkbutton(page, variable=self.notes, text="light up"))
        self.row("cursor", ttk.Checkbutton(page, variable=self.cursor, text="its line and caret"))
        box = self.frame()
        self.row(
            "follows",
            self.line(
                ttk.Checkbutton(box, variable=self.follow_launch, text="pads"),
                ttk.Checkbutton(box, variable=self.follow_controls, text="controls"),
            ),
            "the block a pad starts, the line a control moves; till the editor moves",
        )
        box = self.frame()
        self.row(
            "note colour",
            self.line(
                ttk.Entry(box, textvariable=self.note_colour, width=10),
                ttk.Button(
                    box, text="pick", style="Small.TButton",
                    command=lambda: self.pick_into(self.note_colour),
                ),
            ),
            "empty: the theme's",
        )  # fmt: skip
        self.row("clock", ttk.Checkbutton(page, variable=self.clock, text="tempo and bar"))
        self.text.trace_add("write", lambda *a: self._show_choices())

    def _background_page(self, page) -> None:
        image = self.image.get()
        self.paper = tk.StringVar(value=paper_choice(image))
        self.own_path = tk.StringVar(value=image if paper_choice(image) == OWN_PICTURE else "")
        folder = image[len(stage.SLIDES) :] if image.startswith(stage.SLIDES) else ""
        self.slide_folder = tk.StringVar(value=folder)
        papers = self._choice(page, self.paper, PAPER_CHOICES, width=16)
        papers.bind("<<ComboboxSelected>>", lambda e: self._paper_chosen())
        self.row("wallpaper", papers, "default: pressed, on dark themes")
        self.row(
            "logo",
            self._choice(page, self.logo, stage.LOGO_CORNERS, width=12),
            "name and mark · behind the panels on pressed and edge",
        )
        self.row(
            "logo size", self.percent_scale(self.logo_size, *stage.LOGO_SIZES), "of the height"
        )
        self.row(
            "logo in front",
            ttk.Checkbutton(page, variable=self.logo_front, text="over everything"),
            "on every background",
        )
        with self.group("own"):
            box = self.frame()
            self.row(
                "picture",
                self.line(
                    ttk.Entry(box, textvariable=self.own_path, width=26),
                    ttk.Button(
                        box, text="open", style="Small.TButton",
                        command=lambda: self.pick_image(self.own_path, "Background image"),
                    ),
                ),
                IMAGE_HINT[pillow() is not None],
            )  # fmt: skip
        with self.group("slides"):
            box = self.frame()
            self.row(
                "folder",
                self.line(
                    ttk.Entry(box, textvariable=self.slide_folder, width=26),
                    ttk.Button(box, text="open", style="Small.TButton", command=self._pick_slides),
                ),
                "its pictures in turn, by name",
            )
        with self.group("timing"):
            self.heading("slideshows")
            self.row(
                "change every",
                ttk.Spinbox(
                    page, textvariable=self.slide_bars, from_=1, to=64, increment=1, width=5
                ),
                "bars",
            )
            self.row(
                "fade",
                ttk.Spinbox(
                    page, textvariable=self.slide_fade, from_=0, to=16, increment=0.5, width=5
                ),
                "beats · 0: a cut" + ("" if pillow() is not None else " (fades need Pillow)"),
            )
            self.note("for the wallpaper and for a folder in an image area", column=1)
        with self.group("camera"):
            self.note("camera or video file: set on the camera / video page", column=1)
        with self.group("dim"):
            self.row(
                "dim",
                self.percent_scale(self.image_dim, 0, 95),
                "towards the background colour, so the code stays readable",
            )
        self.own_path.trace_add("write", lambda *a: self._own_typed())
        self.slide_folder.trace_add("write", lambda *a: self._slides_typed())
        self.image.trace_add("write", lambda *a: self._image_changed())

    def _camera_page(self, page) -> None:
        if camera.opencv() is None:
            self.note("needs OpenCV: install JamCoder again, or pip install opencv-python-headless")
        self.note("shown as the wallpaper (background page) or in a camera area (layout page)")
        self.heading("source")
        self.row(
            "camera",
            self._choice(page, self.camera_device, [self._device_name(i) for i, _ in self._cameras]
                         or [self._device_name(0)], width=28),
        )  # fmt: skip
        box = self.frame()
        self.row(
            "video file",
            self.line(
                ttk.Entry(box, textvariable=self.camera_video, width=26),
                ttk.Button(
                    box, text="open", style="Small.TButton",
                    command=lambda: self.pick_file(
                        self.camera_video, "Video", camera.VIDEO_FILES
                    ),
                ),
                ttk.Button(
                    box, text="none", style="Small.TButton",
                    command=lambda: self.camera_video.set(""),
                ),
            ),
            "instead of the camera · no sound",
        )  # fmt: skip
        with self.group("video"):
            self.row(
                "loop",
                ttk.Checkbutton(page, variable=self.camera_loop, text="again from the start"),
                "else its last picture stays",
            )
        self.heading("picture")
        self.row(
            "turn",
            self._choice(page, self.camera_rotate, camera.ROTATIONS, width=5),
            "degrees clockwise",
        )
        self.row("mirror", ttk.Checkbutton(page, variable=self.camera_mirror, text="left ↔ right"))
        self.row(
            "fit",
            self._choice(page, self.camera_fit, camera.FITS),
            "cover: fills the place (a panel to its round corners) · contain: the whole picture",
        )
        self.row("zoom", self.percent_scale(self.camera_zoom, camera.ZOOM_MIN, camera.ZOOM_MAX))
        box = self.frame()
        self.row(
            "tint",
            self.line(
                ttk.Entry(box, textvariable=self.camera_tint, width=10),
                ttk.Button(
                    box, text="pick", style="Small.TButton",
                    command=lambda: self.pick_into(self.camera_tint),
                ),
                ttk.Button(
                    box, text="none", style="Small.TButton",
                    command=lambda: self.camera_tint.set(""),
                ),
            ),
            "in shades of one colour",
        )  # fmt: skip
        self.row("dim", self.percent_scale(self.camera_dim, 0, 95), "so text on it stays readable")
        self.row(
            "pictures/s",
            ttk.Spinbox(
                page, textvariable=self.camera_fps, from_=camera.FPS_MIN, to=camera.FPS_MAX,
                increment=1, width=5,
            ),
            "at most · fewer spare the CPU",
        )  # fmt: skip
        self.camera_video.trace_add("write", lambda *a: self._show_choices())
        self.area_image.trace_add("write", lambda *a: self._show_choices())

    def _show_choices(self) -> None:
        """Only the fields that the choices made so far use."""
        choice = self.paper.get()
        self.show_group("own", choice == OWN_PICTURE)
        self.show_group("slides", choice == SLIDESHOW)
        folder_area = (
            "image" in stage.leaves(self._shape)
            and Path(self.area_image.get().strip() or "/nonexistent").is_dir()
        )
        self.show_group("timing", choice == SLIDESHOW or folder_area)
        self.show_group("camera", choice == CAMERA_VIDEO)
        self.show_group("dim", choice != stage.NO_IMAGE)
        self.show_group("mono", self.text.get() == "mono")
        self.show_group("cycle", self.text.get() == "cycle")
        self.show_group("video", bool(self.camera_video.get().strip()))

    # --- the wallpaper's source -------------------------------------------------------

    def _image_changed(self) -> None:
        """Look.image set (a choice, a saved look): the list and fields follow."""
        image = self.image.get()
        choice = paper_choice(image)
        if self.paper.get() != choice:
            self.paper.set(choice)
        if choice == OWN_PICTURE and self.own_path.get() != image:
            self.own_path.set(image)
        if choice == SLIDESHOW and self.slide_folder.get() != image[len(stage.SLIDES) :]:
            self.slide_folder.set(image[len(stage.SLIDES) :])
        self._show_choices()
        if hasattr(self, "_slots"):
            self._show_shape()  # the camera area's note

    def _own_typed(self) -> None:
        path = self.own_path.get().strip()
        if path and path != self.image.get():
            self.image.set(path)

    def _slides_typed(self) -> None:
        folder = self.slide_folder.get().strip()
        if folder and stage.SLIDES + folder != self.image.get():
            self.image.set(stage.SLIDES + folder)

    def _pick_slides(self) -> None:
        folder = dialogs.open_directory(
            self.window, self.slide_folder.get().strip() or None, "Slide folder"
        )
        if folder:
            self.slide_folder.set(folder)

    def _paper_chosen(self) -> None:
        choice = self.paper.get()
        if choice == OWN_PICTURE:
            if not self.own_path.get().strip():
                self.pick_image(self.own_path, "Background image")
            if self.own_path.get().strip():
                self.image.set(self.own_path.get().strip())
        elif choice == SLIDESHOW:
            if not self.slide_folder.get().strip():
                self._pick_slides()
            if self.slide_folder.get().strip():
                self.image.set(stage.SLIDES + self.slide_folder.get().strip())
        else:
            self.image.set(paper_value(choice))
        self.paper.set(paper_choice(self.image.get()))  # back, if nothing was picked
        self._show_choices()

    def _device_name(self, index: int) -> str:
        names = dict(self._cameras)
        return f"{index + 1}: {names.get(index, 'camera')}"

    @staticmethod
    def _device_index(text: str) -> int:
        try:
            return max(0, int(text.split(":", 1)[0]) - 1)
        except ValueError:
            return 0

    def percent_scale(self, variable: tk.IntVar, low: int, high: int, unit: str = "%") -> ttk.Frame:
        """A slider with its value beside it, in per cent or another `unit`."""
        box = self.frame()
        shown = ttk.Label(box, width=5)

        def show(*args) -> None:
            try:
                shown.configure(text=f"{variable.get()} {unit}")
            except tk.TclError:
                pass

        scale = ttk.Scale(
            box, from_=low, to=high, orient=tk.HORIZONTAL, length=200, variable=variable
        )
        variable.trace_add("write", show)
        show()
        return self.line(scale, shown)

    @staticmethod
    def _number(variable: tk.Variable, default):
        try:
            return variable.get()
        except tk.TclError:  # an empty or half-typed field
            return default

    def look(self) -> stage.Look:
        return stage.look_from(
            {
                "text": self.text.get(),
                "text_colour": self.text_colour.get().strip(),
                "cycle_seconds": self.cycle_seconds.get(),
                "panels": stage.parse_layout(self.panels.get()) or self._shape,
                "code_tabs": self._code_tabs,
                "area_markdown": self.area_markdown.get().strip(),
                "area_image": self.area_image.get().strip(),
                "panel_opacity": self._number(self.panel_opacity, 60),
                "panel_radius": self._number(self.panel_radius, 18),
                "panel_blur": self._number(self.panel_blur, 0),
                "panel_style": self.panel_style.get(),
                "image": self.image.get().strip(),
                "opacity": self._number(self.opacity, 100),
                "image_dim": self._number(self.image_dim, 0),
                "notes": self.notes.get(),
                "cursor": self.cursor.get(),
                "follow_launch": self.follow_launch.get(),
                "follow_controls": self.follow_controls.get(),
                "clock": self.clock.get(),
                "note_colour": self.note_colour.get().strip(),
                "theme": self.look_theme.get(),
                "font": self.font.get().strip(),
                "font_size": self.font_size.get().strip() or 0,
                "long_lines": self.long_lines.get(),
                "camera_device": self._device_index(self.camera_device.get()),
                "camera_rotate": self.camera_rotate.get(),
                "camera_mirror": self.camera_mirror.get(),
                "camera_fit": self.camera_fit.get(),
                "camera_zoom": self._number(self.camera_zoom, 100),
                "camera_tint": self.camera_tint.get().strip(),
                "camera_dim": self._number(self.camera_dim, 0),
                "camera_fps": self.camera_fps.get().strip() or camera.FPS_DEFAULT,
                "camera_video": self.camera_video.get().strip(),
                "logo": self.logo.get(),
                "area_fit": self.area_fit.get(),
                "split_across": split_value(self.split_across.get()),
                "split_down": split_value(self.split_down.get()),
                "logo_size": self.logo_size.get(),
                "logo_front": self.logo_front.get(),
                "slide_bars": self._number(self.slide_bars, 4),
                "slide_fade": self.slide_fade.get().strip() or 0,
                "camera_loop": self.camera_loop.get(),
            }
        )

    def pick_into(self, variable: tk.StringVar) -> None:
        colour = dialogs.colour(self.window, variable.get().strip())
        if colour:
            variable.set(colour)

    def pick_colour(self) -> None:
        colour = dialogs.colour(self.window, self.text_colour.get().strip())
        if colour:
            self.text_colour.set(colour)
            if self.text.get() == "syntax":
                self.text.set("mono")

    def pick_file(self, variable: tk.StringVar, title: str, pattern: str) -> None:
        given = variable.get().strip()
        current = Path(given).expanduser()
        path = dialogs.open_file(
            self.window,
            current.parent if given and current.parent.is_dir() else Path.home(),
            [(title, pattern), ("All files", "*")],
            title,
        )
        if path:
            variable.set(path)

    def pick_image(
        self, variable: tk.StringVar | None = None, title: str = "Background image"
    ) -> None:
        variable = variable or self.image
        given = variable.get().strip()
        current = Path(given).expanduser()
        path = dialogs.open_file(
            self.window,
            current.parent if given and current.parent.is_dir() else Path.home(),
            [("Images", IMAGE_FILES[pillow() is not None]), ("All files", "*")],
            title,
        )
        if path:
            variable.set(path)
