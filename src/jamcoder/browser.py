"""Browser window: samples, synths, effects and scales (F2).

A thin Tk layer over `library` and the backend's `Language`. Everything the
window does to the editor goes through the `host` (the App).
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from . import learn, library, menu_guard, reveal, sounds, synth_load
from . import theme as themes
from .keys import breaking
from .library import (
    NOT_INSTRUMENTS,
    SYNTH_GROUPS,
    synth_about,
    synth_group_of,
    synth_search,
    synth_summary,
)
from .theme import DARK, UI_FONT_FAMILY, UI_FONT_SIZE
from .widgets import CueSwitch, RowTip, Tooltip

PREVIEWS = "@preview"  # what the cue switch cues: every preview (jamcoder_agent.cue)

TABS = ("Samples", "Synths", "Effects", "Scales")
WAVE_W, WAVE_H = 420, 90
KEY_W, KEY_H = 26, 80


def style_trees(root: tk.Misc, theme: dict) -> None:
    style = ttk.Style(root)
    font = (UI_FONT_FAMILY, UI_FONT_SIZE)
    style.configure(
        "Treeview",
        background=theme["bg"],
        fieldbackground=theme["bg"],
        foreground=theme["fg"],
        font=font,
        borderwidth=0,
        relief="flat",
        bordercolor=theme["bg"],
        lightcolor=theme["bg"],
        darkcolor=theme["bg"],
        rowheight=UI_FONT_SIZE * 2 + 4,
    )
    style.configure(
        "Treeview.Heading",
        background=theme["panel"],
        foreground=theme["muted"],
        font=font,
        relief="flat",
        borderwidth=0,
        padding=(6, 4),
        bordercolor=theme["panel"],
        lightcolor=theme["panel"],
        darkcolor=theme["panel"],
    )
    style.map("Treeview.Heading", background=[("active", theme["panel"])])
    style.map(
        "Treeview",
        background=[("selected", theme["select"])],
        foreground=[("selected", theme["fg"])],
    )


def preset_numbers(sound: dict) -> dict[str, float]:
    """A preset's values that are plain numbers ("0.8" as 0.8): what a
    preview plays; patterns and expressions are left out."""
    numbers: dict[str, float] = {}
    for key, value in sound.items():
        try:
            numbers[str(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return numbers


class Browser:
    def __init__(self, host, theme: dict = DARK) -> None:
        self.host = host
        self._quiet = False
        self.theme = theme
        self.backend = host.backend
        self.language = host.backend.language
        self.samples: dict = {}
        self.scales: dict = {}
        self.favorites = library.Favorites(host.config_dir / "favorites.json")
        self.queries: dict[str, tk.StringVar] = {}  # per page: the search
        self.only: dict[str, tk.BooleanVar] = {}  # per page: favourites only
        self.font = (UI_FONT_FAMILY, UI_FONT_SIZE)
        style_trees(host.root, theme)
        self.window = window = tk.Toplevel(host.root, bg=theme["panel"])
        window.title("Browser – JamCoder")
        window.geometry("860x520")
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda e: self.close())
        self.notebook = ttk.Notebook(window, style="Plain.TNotebook")  # tabs without an x
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.frames = {}
        for name in TABS:
            frame = tk.Frame(self.notebook, bg=theme["panel"], padx=8, pady=8)
            self.notebook.add(frame, text=name)
            self.frames[name] = frame
        self._build_samples(self.frames["Samples"])
        self._build_synths(self.frames["Synths"])
        self._build_effects(self.frames["Effects"])
        self._build_scales(self.frames["Scales"])
        self.notebook.bind("<<NotebookTabChanged>>", self._tab_shown, add=True)
        self._bind_tab_keys()
        # main / cue for every preview: at the right of the tabs' row
        cue = host.backend.capabilities.cue
        self.cue_switch = CueSwitch(window, theme, self._toggle_cue) if cue else None
        if self.cue_switch is not None:
            self.cue_switch.canvas.place(relx=1.0, x=-8, y=3, anchor="ne")
            self.cue_switch.show(PREVIEWS in host.cued_names)
        # a sample picked for someone else (the beat editor): Enter gives it to them
        self.picker: Callable[[str, int, int], None] | None = None
        self.refresh()

    def _bind_tab_keys(self) -> None:
        """The editor's keys for its tabs, here for the pages."""
        keys = {
            1: ["<Control-Tab>", "<Control-Next>"],
            -1: ["<Control-Shift-Tab>", "<Control-ISO_Left_Tab>", "<Control-Prior>"],
        }
        for step, sequences in keys.items():
            for sequence in sequences:
                try:
                    self.window.bind(sequence, breaking(lambda s=step: self.cycle(s)))
                except tk.TclError:  # ISO_Left_Tab is X11's own
                    pass
        for number in range(1, len(TABS) + 1):
            self.window.bind(f"<Control-Key-{number}>", breaking(lambda n=number: self.select(n)))

    def cycle(self, step: int) -> None:
        """The next (1) or previous (-1) page, round at the ends."""
        tabs = self.notebook.tabs()
        here = tabs.index(self.notebook.select())
        self.notebook.select(tabs[(here + step) % len(tabs)])

    def select(self, number: int) -> None:
        """A page by its number, counted from 1."""
        tabs = self.notebook.tabs()
        if 1 <= number <= len(tabs):
            self.notebook.select(tabs[number - 1])

    def refresh(self) -> None:
        """Ask for the lists again: the runtime may have connected, or come
        back, after the window was opened."""
        if not self.open:
            return
        self.show_synths()
        self.show_effects()
        self.backend.fetch("samples", self._got_samples)
        self.backend.fetch("scales", self._got_scales)

    # --- helpers ---------------------------------------------------------------------

    @property
    def open(self) -> bool:
        return self.window is not None

    def stop_preview(self) -> None:
        """End what play started, if it goes on too long."""
        self.backend.stop_preview()

    def close(self) -> None:
        if self.window is not None:
            self.backend.stop_preview()
            self.window.destroy()
            self.window = None

    def _tab_shown(self, event=None) -> None:
        """Tell the host, so F2 comes back to this tab."""
        try:
            name = self.notebook.tab(self.notebook.select(), "text")
        except tk.TclError:
            return
        self.host.browser_tab_shown(name)
        self._focus_list(self._page_list())

    def show(self, tab: str) -> None:
        """Come to the front at a tab; an unknown name means the first."""
        self.notebook.select(self.frames.get(tab) or self.frames[TABS[0]])
        self.window.deiconify()
        self.window.lift()

    def _tree(self, parent: tk.Misc, columns: dict[str, int], height: int = 8) -> ttk.Treeview:
        tree = ttk.Treeview(
            parent, columns=list(columns), show="headings", height=height, selectmode="browse"
        )
        for name, width in columns.items():
            tree.heading(name, text=name)
            tree.column(name, width=width, stretch=width > 120, anchor="w")
        return tree

    def _label(self, parent: tk.Misc, text: str = "", **options) -> tk.Label:
        options = {
            "bg": self.theme["panel"],
            "fg": self.theme["muted"],
            "font": self.font,
            "anchor": "w",
            "justify": "left",
        } | options
        return tk.Label(parent, text=text, **options)

    def _entry(self, parent: tk.Misc, variable: tk.StringVar, width: int = 24) -> ttk.Entry:
        return ttk.Entry(parent, textvariable=variable, width=width, font=self.font)

    def _button(self, parent: tk.Misc, text: str, command) -> ttk.Button:
        return ttk.Button(parent, text=text, command=command, style="Small.TButton")

    def _bar(self, frame: tk.Frame, kind: str, shown, play, insert, star, hint: str, more=()):
        """The row over every list, the same on each page: search,
        favourites only, star, play, insert; `hint`, what insert puts in, is
        its tooltip, beside the key (no text on the bar). Returns the search's
        and the favourites switch's variables."""
        top = tk.Frame(frame, bg=self.theme["panel"])
        top.pack(fill=tk.X, pady=(0, 6))
        query = tk.StringVar()
        query.trace_add("write", lambda *a: shown())
        search = self._entry(top, query)
        search.pack(side=tk.LEFT)
        empty = self._label(search, "search: name, words …", fg=self.theme["gutter"])
        empty.configure(bg=self.theme["bg"], cursor="xterm")
        empty.bind("<Button-1>", lambda e: search.focus_set())

        def placeholder(*_args) -> None:  # grey in the empty field, gone with the first key
            if query.get():
                empty.place_forget()
            else:
                empty.place(x=6, rely=0.5, anchor="w")

        query.trace_add("write", placeholder)
        placeholder()
        search.bind("<Down>", breaking(lambda: self._focus_list(self._page_list())))
        search.bind("<Return>", breaking(lambda: self._focus_list(self._page_list())))
        only = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="favourites", variable=only, command=shown).pack(
            side=tk.LEFT, padx=8
        )
        self._button(top, "★", star).pack(side=tk.LEFT)
        button = self._button(top, "▶ play", play or (lambda: None))
        button.pack(side=tk.LEFT, padx=(8, 0))
        Tooltip(button, "space", self.theme, self.font)
        stop = self._button(top, "■ stop", self.stop_preview)
        stop.pack(side=tk.LEFT, padx=(4, 0))
        if play is None:  # kept in their place: insert stays where it is
            button.state(["disabled"])
            stop.state(["disabled"])
        put = self._button(top, "insert", insert)
        put.pack(side=tk.LEFT, padx=8)
        Tooltip(put, f"enter · {hint}" if hint else "enter", self.theme, self.font)
        for text, command, tip in more:
            extra = self._button(top, text, command)
            extra.pack(side=tk.LEFT, padx=(0, 8))
            Tooltip(extra, tip, self.theme, self.font)
        self.queries[kind], self.only[kind] = query, only
        return query, only

    def _list_keys(self, tree: ttk.Treeview, play, insert) -> None:
        """Arrow keys choose (the tree's own), space plays, Enter inserts."""
        if play is not None:
            tree.bind("<space>", breaking(play))
        for key in ("<Return>", "<KP_Enter>"):
            tree.bind(key, breaking(insert))

    def _focus_list(self, tree: ttk.Treeview | None) -> None:
        """The keyboard in a list, on the chosen row or the first."""
        if tree is None or not tree.winfo_exists():
            return
        tree.focus_set()
        rows = tree.get_children()
        if not rows:
            return
        row = self._selected(tree)
        if row is None:
            row = rows[0]
            tree.selection_set(row)
        tree.focus(row)
        tree.see(row)

    def _page_list(self) -> ttk.Treeview | None:
        """The list the keyboard goes to on the page shown."""
        try:
            name = self.notebook.tab(self.notebook.select(), "text")
        except tk.TclError:
            return None
        lists = {"Samples": "chars", "Synths": "synths", "Effects": "effects",
                 "Scales": "scale_list"}  # fmt: skip
        return getattr(self, lists.get(name, ""), None)

    def _star(self, kind: str, name: str) -> str:
        return "★" if self.favorites.has_name(kind, name) else ""

    def _favourite(self, kind: str, name: str | None, shown, tree: ttk.Treeview) -> None:
        """Star a name or take its star away; the list stays where it was."""
        if name is None:
            return
        self.favorites.toggle_name(kind, name)
        if self.favorites.error:
            self.host.say(f"favourite not kept: {self.favorites.error}", error=True)
        row = self._selected(tree)
        shown()
        if row is not None and tree.exists(row):
            tree.selection_set(row)
            tree.see(row)

    def _names(self, kind: str, rows: dict[str, str]) -> list[str]:
        only = self.favorites.names(kind) if self.only[kind].get() else None
        return library.filter_names(rows, self.queries[kind].get(), only)

    @staticmethod
    def _selected(tree: ttk.Treeview) -> str | None:
        rows = tree.selection()
        return rows[0] if rows else None

    @staticmethod
    def _fill(tree: ttk.Treeview, rows: list[tuple]) -> None:
        """Rows of (iid, values) or (iid, values, tags)."""
        tree.delete(*tree.get_children())
        for iid, values, *tags in rows:
            tree.insert("", "end", iid=iid, values=values, tags=tags[0] if tags else ())

    # --- samples ----------------------------------------------------------------------

    def _build_samples(self, frame: tk.Frame) -> None:
        self.sample_query, self.favorites_only = self._bar(
            frame, "sample", self._show_chars, self.preview_sample, self.insert_sample,
            self.toggle_favorite, "play(…) at the cursor",
        )  # fmt: skip
        lists = tk.Frame(frame, bg=self.theme["panel"])
        lists.pack(fill=tk.BOTH, expand=True)
        self.chars = self._tree(lists, {"char": 90, "description": 190, "files": 44}, height=12)
        self.chars.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        self.files = self._tree(lists, {"★": 30, "n": 40, "file": 230}, height=12)
        self.files.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        # one's own samples (bounced, from one's own folders): accent colour, italic
        for tree in (self.chars, self.files):
            tree.tag_configure(
                "own", foreground=self.theme["knob"], font=(UI_FONT_FAMILY, UI_FONT_SIZE, "italic")
            )
        self._keys: list[str] = []  # the keys of the rows in self.chars
        self.chars.bind("<<TreeviewSelect>>", lambda e: self._show_files())
        self.files.bind("<<TreeviewSelect>>", lambda e: self._show_sample())
        for tree in (self.chars, self.files):
            self._list_keys(tree, self.preview_sample, self.insert_sample)
        self.chars.bind("<Right>", breaking(lambda: self._focus_list(self.files)))
        self.files.bind("<Left>", breaking(lambda: self._focus_list(self.chars)))
        self.files.bind("<Double-Button-1>", lambda e: self.insert_sample())
        self._sample_menu = self._menu(("open folder", self.open_sample_folder))
        right = ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",)
        for tree in (self.chars, self.files):
            for button in right:
                tree.bind(button, lambda e, t=tree: self._sample_context(e, t))
        self.sample_info = self._label(frame)
        self.sample_info.pack(fill=tk.X, pady=(6, 2))
        self.wave = tk.Canvas(
            frame, width=WAVE_W, height=WAVE_H, bg=self.theme["bg"], highlightthickness=0
        )
        self.wave.pack(fill=tk.X)

    def _got_samples(self, samples: dict) -> None:
        if self.open:
            self.samples = samples
            self._show_chars()

    def _show_chars(self) -> None:
        only = self.favorites.chars() if self.favorites_only.get() else None
        rows = library.filter_samples(self.samples, self.sample_query.get(), only)
        self._keys = [key for key, *_ in rows]
        self._fill(
            self.chars,
            [
                (f"c{n}", (key, text, count), ("own",) if own else ())
                for n, (key, text, count, own) in enumerate(rows)
            ],
        )
        self._fill(self.files, [])
        self._wave_hint()
        self._first(self.chars)

    def _first(self, tree: ttk.Treeview) -> None:
        """Nothing chosen: the first row, so that what belongs to it shows
        (in a group: its first synth)."""
        rows = tree.get_children()
        if rows and str(rows[0]).startswith("§"):
            rows = tree.get_children(rows[0])
        if rows and not tree.selection():
            tree.selection_set(rows[0])
            tree.focus(rows[0])

    def _wave_hint(self) -> None:
        self.wave.delete("all")
        self.sample_info.configure(text="")
        self.wave.create_text(
            12, WAVE_H / 2, anchor="w", text="choose a file · space plays it · enter inserts it",
            fill=self.theme["gutter"], font=(UI_FONT_FAMILY, UI_FONT_SIZE),
        )  # fmt: skip

    def selected_char(self) -> str | None:
        """The character (or loop folder, "name/") chosen on the left."""
        row = self._selected(self.chars)
        return self._keys[int(row[1:])] if row else None

    def _show_files(self) -> None:
        char = self.selected_char()
        files = self.samples.get(char, {}).get("files") or [] if char else []
        self._fill(
            self.files,
            [
                (
                    str(row),  # the place in the list: numbers repeat across packs
                    (
                        "★" if self.favorites.has(char, f["index"], f.get("pack", 0)) else "",
                        library.sample_number(f["index"], f.get("pack", 0)),
                        f["name"],
                    ),
                    ("own",) if f.get("own") else (),
                )
                for row, f in enumerate(files)
            ],
        )

    def selected_sample(self) -> tuple[str, dict] | None:
        char, row = self.selected_char(), self._selected(self.files)
        if char is None or row is None:
            return None
        return char, self.samples[char]["files"][int(row)]

    def preview_sample(self) -> None:
        """Play the chosen file once (space, the play button); with only a
        character chosen, its first file."""
        if self.selected_sample() is None:
            first = self.files.get_children()
            if not first:
                return
            self.files.selection_set(first[0])
            self.files.focus(first[0])
            self.files.update()
        found = self.selected_sample()
        if found is None or self._quiet:
            return
        char, entry = found
        if "loop" in entry:  # a file of a loop folder
            self.backend.play_file(entry.get("path") or "")
        else:
            self.backend.play_sample(char, entry["index"], entry.get("pack", 0))
        self._show_sample()

    def _show_sample(self) -> None:
        """Choosing a file (click, arrow keys) draws its waveform; it plays
        only on space or the play button: on stage a sample may be wanted
        without hearing it first."""
        found = self.selected_sample()
        if found is None:
            return
        char, entry = found
        if "loop" in entry:
            hint = f'loop("{entry["loop"]}")'
        else:
            pack = f"spack={entry['pack']}, " if entry.get("pack") else ""
            hint = f'play("{char}", {pack}sample={entry["index"]})'
        shape = library.peaks(entry.get("path") or "", WAVE_W // 2) if entry.get("path") else None
        self.wave.delete("all")
        if shape is None:
            self.sample_info.configure(text=f"{entry['name']}   {hint}")
            return
        values, seconds = shape
        middle = WAVE_H / 2
        for i, value in enumerate(values):
            half = max(1.0, value * (middle - 4))
            self.wave.create_line(
                i * 2 + 1, middle - half, i * 2 + 1, middle + half, fill=self.theme["knob"]
            )
        self.sample_info.configure(
            text=f"{entry['name']}   {library.duration_text(seconds)}   {hint}"
        )

    def toggle_favorite(self) -> None:
        found = self.selected_sample()
        if found is not None:
            self.favorites.toggle(found[0], found[1]["index"], found[1].get("pack", 0))
            if self.favorites.error:
                self.host.say(f"favourite not kept: {self.favorites.error}", error=True)
            row = self._selected(self.files)
            self._quiet = True  # refilling selects again: that is no wish to hear it
            try:
                self._show_files()
                self.files.selection_set(row)
                self.files.update()  # the selection events arrive now, still quiet
            finally:
                self._quiet = False

    def _menu(self, *items) -> tk.Menu:
        theme = self.theme
        menu = tk.Menu(
            self.window, tearoff=False, bg=theme["panel"], fg=theme["fg"],
            activebackground=theme["select"], activeforeground=theme["fg"], font=self.font,
        )  # fmt: skip
        for label, command in items:
            menu.add_command(label=label, command=command)
        return menu

    def _sample_context(self, event, tree: ttk.Treeview) -> str:
        """Right click: the row under the pointer is chosen (without playing
        it), then the menu."""
        row = tree.identify_row(event.y)
        if row:
            self._quiet = True
            try:
                tree.selection_set(row)
                tree.focus(row)
                tree.update()  # the selection's events arrive now, still quiet
            finally:
                self._quiet = False
        state = "normal" if self.sample_path() else "disabled"
        self._sample_menu.entryconfigure(0, state=state)
        menu_guard.popup(self._sample_menu, event.x_root, event.y_root)
        return "break"

    def sample_path(self) -> str:
        """The file chosen on the right, else the first (with a path) of the
        character or loop folder chosen on the left; "" without one."""
        found = self.selected_sample()
        if found is not None:
            return str(found[1].get("path") or "")
        char = self.selected_char()
        files = self.samples.get(char, {}).get("files") or [] if char else []
        return next((str(f["path"]) for f in files if f.get("path")), "")

    def open_sample_folder(self) -> None:
        """The system's file manager, in the sample's folder."""
        path = self.sample_path()
        host = self.host

        def failed(problem: str) -> None:  # from reveal's thread: through the queue
            host.post("call", {"fn": lambda text: host.say(f"folder: {text}", error=True),
                               "arg": problem})  # fmt: skip

        if not path or not reveal.show(path, failed):
            host.say("no folder for this sample", error=True)

    def _toggle_cue(self) -> None:
        self.host.cue_source(PREVIEWS)

    def pick(self, picker: Callable[[str, int, int], None]) -> None:
        """The next sample chosen (Enter, insert, a double click) goes to
        `picker(char, index, pack)` instead of into the code."""
        self.picker = picker
        self.window.title("Browser – pick a sample (enter)")

    def _picked(self) -> None:
        self.picker = None
        self.window.title("Browser – JamCoder")

    def insert_sample(self) -> None:
        if self.selected_sample() is None and self.files.get_children():
            first = self.files.get_children()[0]
            self.files.selection_set(first)
            self.files.focus(first)
        found = self.selected_sample()
        if found is not None and self.picker is not None:
            if "loop" in found[1]:
                self.host.say("a loop file: no character of a play string", error=True)
                return
            picker = self.picker
            self._picked()
            picker(found[0], int(found[1]["index"]), int(found[1].get("pack", 0)))
            return
        if found is not None and "loop" in found[1]:
            self.host.insert_loop(found[1]["loop"])
        elif found is not None:
            self.host.insert_sample(found[0], found[1]["index"], found[1].get("pack", 0))

    # --- synths -----------------------------------------------------------------------

    def _build_synths(self, frame: tk.Frame) -> None:
        self._bar(
            frame, "synth", self.show_synths, self.preview_synth, self.insert_synth,
            lambda: self._favourite("synth", (self.selected_synth() or (None,))[0],
                                    self.show_synths, self.synths),
            "",  # the buttons say it: space plays, enter inserts, k to the keys
            more=[("→ keys", self.synth_to_keyboard, "the live keyboard plays it · k")],
        )  # fmt: skip
        lists = tk.Frame(frame, bg=self.theme["panel"])
        lists.pack(fill=tk.BOTH, expand=True)
        self.synths = self._tree(lists, {"★": 30, "synth": 150, "role": 100, "load": 50,
                                         "presets": 70, "sound": 330}, height=10)  # fmt: skip
        self.synths.column("#0", width=24, stretch=False)  # shown for the groups only
        self.synths.tag_configure("problem", foreground=self.theme["error"])
        self.synths.tag_configure("head", foreground=self.theme["knob"],
                                  font=(UI_FONT_FAMILY, UI_FONT_SIZE, "bold"))  # fmt: skip
        self.synths.pack(fill=tk.BOTH, expand=True)
        # the presets of the synth chosen above, as a character's files
        self.presets = self._tree(lists, {"preset": 180, "sound": 560}, height=6)
        self.presets.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self._presets_of = ""  # the synth whose presets are listed
        self._preset_names: list[str] = []  # those of the rows
        RowTip(self.synths, self._synth_tip, self.theme, self.font)
        RowTip(self.presets, self._preset_tip, self.theme, self.font)
        self.synths.bind("<<TreeviewSelect>>", lambda e: self._show_synth())
        for tree in (self.synths, self.presets):
            tree.bind("<Double-Button-1>", lambda e: self.insert_synth())
        self.synths.bind("<Right>", self._to_presets)
        self.presets.bind("<Left>", breaking(self._to_synths))
        # back in the upper list the synth itself is meant, not its preset
        self.synths.bind("<FocusIn>", lambda e: self._no_preset(), add=True)
        self.synths.bind("<ButtonPress-1>", lambda e: self._no_preset(), add=True)
        self._synth_menu = self._menu(
            ("open file", self.open_synth_file), ("open folder", self.open_synth_folder),
            ("guide", self.open_guide),
        )  # fmt: skip
        self._preset_menu = self._menu(  # a preset's row: its file, not the synth's
            ("edit presets", self.edit_presets), ("open folder", self.open_preset_folder)
        )
        right = ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",)
        for button in right:
            self.synths.bind(button, self._synth_context)
            self.presets.bind(button, self._preset_context)
        for tree in (self.synths, self.presets):
            self._list_keys(tree, self.preview_synth, self.insert_synth)
            tree.bind("<k>", breaking(self.synth_to_keyboard))
        self.synth_info = self._label(frame, wraplength=720)
        self.synth_info.pack(fill=tk.X, pady=6)
        row = tk.Frame(frame, bg=self.theme["panel"])
        row.pack(fill=tk.X)
        self._label(row, "group by").pack(side=tk.LEFT)
        self.synth_group = tk.StringVar(value="name")
        groups = ttk.Combobox(row, textvariable=self.synth_group, values=list(SYNTH_GROUPS),
                              width=8, state="readonly", font=self.font)  # fmt: skip
        groups.pack(side=tk.LEFT, padx=6)
        groups.bind("<<ComboboxSelected>>", lambda e: self.show_synths())
        self.preset_name = tk.StringVar(value="")
        save = self._button(row, "save preset", self.save_preset)
        save.pack(side=tk.RIGHT)
        Tooltip(save, "the cursor line's sound, under this name", self.theme, self.font)
        self._entry(row, self.preset_name, 14).pack(side=tk.RIGHT, padx=8)
        self._label(row, "preset").pack(side=tk.RIGHT)
        self.show_synths()

    def show_synths(self) -> None:
        """Synths (grouped by role, method or model, or not), below them the
        presets of the one chosen. A search finds names, roles, kinds, models
        and words; or a preset's name: then its synth, and of the presets
        those that match."""
        if "synth" not in self.queries:  # not built yet
            return
        tree = self.synths
        self.language.presets = sounds.load(self.host.config_dir / "presets")
        infos = getattr(self.language, "synth_info", {}) or {}
        args = {
            name: ", ".join(f"{k}={v}" for k, v in self.language.synths[name].items())
            for name in sorted(self.language.synths)
            if name not in NOT_INSTRUMENTS
        }
        query = self.queries["synth"].get().strip().lower()
        texts = {name: synth_search(name, infos.get(name, {}), args[name]) for name in args}
        found = self._names("synth", texts)
        for name in args:
            if (
                query
                and name not in found
                and any(query in p.lower() for p in self.language.presets.get(name, {}))
                and (not self.only["synth"].get() or self.favorites.has_name("synth", name))
            ):
                found.append(name)
        group = self.synth_group.get() if hasattr(self, "synth_group") else "name"
        field = SYNTH_GROUPS.get(group)
        if field:
            found.sort(key=lambda n: (synth_group_of(infos.get(n, {}), field), n))
        selected = self._selected(tree)
        tree.delete(*tree.get_children())
        tree.configure(show="tree headings" if field else "headings")
        heading = None
        for name in found:
            info = infos.get(name, {})
            parent = ""
            if field:
                value = synth_group_of(info, field)
                if value != heading:
                    heading = value
                    tree.insert("", "end", iid=f"§{value}", text="", open=True,
                                values=("", value.lstrip("~")), tags=("head",))  # fmt: skip
                parent = f"§{heading}"
            summary = synth_summary(info) if info else args[name]
            problem = self._problem(name)
            if problem:  # the synth check found something (synth_check.py)
                summary = f"⚠ {problem.split(' (')[0]} · {summary}"
            count = len(self.language.presets.get(name, {})) or ""
            row = (self._star("synth", name), name, info.get("role", ""),
                   synth_load.dots(self._load(name)), count, summary)  # fmt: skip
            tree.insert(parent, "end", iid=name, values=row,
                        tags=("problem",) if problem else ())  # fmt: skip
        if selected and tree.exists(selected):
            tree.selection_set(selected)
            tree.see(selected)
        self._first(tree)
        self.show_presets()

    def show_presets(self) -> None:
        """Below: the presets of the synth chosen; with a search those whose
        name matches, all if none does (it found the synth)."""
        row = self._selected(self.synths) or ""
        synth = "" if row.startswith("§") else row
        kept = self._preset() if synth == self._presets_of else None
        presets = self.language.presets.get(synth, {}) if synth else {}
        query = self.queries["synth"].get().strip().lower()
        names = [n for n in presets if query and query in n.lower()] or list(presets)
        self._presets_of, self._preset_names = synth, names
        rows = [(f"p{n}", (name, sounds.text(presets[name]))) for n, name in enumerate(names)]
        self._fill(self.presets, rows)
        if kept in names:
            self.choose_preset(kept)

    def choose_preset(self, name: str) -> None:
        row = f"p{self._preset_names.index(name)}"
        self.presets.selection_set(row)
        self.presets.focus(row)
        self.presets.see(row)

    def _preset(self) -> str | None:
        row = self._selected(self.presets)
        return self._preset_names[int(row[1:])] if row else None

    def _no_preset(self) -> None:
        self.presets.selection_set(())

    def _to_presets(self, event=None) -> str | None:
        """→ on a synth: to its presets; on a group's heading it unfolds."""
        if not self._preset_names:
            return None
        self._focus_list(self.presets)
        return "break"

    def _to_synths(self) -> None:
        self._focus_list(self.synths)

    def _preset_tip(self, row: str) -> str:
        """A preset's whole sound."""
        name = self._preset_names[int(row[1:])]
        sound = self.language.presets.get(self._presets_of, {}).get(name)
        return f"{self._presets_of}:{name}\n{sounds.text(sound)}" if sound else ""

    def _synth_tip(self, name: str) -> str:
        """The tooltip of a row: how the synth is built and its parameters."""
        if name.startswith("§"):
            return ""
        info = (getattr(self.language, "synth_info", {}) or {}).get(name, {})
        args = ", ".join(f"{k}={v}" for k, v in self.language.synths.get(name, {}).items())
        count = len(self.language.presets.get(name, {}))
        problem = self._problem(name)
        load = synth_load.about(self._load(name), self._file_of(name))
        lines = [f"⚠ {problem}" if problem else "", synth_about(info), load, args,
                 f"{count} presets" if count else ""]  # fmt: skip
        return "\n".join(line for line in lines if line)

    def _load(self, name: str) -> float | None:
        """Its load: from synth_info.json, one's own from the synth check."""
        info = (getattr(self.language, "synth_info", {}) or {}).get(name, {})
        return info.get("load", (getattr(self.host, "synth_loads", None) or {}).get(name))

    def _file_of(self, name: str) -> str:
        return str(getattr(self.language, "synth_files", {}).get(name, ""))

    def _problem(self, name: str) -> str:
        """What the synth check found wrong with the synth; "" if nothing."""
        found = (getattr(self.host, "synth_problems", None) or {}).get(name)
        return found.text() if found is not None else ""

    def selected_synth(self) -> tuple[str, str | None] | None:
        row = self._selected(self.synths)
        if row is None or row.startswith("§"):  # a group's heading
            return None
        return row, self._preset() if row == self._presets_of else None

    def _synth_context(self, event) -> str:
        """Right click: the synth under the pointer is chosen, then the menu
        (its SuperCollider file: how the synth is built)."""
        row = self.synths.identify_row(event.y)
        if row:
            self.synths.selection_set(row)
            self.synths.focus(row)
        state = "normal" if self.synth_file() else "disabled"
        for entry in (0, 1):
            self._synth_menu.entryconfigure(entry, state=state)
        found = self.selected_synth()
        known = found is not None and learn.guide(found[0]) is not None
        self._synth_menu.entryconfigure(2, state="normal" if known else "disabled")
        menu_guard.popup(self._synth_menu, event.x_root, event.y_root)
        return "break"

    def _preset_context(self, event) -> str:
        row = self.presets.identify_row(event.y)
        if row:
            self.presets.selection_set(row)
            self.presets.focus(row)
            menu_guard.popup(self._preset_menu, event.x_root, event.y_root)
        return "break"

    def edit_presets(self) -> None:
        """The chosen synth's own presets file in a tab (made from the built-in ones)."""
        found = self.selected_synth()
        if found is not None:
            self.host._edit_presets(found[0])

    def open_preset_folder(self) -> None:
        folder = self.host.config_dir / "presets"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.host.say(f"folder: {exc}", error=True)
            return
        self._open(str(folder), reveal.open_file)

    def synth_file(self) -> str:
        """The .scd file of the synth chosen; "" without one (play, a synth
        made in Python, an offline backend)."""
        found = self.selected_synth()
        return self._file_of(found[0]) if found is not None else ""

    def _failed(self, what: str):
        host = self.host

        def failed(problem: str) -> None:  # from a thread: through the queue
            host.post("call", {"fn": lambda text: host.say(f"{what}: {text}", error=True),
                               "arg": problem})  # fmt: skip

        return failed

    def open_synth_file(self) -> None:
        """Its .scd in a tab of JamCoder: colours, F1 and completion help reading it."""
        self._in_editor(self.synth_file())

    def open_guide(self) -> None:
        """How one of JamCoder's synths is built, to play through in a tab."""
        found = self.selected_synth()
        path = learn.guide(found[0]) if found is not None else None
        if path is not None:
            self.host.open_lesson(path)

    def open_synth_folder(self) -> None:
        self._open(self.synth_file(), reveal.show)

    def _show_synth(self) -> None:
        if (self._selected(self.synths) or "") != self._presets_of:
            self.show_presets()
        found = self.selected_synth()
        if found is not None:
            # two lines: what it is and how it is built (the rest: the tooltip)
            said = self.language.help(found[0]) or found[0]
            self.synth_info.configure(text="\n".join(said.splitlines()[:2]))

    def _template(self, synth: str, preset: str | None) -> str:
        """The synth's template; with a preset its notes and dur, then the sound."""
        if preset:
            return self.language.preset_template(synth, preset)
        return self.language.synth_template(synth)

    def preview_synth(self) -> None:
        """The synth, a preset's row with the preset's sound (its numbers)."""
        found = self.selected_synth()
        if found is not None:
            self.backend.play_synth(found[0], preset_numbers(self._preset_sound(*found)))

    def _preset_sound(self, synth: str, preset: str | None) -> dict:
        presets = getattr(self.language, "presets", None) or {}
        return dict(presets.get(synth, {}).get(preset) or {}) if preset else {}

    def synth_to_keyboard(self) -> None:
        """The live keyboard plays the chosen synth, a preset's row with its sound."""
        found = self.selected_synth()
        if found is not None:
            self.host.synth_to_keyboard(*found)

    def insert_synth(self) -> None:
        """A new player line; a preset goes into the line at the cursor
        instead, if that plays the synth."""
        found = self.selected_synth()
        if found is None:
            return
        if found[1] and self.host.put_preset(*found):
            return
        self.host.insert_player(found[0], self._template(*found))

    def save_preset(self) -> None:
        """Keep the sound of the player line at the cursor as a preset of its synth."""
        saved = self.host.save_preset(self.preset_name.get() or None)
        if saved:
            self.show_synths()

    # --- effects ----------------------------------------------------------------------

    def _build_effects(self, frame: tk.Frame) -> None:
        self._bar(
            frame, "effect", self.show_effects, None, self.insert_effect,
            lambda: self._favourite("effect", self._selected(self.effects),
                                    self.show_effects, self.effects),
            "name=default",
        )  # fmt: skip
        columns = {"★": 30, "effect": 110, "parameters": 230, "what it does": 350}
        self.effects = self._tree(frame, columns, height=16)
        self.effects.pack(fill=tk.BOTH, expand=True)
        self.effects.bind("<<TreeviewSelect>>", lambda e: self._show_effect())
        self.effects.bind("<Double-Button-1>", lambda e: self.insert_effect())
        self._list_keys(self.effects, None, self.insert_effect)
        self._effect_menu = self._menu(
            ("open file", lambda: self._in_editor(self.effect_file())),
            ("open folder", lambda: self._open(self.effect_file(), reveal.show)),
            ("open definition", lambda: self._open(self.effect_source(), reveal.open_file)),
        )
        right = ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",)
        for button in right:
            self.effects.bind(button, self._effect_context)
        self.effect_info = self._label(frame, wraplength=720)
        self.effect_info.pack(fill=tk.X, pady=6)
        self.show_effects()

    def show_effects(self) -> None:
        if "effect" not in self.queries:
            return
        texts, docs = {}, {}
        for name in sorted(self.language.effects):
            args = self.language.effects[name]
            docs[name] = self.language.params.get(name, {}).get("doc", "")
            texts[name] = ", ".join(f"{k}={v}" for k, v in args.items() if k != "sus")
        rows = [
            (name, (self._star("effect", name), name, texts[name], docs[name]))
            for name in self._names("effect", {n: f"{texts[n]} {docs[n]}" for n in texts})
        ]
        self._fill(self.effects, rows)
        self._first(self.effects)

    def _effect_context(self, event) -> str:
        """Right click: the effect under the pointer is chosen, then the menu:
        the SuperCollider file Renardo wrote for it, its folder, and the
        Python file where all effects are defined."""
        row = self.effects.identify_row(event.y)
        if row:
            self.effects.selection_set(row)
            self.effects.focus(row)
        has = bool(self.effect_file())
        for entry, on in ((0, has), (1, has), (2, bool(self.effect_source()))):
            self._effect_menu.entryconfigure(entry, state="normal" if on else "disabled")
        menu_guard.popup(self._effect_menu, event.x_root, event.y_root)
        return "break"

    def effect_file(self) -> str:
        name = self._selected(self.effects)
        files = getattr(self.language, "effect_files", {})
        return str(files.get(name, "")) if name is not None else ""

    def effect_source(self) -> str:
        return str(getattr(self.language, "effects_source", "") or "")

    def _in_editor(self, path: str) -> None:
        if not path:
            self.host.say("no file for this", error=True)
            return
        self.host.open_file(Path(path))  # it says when it cannot

    def _open(self, path: str, how) -> None:
        """Open a file (`reveal.open_file`) or its folder (`reveal.show`)."""
        what = "folder" if how is reveal.show else "open"
        if not path or not how(path, self._failed(what)):
            self.host.say("no file for this", error=True)

    def _show_effect(self) -> None:
        name = self._selected(self.effects)
        if name is not None:
            self.effect_info.configure(text=self.language.help(name) or name)

    def insert_effect(self) -> None:
        name = self._selected(self.effects)
        if name is not None:
            default = self.language.effects[name].get(name, 0)
            self.host.insert_text(f"{name}={default}")

    # --- scales -----------------------------------------------------------------------

    def _build_scales(self, frame: tk.Frame) -> None:
        self._bar(
            frame, "scale", self._show_scales, None, self.insert_scale,
            lambda: self._favourite("scale", self._selected(self.scale_list),
                                    self._show_scales, self.scale_list),
            "Scale.default = …",
        )  # fmt: skip
        self.scale_list = self._tree(frame, {"★": 30, "scale": 180, "semitones": 450}, height=12)
        self.scale_list.pack(fill=tk.BOTH, expand=True)
        self.scale_list.bind("<<TreeviewSelect>>", lambda e: self._show_scale())
        self.scale_list.bind("<Double-Button-1>", lambda e: self.insert_scale())
        self._list_keys(self.scale_list, None, self.insert_scale)
        self.keys = tk.Canvas(
            frame,
            width=8 * KEY_W + 2,
            height=KEY_H + 2,
            bg=self.theme["panel"],
            highlightthickness=0,
        )
        self.keys.pack(anchor="w", pady=8)
        self._draw_keys(set())

    def _got_scales(self, scales: dict) -> None:
        if self.open:
            self.scales = scales
            self._show_scales()

    def _show_scales(self) -> None:
        steps = {name: " ".join(f"{s:g}" for s in v) for name, v in self.scales.items()}
        self._fill(
            self.scale_list,
            [
                (name, (self._star("scale", name), name, steps[name]))
                for name in self._names("scale", steps)
            ],
        )

    def _draw_keys(self, lit: set[int]) -> None:
        """One octave; the notes of the scale are filled."""
        theme, keys = self.theme, self.keys
        keys.delete("all")
        layout = library.piano_keys()
        for black_pass in (False, True):  # black keys on top
            for semitone, black, x in layout:
                if black != black_pass:
                    continue
                on = semitone % 12 in lit
                width, height = (KEY_W * 0.6, KEY_H * 0.6) if black else (KEY_W, KEY_H)
                fill = theme["knob"] if on else themes.keys(theme)[1 if black else 0]
                keys.create_rectangle(
                    1 + x * KEY_W,
                    1,
                    1 + x * KEY_W + width,
                    1 + height,
                    fill=fill,
                    outline=theme["scroll"],
                    tags=("lit",) if on else (),
                )

    def _show_scale(self) -> None:
        name = self._selected(self.scale_list)
        if name is not None:
            self._draw_keys({int(round(s)) % 12 for s in self.scales.get(name, [])})

    def insert_scale(self) -> None:
        name = self._selected(self.scale_list)
        if name is not None:
            self.host.insert_text(f"Scale.default = Scale.{name}")
