"""The theme maker (Tools › Theme…): a recipe of a few colours, a preview of
real widgets in the theme it makes, and saving it under a name.

The logic is in theme_maker.py; this is the thin Tk layer. Applying a theme
builds the main window again, which closes this window too: the app opens it
again with `state`, so trying a theme feels like the window stayed.
"""

from __future__ import annotations

import json
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from . import dialogs, photo_colours, rounded
from . import theme as themes
from . import toolbar_icons as icons
from .colour_math import contrast
from .highlight import START, tokenize_line
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE
from .theme_maker import CONTRASTS, MODES, Recipe, file_name, make, read, save, starting
from .track_colours import PALETTE
from .widgets import Tooltip

SAMPLE = """\
Clock.bpm = 122
# drums and bass
d1 >> play("x-o-", sample=2)
b1 >> bass([0, 3, 5], dur=1/2)
p1 >> pluck(P[0, 2, 4], amp=0.8)
l1 >> lead(var([0, 4]), lpf=900"""
SAMPLE_SYNTHS = frozenset({"play", "bass", "pluck", "lead"})
CURRENT, ERROR = 3, 6  # lines of the sample: the cursor's, one with an error
BLOCKS = {3: "green", 4: "yellow", 5: "orange", 6: "magenta"}
PREVIEW_PREFIX = "Preview."
JSON_FILES = (("Theme", "*.json"),)
PICTURES = (("Pictures", "*.png *.jpg *.jpeg *.gif *.webp *.bmp"),)


def refused(name: str, directory: Path) -> str:
    """Why a recipe cannot be saved as `name`, or ""."""
    if not file_name(name):
        return "a name, please"
    if (themes.BUILTIN_DIR / f"{file_name(name)}.json").exists():
        return "a built-in theme has that name"
    path = Path(directory) / f"{file_name(name)}.json"
    if path.exists() and read(path) is None:
        return "a hand-made theme has that name"
    return ""


