"""The app's commands: the list the menus, the command palette and the
key bindings are made from, the menu bar and the keys."""

from __future__ import annotations

import sys
import tkinter as tk

from . import beat_edit as be
from . import (
    documents,
    keys,
    learn,
    menu_guard,
    panels,
)
from . import piano_edit as pe
from . import sample_edit as se
from .blocks import find_block, line_at, whole
from .keys import breaking
from .theme import UI_FONT_FAMILY, UI_FONT_SIZE
from .widgets import entry_keys

PANIC_KEYS = ("<Control-Shift-period>", "<Control-colon>", "<Control-greater>")

# Menu entries whose keys work in every window (App._global_menu_keys), not
# only in the editor: what does not need the text at the cursor.
GLOBAL_LABELS = frozenset((
    "New", "New text file", "Open…", "Save", "Save as…", "Recording", "Quit",
    "Stop cued players", "All tabs", "Projection full screen", "Commands…",
    "Browser", "Looper", "Settings…",
))  # fmt: skip

# The editor's right-click menu: labels of `_commands`, None a separator.
# Which groups show depends on the place clicked (see `context_labels`).
CONTEXT_RUN = ("Run block", "Run line", "Run block at next bar")
CONTEXT_PLAYER = ("Stop / start player", "Mute player", "Solo player", "Cue / main player")
CONTEXT_CODE = ("Help for word", "Inspect pattern", "Value slider", "MIDI learn")
CONTEXT_EDIT = ("Cut", "Copy", "Paste", "Comment lines in / out", "Toggle bookmark")
# the line's editor: in the right-click menu with the one key for all of them
LINE_EDITORS = ("Sample editor", "Beat editor", "Piano roll")


def context_labels(
    player: bool, selection: bool, sample: bool, beat: bool = False, piano: bool = False
) -> list[str | None]:
    """The right-click menu at a place: with `player` (the line has one),
    `selection` (text is selected), `sample` (a `loop(…)` the sample editor
    opens), `beat` (a `play("…")` the beat editor opens), `piano` (notes
    the piano roll opens)."""
    out: list[str | None] = [*CONTEXT_RUN, None]
    if player:
        out += [
            *CONTEXT_PLAYER,
            None,
            "Try synths…",
            "Preset for this line…",
            "Save preset…",
            "Bounce…",
        ]
        out += ["Remove unused parameters", None]
    out += list(CONTEXT_CODE)
    if sample:
        out.append("Sample editor")
    if beat:
        out.append("Beat editor")
    if piano:
        out.append("Piano roll")
    out += [None, *CONTEXT_EDIT, None]
    out += ["New snippet…"] if selection else []
    out.append("Insert snippet…")
    return out


def find_commands(menus: list, labels: list[str | None]) -> list[tuple | None]:
    """The entries of `menus` (as `_commands` gives them) for `labels`, in
    their order. A label no menu has now is left out, and so are separators
    that would then stand at an end or twice."""
    found: dict[str, tuple] = {}

    def walk(items: list) -> None:
        for item in items:
            if item is None:
                continue
            if len(item) == 2:
                walk(item[1])
            else:
                found.setdefault(item[0], item)

    for _title, items in menus:
        walk(items)
    out: list[tuple | None] = []
    for label in labels:
        if label is None:
            if out and out[-1] is not None:
                out.append(None)
        elif label in found:
            out.append(found[label])
    while out and out[-1] is None:
        out.pop()
    return out


