"""One editor tab: Tk Text with line numbers and syntax tags.

What to colour comes from `highlight.Highlighter`, what a block is from
`blocks`, file handling from `documents`. Notes, numbers and sliders are in
editor_live, shared editing in editor_shared.
"""

from __future__ import annotations

import contextlib
import itertools
import re
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont
from tkinter import ttk

from . import (
    arg_lines,
    bookmarks,
    collab,
    editing,
    indent,
    launcher,
    note_complete,
    pattern_eval,
    snippets,
    sounds,
)
from .blocks import Block, find_block
from .documents import Document
from .editor_live import InlineSlider, LivePart
from .editor_shared import SharedPart
from .find_bar import FindBar
from .highlight import TAGS, Highlighter
from .keys import breaking
from .language import AUTO_CHARS, Language, PlayerLine, Problem, in_string, opens_by_itself
from .piano_edit import semitone
from .popups import CompletionPopup, HelpPopup, NoteHeights, NoteMark
from .theme import DARK, FONT_FAMILY, blend
from .tkindex import at, offset, position
from .track_colours import SCREEN
from .visuals_view import Visuals

HIGHLIGHT_DELAY_MS = 30  # bundle fast typing into one pass
LINT_DELAY_MS = 400
# The switch "at the bar" is R inside (as on the nanoKONTROL2) and B in the strip:
# R reads as "record" there.
STRIP_LETTERS = {"R": "B"}
EMPTY_HINT = (
    "Ctrl+Enter runs the block at the cursor  ·  Ctrl+. stops everything\n"
    "Ctrl+Space completes  ·  Ctrl+P all commands  ·  Help > Tutorials"
)
COMPLETE_WINDOW = 200  # lines above and below the cursor that completion sees
DIMMED = ("ok", "knob", "warn", "led_on", "muted")  # what a strip lights, dimmed elsewhere
BRACKET_WINDOW = 60  # lines above and below the cursor searched for a bracket's partner
PAIR_CHARS = "([{)]}\"'"  # typed with their partner, or over it
INDENT = "    "
_serial = itertools.count(1)


class Host:
    """What a tab asks of the window around it. The default does nothing."""

    def tab_player(self, tab, player: PlayerLine, letter: str) -> None: ...

    def tab_live(self, tab, line: int, col: int) -> None: ...

    def tab_slider(self, tab, slider_id: str, value: float) -> None: ...

    def tab_escape(self, tab) -> None: ...

    def tab_failed(self, tab, text: str) -> None:
        """Something in the tab went wrong and was skipped (for the log)."""

    def tab_learn(self, tab) -> bool:
        """MIDI learn at the tab's cursor; False: there is nothing to learn from."""
        return False

    def note_scale(self, name: str | None = None) -> tuple[list, float, int]:
        """(semitones of the scale, root, octave) for the note heights."""
        return [0, 2, 4, 5, 7, 9, 11], 0.0, 5

    def tempo(self) -> float:
        return 120.0

    def loop_file(self, name: str, on_done: Callable[[str], None]) -> None:
        """The path of the file `loop("name")` plays, "" if there is none."""

    def sound_of(self, path: str, on_done: Callable) -> None:
        """Its outline (audio_file.Sound) or None, later."""

    def note_result(self, code: str, on_done) -> None:
        """What the note expression `code` plays (pattern_eval.Result or None),
        to `on_done`, now or later."""
        on_done(pattern_eval.offline(code))


CONTROL = 0x4  # the Ctrl bit in a Tk event's state
# keys that type nothing open no completion: F1's help would be covered
_QUIET_KEYS = {"Up", "Down", "Return", "KP_Enter", "Tab", "Escape", "space"} | {
    f"F{n}" for n in range(1, 25)
}
_MOVE_KEYS = {"Left", "Right", "Home", "End", "Prior", "Next"}
_MODIFIER_KEYS = {
    "Shift_L",
    "Shift_R",
    "Control_L",
    "Control_R",
    "Alt_L",
    "Alt_R",
    "Super_L",
    "Super_R",
    "Meta_L",
    "Meta_R",
    "Caps_Lock",
    "ISO_Level3_Shift",
    "Mode_switch",
}


PLAIN_SUFFIXES = (".txt", ".md")  # text to edit, not code to run