class ThemeMaker:
    def __init__(
        self,
        parent: tk.Misc,
        theme: dict,
        directory: Path,
        apply: Callable[[str, dict], None],
        state: dict,
    ) -> None:
        """`apply(name, state)` switches the app to the theme `name` and opens
        this window again with `state`; `state` holds the recipe, the name,
        the theme to go back to on cancel and the files made here."""
        self.theme, self.directory, self._apply = theme, Path(directory), apply
        self.state = state
        self.font = (UI_FONT_FAMILY, UI_FONT_SIZE)
        self.mono = (FONT_FAMILY, UI_FONT_SIZE + 1)
        self.window = window = tk.Toplevel(parent, bg=theme["panel"])
        window.title("Theme – JamCoder")
        window.transient(parent)
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.cancel)
        window.bind("<Escape>", lambda e: self.cancel())
        recipe: Recipe = state["recipe"]
        self.name = tk.StringVar(value=state["name"])
        self.base = tk.StringVar(value=state.get("base") or state["original"])
        self.mode = tk.StringVar(value=recipe.mode)
        self.level = tk.StringVar(value=recipe.contrast)
        self.colours = {"accent": recipe.accent, "ground": recipe.ground, "second": recipe.second}
        self._job: str | None = None
        self._swatches: dict[str, tk.Label] = {}
        self._size = (0, 0)

        bar = ttk.Frame(window, style="Panel.TFrame", padding=(18, 0, 18, 14))
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        self.problem = ttk.Label(bar, style="Muted.TLabel", text="")
        self.problem.pack(side=tk.LEFT)
        ttk.Button(bar, text="save", style="Accent.TButton", command=self.save).pack(side=tk.RIGHT)
        ttk.Button(bar, text="apply", command=self.apply).pack(side=tk.RIGHT, padx=(0, 8))
        ttk.Button(bar, text="cancel", command=self.cancel).pack(side=tk.RIGHT, padx=(0, 8))

        left = ttk.Frame(window, style="Panel.TFrame", padding=(18, 14, 12, 14))
        left.pack(side=tk.LEFT, fill=tk.Y)
        self.preview = tk.Frame(window, bg=theme["panel"])
        self.preview.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 18), pady=14)
        self._controls(left)
        self.refresh()
        if state.get("geometry"):
            window.geometry(state["geometry"])

    # --- the recipe ----------------------------------------------------------------

    def recipe(self) -> Recipe:
        c = self.colours
        return Recipe(c["accent"], c["ground"], c["second"], self.mode.get(), self.level.get())

    def _controls(self, page: ttk.Frame) -> None:
        """A grid: name, the main control, a button beside it, a hint. The main
        controls are one width, the buttons beside them too."""
        row = 0

        def put(label: str, widget: tk.Widget, beside=None, hint: str = "", fill=True) -> None:
            nonlocal row
            name = ttk.Label(page, text=label)
            name.grid(row=row, column=0, sticky="w", pady=4)
            widget.grid(row=row, column=1, sticky="ew" if fill else "w", padx=(12, 0), pady=4)
            if beside is not None:
                beside.grid(row=row, column=2, sticky="ew", padx=(6, 0), pady=4)
            for each in (name, widget) if hint else ():  # explained on hover (leitlinien 5)
                Tooltip(each, hint, self.theme, (UI_FONT_FAMILY, UI_FONT_SIZE))
            row += 1

        ttk.Label(page, text="recipe", style="Heading.TLabel").grid(
            row=row, column=0, columnspan=4, sticky="w", pady=(0, 6)
        )
        row += 1
        choose = ttk.Combobox(page, textvariable=self.base, state="readonly", width=14,
                              values=themes.names(self.directory))  # fmt: skip
        choose.bind("<<ComboboxSelected>>", lambda e: self.start_from(self.base.get()))
        reset = ttk.Button(page, text="reset", style="Small.TButton",
                           command=lambda: self.start_from(self.base.get()))  # fmt: skip
        put("from", choose, reset, "a saved theme")
        put("name", ttk.Entry(page, textvariable=self.name, width=14))
        put("mode", self._switch(page, self.mode, MODES, self._mode_chosen), fill=False)
        put("contrast", self._switch(page, self.level, CONTRASTS), fill=False)
        for key, optional, hint in (("accent", False, "knobs, focus"),
                                    ("ground", True, "tints the panels"),
                                    ("second", True, "the selection")):  # fmt: skip
            auto = None
            if optional:
                auto = ttk.Button(page, text="auto", style="Small.TButton",
                                  command=lambda k=key: self.set_colour(k, None))  # fmt: skip
            put(key, self._swatch(page, key), auto, hint)
        self.notes = ttk.Label(page, style="Muted.TLabel", text="", wraplength=300)
        self.notes.grid(row=row, column=0, columnspan=4, sticky="w", pady=(8, 0))
        row += 1
        buttons = ttk.Frame(page, style="Panel.TFrame")
        buttons.grid(row=row, column=0, columnspan=4, sticky="w", pady=(14, 0))
        for column in range(3):
            buttons.columnconfigure(column, uniform="button")

        def button(text, command, r, c):
            made = ttk.Button(buttons, text=text, style="Small.TButton", command=command)
            made.grid(row=r, column=c, sticky="ew", padx=(0, 8), pady=(0, 8))
            return made

        column = 0
        if self.state.get("wallpaper"):
            button("from wallpaper", lambda: self.from_photo(self.state["wallpaper"]), 0, column)
            column += 1
        button("photo…", self.choose_photo, 0, column)
        self.again = button("try again", self.try_again, 0, column + 1)
        button("import…", self.import_file, 1, 0)
        button("export…", self.export_file, 1, 1)
        self._show_again()

    def start_from(self, name: str) -> None:
        """The recipe of the saved theme `name`, as it was saved: every change
        made here since, and the photo's reading, are gone."""
        recipe = recipe_of(name, self.directory)
        self.base.set(name)
        self.state["base"] = name
        for key in ("photo", "photo_light", "mode_pinned"):
            self.state.pop(key, None)
        self.name.set(starting_name(name, self.directory))
        self.mode.set(recipe.mode)
        self.level.set(recipe.contrast)
        self.colours = {"accent": recipe.accent, "ground": recipe.ground, "second": recipe.second}
        self.problem.configure(text="")
        self._show_again()
        self.refresh()

    def _mode_chosen(self) -> None:
        """Dark or light chosen by hand: a photo no longer decides it."""
        self.state["mode_pinned"] = True
        self.refresh()

    def _switch(self, page, variable: tk.StringVar, values, command=None) -> ttk.Frame:
        box = ttk.Frame(page, style="Panel.TFrame")
        for value in values:
            ttk.Radiobutton(
                box,
                text=value,
                value=value,
                variable=variable,
                style="Switch.Toolbutton",
                command=command or self.refresh,
            ).pack(side=tk.LEFT)
        return box

    def _swatch(self, page, key: str) -> tk.Label:
        """The colour, its value on it; one size whether a colour or auto."""
        swatch = tk.Label(page, width=9, font=self.mono, cursor="hand2", padx=4, pady=2,
                          relief="solid", bd=1)  # fmt: skip
        swatch.bind("<Button-1>", lambda e: self.pick(key))
        self._swatches[key] = swatch
        return swatch

    def pick(self, key: str) -> None:
        chosen = dialogs.colour(self.window, self.colours[key] or self.colours["accent"])
        if chosen:
            self.set_colour(key, chosen)

    def set_colour(self, key: str, value: str | None) -> None:
        """A colour chosen by hand: it stays when the photo is read again."""
        self.colours[key] = value
        photo = self.state.get("photo")
        if photo:
            photo["pinned"].add(key)
        self.refresh()

    # --- colours from a photo ------------------------------------------------------

    def choose_photo(self) -> None:
        wallpaper = self.state.get("wallpaper") or ""
        start = Path(wallpaper).parent if wallpaper else Path.home()
        path = dialogs.open_file(self.window, start, PICTURES, "Colours from a photo")
        if path:
            self.from_photo(path)

    def from_photo(self, path: str) -> None:
        """Read the photo's colours: the first suggestion, its mode."""
        try:
            found = photo_colours.groups(photo_colours.load(path, self.window))
        except (OSError, ValueError) as error:
            self.problem.configure(text=str(error) or "cannot read that picture")
            return
        self.problem.configure(text="")
        self.state["photo"] = {
            "suggestions": photo_colours.suggestions(found),
            "at": 0,
            "pinned": set(),
            "name": Path(path).name,
        }
        self.state["photo_light"] = photo_colours.light(found)
        if not self.state.get("mode_pinned"):  # else the mode chosen by hand stays
            self.mode.set("light" if self.state["photo_light"] else "dark")
        self._take_suggestion()

    def try_again(self) -> None:
        photo = self.state.get("photo")
        if not photo or not photo["suggestions"]:
            return
        photo["at"] = (photo["at"] + 1) % len(photo["suggestions"])
        self._take_suggestion()

    def _take_suggestion(self) -> None:
        photo = self.state["photo"]
        if photo["suggestions"]:
            chosen = photo["suggestions"][photo["at"]]
            for key in ("ground", "accent", "second"):
                value = getattr(chosen, key)
                if key in photo["pinned"] or (key == "accent" and value is None):
                    continue  # chosen by hand, or no accent in the photo: keep
                self.colours[key] = value
        self._show_again()
        self.refresh()

    def _show_again(self) -> None:
        photo = self.state.get("photo")
        many = bool(photo) and len(photo["suggestions"]) > 1
        if many:
            self.again.configure(text=f"try again {photo['at'] + 1}/{len(photo['suggestions'])}")
            self.again.state(["!disabled"])
        else:
            self.again.configure(text="try again")
            self.again.state(["disabled"])  # stays in its place: nothing moves

    def _photo_note(self) -> str:
        photo = self.state.get("photo")
        if not photo:
            return ""
        notes = []
        chosen = photo["suggestions"][photo["at"]] if photo["suggestions"] else None
        if "accent" not in photo["pinned"] and (chosen is None or chosen.accent is None):
            notes.append("the photo has no accent: pick one")
        suggested = "light" if self.state.get("photo_light") else "dark"
        if self.mode.get() != suggested:
            notes.append(f"the photo is {suggested}, the mode yours")
        return "; ".join(notes)

    def _show_swatches(self) -> None:
        panel, muted = self.theme["panel"], self.theme["muted"]
        for key, swatch in self._swatches.items():
            value = self.colours[key]
            if value:
                ink = max(("#000000", "#ffffff"), key=lambda c, v=value: contrast(c, v))
                swatch.configure(text=value, bg=value, fg=ink)
            else:
                swatch.configure(text="auto", bg=panel, fg=muted)

    # --- the preview ---------------------------------------------------------------

    def refresh(self) -> None:
        """The preview again, a moment after the last change."""
        self._show_swatches()
        if self._job is not None:
            self.window.after_cancel(self._job)
        self._job = self.window.after(40, self._draw)

    def _draw(self) -> None:
        self._job = None
        made = make(self.recipe())
        self.notes.configure(text="; ".join(filter(None, [self._photo_note(), *made.notes])))
        for child in self.preview.winfo_children():
            child.destroy()
        build_preview(self.preview, made.theme, self.font, self.mono)
        self._keep_size()

    def _keep_size(self) -> None:
        """The preview never shrinks when a colour changes: its largest size so far."""
        self.preview.update_idletasks()
        children = self.preview.winfo_children()
        width = max([self._size[0], *(c.winfo_reqwidth() for c in children)])
        height = max([self._size[1], *(c.winfo_reqheight() for c in children)])
        self._size = (width, height)
        self.preview.configure(width=width, height=height)
        self.preview.pack_propagate(False)

    # --- files -----------------------------------------------------------------------

    def import_file(self) -> None:
        path = dialogs.open_file(self.window, self.directory, JSON_FILES, "Import theme")
        if not path:
            return
        recipe = read(Path(path))
        if recipe is None:
            self.problem.configure(text="no recipe in that file")
            return
        self.problem.configure(text="")
        self.name.set(Path(path).stem)
        self.mode.set(recipe.mode)
        self.level.set(recipe.contrast)
        self.colours = {"accent": recipe.accent, "ground": recipe.ground, "second": recipe.second}
        self.refresh()

    def export_file(self) -> None:
        name = file_name(self.name.get()) or "theme"
        path = dialogs.save_file(
            self.window,
            Path.home(),
            f"{name}.json",
            JSON_FILES,
            extension=".json",
            title="Export theme",
        )
        if path:
            Path(path).write_text(json.dumps(self.recipe().as_dict(), indent=2) + "\n")
            self.problem.configure(text=f"exported {Path(path).name}")

    # --- leaving -----------------------------------------------------------------------

    def _write(self) -> str | None:
        """Save the recipe under its name; the file's name, or None (refused)."""
        name = self.name.get().strip()
        why = refused(name, self.directory)
        if why:
            self.problem.configure(text=why)
            return None
        path = self.directory / f"{file_name(name)}.json"
        if not path.exists():
            self.state["made"].append(str(path))
        save(self.directory, name, self.recipe())
        return file_name(name)

    def apply(self) -> None:
        """Switch the app to it and come back (the window is built again)."""
        name = self._write()
        if name is None:
            return
        self.state.update(recipe=self.recipe(), name=self.name.get().strip(), applied=True)
        self.state["geometry"] = f"+{self.window.winfo_x()}+{self.window.winfo_y()}"
        self.window.destroy()
        self._apply(name, self.state)

    def save(self) -> None:
        name = self._write()
        if name is None:
            return
        self.state["made"].clear()  # kept now
        self.state["done"] = True
        self.window.destroy()
        self._apply(name, self.state)

    def cancel(self) -> None:
        """Close; a theme only tried goes, the theme before comes back."""
        for path in self.state["made"]:
            Path(path).unlink(missing_ok=True)
        self.state["done"] = True
        self.window.destroy()
        if self.state.get("applied"):
            self._apply(self.state["original"], self.state)


