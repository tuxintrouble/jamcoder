"""Settings windows (Settings > Settings…, Settings > Projection settings…). Thin Tk
layer: they show the values and hand them back; the app applies and saves."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from . import camera, capture, dialogs, glow, panels, prompts, stage
from .backends.base import Option, option_values
from .controller_panel import Tooltip
from .language import AUTO_CHARS, AUTO_CHOICES
from .projection import pillow
from .session import DEFAULT_PORT
from .theme import DARK, FONT_FAMILY, UI_FONT_SIZE

DEFAULTS = {
    "name": "",
    "session_token": True,
    "session_port": DEFAULT_PORT,
    "complete_after": AUTO_CHARS,
    "comment_stops": True,
    "new_file_header": "",
    "record_folder": "",
    "record_format": "flac",
    "record_fps": capture.DEFAULT_FPS,
}


SCREEN_MARGIN = 120  # pixels kept free above and below a tall form (panels, title bar)


def cleaned(values: dict) -> dict:
    """What the dialog's fields mean; a bad port falls back to the default."""
    try:
        port = int(str(values.get("session_port")).strip())
        port = port if 1 <= port <= 65535 else DEFAULT_PORT
    except ValueError:
        port = DEFAULT_PORT
    return {
        "name": str(values.get("name") or "").strip()[:24],
        "session_token": bool(values.get("session_token")),
        "session_port": port,
        "theme": str(values.get("theme") or ""),
        "console_side": panels.console_side(values.get("console_side")),
        "complete_after": complete_after(values.get("complete_after")),
        "comment_stops": bool(values.get("comment_stops", True)),
        "new_file_header": str(values.get("new_file_header") or "").rstrip(),
        "record_folder": str(values.get("record_folder") or "").strip(),
        "record_format": fmt
        if (fmt := values.get("record_format")) in capture.FORMATS
        else DEFAULTS["record_format"],
        "record_fps": record_fps(values.get("record_fps")),
    }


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


