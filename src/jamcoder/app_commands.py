"""The app's commands: the list the menus, the command palette and the
key bindings are made from, the menu bar and the keys."""

from __future__ import annotations

import tkinter as tk

from . import (
    documents,
    keys,
    learn,
    menu_guard,
    panels,
)
from .blocks import find_block, line_at, whole
from .keys import breaking
from .theme import FONT_FAMILY, UI_FONT_SIZE

PANIC_KEYS = ("<Control-Shift-period>", "<Control-colon>", "<Control-greater>")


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
                    ("Save scene", "Ctrl+Alt+S", ["<Control-Alt-s>"], self.save_scene),
                    ("Scenes…", "", [], self.scene_palette),
                    None,
                    (
                        "Recording…",
                        "Shift+F12 · Ctrl+Alt+R",
                        ["<Shift-F12>"],
                        self.toggle_record_window,
                    ),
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
                            ("Replace…", "Ctrl+H", ["<Control-h>"], lambda: self._find(True)),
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
                                "Delete lines",
                                "Ctrl+Shift+K",
                                ["<Control-K>"],
                                lambda: self._on_tab("delete_lines"),
                            ),
                        ],
                    ),
                    ("Duplicate block", "Ctrl+D", ["<Control-d>"], self.duplicate_block),
                    (
                        "Duplicate lines",
                        "Ctrl+Shift+D",
                        ["<Control-D>"],
                        lambda: self._on_tab("duplicate_lines"),
                    ),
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
                            ("New snippet…", "", [], self.new_snippet),
                            ("Edit snippet…", "", [], self.edit_snippet),
                        ],
                    ),
                    ("Insert banner…", "", [], self.insert_banner),
                    None,
                    ("Number up", "Alt+Up", [], lambda: self._step(1)),
                    ("Number down", "Alt+Down", [], lambda: self._step(-1)),
                    ("Value slider", "Ctrl+E", ["<Control-e>"], self.value_slider),
                    ("MIDI learn", "Ctrl+L", ["<Control-l>"], self.midi_learn),
                    ("Player controls as in code", "", [], self.sort_controls),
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
                        ["<Control-Key-0>"],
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
                    # what shows something is here; what does something in Tools
                    None,
                    ("Mixer", "F6 · Ctrl+Alt+M", [], lambda: self.toggle_view("mixer")),
                    ("Player", "F7 · Ctrl+Alt+P", [], lambda: self.toggle_view("player")),
                    ("Controls", "Shift+F7 · Ctrl+Alt+C", [], lambda: self.toggle_view("controls")),
                    ("Launcher", "F8 · Ctrl+Alt+G", [], lambda: self.toggle_view("launcher")),
                    ("Next view", "Shift+F6", [], self.switch_control_view),
                    ("Keyboard", "F9 · Ctrl+Alt+K", ["<F9>"], self.toggle_keyboard),
                    None,
                    ("Projection", "F5", [], self.toggle_projection),  # the key: projection_key
                    (
                        "Projection fullscreen",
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
                    ("Sample editor", "Shift+F8", [], self.open_sample_editor),
                    ("Looper", "Shift+F11 · Ctrl+Alt+O", ["<Shift-F11>"], self.toggle_loop_record),
                    None,
                    (
                        "Keyboard",  # playing live, with the window open or not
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
                    ("Cheat sheet", "", [], lambda: self.open_lesson(learn.CHEATSHEET)),
                    None,
                    ("Check setup…", "", [], self.show_setup),
                    ("JamCoder on GitHub", "", [], self.open_home),
                    ("About JamCoder", "", [], self.show_about),
                ],
            ),
        ]

    def _build_menu(self) -> None:
        theme = self.theme
        colors = {
            "bg": theme["panel"],
            "fg": theme["fg"],
            "activebackground": theme["select"],
            "activeforeground": theme["fg"],
            "borderwidth": 0,
            "font": (FONT_FAMILY, UI_FONT_SIZE),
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
        together.add_command(label="Leave session", command=self.leave_session)
        menubar.add_cascade(label="Session", menu=together)
        menubar.add_cascade(label="Help", menu=menus["Help"])
        self._underline(menubar, "gi")  # Alt+letter opens a menu, a letter picks an entry
        self.root.configure(menu=menubar)
        menu_guard.install(self.root)  # Wayland: a menu left open over another program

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
            widget.bind(sequence, breaking(command))