class CommandsPart:
    """Mixed into `App` (commands, menus, keys); uses its tabs, backend and settings."""

    def _commands(self) -> list[tuple[str, list[tuple]]]:
        """Menus as (label, accelerator text, key sequences, command); None = separator."""
        caps = self.backend.capabilities
        run = [
            ("Run block", "Ctrl+Enter", ["<Control-Return>"], lambda: self.run(find_block)),
            ("Run line", "Alt+Enter", ["<Alt-Return>"], lambda: self.run(line_at)),
            ("Run all", "Ctrl+Shift+Enter", ["<Control-Shift-Return>"], lambda: self.run(whole)),
        ]
        if caps.quantized_execute:
            run.append(
                (
                    "Run block at next bar",
                    "Ctrl+Alt+Enter",
                    ["<Control-Alt-Return>"],
                    lambda: self.run(find_block, quantize="bar"),
                )
            )
        if caps.players:
            run += [
                None,
                ("Mute player", "Ctrl+M", ["<Control-m>"], lambda: self.player_key("M")),
                ("Solo player", "Ctrl+Shift+M", ["<Control-M>"], lambda: self.player_key("solo")),
                ("Stop / start player", "F10", ["<F10>"], lambda: self.player_key("S")),
                (
                    "Stop / start player at bar",
                    "Shift+F10",
                    ["<Shift-F10>"],
                    lambda: self.player_key("R"),
                ),
            ]
        if caps.cue:
            run += [
                None,
                ("Run block into cue", "Alt+Shift+Enter", ["<Alt-Shift-Return>"], self.run_cue),
                ("Cue / main player", "Ctrl+Shift+H", ["<Control-H>"], self.cue_key),
                ("Stop cued players", "Ctrl+Alt+.", ["<Control-Alt-period>"], self.stop_cued),
                ("Cue keyboard", "", [], lambda: self.cue_source("@keyboard")),
                ("Cue input", "", [], lambda: self.cue_source("@input")),
            ]
        run += [
            None,
            ("Stop all", "Ctrl+.", ["<Control-period>"], self.stop_all),
            # Shift turns the period into ':' (German layout) or '>' (US)
            ("Panic", "Ctrl+Shift+.", [*PANIC_KEYS], self.panic),
            ("Restart last players", "Ctrl+Shift+F10", [], self.restart_players),
            None,
            ("Play / pause sequence", "Ctrl+Shift+F8", [], self.toggle_sequence),
            (
                "Launcher slots",  # bound in _panel_keys
                [
                    (f"Slot {n}", f"Alt+{n % 10}", [], lambda n=n: self.launch(n))
                    for n in range(1, 11)
                ],
            ),
            ("Metronome on / off", "F12", [], self.toggle_metronome),
        ]
        return [
            (
                "File",
                [
                    ("New", "Ctrl+N", ["<Control-n>"], self.new_file),
                    ("New text file", "Ctrl+Shift+N", ["<Control-N>"], self.new_text_file),
                    ("New synth…", "", [], self.new_synth),
                    ("Open…", "Ctrl+O", ["<Control-o>"], self.open_dialog),
                    ("Save", "Ctrl+S", ["<Control-s>"], self.save),
                    ("Save as…", "Ctrl+Shift+S", ["<Control-S>"], self.save_as),
                    ("Restore autosave", "", [], self.restore_autosave),
                    None,
                    # a copy of the text to go back to (launcher scenes are # [scene])
                    ("Save snapshot", "Ctrl+Alt+S", ["<Control-Alt-s>"], self.save_scene),
                    ("Snapshots…", "", [], self.scene_palette),
                    None,
                    ("Close tab", "Ctrl+W", ["<Control-w>"], self.close_tab),
                    ("Quit", "Ctrl+Q", ["<Control-q>"], self.close),
                ],
            ),
            (
                "Edit",
                [
                    ("Undo", "Ctrl+Z", ["<Control-z>"], lambda: self._text_event("<<Undo>>")),
                    (
                        "Redo",
                        "Ctrl+Shift+Z",
                        ["<Control-Z>", "<Control-y>"],
                        lambda: self._text_event("<<Redo>>"),
                    ),
                    None,
                    ("Cut", "Ctrl+X", [], lambda: self._text_event("<<Cut>>")),
                    ("Copy", "Ctrl+C", [], lambda: self._text_event("<<Copy>>")),
                    ("Paste", "Ctrl+V", [], lambda: self._text_event("<<Paste>>")),
                    ("Select all", "Ctrl+A", ["<Control-a>"], self.select_all),
                    None,
                    (
                        "Find",
                        [
                            ("Find…", "Ctrl+F", ["<Control-f>"], lambda: self._find(False)),
                            (
                                "Replace…",
                                "Ctrl+R",
                                ["<Control-r>", "<Control-h>"],  # Ctrl+H: as elsewhere
                                lambda: self._find(True),
                            ),
                            ("Find next", "Ctrl+G", ["<Control-g>"], lambda: self._find_next(1)),
                            (
                                "Find previous",
                                "Ctrl+Shift+G",
                                ["<Control-G>"],
                                lambda: self._find_next(-1),
                            ),
                            None,
                            ("Go to line…", "Alt+G", ["<Alt-g>"], self.goto_line),
                            ("Go to player…", "Ctrl+Shift+O", ["<Control-O>"], self.player_palette),
                        ],
                    ),
                    None,
                    (
                        "Lines",
                        [
                            ("Indent", "Ctrl+I", ["<Control-i>"], lambda: self._shift(False)),
                            (
                                "Unindent",
                                "Ctrl+Shift+I",
                                ["<Control-I>"],
                                lambda: self._shift(True),
                            ),
                            (
                                "Comment lines in / out",
                                "Ctrl+/",
                                ["<Control-slash>", "<Control-numbersign>"],
                                self.comment_line,
                            ),
                            (
                                "Move lines up",
                                "Ctrl+Shift+Up",
                                ["<Control-Shift-Up>"],
                                lambda: self._on_tab("move_lines", -1),
                            ),
                            (
                                "Move lines down",
                                "Ctrl+Shift+Down",
                                ["<Control-Shift-Down>"],
                                lambda: self._on_tab("move_lines", 1),
                            ),
                            (
                                "Arguments one per line / on one line",
                                "Ctrl+J",
                                ["<Control-j>"],
                                self.arguments_lines,
                            ),
                            (
                                "Duplicate lines",
                                "Ctrl+Shift+D",
                                ["<Control-D>"],
                                lambda: self._on_tab("duplicate_lines"),
                            ),
                            (
                                "Delete lines",
                                "Ctrl+Shift+K",
                                ["<Control-K>"],
                                lambda: self._on_tab("delete_lines"),
                            ),
                        ],
                    ),
                    ("Duplicate block", "Ctrl+D", ["<Control-d>"], self.duplicate_block),
                    ("Next block", "Ctrl+Down", ["<Control-Down>"], lambda: self.goto_block(1)),
                    ("Previous block", "Ctrl+Up", ["<Control-Up>"], lambda: self.goto_block(-1)),
                    None,
                    (
                        "Bookmarks",
                        [
                            ("Toggle bookmark", "Ctrl+B", ["<Control-b>"], self.toggle_bookmark),
                            ("Next bookmark", "F3", ["<F3>"], lambda: self.goto_bookmark(1)),
                            (
                                "Previous bookmark",
                                "Shift+F3",
                                ["<Shift-F3>"],
                                lambda: self.goto_bookmark(-1),
                            ),
                            ("Bookmarks…", "", [], self.bookmark_palette),
                            ("Clear bookmarks", "", [], self.clear_bookmarks),
                        ],
                    ),
                ],
            ),
            (
                "Code",
                [
                    ("Complete", "Ctrl+Space", ["<Control-space>"], self.complete),
                    ("Inspect pattern", "Alt+I", ["<Alt-i>"], self.inspect),
                    None,
                    (
                        "Snippets",
                        [
                            ("Insert snippet…", "Ctrl+K", ["<Control-k>"], self.snippet_palette),
                            ("New snippet…", "Ctrl+Alt+N", ["<Control-Alt-n>"], self.new_snippet),
                            ("Edit snippet…", "", [], self.edit_snippet),
                        ],
                    ),
                    (
                        "Macros",
                        [
                            ("Macros…", "", [], self.macro_palette),
                            ("New macro…", "", [], self.new_macro),
                            ("Edit macro…", "", [], self.edit_macro),
                        ],
                    ),
                    (
                        "Remove unused parameters",
                        "Ctrl+Shift+U",
                        ["<Control-U>"],
                        self.remove_unheard,
                    ),
                    ("Try synths…", "Ctrl+Alt+H", [], self.try_synths),
                    (
                        "Presets",
                        [
                            (
                                "Preset for this line…",
                                "Ctrl+Shift+P",
                                ["<Control-P>"],
                                self.choose_preset,
                            ),
                            ("Save preset…", "Ctrl+Shift+W", ["<Control-W>"], self.save_preset),
                            ("Save effects as :name…", "", [], self.save_effects),
                            ("Edit presets…", "", [], self.edit_presets),
                            ("Import amsynth banks", "", [], self.import_amsynth),
                            ("Import DX7 cartridges", "", [], self.import_dx7),
                            ("Import DX7 folder…", "", [], self.import_dx7_folder),
                        ],
                    ),
                    ("Insert banner…", "", [], self.insert_banner),
                    None,
                    ("Number up", "Alt+Up", [], lambda: self._step(1)),
                    ("Number down", "Alt+Down", [], lambda: self._step(-1)),
                    ("Value slider", "Ctrl+E", ["<Control-e>"], self.value_slider),
                    ("MIDI learn", "Ctrl+L", ["<Control-l>"], self.midi_learn),
                    None,
                    (
                        "Older version of block",
                        "Alt+PgUp",
                        ["<Alt-Prior>"],
                        lambda: self.block_version(-1),
                    ),
                    (
                        "Newer version of block",
                        "Alt+PgDn",
                        ["<Alt-Next>"],
                        lambda: self.block_version(1),
                    ),
                ],
            ),
            ("Run", run),
            (
                "View",
                [
                    (
                        "Larger font",
                        "Ctrl++",
                        ["<Control-plus>", "<Control-equal>", "<Control-KP_Add>"],
                        lambda: self.set_font_size(self.font_size + 1),
                    ),
                    (
                        "Smaller font",
                        "Ctrl+-",
                        ["<Control-minus>", "<Control-KP_Subtract>"],
                        lambda: self.set_font_size(self.font_size - 1),
                    ),
                    (
                        "Reset font",
                        "Ctrl+0",
                        ["<Control-Key-0>", "<Control-KP_0>", "<Control-KP_Insert>"],
                        lambda: self.set_font_size(documents.FONT_DEFAULT),
                    ),
                    None,
                    (
                        "Next tab",
                        "Ctrl+Tab",
                        ["<Control-Tab>", "<Control-Next>"],
                        lambda: self.cycle_tab(1),
                    ),
                    (
                        "Previous tab",
                        "Ctrl+Shift+Tab",
                        ["<Control-Shift-Tab>", *self._iso_left_tab(), "<Control-Prior>"],
                        lambda: self.cycle_tab(-1),
                    ),
                    (
                        "All tabs",
                        "Ctrl+Shift+A",
                        ["<Control-Shift-A>", "<Control-Shift-a>"],
                        self.tab_list,
                    ),  # fmt: skip
                    # what shows something is here; what does something in Tools
                    None,
                    ("Mixer", "F6 · Ctrl+Alt+M", [], lambda: self.toggle_view("mixer")),
                    ("Player", "F7 · Ctrl+Alt+P", [], lambda: self.toggle_view("player")),
                    ("Controls", "Shift+F7 · Ctrl+Alt+C", [], lambda: self.toggle_view("controls")),
                    ("Launcher", "F8 · Ctrl+Alt+G", [], lambda: self.toggle_view("launcher")),
                    ("Sequence", "Ctrl+F8 · Ctrl+Alt+A", [], lambda: self.toggle_view("sequence")),
                    ("Next view", "Shift+F6", [], self.switch_control_view),
                    ("Fold / unfold view", "Ctrl+Alt+V", [], self.toggle_views),
                    ("Player controls as in code", "", [], self.sort_controls),
                    ("Keyboard", "F9 · Ctrl+Alt+K", ["<F9>"], self.toggle_keyboard),
                    ("Visuals on / off", "Ctrl+Alt+U", [], self.toggle_visuals),
                    None,
                    ("Projection", "F5", [], self.toggle_projection),  # the key: projection_key
                    (
                        "Projection full screen",
                        "Shift+F5",
                        ["<Shift-F5>"],
                        self.projection_fullscreen,
                    ),
                ],
            ),
            (
                "Tools",
                [
                    ("Commands…", "Ctrl+P", ["<Control-p>"], self.command_palette),
                    None,
                    ("Browser", "F2 · Ctrl+Alt+B", ["<F2>"], self.show_browser),
                    ("Sample editor", "Shift+F8 · Ctrl+Alt+W", [], self.open_sample_editor),
                    (
                        "Editor for this line",
                        "Ctrl+Alt+E",
                        ["<Control-Alt-e>"],
                        self.open_line_editor,
                    ),  # fmt: skip
                    ("Beat editor", "Ctrl+Alt+D", [], self.open_beat_editor),
                    ("Piano roll", "Ctrl+Alt+I", [], self.open_piano_roll),
                    ("Circle of fifths", "Ctrl+Alt+F", [], self.open_fifths),
                    ("Looper", "Shift+F11 · Ctrl+Alt+O", ["<Shift-F11>"], self.toggle_loop_record),
                    ("Bounce…", "Ctrl+Shift+B", ["<Control-B>"], self.open_bounce),
                    (
                        "Recording",
                        "Shift+F12 · Ctrl+Alt+R",
                        ["<Shift-F12>"],
                        self.toggle_record_window,
                    ),
                    None,
                    (
                        "Keyboard options",  # playing live, with the window open or not
                        [
                            (
                                "Next live synth",
                                "Shift+F9",
                                ["<Shift-F9>"],
                                lambda: self.step_live_synth(1),
                            ),
                            (
                                "Previous live synth",
                                "Ctrl+Shift+F9",
                                ["<Control-Shift-F9>"],
                                lambda: self.step_live_synth(-1),
                            ),
                            ("Arpeggiator on / off", "Alt+F9", ["<Alt-F9>"], self.toggle_arp),
                            (
                                "Arpeggio to code",
                                "Alt+Shift+F9",
                                ["<Alt-Shift-F9>"],
                                self.arp_to_code,
                            ),
                        ],
                    ),
                    None,
                    ("Settings…", "Ctrl+,", ["<Control-comma>"], self.show_settings),
                    ("Theme…", "", [], self.show_theme_maker),
                    ("Projection settings…", "", [], self.projection_settings),
                ],
            ),
            (
                "Help",
                [
                    ("Help for word", "F1", ["<F1>"], self.show_help),
                    ("Keys…", "", [], self.key_palette),
                    None,
                    ("Tutorials…", "", [], lambda: self.lesson_palette("tutorials")),
                    ("Examples…", "", [], lambda: self.lesson_palette("examples")),
                    ("JamCoder's synths…", "", [], lambda: self.lesson_palette("synths")),
                    ("Cheat sheet", "", [], lambda: self.open_lesson(learn.CHEATSHEET)),
                    None,
                    ("Check setup", "", [], self.show_setup),
                    ("Check synths again", "", [], self.check_synths_again),
                    ("JamCoder manual", "", [], self.open_manual),
                    ("JamCoder on GitHub", "", [], self.open_home),
                    ("About JamCoder", "", [], self.show_about),
                ],
            ),
        ]

    def _visuals_menu(self, view: tk.Menu, colors: dict) -> None:
        """Where the cards stand, what they show and what moves."""
        if not self.backend.capabilities.note_events:
            return
        menu = tk.Menu(view, tearoff=False, **colors)
        groups = (
            (
                self.visuals_at,
                (
                    ("comments", "Only where a comment asks"),
                    ("below", "Below every player"),
                    ("behind", "Behind every player"),
                ),
            ),
            (
                self.visuals_show,
                (
                    ("punchcard", "Punchcard"),
                    ("spectrum", "Spectrum"),
                    ("both", "Punchcard and spectrum"),
                    ("level", "Level"),
                    ("scope", "Scope"),
                    ("keyboard", "Keyboard"),
                ),
            ),
            (self.visuals_move, (("line", "Moving line"), ("notes", "Fixed line"))),
        )
        for n, (variable, choices) in enumerate(groups):
            if n:
                menu.add_separator()
            for value, label in choices:
                menu.add_radiobutton(
                    label=label,
                    variable=variable,
                    value=value,
                    command=self.visuals_changed,
                    selectcolor=self.theme["fg"],
                )
        view.add_cascade(label="Visuals show", menu=menu)

    def _build_menu(self) -> None:
        theme = self.theme
        colors = {
            "bg": theme["panel"],
            "fg": theme["fg"],
            "activebackground": theme["select"],
            "activeforeground": theme["fg"],
            "borderwidth": 0,
            "font": (UI_FONT_FAMILY, UI_FONT_SIZE),
        }
        menubar = tk.Menu(self.root, **colors)
        self._bindings: list[tuple[str, object]] = []
        menus: dict[str, tk.Menu] = {}

        def fill(menu: tk.Menu, items: list) -> None:
            for item in items:
                if item is None:
                    menu.add_separator()
                elif len(item) == 2:  # (label, items): a submenu
                    sub = tk.Menu(menu, tearoff=False, **colors)
                    fill(sub, item[1])
                    menu.add_cascade(label=item[0], menu=sub)
                else:
                    label, accelerator, sequences, command = item
                    menu.add_command(label=label, accelerator=accelerator, command=command)
                    self._bindings += [(sequence, command) for sequence in sequences]

        for title, items in self._commands():
            menu = tk.Menu(menubar, tearoff=False, **colors)
            fill(menu, items)
            if title != "Help":  # that one comes last, after the menus built below
                menubar.add_cascade(label=title, menu=menu)
            menus[title] = menu
        recent = tk.Menu(menus["File"], tearoff=False, **colors)
        recent.configure(postcommand=lambda: self._fill_recent(recent))
        menus["File"].insert_cascade(2, label="Open recent", menu=recent)
        view = menus["View"]
        check = {"selectcolor": theme["fg"]}
        view.add_separator()
        caps = self.backend.capabilities
        shows = [
            ("Toolbar", "", self.show_toolbar, self.set_toolbar, True),
            ("Console", "F4 · Ctrl+Alt+J", self.show_console, self._console_toggled, True),
            ("OSC stream", "Shift+F4", self.osc_on, self._osc_toggled, True),
            (
                "Player switches in the margin",
                "",
                self.show_player_strip,
                self._player_strip_toggled,
                caps.players,
            ),
        ]
        for label, accelerator, variable, command, wanted in shows:
            if wanted:
                view.add_checkbutton(
                    label=label,
                    accelerator=accelerator,
                    variable=variable,
                    command=command,
                    **check,
                )
        self._visuals_menu(view, colors)
        arrange = tk.Menu(view, tearoff=False, **colors)
        places = [
            ("Console", self.console_place, panels.SIDES, self.set_console_side),
            ("OSC stream", self.osc_place, panels.OSC_SIDES, self.set_osc_side),
        ]
        for n, (name, variable, sides, setter) in enumerate(places):
            if n:
                arrange.add_separator()
            for side in sides:
                arrange.add_radiobutton(
                    label=f"{name} {'in a window' if side == 'window' else f'at the {side}'}",
                    variable=variable,
                    value=side,
                    command=lambda setter=setter, side=side: setter(side),
                    **check,
                )
        if self.backend.capabilities.keyboard:
            arrange.add_separator()
            arrange.add_checkbutton(
                label="Keyboard in a window",
                variable=self.detach_keyboard,
                command=self._keyboard_detach_toggled,
                **check,
            )
        arrange.add_separator()
        for edge in ("right", "bottom"):
            arrange.add_checkbutton(
                label=f"Auto-hide at the {edge}",
                variable=self.auto_hide[edge],
                command=lambda edge=edge: self._auto_hide_toggled(edge),
                **check,
            )
        view.add_cascade(label="Arrange", menu=arrange)
        view.add_command(label="Full screen", accelerator="F11", command=self.toggle_fullscreen)
        view.add_command(label="Clear console", command=self.clear_log)
        self._bindings += self._panel_keys()
        runtime = menus["Run"]  # the engine: its state is in the status line
        runtime.add_separator()
        runtime.add_command(  # stops the music: the key wants a second press
            label="Restart engine", accelerator="Ctrl+Shift+R ×2", command=self.restart_engine
        )
        runtime.add_checkbutton(
            label="Keep engine running on quit",
            variable=self.keep_runtime,
            selectcolor=theme["fg"],
            command=self._keep_runtime_toggled,
        )
        together = tk.Menu(menubar, tearoff=False, **colors)
        together.add_command(label="Host session", command=self.host_dialog)
        together.add_command(label="Join session…", command=self.join_dialog)
        together.add_command(label="Remove guest…", command=self.remove_guest)
        together.add_command(label="Leave session", command=self.leave_session)
        menubar.add_cascade(label="Session", menu=together)
        menubar.add_cascade(label="Help", menu=menus["Help"])
        self._underline(menubar, "gi")  # Alt+letter opens a menu, a letter picks an entry
        self.root.configure(menu=menubar)
        menu_guard.install(self.root)  # Wayland: a menu left open over another program
        entry_keys(self.root)  # Ctrl+A, Ctrl+End in fields

    @classmethod
    def _underline(cls, menu: tk.Menu, avoid: str = "") -> None:
        """Every entry gets its letter, in submenus too; the menu bar none of
        `avoid` (Alt+G and Alt+I are commands)."""
        last = menu.index("end")
        entries = range(0 if last is None else last + 1)
        labels = [
            None if menu.type(i) in ("separator", "tearoff") else menu.entrycget(i, "label")
            for i in entries
        ]
        for i, index in zip(entries, keys.underlines(labels, avoid), strict=True):
            if index >= 0:
                menu.entryconfigure(i, underline=index)
            if menu.type(i) == "cascade":
                cls._underline(menu.nametowidget(menu.entrycget(i, "menu")))

    def _bind_keys(self, widget: tk.Misc) -> None:
        """Bind shortcuts on the Text itself, so they beat its default bindings."""
        for sequence, command in self._bindings:
            for each in keys.caps_safe(sequence):  # Caps Lock does not change the key
                widget.bind(each, breaking(command))

    def _bind_context_menu(self, tab) -> None:
        """Right click in the editor: the commands for that place."""
        text = tab.text
        right = ("<Button-3>", "<Button-2>") if sys.platform == "darwin" else ("<Button-3>",)
        for sequence in right:
            text.bind(sequence, lambda event, tab=tab: self.context_menu(tab, event))

    def open_line_editor(self) -> None:
        """Ctrl+Alt+E: the editor for the player at the cursor, by what it
        plays: `play("…")` the beat editor, `loop(…)` the sample editor,
        notes the piano roll."""
        tab = self.tab
        if tab is None:
            return
        text, line = tab.get_text(), tab.cursor_line
        if be.find(text, line) is not None:
            self.open_beat_editor()
        elif se.find(text, line) is not None:
            self.open_sample_editor()
        elif pe.find(text, line) is not None:
            self.open_piano_roll()
        else:
            self.say("no player line here: Tools > Beat editor / Piano roll for a new one")

    def context_menu(self, tab, event=None) -> tk.Menu:
        """The editor's right-click menu at the mouse (or the cursor). A click
        outside the selection moves the cursor there first, as most editors do."""
        text = tab.text
        if event is not None:
            here = text.index(f"@{event.x},{event.y}")
            inside = bool(text.tag_ranges("sel")) and (
                text.compare("sel.first", "<=", here) and text.compare(here, "<", "sel.last")
            )
            if not inside:
                text.tag_remove("sel", "1.0", tk.END)
                text.mark_set(tk.INSERT, here)
        text.focus_set()
        selection = bool(text.tag_ranges("sel"))
        sample = se.find(tab.get_text(), tab.cursor_line) is not None
        beat = be.find(tab.get_text(), tab.cursor_line) is not None
        piano = pe.find(tab.get_text(), tab.cursor_line) is not None
        labels = context_labels(tab.player_at_cursor() is not None, selection, sample, beat, piano)
        theme = self.theme
        menu = tk.Menu(
            text,
            tearoff=False,
            bg=theme["panel"],
            fg=theme["fg"],
            activebackground=theme["select"],
            activeforeground=theme["fg"],
            borderwidth=0,
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
        )
        for item in find_commands(self._commands(), labels):
            if item is None:
                menu.add_separator()
            else:
                label, accelerator, _, command = item
                if label in LINE_EDITORS:  # the editor for this line: one key
                    accelerator = "Ctrl+Alt+E"
                menu.add_command(label=label, accelerator=accelerator, command=command)
        self._context = menu  # for tests
        if event is not None:
            menu_guard.popup(menu, event.x_root, event.y_root)
        return menu