class EditorTab(LivePart, SharedPart, ttk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        document: Document,
        font_size: int,
        on_change: Callable[[EditorTab], None],
        theme: dict = DARK,
        language: Language | None = None,
        on_info: Callable[[EditorTab, str, bool], None] | None = None,
        host: Host | None = None,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self.theme = theme
        self.on_change = on_change
        self.language = language or Language()
        self.on_info = on_info or (lambda tab, text, warn: None)
        self.host = host or Host()
        self.find: FindBar | None = None  # made with the first Ctrl+F
        self.auto_complete = AUTO_CHARS  # letters before the list opens by itself; 0: never
        self.note_heights = True  # each note's height at its number while a list is typed
        self._heights_job: str | None = None
        self.note_result = "layer"  # where an expression's result goes: layer, behind
        self._result_for: tuple | None = None  # the expression asked for last
        self.auto_pair = True  # ( [ { " ' come with their partner
        self._marks_job: str | None = None  # the matching bracket and the same words, soon
        self._typed: tuple[int, float] | None = None  # kind of the last typed character, when
        self.ruler_column = 0  # the thin line after this many characters; 0: none
        self.autofold = False  # the settings' say; the file's `# [autofold]` wins
        self._line_seen: str | None = None  # the cursor's line as it came there (mark "seen")
        self.setup_pending = False  # its `# [setup]` blocks wait for the engine (app_files)
        self._folding = False
        self.block_colours: dict[int, str] = {}  # line -> #rrggbb: a thin line beside the code
        self.elsewhere: frozenset[int] = frozenset()  # lines whose player another line started
        self._origin = 6  # x of column 0 (the text's padx), less any sideways scroll
        self._failures: set[tuple[str, str]] = set()  # reported once each
        self.serial = next(_serial)
        self.players: list[PlayerLine] = []
        self.player_states: dict[str, dict] = {}
        self.bindings: dict[str, int] = {}
        self.sliders: list[InlineSlider] = []
        self._slider_count = itertools.count(1)
        self._lit: dict[str, tuple[list, str]] = {}  # player -> (ranges, timer)
        self._note_tags: set[str] = set()
        self._gutter_job: str | None = None
        self._merging = False  # the last change may take the next one into its undo step
        self.linting = True
        self._live_job: str | None = None
        self._has_strip = type(self.language).players is not Language.players
        self.show_strip = True  # the players' buttons left of the numbers (View menu)
        self.show_numbers = True  # the line numbers (settings, page editor)
        self._sized_strip = -1
        self.problems: list[Problem] = []
        self._lint_job: str | None = None
        self._stops: list[tuple[str, str]] = []  # marks of the snippet being filled in
        self._stop = 0
        self.highlighter = Highlighter(tokenize=self.language.tokenizer())
        self._was_plain = self.plain
        # shared editing: local edits go out through `on_edit`, see apply_remote
        self.on_edit: Callable[[collab.Change], None] | None = None
        self.authors = collab.Authors()
        self.author_id = collab.LOCAL  # this person's number in a session
        self.last_edit: int | None = None  # offset of the newest edit, whoever made it
        self.edits = 0  # counts edits, so viewers notice new authors
        self.show_authors = False
        self.peers: dict[int, tuple[collab.Peer, tk.Label]] = {}
        self._shadow = ""  # the text as the other side knows it (kept in a session only)
        self._starts: list[int] | None = None  # offsets of the line starts in _shadow
        self._badge: tk.Label | None = None  # "● session" while the tab is shared
        self._highlight_job: str | None = None
        self._loading = False

        self.gutter = tk.Canvas(self, width=48, bg=theme["bg"], highlightthickness=0, bd=0)
        self.text = tk.Text(
            self,
            bg=theme["bg"],
            fg=theme["fg"],
            insertbackground=theme["fg"],
            selectbackground=theme["select"],
            selectforeground=theme["fg"],
            inactiveselectbackground=theme["select"],
            undo=True,
            maxundo=-1,
            # the selection stays this editor's own: not handed to X as PRIMARY,
            # where any other selection (another tab, another JamCoder in a
            # session on the same desktop) would take it away; Ctrl+C still copies
            exportselection=False,
            autoseparators=True,
            wrap="none",
            borderwidth=0,
            highlightthickness=0,
            padx=6,
            pady=6,
            insertwidth=2,
        )
        self.scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.text.yview)
        # sideways only while a line goes past the edge
        self.xscroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.text.xview)
        self.text.configure(yscrollcommand=self._on_scroll, xscrollcommand=self._on_xscroll)
        self.gutter.pack(side=tk.LEFT, fill=tk.Y)
        self.gutter.bind("<Button-1>", self._strip_clicked)
        self.scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for tag in TAGS:
            self.text.tag_configure(tag, foreground=theme["syntax"][tag])
        for tag, colour in self._mark_colours(theme).items():  # over the comment's colour
            self.text.tag_configure(tag, foreground=colour)
        self.text.tag_configure("current_line", background=theme["current_line"])
        self.text.tag_configure("pending", background=theme["pending"])
        self.text.tag_configure("flash", background=theme["flash"])
        self.text.tag_configure(
            "error", underline=True, underlinefg=theme["error"], background=theme["error_bg"]
        )
        self.text.tag_configure("warning", underline=True, underlinefg=theme["warn"])
        self.text.tag_configure("note", background=theme["note"])
        self.text.tag_configure(
            "same_word", background=blend(theme["current_line"], theme["select"], 0.45)
        )
        self.text.tag_configure(
            "bracket", background=blend(theme["bg"], theme["select"], 0.8), foreground=theme["fg"]
        )
        self.text.tag_raise("note")
        self.text.tag_lower("same_word")
        self.text.tag_lower("current_line")
        self.text.tag_raise("sel")
        self.ruler = tk.Frame(
            self.text, width=1, bg=blend(theme["bg"], theme["gutter"], 0.45), cursor="xterm"
        )
        self.ruler.bind("<Button-1>", self._ruler_clicked)
        self.popup = CompletionPopup(self.text, theme)
        self.heights = NoteHeights(self.text, theme)
        self.help = HelpPopup(self.text, theme)
        # an empty editor says how to go on; the first letter takes it away
        self.hint = tk.Label(
            self.text,
            text=EMPTY_HINT,
            bg=theme["bg"],
            fg=theme["gutter"],
            font=(FONT_FAMILY, 10),
            justify="left",
            cursor="xterm",
        )
        self.hint.bind("<Button-1>", lambda e: self.text.focus_set())
        self._show_hint()
        for event in ("<KeyPress>", "<ButtonPress>", "<FocusOut>", "<Destroy>"):
            self.text.bind(event, lambda e: self.help.hide(), add=True)
        self._hover_job: str | None = None
        self._hover_word: tuple[str, str] | None = None  # shown by hovering: (word, start)
        self.text.bind("<Motion>", self._hover, add=True)
        self.text.bind("<Leave>", lambda e: self._hover_end(), add=True)

        self.cards = Visuals(self)
        self.set_font_size(font_size)
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyPress>", self.end_merge, add=True)
        self.text.bind("<Configure>", lambda e: self._draw_gutter())
        self.text.bind("<KeyRelease>", self._key_released, add=True)
        self.text.bind("<ButtonRelease-1>", self._clicked, add=True)
        self.text.bind("<FocusOut>", lambda e: self._hide_popups(), add=True)
        self.text.bind("<Tab>", self._tab)
        for sequence in ("<Shift-Tab>", "<ISO_Left_Tab>"):  # X11 names Shift+Tab its own key
            try:
                self.text.bind(sequence, self._back_tab)
            except tk.TclError:
                pass  # no such key on this system
        self.text.bind("<BackSpace>", self._backspace)
        self.text.bind("<Control-BackSpace>", lambda e: self.delete_word(-1))
        self.text.bind("<Control-Delete>", lambda e: self.delete_word(1))
        self.text.bind("<Home>", lambda e: self.home(select=False))
        self.text.bind("<Shift-Home>", lambda e: self.home(select=True))
        self.text.bind("<KeyPress>", self._undo_step, add=True)
        self.text.bind("<KeyPress>", self._pair_key, add=True)
        self.text.bind("<<Paste>>", self._paste)
        self.text.bind("<KeyPress-space>", self._space, add=True)
        self.text.bind("<KP_Enter>", self._return)
        for sequence, direction, fine in (
            ("<Alt-Up>", 1, False),
            ("<Alt-Down>", -1, False),
            ("<Alt-Shift-Up>", 1, True),
            ("<Alt-Shift-Down>", -1, True),
        ):
            self.text.bind(sequence, breaking(self.step_number, direction, fine))
        self._slider: dict | None = None  # the value slider (Ctrl+E) while it is up
        self.text.bind("<Control-ButtonPress-1>", self._ctrl_click)
        # Tk's Emacs keys that would change the text by surprise on stage
        self.text.bind("<Control-t>", lambda e: "break")  # swap two characters
        # Ctrl+H deletes a character in Tk's Text: gone from the class (a "break"
        # here would also swallow Ctrl+Alt+H, which Tk lets fall back to it)
        self.text.bind_class("Text", "<Control-h>", "")
        self.text.bind("<Alt-Button-4>", lambda e: self._wheel(e, 1))
        self.text.bind("<Alt-Button-5>", lambda e: self._wheel(e, -1))
        self.text.bind("<Alt-MouseWheel>", lambda e: self._wheel(e, 1 if e.delta > 0 else -1))
        self.text.bind("<Return>", self._return)
        self.text.bind("<Escape>", self._escape)
        self.text.bind("<Up>", lambda e: self._popup_move(-1))
        self.text.bind("<Down>", lambda e: self._popup_move(1))
        self.text.bind("<<Accept>>", lambda e: self.accept_completion())
        self.text.bind("<Destroy>", lambda e: self._hide_popups(), add=True)

    def destroy(self) -> None:
        """Take the timers along: one that fires after the widgets are gone
        raises in Tk's event loop."""
        jobs = (
            "_gutter_job",
            "_live_job",
            "_lint_job",
            "_highlight_job",
            "_hover_job",
            "_heights_job",
        )
        timers = [getattr(self, name, None) for name in jobs]
        timers += [timer for _ranges, timer in self._lit.values()]
        for timer in timers:
            if timer is not None:
                try:
                    self.after_cancel(timer)
                except tk.TclError:
                    pass
        self._lit = {}
        self.cards.close()
        super().destroy()

    # --- text ---------------------------------------------------------------------

    def get_text(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set_text(self, text: str, dirty: bool = False) -> None:
        """Replace the whole buffer (load, restore). Clears the undo history."""
        self._loading = True
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._loading = False
        self._show_hint()
        self._shadow, self._starts = text, None
        self.authors.reset(len(text))
        self.text.mark_set("insert", "1.0")
        self.document.dirty = dirty
        self.document.backed_up = not dirty
        self.highlight_now()
        self.lint_now()
        self._seen(None)  # a new text: no line was changed in it
        self._cursor_moved()

    @property
    def cursor_line(self) -> int:
        return int(self.text.index("insert").split(".")[0])

    def view_lines(self) -> tuple[int, int]:
        """The first and last line visible in the editor (as scrolled; a tab
        not shown keeps where it was scrolled to)."""
        top = int(self.text.index("@0,0").split(".")[0])
        bottom = int(self.text.index(f"@0,{max(0, self.text.winfo_height() - 1)}").split(".")[0])
        return top, max(top, bottom)

    def set_font_size(self, size: int) -> None:
        self.font = (FONT_FAMILY, size)
        self.text.configure(font=self.font)
        metrics = tkfont.Font(font=self.font)
        self._char, self.line_height = metrics.measure("0"), metrics.metrics("linespace")
        self.cards.update()
        self._size_gutter()
        self._place_ruler()

    # --- the line at the longest line ---------------------------------------------

    def _strip_width(self) -> int:
        """The players' buttons take room only when the text has players."""
        shown = self._has_strip and self.show_strip and bool(self.players)
        return 10 * self._char if shown else 0

    def _size_gutter(self) -> None:
        self._sized_strip = strip = self._strip_width()
        numbers = 4 * self._char + 14 if self.show_numbers else 8  # 8: bookmark and colour
        self.gutter.configure(width=strip + numbers)
        self._draw_gutter()
        self.event_generate("<<GutterSized>>")  # the app's fold arrow sits at the strip's edge

    def set_gutter(self, strip: bool | None = None, numbers: bool | None = None) -> None:
        """Show or hide the players' buttons and the line numbers."""
        if strip is not None:
            self.show_strip = strip
        if numbers is not None:
            self.show_numbers = numbers
        self._size_gutter()

    def set_block_colours(self, colours: dict[int, str]) -> None:
        """{line: #rrggbb} of the blocks that have a colour (the app's tracks)."""
        if colours != self.block_colours:
            self.block_colours = colours
            self._draw_gutter()

    # --- autofold --------------------------------------------------------------------

    def folds(self, line: int) -> bool:
        """Whether long lines fold by themselves at `line`: the nearest
        `# [autofold]` / `# [autofold off]` above it, else the settings."""
        if self.plain or self.language.name != "renardo" or not self.ruler_column:
            return False
        said = launcher.autofold(self.get_text(), line)
        return self.autofold if said is None else said

    def _line_left(self) -> None:
        """The cursor went to another line: the one it left folds if it was
        changed there and is now longer than the line length."""
        if self._folding:
            return
        seen = self._seen_line()
        if seen is not None and seen == self._cursor()[0]:
            return  # still on it: what it was when the cursor came stays the measure
        if seen is not None and self._row(seen) != self._line_seen:
            self.fold_line(seen)
        self._seen(self._cursor()[0])  # after the fold: the cursor may have moved down

    def _seen(self, line: int | None) -> None:
        """Remember `line` as the cursor found it; a mark keeps its place
        when lines come or go above it (typed elsewhere, a guest's edit)."""
        if line is None:
            self._line_seen = None
            return
        self.text.mark_set("seen", f"{line}.0")
        self.text.mark_gravity("seen", "left")
        self._line_seen = self._row(line)

    def _seen_line(self) -> int | None:
        if self._line_seen is None or "seen" not in self.text.mark_names():
            return None
        return int(self.text.index("seen").split(".")[0])

    def fold_here(self) -> bool:
        """Before a run: the cursor's line folds if it was changed and is too long."""
        line = self._cursor()[0]
        if self._seen_line() != line or self.text.tag_ranges("sel"):
            return False
        if self._row(line) == self._line_seen or not self.fold_line(line):
            return False
        self._seen(self._cursor()[0])
        return True

    def fold_line(self, line: int) -> bool:
        """Line `line` folded as Ctrl+J would, if autofold is on and it is
        too long (arg_lines.fold_long); one undo step, the cursor stays on
        its text."""
        if not self.folds(line):
            return False
        found = arg_lines.fold_long(self.get_text().split("\n"), line, self.ruler_column)
        if found is None:
            return False
        self._folding = True
        try:
            self._replace(f"{line}.0", f"{line}.end", found[1])
            if self._cursor()[0] == line:  # still on it (a run): to the statement's end
                self.text.mark_set("insert", f"{line + found[1].count(chr(10))}.end")
        finally:
            self._folding = False
        self.highlight_now()
        self._draw_gutter()
        return True

    def _row(self, line: int) -> str:
        return self.text.get(f"{line}.0", f"{line}.end")

    def set_ruler(self, column: int) -> None:
        self.ruler_column = column
        self._place_ruler()

    def _on_xscroll(self, first: str, last: str) -> None:
        self.xscroll.set(first, last)
        wide = float(first) > 0.0 or float(last) < 1.0
        if wide and not self.xscroll.winfo_manager():
            self.xscroll.pack(side=tk.BOTTOM, fill=tk.X, before=self.text)
        elif not wide and self.xscroll.winfo_manager() and not self._long_line_below():
            self.xscroll.pack_forget()
        self._place_ruler()

    def _long_line_below(self) -> bool:
        """Is a line too long for the window right where the bar is? Tk counts
        only lines in sight: without the bar that line would be, and the bar
        would come back and cover it again, without end."""
        text = self.text
        last = int(text.index(f"@0,{text.winfo_height()}").split(".")[0])
        covered = self.xscroll.winfo_height() // max(1, self.line_height) + 2
        lines = text.get(f"{last}.0", f"{last + covered}.end").split("\n")
        room = text.winfo_width() - 2 * int(text.cget("padx")) - self._char
        return any(len(line.expandtabs(4)) * self._char > room for line in lines)

    def _place_ruler(self) -> None:
        """At its column, also when the text is scrolled sideways: the cursor's
        place on screen says where column 0 is."""
        if not self.ruler_column:
            self.ruler.place_forget()
            return
        box = self.text.bbox("insert")
        if box is not None:
            line_text = self.text.get("insert linestart", "insert")
            self._origin = box[0] - len(line_text.expandtabs(4)) * self._char
        elif float(self.text.xview()[0]) == 0:
            self._origin = int(self.text.cget("padx"))
        x = self._origin + self.ruler_column * self._char
        if 0 < x < self.text.winfo_width():
            self.ruler.place(x=x, y=0, relheight=1, width=1, bordermode="outside")
        else:
            self.ruler.place_forget()

    def _ruler_clicked(self, event) -> None:
        """A click on the line goes to the text below it."""
        self.text.focus_set()
        self.text.mark_set("insert", f"@{event.x + self.ruler.winfo_x()},{event.y}")
        self._clicked()

    # --- change tracking -------------------------------------------------------

    def _show_hint(self) -> None:
        """The hint is there exactly while the editor is empty."""
        if self.text.compare("end-1c", "==", "1.0"):
            self.hint.place(x=10, y=48)  # below the first line, where the cursor is
        else:
            self.hint.place_forget()

    def _on_modified(self, event=None) -> None:
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)  # re-arm: <<Modified>> fires only on a flag change
        self._show_hint()
        if self._loading:
            return
        self._take_local()
        self.highlighter.touch(self._cursor()[0])  # its tags may be gone, its text the same
        self.document.dirty = True
        self.document.backed_up = False
        if self._highlight_job is None:
            self._highlight_job = self.after(HIGHLIGHT_DELAY_MS, self.highlight_now)
        if self._lint_job is not None:
            self.after_cancel(self._lint_job)
        self._lint_job = self.after(LINT_DELAY_MS, self.lint_now)
        self.on_change(self)

    def _take_local(self) -> None:
        """Find what was typed here since the last look and pass it on.
        Only a session needs that; alone, nobody asks who wrote what."""
        if not self.show_authors and self.on_edit is None:
            return
        change = collab.diff(self._shadow, self.get_text())
        if change is not None:  # typed here, not applied from a peer
            self._shadow = collab.apply(self._shadow, change)
            self.authors.change(change, self.author_id)
            self._moved_by(change, self.author_id)
            if self.on_edit is not None:
                self.on_edit(change)

    def flush_local(self) -> None:
        """Pass on what was typed here right now. <<Modified>> comes late:
        an edit from someone else must not meet a text the others do not
        know yet, or it lands in the wrong place."""
        if self.text.edit_modified():
            self._on_modified()

    def _replace(self, start: str, end: str, new: str, merge: bool = False) -> None:
        """Put `new` in the place of start..end as one undo step. With
        `merge` it joins the step before it, if that was such a change too."""
        text = self.text
        if not merge or not self._merging:
            text.edit_separator()
        text.configure(autoseparators=False)  # or delete and insert are two steps
        try:
            text.replace(start, end, new)
        finally:
            text.configure(autoseparators=True)
        self._merging = merge
        if not merge:
            text.edit_separator()

    def shift_lines(self, out: bool = False) -> None:
        """Ctrl+I / Ctrl+Shift+I: the selected lines (or the cursor's) one step
        in or out, as one undo step; the selection stays on them."""
        text = self.text
        selected = bool(text.tag_ranges("sel"))
        if selected:
            first = int(text.index("sel.first").split(".")[0])
            last_index = text.index("sel.last")
            last = int(last_index.split(".")[0])
            if last > first and last_index.endswith(".0"):
                last -= 1  # a selection that ends at a line start leaves that line alone
        else:
            first = last = self.cursor_line
        old = text.get(f"{first}.0", f"{last}.end")
        new = "\n".join(indent.shift_lines(old.split("\n"), out))
        if new == old:
            return
        line, col = position(text, "insert")
        inside = first <= line <= last
        moved = (
            len(new.split("\n")[line - first]) - len(old.split("\n")[line - first]) if inside else 0
        )
        self._replace(f"{first}.0", f"{last}.end", new)
        text.tag_remove("sel", "1.0", "end")
        if selected:  # the same lines stay selected, for another step
            text.tag_add("sel", f"{first}.0", f"{last}.end")
        if inside:  # the cursor moves with its line's text
            text.mark_set("insert", at(line, max(0, col + moved)))
        self._draw_gutter()

    def replace_ranges(self, ranges: list[tuple[int, int]], new: str) -> None:
        """Put `new` in every (start, end) character range, as one undo step.
        From the last to the first, so the earlier offsets stay right."""
        text = self.text
        text.edit_separator()
        text.configure(autoseparators=False)
        try:
            for start, end in sorted(ranges, reverse=True):
                text.replace(offset(start), offset(end), new)
        finally:
            text.configure(autoseparators=True)
        text.edit_separator()

    def show_find(self, replace: bool = False) -> FindBar:
        if self.find is None:
            self.find = FindBar(self)
        self.find.show(replace)
        return self.find

    def find_next(self, direction: int) -> int | None:
        """Ctrl+G: on with the last search, also when the bar is closed."""
        if self.find is None or not self.find.query.get():
            self.show_find()
            return None
        return self.find.go(direction)

    def end_merge(self, event=None) -> None:
        """What comes next is an undo step of its own."""
        if self._merging:
            self._merging = False
            self.text.edit_separator()

    def mark_saved(self) -> None:
        self.document.dirty = False
        self.document.backed_up = True

    # --- highlighting --------------------------------------------------------------

    def set_synths(self, names) -> None:
        if self.highlighter.set_synths(names):
            self.highlight_now()

    @property
    def plain(self) -> bool:
        """A text file (.txt, .md): only editing; no colours, no completion,
        nothing runs. Say, what a projection panel shows the audience."""
        path = self.document.path
        if path is None:
            return self.document.text
        return path.suffix.lower() in PLAIN_SUFFIXES

    def kind_changed(self, language: Language | None = None) -> None:
        """After a save under another name: code became text or text code,
        or another language (`language`: the new name's, .py or .scd)."""
        if language is not None and language is not self.language:
            self.language = language
            self._was_plain = not self.plain  # colours, completion and lint from scratch
        if self.plain != self._was_plain:
            self._was_plain = self.plain
            self.highlighter = Highlighter(self.highlighter.synths, self.language.tokenizer())
            self.popup.hide()
            self.highlight_now()
            self.lint_now()

    def highlight_now(self) -> None:
        if self._highlight_job is not None:
            self.after_cancel(self._highlight_job)
            self._highlight_job = None
        text = self.text
        if self.plain:
            for tag in TAGS:
                text.tag_remove(tag, "1.0", "end")
            self._draw_gutter()
            return
        lines = self.get_text().split("\n")
        marks = self.language.name == "renardo"
        for line, tokens in self.highlighter.update(lines):
            for tag in TAGS:
                text.tag_remove(tag, f"{line}.0", f"{line}.end")
            for token in tokens:
                text.tag_add(token.tag, at(line, token.start), at(line, token.end))
            if marks:
                self._colour_mark(line, lines[line - 1])
        self._draw_gutter()

    @staticmethod
    def _mark_colours(theme: dict) -> dict[str, str]:
        """The tags of a mark's words: its keywords, and each colour's name in that colour."""
        return {"mark_key": theme["syntax"]["keyword"]} | {
            f"mark_{name}": colour for name, colour in SCREEN.items()
        }

    def _colour_mark(self, line: int, row: str) -> None:
        """A launcher mark's words in what they mean (launcher.mark_parts):
        keywords as such, a colour's name in its colour, labels as comment."""
        text = self.text
        for tag in self._mark_colours(DARK):
            text.tag_remove(tag, f"{line}.0", f"{line}.end")
        for start, end, kind in launcher.mark_parts(row):
            text.tag_add(f"mark_{kind}", at(line, start), at(line, end))

    # --- gutter ---------------------------------------------------------------------

    def _on_scroll(self, first: str, last: str) -> None:
        self.scroll.set(first, last)
        self._draw_gutter()
        self._heights_moved()
        if self.peers:
            self._place_peers()

    def _cursor_moved(self) -> None:
        self._line_left()
        self.text.tag_remove("current_line", "1.0", "end")
        self.text.tag_add("current_line", "insert linestart", "insert lineend+1c")
        self._draw_gutter()
        self._inform()
        self._place_ruler()
        if self._marks_job is None:
            self._marks_job = self.after_idle(self._mark_around)

    def _mark_around(self) -> None:
        """The bracket's partner at the cursor, and the other places of the
        name the cursor is in (not with a selection)."""
        self._marks_job = None
        text = self.text
        text.tag_remove("bracket", "1.0", "end")
        text.tag_remove("same_word", "1.0", "end")
        line, col = self._cursor()
        first = max(1, line - BRACKET_WINDOW)
        window = text.get(f"{first}.0", f"{line + BRACKET_WINDOW}.0 lineend")
        cursor = len(text.get(f"{first}.0", "insert"))
        found = editing.matching(editing.brackets(window), window, cursor)
        if found is not None:
            for spot in found:
                start = f"{first}.0 + {spot}c"
                text.tag_add("bracket", start, f"{start} + 1c")
        if text.tag_ranges("sel"):
            return
        row = self._line_text()
        word = editing.word_at(row, col)
        if word is None:
            return
        spans = editing.occurrences(self.get_text(), row[word[0] : word[1]])
        if len(spans) > 1:
            for start, end in spans:
                text.tag_add("same_word", offset(start), offset(end))

    def _hide_popups(self) -> None:
        self.popup.hide()
        self.heights.hide()

    def _clicked(self, event=None) -> None:
        self.popup.hide()
        self.end_snippet()
        self._cursor_moved()
        self.note_heights_follow()

    def _key_released(self, event) -> None:
        self._cursor_moved()
        if event.keysym != "Escape" and event.keysym not in _MODIFIER_KEYS:
            self.note_heights_follow()
        if event.keysym in _MOVE_KEYS:
            self.popup.hide()
        elif (
            event.keysym not in _QUIET_KEYS
            and event.keysym not in _MODIFIER_KEYS
            and not event.state & CONTROL  # not a Ctrl shortcut
        ):
            # by the key, not by event.char: with an input method (IBus, Fcitx)
            # a key release carries no character; complete() looks at the text
            self.complete(auto=True)

    # --- status-line help and warnings ------------------------------------------

    def _inform(self) -> None:
        line, col = self._cursor()
        for problem in self.problems:
            if problem.line == line:
                self.on_info(self, problem.message, True)
                return
        hint = "" if self.plain else self.language.hint(self._line_text(), col)
        self.on_info(self, hint, False)

    def _failed_once(self, where: str, exc: Exception) -> None:
        """Tell the host about a skipped step, once per step and kind of error."""
        key = (where, type(exc).__name__)
        if key not in self._failures:
            self._failures.add(key)
            self.host.tab_failed(self, f"{where} skipped after {exc!r}")

    def lint_now(self) -> None:
        if self._lint_job is not None:
            self.after_cancel(self._lint_job)
            self._lint_job = None
        text = self.get_text()
        try:
            self.problems = self.language.lint(text) if self.linting and not self.plain else []
            self.players = [] if self.plain else self.language.players(text)
        except Exception as exc:  # a linter bug must never get in the way of playing
            self.problems, self.players = [], []
            self._failed_once("lint", exc)
        self._scan_sliders()
        try:
            self.cards.update()
        except Exception as exc:  # the warnings and the gutter go on
            self._failed_once("visuals", exc)
        if self._strip_width() != self._sized_strip:
            self._size_gutter()  # the first player came, or the last went
        else:
            self._draw_gutter()
        self.text.tag_remove("warning", "1.0", "end")
        for p in self.problems:
            self.text.tag_add("warning", at(p.line, p.start), at(p.line, p.end))

    # --- completion ---------------------------------------------------------------

    def _cursor(self) -> tuple[int, int]:
        return position(self.text, "insert")

    def _line_text(self) -> str:
        return self.text.get("insert linestart", "insert lineend")

    def complete(self, auto: bool = False) -> None:
        """Open the completion list (Ctrl+Space, or by itself where it helps)."""
        if self.plain:
            self.popup.hide()
            return
        line, col = self._cursor()
        # Completion looks at the block around the cursor: a window of lines is
        # enough, the whole buffer per key press is not needed.
        first = max(1, line - COMPLETE_WINDOW)
        lines = self.text.get(f"{first}.0", f"{line + COMPLETE_WINDOW}.0 lineend").split("\n")
        before = self._line_text()[:col]
        if auto and in_string(before):
            self.popup.hide()  # "x-o-" in a play() is not a name
            return
        found = self.language.complete(lines, line - first + 1, col)
        typed = before[found.start :] if found else ""
        opens = found is not None and (
            self.popup.visible
            or opens_by_itself(typed, found.auto, self.auto_complete)
            or (self.auto_complete > 0 and found.items[:1] and found.items[0].kind == "macro")
        )  # `p1 >> pluck:`: the presets at once
        if found is None or (auto and not opens):
            self.popup.hide()
        elif len(found.items) == 1 and found.items[0].insert == typed:
            self.popup.hide()  # nothing left to complete
        else:
            self.popup.show(at(line, found.start), found.items)

    def accept_completion(self) -> str:
        """The chosen item in the place of the word before the cursor. Not
        from where the list opened: a blank typed since (after a comma)
        would go with it."""
        item = self.popup.selected
        self.popup.hide()
        if item is not None and item.kind == "macro":  # `pluck:so`, `:du`: it is done
            line, col = self._cursor()
            typed = re.search(r"[\w-]*\Z", self._line_text()[:col]).group()
            self._replace(at(line, col - len(typed)), "insert", item.insert)
            self.expand_macro()
        elif item is not None and item.kind == "preset":
            synth, _, name = item.insert.partition("/")
            sound = getattr(self.language, "presets", {}).get(synth, {}).get(name)
            line, col = self._cursor()
            typed = re.search(r"\w*\Z", self._line_text()[:col]).group()
            self.text.delete(at(line, col - len(typed)), "insert")
            if sound:
                self.put_sound(sound)
        elif item is not None:
            line, col = self._cursor()
            typed = re.search(r"\w*\Z", self._line_text()[:col]).group()
            new, after = item.insert, self.text.get("insert", "insert lineend")
            if new.endswith("(") and after[:1] == "(":  # the bracket is there: into it
                self._replace(at(line, col - len(typed)), "insert", new[:-1])
                self.text.mark_set("insert", "insert +1c")
            elif new.endswith("(") and not re.match(r"\w", after):  # the pair, the cursor in it
                self._replace(at(line, col - len(typed)), "insert", new + ")")
                self.text.mark_set("insert", "insert -1c")
            else:
                self._replace(at(line, col - len(typed)), "insert", new)
        return "break"

    def expand_macro(self) -> bool:
        """The macro before the cursor (language.expand): `p1 >> pluck:soft`,
        `lpf=:knob`, `:Am7`, `:dub` … becomes its code, as one undo step
        (Tab, a chosen item; `(` for a preset)."""
        expand = getattr(self.language, "expand", None)
        if expand is None or self.plain:
            return False
        line, col = self._cursor()
        scale = getattr(self.host, "note_scale", None)
        found = expand(self._line_text(), col, scale, self.get_text(), line)
        if found is None:
            return False
        self.popup.hide()
        learn = found.learn and getattr(self.host, "tab_learn", None)
        with self._one_step():
            self.text.delete(at(line, found.start), f"insert +{found.after}c")
            if found.comment:
                self._preset_comment(line, found.comment)
            if found.sound is not None:
                self._sound_in(found.sound)
            elif not learn:
                self.insert_snippet(found.snippet, separate=False)
        if learn and not learn(self):  # no controller to learn from: the knob as code
            with self._one_step():
                self.insert_snippet(found.snippet, separate=False)
        return True

    def _preset_comment(self, line: int, preset: str) -> None:
        """`# pluck:soft` over the player's line; one of an earlier preset
        there gets replaced."""
        indent = re.match(r"\s*", self.text.get(f"{line}.0", f"{line}.end")).group()
        above = self.text.get(f"{line - 1}.0", f"{line - 1}.end") if line > 1 else ""
        comment = f"{indent}# {preset}"
        if re.fullmatch(r"\s*# \w+:[\w-]+\s*", above):
            self.text.replace(f"{line - 1}.0", f"{line - 1}.end", comment)
        else:
            self.text.insert(f"{line}.0", comment + "\n")

    def put_sound(self, sound: dict) -> None:
        """A preset in the player line at the cursor: the values it names
        come (at the end, Tab through them), the line's others stay (sounds.py)."""
        with self._one_step():
            self._sound_in(sound)

    def _sound_in(self, sound: dict) -> None:
        text = self.text
        line, _ = self._cursor()
        sound = dict(sound)
        pattern = sound.pop(sounds.FIRST, None)
        found = sounds.without(self.get_text(), line, set(sound), pattern)
        if found is not None:
            first, last, new, close = found
            text.replace(f"{first}.0", f"{last}.end", new)
            self.highlighter.touch(first, last)
            text.mark_set("insert", at(*close))
        elif text.get("insert") == "(":  # not readable: nothing goes before the bracket
            return
        if sound:  # a drum pattern alone: nothing more to add
            before = text.get("insert linestart", "insert")
            if found is not None and not before.strip() and line < self._cursor()[0]:
                above = text.get("insert -1l linestart", "insert -1l lineend")
                text.mark_set("insert", "insert linestart")  # the `)` stands alone
                self.insert_snippet(sounds.own_lines(above, sound), separate=False)
                return
            self.insert_snippet(sounds.joined(before) + sounds.snippet(sound), separate=False)

    @contextlib.contextmanager
    def _one_step(self):
        """The changes inside as one undo step."""
        text = self.text
        text.edit_separator()
        text.configure(autoseparators=False)
        try:
            yield
        finally:
            text.configure(autoseparators=True)
            text.edit_separator()
            self._merging = False

    def _space(self, event) -> None:
        """A blank ends the word: the list goes (Ctrl+Space opens it instead)."""
        if not event.state & CONTROL:
            self.popup.hide()

    def _popup_move(self, step: int) -> str | None:
        if self.popup.visible:
            self.popup.move(step)
            return "break"
        return None  # the normal cursor movement

    # --- the heights of a note list being typed ------------------------------------

    def note_heights_follow(self) -> None:
        """Draw the notes of the list the cursor is in, or take them away. In
        an expression (`P[0, 2, 4] + [0, 1]`) the notes typed are pale and
        what it plays is shown too: over them if it is as long, else as a
        layer over the notes typed, or behind the line (setting "note_result")."""
        if not self.note_heights or self.plain:
            self.heights.hide()
            return
        line, _col = self._cursor()
        first = max(1, line - 20)
        before = self.text.get(f"{first}.0", "insert")
        after = note_complete.statement_after(self.text.get("insert", f"{line + 20}.0 lineend"))
        found = note_complete.argument(before, after)
        text = before + after
        spots = note_complete.numbers(text, *found.base) if found and found.base else []
        if not spots:
            self.heights.hide()
            return
        steps, _root, _octave = self.host.note_scale(note_complete.scale_name(before, after))

        def at(offset: int) -> tuple[int, int]:
            begin = text.rfind("\n", 0, offset) + 1
            return first + text.count("\n", 0, offset), offset - begin

        def columns(span: tuple[int, int]) -> tuple[int, int]:
            return at(span[0])[1], at(span[1])[1]

        typed = []
        for spot in spots:
            where, start = at(spot.start)
            typed.append(
                NoteMark(
                    where, start, at(spot.end)[1], semitone(spot.degree, steps),
                    columns(spot.chord) if spot.chord else None,
                    spot.start <= len(before) <= spot.end,
                    "note" if found.pure else "input",
                )
            )  # fmt: skip
        if found.pure:
            self.heights.show(line, typed)
            return
        code, asked = found.code(text), (found.code(text), tuple(steps), line)
        self._result_for = asked
        answered = []

        def show(result) -> None:
            answered.append(result)
            if self._result_for != asked or not self.text.winfo_exists():
                return
            marks, row = list(typed), None
            items = found.items
            if (
                result is not None
                and len(result.notes) == len(items)
                and not any(text[a] == "[" for a, _ in items)
            ):  # as long as the list: each result over its own element
                for (a, b), notes in zip(items, result.notes, strict=True):
                    where, start = at(a)
                    chord = columns((a, b)) if text[a] == "(" else None
                    for degree in notes or ():
                        mark = NoteMark(where, start, at(b)[1], semitone(degree, steps),
                                        chord, False, "result")  # fmt: skip
                        marks.append(mark)
            elif result is not None:
                row = [
                    [semitone(d, steps) for d in notes] if notes else None for notes in result.notes
                ]
            self.heights.show(line, marks, row, bool(result and result.random),
                              self.note_result, columns(found.base))  # fmt: skip

        self.host.note_result(code, show)
        if not answered:  # the runtime is asked: the notes typed meanwhile
            self.heights.show(line, typed)

    def _heights_moved(self) -> None:
        """The text scrolled: the strokes stay at their numbers."""
        if self.heights.visible and self._heights_job is None:
            self._heights_job = self.after_idle(self._heights_again)

    def _heights_again(self) -> None:
        self._heights_job = None
        if self.heights.visible:
            self.note_heights_follow()

    def _tab(self, event=None) -> str:
        if self.popup.visible and not self._stops and self.expand_macro():
            return "break"  # `:Am7` typed out: the macro, not what the list offers
        if self.popup.visible:
            return self.accept_completion()
        if self._stops:
            self.next_stop()
            return "break"
        if self._selected_lines() > 1:  # as everywhere: Tab moves the selected lines in
            self.shift_lines()
            return "break"
        if self.expand_macro():  # `pluck:soft`, also before a call that is there
            return "break"
        line, col = self._cursor()
        row = self._line_text()
        end = "insert"
        if row[col - 1 : col] == "(" and row[col:].strip() == ")":  # in the empty pair
            row, col, end = row[: col - 1], col - 1, "insert lineend"  # `play(|)`: as `play`
        template = self.language.template(row, col)
        if template is not None:
            self.text.delete(at(line, template[0]), end)
            self.insert_snippet(template[1])
        else:
            self.text.insert("insert", INDENT)
        return "break"

    def _selected_lines(self) -> int:
        """How many lines the selection touches (0 without one)."""
        if not self.text.tag_ranges("sel"):
            return 0
        first = int(self.text.index("sel.first").split(".")[0])
        last_index = self.text.index("sel.last")
        last = int(last_index.split(".")[0])
        if last > first and last_index.endswith(".0"):
            last -= 1
        return last - first + 1

    def _back_tab(self, event=None) -> str:
        """Shift+Tab: the selected lines, or the cursor's, one step out."""
        if self.popup.visible:
            self.popup.hide()
        self.shift_lines(out=True)
        return "break"

    def _return(self, event=None) -> str | None:
        trial = getattr(self.host, "sound_trial_key", None)  # Alt+Up/Down tries synths
        if not self.popup.visible and trial is not None and trial(self, "Return"):
            return "break"
        if self.popup.visible:
            if self.popup.selected is not None:  # Return takes the item, as Tab does,
                return self.accept_completion()  # never a new line with the list open
            self.popup.hide()
        if self._stops:
            self.end_snippet(to_end=True)
            return "break"
        return self.new_line()

    def new_line(self) -> str:
        """Return: the new line starts where the block goes on (indent.py)."""
        text = self.text
        if text.tag_ranges("sel"):
            text.delete("sel.first", "sel.last")
        before = text.get("insert linestart", "insert")
        text.edit_separator()
        if before and not before.strip():
            text.delete("insert linestart", "insert")  # no blanks on an empty line
        inner = indent.after_return(before)
        if before[-1:] in editing.OPENERS and text.get("insert") == editing.OPENERS[before[-1]]:
            base = before[: len(before) - len(before.lstrip())]  # f(|) : the ) on a line below
            text.insert("insert", "\n" + inner + "\n" + base)
            text.mark_set("insert", f"insert -{len(base) + 1}c")
        else:
            text.insert("insert", "\n" + inner)
        text.see("insert")
        return "break"

    # --- keys of every editor -------------------------------------------------------

    def delete_word(self, direction: int) -> str:
        """Ctrl+Backspace / Ctrl+Delete: the word (or run of signs) before or
        after the cursor; at the line's edge the line break."""
        text = self.text
        if text.tag_ranges("sel"):
            text.delete("sel.first", "sel.last")
            return "break"
        line, col = self._cursor()
        row = self._line_text()
        if direction < 0:
            to = editing.word_left(row, col)
            start, end = ("insert -1c", "insert") if to < 0 else (at(line, to), "insert")
        else:
            to = editing.word_right(row, col)
            start, end = ("insert", "insert +1c") if to < 0 else ("insert", at(line, to))
        text.edit_separator()
        text.delete(start, end)
        text.see("insert")
        return "break"

    def home(self, select: bool) -> str:
        """Home goes to the code first, then to the line start; Shift selects."""
        line, col = self._cursor()
        target = at(line, editing.smart_home(self._line_text(), col))
        if select:
            self.text.tk.call("tk::TextKeySelect", self.text._w, target)
        else:
            self.text.tag_remove("sel", "1.0", "end")
            self.text.mark_set("insert", target)
        self.text.see("insert")
        return "break"

    def _undo_step(self, event) -> None:
        """Typing makes an undo step a word (or run of blanks or signs), and
        one after a pause; Tk alone would take back the whole line at once."""
        char = event.char
        if not char or not char.isprintable() or event.state & CONTROL:
            return
        kind, now = editing.kind(char), time.monotonic()
        if self._typed is not None and (kind != self._typed[0] or now - self._typed[1] > 1):
            self.text.edit_separator()
        self._typed = (kind, now)

    def _paste(self, event=None) -> str:
        """Paste in the place of the selection, lines indented as the cursor's
        line (editing.reindent), as one undo step."""
        text = self.text
        try:
            pasted = text.clipboard_get().replace("\r\n", "\n")
        except tk.TclError:
            return "break"  # nothing to paste
        if text.tag_ranges("sel"):
            start, end = text.index("sel.first"), text.index("sel.last")
        else:
            start = end = text.index("insert")
        new = editing.reindent(pasted, text.get(f"{start} linestart", start))
        self._replace(start, end, new)
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", f"{start} + {len(new)}c")
        text.see("insert")
        return "break"

    def duplicate_lines(self) -> None:
        """Ctrl+Shift+D: the selected lines (or the cursor's) once more below;
        cursor and selection go to the copy."""
        text = self.text
        first, last = self.selected_lines()
        block = text.get(f"{first}.0", f"{last}.end")
        selection = [text.index(i) for i in text.tag_ranges("sel")]
        line, col = self._cursor()
        self._replace(f"{last}.end", f"{last}.end", "\n" + block)
        step = last - first + 1
        text.tag_remove("sel", "1.0", "end")
        if selection:
            text.tag_add(
                "sel", *(f"{int(i.split('.')[0]) + step}.{i.split('.')[1]}" for i in selection)
            )
        text.mark_set("insert", at(line + step, col))
        text.see("insert")

    def _pair_key(self, event) -> str | None:
        """( [ { " ' with their partner, ) ] } " ' over the one there; a
        selection gets put in the pair."""
        char = event.char
        if char == "(" and not self.text.tag_ranges("sel") and self.expand_macro():
            return "break"  # `p1 >> pluck:soft(`: the preset's call
        if not self.auto_pair or self.plain or not char or char not in PAIR_CHARS:
            return None
        if self.popup.visible:
            self.popup.hide()
        text = self.text
        if text.tag_ranges("sel"):
            if char in editing.CLOSERS:
                return None
            inner = text.get("sel.first", "sel.last")
            start = text.index("sel.first")
            self._replace("sel.first", "sel.last", char + inner + editing.closing(char))
            text.tag_add("sel", f"{start} +1c", f"{start} +{len(inner) + 1}c")
            text.mark_set("insert", f"{start} +{len(inner) + 1}c")
            return "break"
        what = editing.typed(
            char, text.get("insert linestart", "insert"), text.get("insert", "insert lineend")
        )
        if what == "over":
            text.mark_set("insert", "insert +1c")
        elif what == "pair":
            text.edit_separator()
            text.insert("insert", char + editing.closing(char))
            text.mark_set("insert", "insert -1c")
        else:
            return None
        text.see("insert")
        return "break"

    def move_lines(self, direction: int) -> bool:
        """Ctrl+Shift+Up / Down: the selected lines (or the cursor's) one line
        up or down, as one undo step; cursor and selection go along."""
        text = self.text
        first, last = self.selected_lines()
        total = int(text.index("end-1c").split(".")[0])
        top, bottom = (first - 1, last) if direction < 0 else (first, last + 1)
        if top < 1 or bottom > total:
            return False
        old = text.get(f"{top}.0", f"{bottom}.end").split("\n")
        start, end = first - top, last - top
        new = editing.move_lines(old, start, end, direction)
        selection = [text.index(i) for i in text.tag_ranges("sel")]
        line, col = self._cursor()
        self._replace(f"{top}.0", f"{bottom}.end", "\n".join(new))
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", at(line + direction, col))
        if selection:
            lines = [(int(i.split(".")[0]) + direction, i.split(".")[1]) for i in selection]
            text.tag_add("sel", *(f"{n}.{c}" for n, c in lines))
        text.see("insert")
        self._draw_gutter()
        return True

    def arguments_lines(self) -> bool:
        """Ctrl+J: the arguments of the call at the cursor one a line, or
        back on one line (arg_lines), as one undo step; the cursor goes to
        the statement's start. False if there is no call there."""
        text = self.text
        lines = text.get("1.0", "end-1c").split("\n")
        found = arg_lines.statement(lines, self._cursor()[0])
        if found is None:
            return False
        first, last = found
        new = arg_lines.toggle("\n".join(lines[first - 1 : last]))
        if new is None:
            return False
        self._folding = True
        try:
            self._replace(f"{first}.0", f"{last}.end", new)
            text.tag_remove("sel", "1.0", "end")
            text.mark_set("insert", f"{first}.end")
        finally:
            self._folding = False
        self._seen(first)  # joined on purpose: autofold leaves it
        text.see("insert")
        return True

    def delete_lines(self) -> None:
        """Ctrl+Shift+K: the selected lines (or the cursor's) go."""
        text = self.text
        first, last = self.selected_lines()
        col = self._cursor()[1]
        total = int(text.index("end-1c").split(".")[0])
        if last < total:
            self._replace(f"{first}.0", f"{last + 1}.0", "")
        elif first > 1:
            self._replace(f"{first - 1}.end", f"{last}.end", "")
            first -= 1
        else:
            self._replace("1.0", "end-1c", "")
        text.tag_remove("sel", "1.0", "end")
        row = text.get(f"{first}.0", f"{first}.end")
        text.mark_set("insert", at(first, min(col, len(row))))
        text.see("insert")
        self._draw_gutter()

    def _backspace(self, event=None) -> str | None:
        if self.text.tag_ranges("sel"):
            return None
        if self.auto_pair and editing.empty_pair(
            self.text.get("insert linestart", "insert"), self.text.get("insert", "insert lineend")
        ):
            self.text.delete("insert -1c", "insert +1c")
            return "break"
        count = indent.backspace(self.text.get("insert linestart", "insert"))
        if count < 2:
            return None  # Tk's own
        self.text.delete(f"insert - {count}c", "insert")
        return "break"

    def _escape(self, event=None) -> str:
        if self.heights.visible:  # first only the heights: typing goes on
            self.heights.hide()
            return "break"
        if self.popup.visible:  # first only the list: a synth tried stays
            self.popup.hide()
            return "break"
        self.end_snippet()
        self.host.tab_escape(self)
        return "break"

    # --- snippets --------------------------------------------------------------------

    def insert_snippet(self, body: str, separate: bool = True) -> None:
        """Insert at the cursor and select the first placeholder."""
        self.end_snippet()
        indent = self._line_text()[: self._cursor()[1]]
        if not indent.strip():  # keep the indentation for the following lines
            body = body.replace("\n", "\n" + indent)
        plain, stops = snippets.expand(body)
        if separate:
            self.text.edit_separator()
        self.text.mark_set("snippet", "insert")
        self.text.mark_gravity("snippet", "left")
        self.text.insert("insert", plain)
        for i, stop in enumerate(stops):
            names = (f"stop{i}a", f"stop{i}b")
            for name, chars, gravity in zip(
                names, (stop.start, stop.end), ("left", "right"), strict=True
            ):
                self.text.mark_set(name, f"snippet+{chars}c")
                self.text.mark_gravity(name, gravity)
            self._stops.append(names)
        self._stop = -1
        if self._stops:
            self.next_stop()
        self.text.focus_set()

    def next_stop(self) -> None:
        self._stop += 1
        if self._stop >= len(self._stops):
            self.end_snippet(to_end=True)
            return
        start, end = self._stops[self._stop]
        self.text.tag_remove("sel", "1.0", "end")
        self.text.mark_set("insert", end)
        if self.text.compare(start, "<", end):
            self.text.tag_add("sel", start, end)
        self.text.see("insert")
        if self._stop == len(self._stops) - 1:
            self.end_snippet()  # the last stop: nothing left to jump to
        self._cursor_moved()

    def end_snippet(self, to_end: bool = False) -> None:
        if not self._stops:
            return
        if to_end:
            self.text.tag_remove("sel", "1.0", "end")
            self.text.mark_set("insert", self._stops[-1][1])
        for names in self._stops:
            for name in names:
                self.text.mark_unset(name)
        self._stops = []
        self._cursor_moved()

    # --- bookmarks: Tk marks at the start of a line, so they move with the text ---

    def bookmarks(self) -> list[int]:
        """The bookmarked lines, in order."""
        text = self.text
        return sorted(
            {int(text.index(m).split(".")[0]) for m in text.mark_names() if m.startswith("bm:")}
        )

    def _bookmark_marks(self, line: int) -> list[str]:
        text = self.text
        return [
            m
            for m in text.mark_names()
            if m.startswith("bm:") and int(text.index(m).split(".")[0]) == line
        ]

    def toggle_bookmark(self, line: int | None = None) -> bool:
        """Bookmark the line (the cursor's) or take its bookmark away; True if it has one now."""
        line = self.cursor_line if line is None else line
        marks = self._bookmark_marks(line)
        for mark in marks:
            self.text.mark_unset(mark)
        if not marks:
            self._add_bookmark(line)
        self._draw_gutter()
        return not marks

    def _add_bookmark(self, line: int) -> None:
        name = f"bm:{next(_serial)}"
        self.text.mark_set(name, f"{line}.0")
        self.text.mark_gravity(name, "right")  # Return at the line start: it goes with the code

    def set_bookmarks(self, lines: list[int]) -> None:
        """Replace all bookmarks; lines past the end are left out."""
        for mark in [m for m in self.text.mark_names() if m.startswith("bm:")]:
            self.text.mark_unset(mark)
        last = int(self.text.index("end-1c").split(".")[0])
        for line in lines:
            if 0 < line <= last:
                self._add_bookmark(line)
        self._draw_gutter()

    def goto_bookmark(self, direction: int) -> int | None:
        """Jump to the next (1) or previous (-1) bookmark; its line, or None."""
        line = bookmarks.step(self.bookmarks(), self.cursor_line, direction)
        if line is not None:
            self.text.mark_set("insert", f"{line}.0")
            self.text.see("insert")
            self._cursor_moved()
        return line

    # --- drawing the gutter: line numbers and the S/M/R strip ----------------------

    def _draw_gutter(self) -> None:
        """Draw the gutter soon. One keystroke asks for it several times
        (highlight, cursor, lint); it is drawn once, when Tk is idle."""
        if self._gutter_job is None:
            self._gutter_job = self.after_idle(self._draw_gutter_now)

    def _draw_gutter_now(self) -> None:
        self._gutter_job = None
        if self.xscroll.winfo_manager():  # it may have waited for a long line below
            self._on_xscroll(*map(str, self.text.xview()))
        gutter, text = self.gutter, self.text
        gutter.delete("all")
        width = int(gutter.cget("width"))
        current = self.cursor_line
        index = text.index("@0,0")
        full_height = 0
        players = {p.line: p for p in self.players}
        marked = set(self.bookmarks())
        self._place_sliders()
        self.cards.draw()
        while True:
            info = text.dlineinfo(index)
            if info is None or info[3] < full_height:
                break  # past the last fully visible line (Tk reports the clipped height)
            info = (*info[:3], min(info[3], self.line_height))  # without a card's room below
            full_height = full_height or info[3]
            line = int(index.split(".")[0])
            if line in marked:  # a bar at the very left edge
                gutter.create_rectangle(
                    0, info[1] + 2, 4, info[1] + info[3] - 2, fill=self.theme["knob"], width=0
                )
            colour = self.block_colours.get(line)
            if colour:  # the block's track colour, a thin line right beside the code
                gutter.create_rectangle(
                    width - 3, info[1], width - 1, info[1] + info[3], fill=colour, width=0
                )
            player = players.get(line) if self.show_strip else None
            if player is not None:
                self._draw_player(player, info[1] + info[3] // 2)
            if self.show_numbers:
                gutter.create_text(
                    width - 8,
                    info[1] + info[3] // 2,
                    anchor="e",
                    text=str(line),
                    font=self.font,
                    fill=self.theme["fg"] if line == current else self.theme["gutter"],
                )
            index = text.index(f"{line + 1}.0")
            if int(index.split(".")[0]) == line:  # last line
                break

    def _draw_player(self, player: PlayerLine, y: int) -> None:
        """Mixer strip, running dot and S/M/R, as the mixer's strip: S lit =
        it plays, M lit = muted, R lit = a stop at the bar is pending."""
        gutter, theme, char = self.gutter, self.theme, self._char
        state = self.player_states.get(player.name)
        channel = self.bindings.get(player.name)
        font = (FONT_FAMILY, max(7, self.font[1] - 2))
        if player.line in self.elsewhere:  # it plays, but what another line started
            theme = {**theme, **{k: blend(theme["bg"], theme[k], 0.4) for k in DIMMED}}
        if channel:
            gutter.create_text(
                2 * char + 2, y, anchor="e", text=str(channel), font=font, fill=theme["muted"]
            )
        cued = bool(state and state.get("cued"))
        dot = (
            theme["cue"] if cued else theme["knob"] if state and state.get("solo") else theme["ok"]
        )
        gutter.create_text(
            3 * char + 2,
            y,
            text=("◉" if cued else "●") if state else "○",  # ◉: in the headphones only
            font=font,
            fill=dot if state else theme["gutter"],
        )
        lit = {  # S B M, lit and coloured as the mixer's strip (mixer_panel.COLOURS)
            "S": (state is not None, theme["ok"]),
            "R": (bool(state and state.get("stopping")), theme["warn"]),  # waits: yellow
            "M": (bool(state and state.get("muted")), theme["led_on"]),
        }
        for i, (letter, (on, colour)) in enumerate(lit.items()):
            gutter.create_text(
                (5 + 1.6 * i) * char,
                y,
                text=STRIP_LETTERS.get(letter, letter),
                font=font + ("bold",),
                fill=colour if on else theme["gutter"],
                tags=("strip", f"line:{player.line}", f"key:{letter}"),
            )

    def _strip_clicked(self, event) -> None:
        """A click on S, M or R. One binding for the whole gutter: a binding
        per item would stay in Tk for good each time the gutter is redrawn."""
        gutter = self.gutter
        for item in gutter.find_overlapping(event.x - 2, event.y - 2, event.x + 2, event.y + 2):
            tags = gutter.gettags(item)
            if "strip" not in tags:
                continue
            line = next(int(t[5:]) for t in tags if t.startswith("line:"))
            key = next(t[4:] for t in tags if t.startswith("key:"))
            if self._highlight_job is not None:  # typed just now: the strip is old
                self.highlight_now()
            player = next((p for p in self.players if p.line == line), None)
            if player is not None:
                self.host.tab_player(self, player, key)
            return

    def set_players(self, states: dict[str, dict], bindings: dict[str, int]) -> None:
        """Running players and controller channels, for the strip in the gutter."""
        if (states, bindings) != (self.player_states, self.bindings):
            self.player_states, self.bindings = states, bindings
            self._draw_gutter()

    def set_elsewhere(self, lines) -> None:
        """Lines of running players that another line (block) started: their
        strip is dimmed, the line that runs stays lit."""
        lines = frozenset(lines)
        if lines != self.elsewhere:
            self.elsewhere = lines
            self._draw_gutter()

    def current_players(self) -> list[PlayerLine]:
        """The players of the text as it is now, not as the last lint saw it."""
        if self.plain:
            return []
        try:
            return self.language.players(self.get_text())
        except Exception as exc:  # a parser bug must never get in the way of playing
            self._failed_once("players", exc)
            return []

    def player_at_cursor(self) -> PlayerLine | None:
        line = self.cursor_line
        return next((p for p in self.players if p.line <= line <= p.end_line), None)

    def statement(self, player: PlayerLine) -> Block:
        lines = self.text.get(f"{player.line}.0", f"{player.end_line}.end")
        return Block(player.line, player.end_line, lines)

    # --- small edits --------------------------------------------------------------------

    def selected_lines(self) -> tuple[int, int]:
        """The lines of the selection (one ending at a line start leaves that
        line out), or the cursor's line."""
        text = self.text
        if not text.tag_ranges("sel"):
            return self.cursor_line, self.cursor_line
        first = int(text.index("sel.first").split(".")[0])
        end = text.index("sel.last")
        last = int(end.split(".")[0])
        if last > first and end.endswith(".0"):
            last -= 1
        return first, last

    def toggle_comment(self) -> tuple[bool, int, int]:
        """Ctrl+/: the selected lines (or the cursor's) in or out of comments
        together, as one undo step (indent.toggle_comments). Returns whether
        they are comments now, and the first and last line."""
        text = self.text
        first, last = self.selected_lines()
        selected = bool(text.tag_ranges("sel"))
        old = text.get(f"{first}.0", f"{last}.end")
        lines, on = indent.toggle_comments(old.split("\n"))
        new = "\n".join(lines)
        if new != old:
            line, col = position(text, "insert")
            change = (
                len(lines[line - first]) - len(old.split("\n")[line - first])
                if first <= line <= last
                else 0
            )
            self._replace(f"{first}.0", f"{last}.end", new)
            if selected:
                text.tag_add("sel", f"{first}.0", f"{last}.end")
            if first <= line <= last:
                text.mark_set("insert", at(line, max(0, col + change)))
            self._cursor_moved()
        return on, first, last

    def duplicate_block(self) -> None:
        """Copy the block below itself, as a starting point for a variation."""
        block = find_block(self.get_text(), self.cursor_line)
        if block is None:
            return
        self.text.edit_separator()
        self.text.insert(f"{block.last_line}.end", "\n\n" + block.code)
        self.text.mark_set("insert", f"{block.last_line + 2}.0")
        self.text.see(f"{block.last_line + 2 + block.last_line - block.first_line}.0")
        self._cursor_moved()

    def replace_block(self, block: Block, code: str) -> None:
        """Put `code` in the place of `block` (one undo step)."""
        self._replace(f"{block.first_line}.0", f"{block.last_line}.end", code)
        self.text.mark_set("insert", f"{block.first_line}.0")
        self.text.see("insert")
        self._cursor_moved()

    # --- run feedback ---------------------------------------------------------------

    def mark_block(self, name: str, first_line: int) -> None:
        """Remember where a block starts, even if lines above it change."""
        self.text.mark_set(name, f"{first_line}.0")
        self.text.mark_gravity(name, "right")  # text inserted right here pushes it down

    def block_line(self, name: str, default: int) -> int:
        try:
            line = int(self.text.index(name).split(".")[0])
            self.text.mark_unset(name)
            return line
        except tk.TclError:
            return default

    def set_pending(self, first: int, last: int, on: bool) -> None:
        if on:
            self.text.tag_add("pending", f"{first}.0", f"{last}.end+1c")
        else:  # only this block's: others may still wait for the bar
            self.text.tag_remove("pending", f"{first}.0", f"{last}.end+1c")

    def flash(self, first: int, last: int, ms: int = 250, colour: str | None = None) -> None:
        """Light a block up; in a session in the colour of who ran it."""
        tint = blend(colour, self.theme["bg"], 0.55) if colour else self.theme["flash"]
        self.text.tag_configure("flash", background=tint)
        start, end = f"{first}.0", f"{last}.end+1c"
        self.text.tag_add("flash", start, end)
        self.after(ms, self._flash_off)

    def _flash_off(self) -> None:
        if self.text.winfo_exists():
            self.text.tag_remove("flash", "1.0", "end")

    def clear_errors(self, first: int, last: int) -> None:
        self.text.tag_remove("error", f"{first}.0", f"{last}.end+1c")

    def mark_error(self, line: int, see: bool = True) -> None:
        self.text.tag_add("error", f"{line}.0", f"{line}.end")
        if see:
            self.text.see(f"{line}.0")