def folder_lines(text: str) -> list[str]:
    """One folder a line; empty lines and repeats are dropped."""
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line and line not in out:
            out.append(line)
    return out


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

    def heading(self, text: str) -> None:
        top = 0 if self._row == 0 else 14
        ttk.Label(self.body, text=text, style="Heading.TLabel").grid(
            row=self._row, column=0, columnspan=2, sticky="w", pady=(top, 4)
        )
        self._row += 1

    def row(self, label: str, widget: tk.Widget, hint: str = "") -> None:
        ttk.Label(self.body, text=label).grid(row=self._row, column=0, sticky="nw", pady=5)
        widget.grid(row=self._row, column=1, sticky="w", padx=(16, 0), pady=3)
        self._row += 1
        if hint:
            self.note(hint, column=1)

    def note(self, text: str, column: int = 0) -> None:
        ttk.Label(self.body, text=text, style="Muted.TLabel").grid(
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
        for index, (text, command) in reversed(list(enumerate(pairs))):
            style = "Accent.TButton" if index == 0 else "TButton"
            button = ttk.Button(self._bar, text=text, command=command, style=style)
            button.pack(side=tk.RIGHT, padx=(8, 0), pady=(10, 0))

    def close(self) -> None:
        self.window.destroy()


class SettingsDialog(_Form):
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
    ) -> None:
        super().__init__(parent, "Settings – JamCoder", theme)
        self.on_save = on_save
        self.backend_name, self.options = backend_name, list(options or [])
        window = self.body  # the parent of every row's widgets
        current = {**DEFAULTS, **settings}
        self.name = tk.StringVar(value=str(current.get("name") or default_name))
        self.token = tk.BooleanVar(value=bool(current["session_token"]))
        self.port = tk.StringVar(value=str(current["session_port"]))
        self.theme_name = tk.StringVar(value=str(current.get("theme") or themes[0]))
        self.console_side = tk.StringVar(value=panels.console_side(current.get("console_side")))
        after = complete_after(current.get("complete_after"))
        self.complete_after = tk.StringVar(value=str(after) if after else "off")
        self.comment_stops = tk.BooleanVar(value=bool(current["comment_stops"]))
        self.record_folder = tk.StringVar(value=str(current["record_folder"]))
        self.record_format = tk.StringVar(value=str(current["record_format"]))
        self.record_fps = tk.StringVar(value=str(current["record_fps"]))

        self.heading("session")
        first = ttk.Entry(window, textvariable=self.name, width=24)
        self.row("name", first)
        self.row("port", ttk.Entry(window, textvariable=self.port, width=8))
        self.row(
            "token",
            ttk.Checkbutton(window, variable=self.token, text="ask for a token"),
            "without a token anyone in the network can join and run code",
        )
        self.heading("look")
        self.row(
            "theme",
            ttk.Combobox(
                window, textvariable=self.theme_name, values=themes, state="readonly", width=14
            ),
        )
        self.row(
            "console",
            ttk.Combobox(
                window,
                textvariable=self.console_side,
                values=list(panels.SIDES),
                state="readonly",
                width=14,
            ),
        )
        self.heading("editor")
        self.row(
            "complete after",
            ttk.Combobox(
                window,
                textvariable=self.complete_after,
                values=list(AUTO_CHOICES),
                state="readonly",
                width=6,
            ),
            "letters typed before the list opens by itself (Ctrl+Space always)",
        )
        self.row(
            "comment out",
            ttk.Checkbutton(window, variable=self.comment_stops, text="stops the players"),
            "Ctrl+/ on lines that play; off: only the text changes",
        )
        self.header = tk.Text(
            window,
            width=44,
            height=4,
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
        self.header.insert("1.0", str(current["new_file_header"]))
        self.row("new file", self.header, "starts every new file; {date} {time} {name} {title}")
        self.heading("recording")
        box = self.frame()
        self.row(
            "folder",
            self.line(
                ttk.Entry(box, textvariable=self.record_folder, width=30),
                ttk.Button(box, text="choose", style="Small.TButton", command=self._record_folder),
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
        self.fields: dict[str, tk.Variable | tk.Text] = {}
        if self.options:
            self.heading(backend_name)
            stored = option_values(self.options, settings.get(backend_name))
            for option in self.options:
                self._option(option, stored[option.key])
            self.note("path, arguments and SuperCollider apply at the next start")
        self.buttons(("save", self.save), ("cancel", self.close))
        self.window.bind("<Return>", self._return)
        self.window.bind("<Escape>", lambda e: self.close())
        first.focus_set()

    def _option(self, option: Option, value) -> None:
        window = self.body  # the parent of every row's widgets
        if option.kind == "bool":
            variable = tk.BooleanVar(value=bool(value))
            self.fields[option.key] = variable
            self.row(option.label, ttk.Checkbutton(window, variable=variable, text=option.hint))
        elif option.kind == "folders":
            box = self.frame()
            text = tk.Text(
                box,
                width=44,
                height=3,
                wrap="none",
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
            text.insert("1.0", "\n".join(value))
            self.fields[option.key] = text
            add = ttk.Button(
                box, text="add", style="Small.TButton", command=lambda: self.add_folder(text)
            )
            text.pack(side=tk.LEFT)
            add.pack(side=tk.LEFT, padx=(6, 0), anchor="n")
            self.row(option.label, box, option.hint)
        else:
            variable = tk.StringVar(value=str(value))
            self.fields[option.key] = variable
            if option.kind == "choice":
                widget = ttk.Combobox(
                    window, textvariable=variable, values=["", *option.choices], width=34
                )
            elif option.kind == "path":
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
                widget = ttk.Entry(window, textvariable=variable, width=36)
            self.row(option.label, widget, option.hint)

    def _return(self, event) -> None:
        if not isinstance(event.widget, tk.Text):  # Return in the folder list is a new line
            self.save()

    def pick_path(self, variable: tk.StringVar) -> None:
        current = Path(variable.get().strip() or Path.home()).expanduser()
        path = dialogs.open_file(self.window, current.parent if current.is_file() else current)
        if path:
            variable.set(path)

    def add_folder(self, text: tk.Text) -> None:
        path = dialogs.open_directory(self.window, Path.home(), "Sample folder")
        if path:
            lines = folder_lines(text.get("1.0", "end") + "\n" + path)
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(lines))

    def values(self) -> dict:
        values = cleaned(
            {
                "name": self.name.get(),
                "session_token": self.token.get(),
                "session_port": self.port.get(),
                "theme": self.theme_name.get(),
                "console_side": self.console_side.get(),
                "complete_after": self.complete_after.get(),
                "comment_stops": self.comment_stops.get(),
                "new_file_header": self.header.get("1.0", "end-1c"),
                "record_folder": self.record_folder.get(),
                "record_format": self.record_format.get(),
                "record_fps": self.record_fps.get(),
            }
        )
        if self.options:
            raw = {
                key: folder_lines(field.get("1.0", "end"))
                if isinstance(field, tk.Text)
                else field.get()
                for key, field in self.fields.items()
            }
            values[self.backend_name] = option_values(self.options, raw)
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


IMAGE_HINT = {True: "any size, JPEG too", False: "PNG or GIF (more with Pillow)"}
IMAGE_FILES = {True: "*.png *.jpg *.jpeg *.gif *.webp *.bmp", False: "*.png *.gif"}


CURRENT_TAB = "current tab"  # a code area that shows whatever tab is open


class ProjectionDialog(_Form):
    """How the projection looks, on four pages: layout, text, background and
    visuals. Every change shows at once in an open projection window and is
    saved; there is nothing to confirm."""

    def __init__(
        self,
        parent: tk.Misc,
        look: stage.Look,
        on_change: Callable[[stage.Look], None],
        theme: dict = DARK,
        tabs: Callable[[], list[str]] | None = None,
        presets: dict | None = None,
        save_presets: Callable[[dict], None] | None = None,
    ) -> None:
        super().__init__(parent, "Projection – JamCoder", theme)
        self.on_change = on_change
        self.tabs = tabs or (lambda: [])  # names of the open tabs, for the code areas
        self._code_tabs = list(look.code_tabs)  # per code area; "" = the current tab
        self.presets = dict(presets) if isinstance(presets, dict) else {}  # name -> look
        self._save_presets = save_presets or (lambda presets: None)
        self._quiet = False  # while a preset fills in every field: one change at the end
        self.text = tk.StringVar(value=look.text)
        self.text_colour = tk.StringVar(value=look.text_colour)
        self.cycle_seconds = tk.StringVar(value=f"{look.cycle_seconds:g}")
        self.visuals = tk.StringVar(value=look.visuals)
        self.figure = tk.StringVar(value=look.figure)
        self.band_seconds = tk.StringVar(value=f"{look.band_seconds:g}")
        self.band_colour = tk.StringVar(value=look.band_colour)
        self.band_glow = tk.IntVar(value=look.band_glow)
        self.band_opacity = tk.IntVar(value=look.band_opacity)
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
        self.clock = tk.BooleanVar(value=look.clock)
        self.note_colour = tk.StringVar(value=look.note_colour)
        self.font = tk.StringVar(value=look.font)
        self.font_size = tk.StringVar(value=str(look.font_size or ""))
        self.camera = tk.StringVar(value=look.camera)
        self._cameras = camera.devices()
        self.camera_device = tk.StringVar(value=self._device_name(look.camera_device))
        self.camera_rotate = tk.StringVar(value=str(look.camera_rotate))
        self.camera_mirror = tk.BooleanVar(value=look.camera_mirror)
        self.camera_fit = tk.StringVar(value=look.camera_fit)
        self.camera_zoom = tk.IntVar(value=look.camera_zoom)
        self.camera_tint = tk.StringVar(value=look.camera_tint)
        self.camera_dim = tk.IntVar(value=look.camera_dim)
        self.camera_fps = tk.StringVar(value=str(look.camera_fps))

        outer = self.body
        self.pages = ttk.Notebook(outer, style="Plain.TNotebook")  # tabs without a close button
        self.pages.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self._layout_page(self._page("layout"))
        self._text_page(self._page("text"))
        self._background_page(self._page("background"))
        self._visuals_page(self._page("visuals"))
        self._camera_page(self._page("camera"))
        self.body, self._row = outer, 1
        self.note("in the projection window: m mode · f or F11 fullscreen · + - size")
        self.preset = tk.StringVar(value="")
        box = self.frame()
        self.preset_box = self._choice(box, self.preset, sorted(self.presets), width=20)
        self.preset_box.bind("<<ComboboxSelected>>", lambda e: self.load_preset(self.preset.get()))
        self.row(
            "saved looks",
            self.line(
                self.preset_box,
                ttk.Button(box, text="save…", style="Small.TButton", command=self.ask_preset),
                ttk.Button(box, text="delete", style="Small.TButton", command=self.delete_preset),
            ),
            "pick one to load it; save keeps everything above under a name",
        )
        variables = [
            self.text, self.text_colour, self.cycle_seconds, self.visuals, self.figure,
            self.band_seconds, self.band_colour, self.band_glow, self.band_opacity,
            self.panels, self.area_markdown, self.area_image, self.panel_opacity,
            self.panel_radius, self.panel_blur, self.panel_style, self.image, self.opacity,
            self.image_dim, self.notes, self.clock, self.note_colour, self.font, self.font_size,
            self.camera, self.camera_device, self.camera_rotate, self.camera_mirror,
            self.camera_fit, self.camera_zoom, self.camera_tint, self.camera_dim, self.camera_fps,
        ]  # fmt: skip
        for variable in variables:
            variable.trace_add("write", lambda *args: self._changed())
        self.panels.trace_add("write", lambda *args: self._layout_typed())
        self.window.bind("<Escape>", lambda e: self.close())

    def _page(self, name: str) -> ttk.Frame:
        """A page of the dialog; the rows that follow go onto it."""
        page = ttk.Frame(self.pages, style="Panel.TFrame", padding=(6, 12, 6, 6))
        self.pages.add(page, text=name)
        self.body, self._row = page, 0
        return page

    def _choice(self, parent, variable: tk.StringVar, values, width: int = 10) -> ttk.Combobox:
        return ttk.Combobox(
            parent, textvariable=variable, values=list(values), state="readonly", width=width
        )

    # --- pages -------------------------------------------------------------------

    def _layout_page(self, page) -> None:
        theme = self.theme
        gallery = self.frame()
        for i, (name, shape) in enumerate(stage.LAYOUT_PRESETS.items()):
            canvas = self._picture(gallery, shape, 64, 40, numbers=False)
            canvas.configure(cursor="hand2")
            canvas.bind("<Button-1>", lambda e, shape=shape: self._choose_shape(shape))
            canvas.grid(row=i // 4, column=i % 4, padx=(0, 8), pady=(0, 8))
            Tooltip(canvas, lambda name=name: name, theme, (FONT_FAMILY, 9))
        self.row("layout", gallery, "click one; an empty area shows no panel")
        self._preview = tk.Frame(page, bg=theme["panel"])
        self._preview.grid(row=self._row, column=1, sticky="w", padx=(16, 0), pady=(4, 4))
        self._row += 1
        self._slots = ttk.Frame(page, style="Panel.TFrame")
        self._slots.grid(row=self._row, column=1, sticky="w", padx=(16, 0))
        self._row += 1
        self._slot_vars: list[tk.StringVar] = []
        self.panels_entry = tk.Entry(
            page,
            textvariable=self.panels,
            width=34,
            bg=theme["bg"],
            fg=theme["fg"],
            insertbackground=theme["fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme["scroll"],
            highlightcolor=theme["knob"],
        )
        self.row(
            "as a list",
            self.panels_entry,
            "a list: side by side; a list in it: stacked — [[code, log], osc]",
        )
        box = self.frame()
        self.row(
            "markdown",
            self.line(
                ttk.Entry(box, textvariable=self.area_markdown, width=24),
                ttk.Button(
                    box, text="open", style="Small.TButton",
                    command=lambda: self.pick_file(self.area_markdown, "Markdown", "*.md *.txt"),
                ),
            ),
            "the file a \"markdown\" area shows (headings, lists, pictures)",
        )  # fmt: skip
        box = self.frame()
        self.row(
            "image",
            self.line(
                ttk.Entry(box, textvariable=self.area_image, width=24),
                ttk.Button(
                    box, text="open", style="Small.TButton",
                    command=lambda: self.pick_image(self.area_image, "Area image"),
                ),
            ),
            "the picture an \"image\" area shows",
        )  # fmt: skip
        self.note("a code area shows the current tab or one you choose", column=0)
        self.note("in a session everyone gets a code area of their own", column=0)
        self._show_shape()

    def _picture(self, parent, shape, width: int, height: int, numbers: bool) -> tk.Canvas:
        """A small drawing of a layout; with `numbers` each area is numbered."""
        theme = self.theme
        canvas = tk.Canvas(parent, width=width, height=height, bg=theme["bg"], highlightthickness=0)
        for n, (kind, (x, y, w, h)) in enumerate(stage.layout_boxes(shape, width, height), 1):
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
        self.panels_entry.configure(highlightbackground=self.theme["scroll" if layout else "error"])
        if layout is not None and layout != self._shape:
            self._shape = layout
            self._show_shape()

    def _show_shape(self) -> None:
        """The layout drawn with its numbered areas, and a choice per area."""
        for child in [*self._preview.winfo_children(), *self._slots.winfo_children()]:
            child.destroy()
        self.code_tab_vars: list[tk.StringVar] = []
        self._picture(self._preview, self._shape, 220, 120, numbers=True).pack()
        self._slot_vars = []
        code = 0  # code areas so far
        for n, kind in enumerate(stage.leaves(self._shape), 1):
            variable = tk.StringVar(value=kind)
            ttk.Label(self._slots, text=str(n), width=3).grid(row=n, column=0, sticky="w")
            self._choice(self._slots, variable, stage.AREA_KINDS).grid(
                row=n, column=1, sticky="w", pady=2
            )
            variable.trace_add("write", lambda *args: self._slot_chosen())
            self._slot_vars.append(variable)
            if kind == "code":
                self._tab_choice(code).grid(row=n, column=2, sticky="w", padx=(6, 0), pady=2)
                code += 1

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
            "font",
            ttk.Combobox(page, textvariable=self.font, values=["", *families], width=24),
            "empty: the editor's",
        )
        self.row(
            "size (px)",
            ttk.Spinbox(page, textvariable=self.font_size, from_=0, to=400, increment=2, width=6),
            "empty: fits the lines (+ -)",
        )
        self.row("colours", self._choice(page, self.text, stage.TEXT_MODES))
        box = self.frame()
        self.row(
            "colour",
            self.line(
                ttk.Entry(box, textvariable=self.text_colour, width=10),
                ttk.Button(box, text="pick", style="Small.TButton", command=self.pick_colour),
            ),
        )
        self.row("cycle (s)", ttk.Entry(page, textvariable=self.cycle_seconds, width=6))
        self.row("notes", ttk.Checkbutton(page, variable=self.notes, text="light up"))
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
        )  # fmt: skip
        self.row("clock", ttk.Checkbutton(page, variable=self.clock, text="tempo and bar"))

    def _background_page(self, page) -> None:
        box = self.frame()
        self.row(
            "image",
            self.line(
                ttk.Entry(box, textvariable=self.image, width=26),
                ttk.Button(
                    box, text="open", style="Small.TButton",
                    command=lambda: self.pick_image(self.image, "Background image"),
                ),
                ttk.Button(
                    box, text="none", style="Small.TButton", command=lambda: self.image.set("")
                ),
            ),
            IMAGE_HINT[pillow() is not None],
        )  # fmt: skip
        self.row("dim image", self.percent_scale(self.image_dim, 0, 95), "the whole picture")
        self.heading("panels")
        self.row(
            "style",
            self._choice(page, self.panel_style, stage.PANEL_STYLES),
            "dots: the pattern panels have over visuals, also without them",
        )
        self.row(
            "opacity",
            self.percent_scale(self.panel_opacity, 0, 100),
            "how much the panels cover the picture",
        )
        self.row("corners", self.percent_scale(self.panel_radius, 0, 60), "radius in pixels")
        blur = "frosted glass behind the panels" if pillow() is not None else "needs Pillow"
        self.row("blur", self.percent_scale(self.panel_blur, 0, 30), blur)
        self.heading("window")
        self.row(
            "opacity",
            self.percent_scale(self.opacity, 20, 100),
            "of the window; needs a compositor",
        )

    def _visuals_page(self, page) -> None:
        self.row("visuals", self._choice(page, self.visuals, stage.VISUAL_MODES))
        self.row(
            "figure",
            self._choice(page, self.figure, stage.FIGURES),
            "spectrum, scope, meter: what is heard; rings, flow: the notes",
        )
        self.heading("note band and sound")
        self.row(
            "through (s)",
            ttk.Spinbox(
                page, textvariable=self.band_seconds, from_=0.5, to=30, increment=0.5, width=6
            ),
            "seconds a note takes through the picture",
        )
        box = self.frame()
        self.row(
            "colour",
            self.line(
                ttk.Entry(box, textvariable=self.band_colour, width=10),
                ttk.Button(
                    box, text="pick", style="Small.TButton",
                    command=lambda: self.pick_into(self.band_colour),
                ),
                ttk.Button(
                    box, text="per player", style="Small.TButton",
                    command=lambda: self.band_colour.set(""),
                ),
            ),
        )  # fmt: skip
        soft = "soft edges; costs CPU" if glow.pillow() is not None else "needs Pillow"
        self.row("glow", self.percent_scale(self.band_glow, 0, 100), soft)
        self.row("opacity", self.percent_scale(self.band_opacity, 10, 100), "below 100: costs CPU")

    def _camera_page(self, page) -> None:
        if camera.opencv() is None:
            self.note("needs OpenCV: install JamCoder again, or pip install opencv-python-headless")
        self.row(
            "show",
            self._choice(page, self.camera, camera.MODES),
            "wallpaper: behind the panels · panel: in the camera areas (layout page)",
        )
        self.row(
            "camera",
            self._choice(page, self.camera_device, [self._device_name(i) for i, _ in self._cameras]
                         or [self._device_name(0)], width=28),
        )  # fmt: skip
        self.row("turn", self._choice(page, self.camera_rotate, camera.ROTATIONS, width=5), "°")
        self.row("mirror", ttk.Checkbutton(page, variable=self.camera_mirror, text="left ↔ right"))
        self.row(
            "fit",
            self._choice(page, self.camera_fit, camera.FITS),
            "cover: fills the place · contain: the whole picture",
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
            "fewer spare the CPU",
        )  # fmt: skip

    def _device_name(self, index: int) -> str:
        names = dict(self._cameras)
        return f"{index + 1}: {names.get(index, 'camera')}"

    @staticmethod
    def _device_index(text: str) -> int:
        try:
            return max(0, int(text.split(":", 1)[0]) - 1)
        except ValueError:
            return 0

    def percent_scale(self, variable: tk.IntVar, low: int, high: int) -> ttk.Frame:
        """A slider with its value in per cent beside it."""
        box = self.frame()
        shown = ttk.Label(box, width=5)

        def show(*args) -> None:
            try:
                shown.configure(text=f"{variable.get()} %")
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
                "visuals": self.visuals.get(),
                "figure": self.figure.get(),
                "band_seconds": self.band_seconds.get(),
                "band_colour": self.band_colour.get().strip(),
                "band_glow": self._number(self.band_glow, 0),
                "band_opacity": self._number(self.band_opacity, 100),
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
                "clock": self.clock.get(),
                "note_colour": self.note_colour.get().strip(),
                "font": self.font.get().strip(),
                "font_size": self.font_size.get().strip() or 0,
                "camera": self.camera.get(),
                "camera_device": self._device_index(self.camera_device.get()),
                "camera_rotate": self.camera_rotate.get(),
                "camera_mirror": self.camera_mirror.get(),
                "camera_fit": self.camera_fit.get(),
                "camera_zoom": self._number(self.camera_zoom, 100),
                "camera_tint": self.camera_tint.get().strip(),
                "camera_dim": self._number(self.camera_dim, 0),
                "camera_fps": self.camera_fps.get().strip() or camera.FPS_DEFAULT,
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