def new_state(recipe: Recipe, name: str, original: str, wallpaper: str = "") -> dict:
    """`wallpaper`: the projection's own picture, offered as the first photo."""
    return {
        "recipe": recipe, "name": name, "original": original, "made": [], "applied": False,
        "wallpaper": wallpaper,
    }  # fmt: skip


def starting_name(current: str, directory: Path) -> str:
    """The name the maker offers: the current theme's if it is one's own
    recipe (editing it), else a new one."""
    if read(Path(directory) / f"{current}.json") is not None:
        return current
    return "my theme"


# --- the preview: real widgets in the made theme ----------------------------------


def build_preview(parent: tk.Frame, theme: dict, font, mono) -> None:
    """A small JamCoder in `theme`: toolbar, code with gutter, cursor line,
    selection, a sounding note and an error, controls, knobs and LEDs."""
    style = ttk.Style(parent)
    themes.apply_widgets(style, theme, font, PREVIEW_PREFIX)
    parent.rounded = rounded.install(style, parent, theme, PREVIEW_PREFIX)
    p = PREVIEW_PREFIX
    panel, bg, fg = theme["panel"], theme["bg"], theme["fg"]
    outer = tk.Frame(parent, bg=panel, highlightthickness=1, highlightbackground=theme["scroll"])
    outer.pack(fill=tk.BOTH, expand=True)

    top = tk.Frame(outer, bg=panel)
    top.pack(fill=tk.X, padx=6, pady=(4, 2))
    tk.Label(top, text="≡ tabs", bg=panel, fg=fg, font=font).pack(side=tk.LEFT, padx=(0, 8))
    for icon in ("browser", "mixer", "launcher", "recording"):
        canvas = tk.Canvas(top, width=16, height=16, bg=panel, highlightthickness=0)
        icons.draw(canvas, icon, 16, theme["muted"], theme["muted"])
        canvas.pack(side=tk.LEFT, padx=(0, 6))
    tk.Label(top, text="panic", bg=theme["error_bg"], fg=theme["error"], font=font, padx=6).pack(
        side=tk.RIGHT
    )

    code = tk.Frame(outer, bg=bg)
    code.pack(fill=tk.X, padx=0, pady=0)
    lines = SAMPLE.split("\n")
    gutter = tk.Canvas(code, width=44, height=len(lines) * 19 + 8, bg=bg, highlightthickness=0)
    gutter.pack(side=tk.LEFT, fill=tk.Y)
    text = tk.Text(
        code, height=len(lines), width=40, bg=bg, fg=fg, font=mono, bd=0, relief="flat",
        highlightthickness=0, padx=6, pady=4, insertbackground=fg, spacing1=1, spacing3=1,
        selectbackground=theme["select"], inactiveselectbackground=theme["select"],
    )  # fmt: skip
    text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    text.insert("1.0", SAMPLE)
    for tag in ("current_line", "error", "note", "chosen"):
        text.tag_configure(tag)
    text.tag_configure("current_line", background=theme["current_line"])
    text.tag_configure("error", background=theme["error_bg"])
    text.tag_configure("note", background=theme["note"])
    text.tag_configure("chosen", background=theme["select"])
    for key, value in theme["syntax"].items():
        text.tag_configure(key, foreground=value)
    state = START
    for number, line in enumerate(lines, 1):
        tokens, state = tokenize_line(line, state, SAMPLE_SYNTHS)
        for token in tokens:
            text.tag_add(token.tag, f"{number}.{token.start}", f"{number}.{token.end}")
    text.tag_add("current_line", f"{CURRENT}.0", f"{CURRENT + 1}.0")
    text.tag_add("error", f"{ERROR}.0", f"{ERROR}.end")
    text.tag_add("note", "5.13", "5.14")  # the 2 of P[0, 2, 4] sounds
    text.tag_add("chosen", "4.6", "4.10")
    for tag in ("current_line", "error", "note", "chosen"):
        text.tag_lower(tag)
    text.mark_set("insert", f"{CURRENT}.5")
    text.configure(state=tk.DISABLED)

    def draw_gutter() -> None:
        gutter.delete("all")
        for number in range(1, len(lines) + 1):
            box = text.bbox(f"{number}.0")
            if not box:
                continue
            y = box[1] + box[3] // 2
            ink = fg if number == CURRENT else theme["gutter"]
            gutter.create_text(34, y, text=str(number), fill=ink, font=mono, anchor="e")
            if number in BLOCKS:
                mark = PALETTE[BLOCKS[number]]
                gutter.create_line(41, box[1], 41, box[1] + box[3], fill=mark, width=2)

    text.bind("<Configure>", lambda e: text.after_idle(draw_gutter))

    below = tk.Frame(outer, bg=panel)
    below.pack(fill=tk.X, padx=10, pady=(10, 4))
    ttk.Button(below, text="button", style=p + "TButton").pack(side=tk.LEFT)
    ttk.Button(below, text="save", style=p + "Accent.TButton").pack(side=tk.LEFT, padx=6)
    on = tk.BooleanVar(master=below, value=True)
    ttk.Checkbutton(below, text="click", variable=on, style=p + "TCheckbutton").pack(
        side=tk.LEFT, padx=6
    )
    entry = ttk.Entry(below, width=8, style=p + "TEntry", font=font)
    entry.insert(0, "lpf")
    entry.pack(side=tk.LEFT, padx=6)

    row = tk.Frame(outer, bg=panel)
    row.pack(fill=tk.X, padx=10, pady=(4, 10))
    knobs = tk.Canvas(row, width=150, height=46, bg=panel, highlightthickness=0)
    knobs.pack(side=tk.LEFT)
    for i, (value, dim) in enumerate(((0.7, False), (0.35, False), (0.5, True))):
        x = 20 + i * 44
        knobs.create_arc(x - 15, 6, x + 15, 36, start=-45, extent=270, style=tk.ARC,
                         outline=theme["scroll"], width=4)  # fmt: skip
        knobs.create_arc(x - 15, 6, x + 15, 36, start=225, extent=-270 * value, style=tk.ARC,
                         outline=theme["knob_dim" if dim else "knob"], width=4)  # fmt: skip
    for i, lit in enumerate((True, False)):
        knobs.create_oval(138 - i * 0, 6 + i * 16, 146, 14 + i * 16,
                          fill=theme["led_on" if lit else "led_off"], outline="")  # fmt: skip
    log = tk.Frame(row, bg=panel)
    log.pack(side=tk.LEFT, padx=(12, 0))
    for word, key in (("ok", "ok"), ("waiting", "warn"), ("error", "error"), ("cue", "cue")):
        tk.Label(log, text=word, bg=panel, fg=theme[key], font=font).pack(side=tk.LEFT, padx=4)
    tk.Label(outer, text="bar 2 · 122 BPM", bg=panel, fg=theme["muted"], font=font).pack(
        side=tk.RIGHT, padx=10, pady=(0, 6)
    )


def recipe_of(theme_name: str, directory: Path) -> Recipe:
    return starting(theme_name, directory, themes.BUILTIN_DIR)
