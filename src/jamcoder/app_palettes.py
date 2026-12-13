"""Browsers, help, completion, the palettes and bookmarks in the app."""

from __future__ import annotations

from pathlib import Path

from . import (
    bookmarks,
    library,
    prompts,
    snippets,
)
from .browser import Browser
from .editor import EditorTab
from .popups import Palette
from .tkindex import at, position

# Help > Keys: a key that needs Shift on a German keyboard, and the one that does not
KEY_ALTERNATIVES = {"Ctrl+/": "Ctrl+/ or #"}
SAVE_DELAY_MS = 500  # settings are written this long after the last change


class PalettesPart:
    """Mixed into `App` (browsers, palettes, bookmarks); uses its tabs, backend and settings."""

    # --- browsers and help -------------------------------------------------------

    def _load_presets(self) -> None:
        language = self.backend.language
        if hasattr(language, "presets"):
            language.presets = library.load_presets(self.config_dir / "presets")

    def show_browser(self, tab: str | None = None) -> None:
        """The browser at a tab, or (F2) at the one it showed last."""
        if self.browser is None or not self.browser.open:
            self.browser = Browser(self, self.theme)
        self.browser.show(tab or str(self.settings.get("browser_tab") or ""))

    def browser_tab_shown(self, tab: str) -> None:
        if self.settings.get("browser_tab") != tab:
            self.settings["browser_tab"] = tab
            self._save_settings_soon()

    def show_help(self) -> None:
        if self.tab is not None and not self.tab.show_help():
            self.say("no help for this word")

    def insert_text(self, text: str) -> None:
        if self.tab is not None:
            self.tab.insert_text(text)

    def insert_loop(self, name: str) -> None:
        """A file of a loop folder at the cursor: loop("name")."""
        tab = self.tab
        if tab is None:
            return
        line, col = position(tab.text, "insert")
        old = tab.text.get(f"{line}.0", f"{line}.end")
        new, cursor = library.insert_loop(old, col, name, tab.get_text())
        tab.text.delete(f"{line}.0", f"{line}.end")
        tab.text.insert(f"{line}.0", new)
        tab.text.mark_set("insert", at(line, cursor))
        tab.text.focus_set()

    def insert_sample(self, char: str, index: int, pack: int = 0) -> None:
        """Put a sample character at the cursor, with `spack=` and `sample=`
        where they fit."""
        tab = self.tab
        if tab is None:
            return
        line, col = position(tab.text, "insert")
        old = tab.text.get(f"{line}.0", f"{line}.end")
        new, cursor = library.insert_sample(old, col, char, index, pack)
        tab.text.delete(f"{line}.0", f"{line}.end")
        tab.text.insert(f"{line}.0", new)
        tab.text.mark_set("insert", at(line, cursor))
        tab.text.focus_set()

    def insert_player(self, synth: str, template: str) -> None:
        """A new player line for a synth, on its own line, with tab stops."""
        tab = self.tab
        if tab is None:
            return
        name = self.backend.language.player_name(synth, tab.get_text())
        if tab.text.get("insert linestart", "insert lineend").strip():
            tab.text.mark_set("insert", "insert lineend")
            tab.text.insert("insert", "\n\n")
        tab.insert_snippet(f"{name} >> {synth}{template}")

    def save_preset(self, name: str) -> bool:
        """Keep the player statement at the cursor as a preset of its synth."""
        tab = self.tab
        player = tab.player_at_cursor() if tab is not None else None
        found = library.preset_from_statement(tab.statement(player).code) if player else None
        if found is None:
            self.say("put the cursor on a player line")
            return False
        try:
            path = library.save_preset(self.config_dir / "presets", found[0], name, found[1])
        except OSError as exc:
            self._failed("preset not saved", exc)
            return False
        self._load_presets()
        self.say(f"preset saved: {found[0]}/{path.stem}")
        return True

    # --- completion and palettes ------------------------------------------------

    def complete(self) -> None:
        if self.tab is not None:
            self.tab.complete()

    def _text_event(self, name: str) -> None:
        """Let the editor's own binding do it (undo, redo)."""
        if self.tab is not None:
            self.tab.text.event_generate(name)

    def _find(self, replace: bool) -> None:
        if self.tab is not None:
            self.tab.show_find(replace)

    def _find_next(self, direction: int) -> None:
        if self.tab is not None:
            self.tab.find_next(direction)

    def _shift(self, out: bool) -> None:
        if self.tab is not None:
            self.tab.shift_lines(out)

    def value_slider(self) -> None:
        """A slider for the parameter at the cursor (lpf=800): drag it or use ↑ ↓."""
        tab = self.tab
        if tab is not None and not tab.open_slider():
            self.say("no parameter here (e.g. lpf=800)")

    def select_all(self) -> None:
        tab = self.tab
        if tab is not None:
            tab.text.tag_add("sel", "1.0", "end-1c")
            tab.text.mark_set("insert", "end-1c")

    # --- bookmarks ---------------------------------------------------------------

    def toggle_bookmark(self) -> None:
        tab = self.tab
        if tab is None:
            return
        on = tab.toggle_bookmark()
        self.say(f"bookmark {tab.cursor_line}" if on else "bookmark off")
        self._keep_bookmarks(tab)

    def goto_bookmark(self, direction: int) -> None:
        tab = self.tab
        if tab is not None and tab.goto_bookmark(direction) is None:
            self.say("no bookmarks (Ctrl+B)")

    def player_palette(self) -> None:
        """Ctrl+Shift+O: every player of the text, to jump to its line."""
        tab = self.tab
        if tab is None:
            return
        line_of = lambda n: tab.text.get(f"{n}.0", f"{n}.0 lineend").strip()  # noqa: E731
        entries = [
            (f"{p.name:<4} {p.line:>4}  {line_of(p.line)}", p.line) for p in tab.current_players()
        ]
        if not entries:
            self.say("no players in the text")
            return
        self._open_palette("Players", entries, lambda line: self._jump_to(tab, line))

    def bookmark_palette(self) -> None:
        tab = self.tab
        if tab is None:
            return
        entries = [
            (f"{line:>4}  {tab.text.get(f'{line}.0', f'{line}.0 lineend').strip()}", line)
            for line in tab.bookmarks()
        ]
        if not entries:
            self.say("no bookmarks (Ctrl+B)")
            return
        self._open_palette("Bookmarks", entries, lambda line: self._jump_to(tab, line))

    def _jump_to(self, tab: EditorTab, line: int) -> None:
        tab.text.mark_set("insert", f"{line}.0")
        tab.text.see("insert")
        tab.text.focus_set()

    def clear_bookmarks(self) -> None:
        tab = self.tab
        if tab is not None:
            tab.set_bookmarks([])
            self._keep_bookmarks(tab)
            self.say("bookmarks cleared")

    def _keep_bookmarks(self, tab: EditorTab) -> None:
        """Bookmarks of a saved file come back when it is opened again."""
        if tab.document.path is not None:
            bookmarks.store(self.settings, str(tab.document.path), tab.bookmarks())
            self._save_settings()

    def _open_palette(
        self,
        title: str,
        entries: list[tuple[str, object]],
        on_pick,
        actions=None,
        hint="",
        preview=None,
    ) -> None:
        if self.palette is not None:
            self.palette.close()
        self.palette = Palette(
            self.root, title, entries, on_pick, self.theme, actions, hint, preview
        )

    def key_palette(self) -> None:
        """Help > Keys: every command that has a key, to search and to run."""
        self.command_palette(keys_only=True)

    def command_palette(self, keys_only: bool = False) -> None:
        entries = []

        def add(menu: str, items: list) -> None:
            for item in items:
                if item is None:
                    continue
                if len(item) == 2:
                    add(menu, item[1])
                elif item[3] not in (self.command_palette, self.key_palette):
                    label, accelerator, _, command = item
                    if keys_only and accelerator:
                        key = KEY_ALTERNATIVES.get(accelerator, accelerator)
                        entries.append((f"{key:<15}{menu}: {label.rstrip('…')}", command))
                    elif not keys_only:
                        shortcut = f"   {accelerator}" if accelerator else ""
                        entries.append((f"{menu}: {label.rstrip('…')}{shortcut}", command))

        for menu, items in self._commands():
            add(menu, items)
        panel = [
            ("View: Console", "F4", self.toggle_console),
            ("View: OSC stream", "Shift+F4", self.toggle_osc),
            ("View: Pad controller", "", self.toggle_controller),
            ("View: Clear log", "", self.clear_log),
        ]
        for label, key, command in panel:
            if keys_only and key:
                entries.append((f"{key:<15}{label}", command))
            elif not keys_only:
                entries.append((f"{label}   {key}".rstrip(), command))
        self._open_palette("Keys" if keys_only else "Commands", entries, lambda command: command())

    def snippet_dirs(self) -> list[Path]:
        return [snippets.BUILTIN_DIR, *self.backend.language.snippet_dirs, self.snippet_dir]

    def snippet_palette(self) -> None:
        found = snippets.load(self.snippet_dirs())
        width = max((len(s.name) for s in found), default=0)
        entries = [
            (f"{s.name:<{width}}  {s.description}" if s.description else s.name, s.body)
            for s in found
        ]
        self._open_palette(
            "Snippets",
            entries,
            self._insert_snippet,
            preview=lambda body: snippets.expand(str(body))[0],
        )

    def new_snippet(self, name: str | None = None) -> EditorTab | None:
        """A snippet of one's own from the selection (or a small example),
        opened as a file: saving it is all it takes."""
        if name is None:
            name = prompts.ask_text(self.root, "New snippet", "name", self.theme, ok="create")
        if not name or not name.strip():
            return None
        body = self.tab.text.get("sel.first", "sel.last") if self._has_selection() else ""
        try:
            path = snippets.create(self.snippet_dir, name, body)
        except OSError as exc:
            self._failed("snippet not created", exc)
            return None
        return self._open_snippet(path)

    def _has_selection(self) -> bool:
        return self.tab is not None and bool(self.tab.text.tag_ranges("sel"))

    def edit_snippet(self) -> None:
        """Pick a snippet and open its file; a built-in one is copied first."""
        own = self.snippet_dir.resolve()
        entries = []
        for snippet in snippets.load(self.snippet_dirs()):
            mine = snippet.path is not None and snippet.path.parent.resolve() == own
            label = snippet.name if mine else f"{snippet.name}   (built-in: edits a copy)"
            entries.append((label, snippet))
        self._open_palette("Edit snippet", entries, self._edit_snippet)

    def _edit_snippet(self, snippet: snippets.Snippet) -> EditorTab | None:
        try:
            return self._open_snippet(snippets.own_copy(snippet, self.snippet_dir))
        except OSError as exc:
            self._failed("snippet not opened", exc)
            return None

    def _open_snippet(self, path: Path) -> EditorTab | None:
        tab = self.open_file(path)
        if tab is not None:
            self.say("snippet: ${1:text} is a tab stop, $0 the end; save to use it")
        return tab

    def insert_banner(self, comment: str | None = None) -> None:
        """Big letters as comment lines, above the cursor's line (one undo
        step). Without `comment` a dialog asks for text, font and frame."""
        tab = self.tab
        if tab is None:
            return
        if comment is None:
            selected = tab.text.get("sel.first", "sel.last") if tab.text.tag_ranges("sel") else ""
            comment = prompts.ask_banner(self.root, self.theme, selected.strip()[:40])
        if not comment:
            return
        line = tab.cursor_line
        tab._replace(f"{line}.0", f"{line}.0", comment)
        tab.text.mark_set("insert", f"{line + comment.count(chr(10))}.0")
        tab.text.see("insert")
        tab.text.focus_set()

    def _insert_snippet(self, body: str) -> None:
        if self.tab is not None:
            self.tab.insert_snippet(body)

    def _save_settings(self) -> bool:
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        try:
            library.save_settings(self.config_dir, self.settings)
        except OSError as exc:
            self._failed("settings not saved", exc)
            return False
        return True

    def _save_settings_soon(self) -> None:
        """Save once things have been quiet for a moment, not on every step."""
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(SAVE_DELAY_MS, self._save_settings)
