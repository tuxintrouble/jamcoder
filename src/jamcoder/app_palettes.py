"""Browsers, help, completion, the palettes and bookmarks in the app."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from . import (
    bookmarks,
    documents,
    library,
    macros,
    prompts,
    snippets,
    sounds,
)
from .browser import Browser
from .editor import EditorTab
from .popups import Palette
from .recording import synth_code
from .tkindex import at, position

# Help > Keys: a key that needs Shift on a German keyboard, and the one that does not
KEY_ALTERNATIVES = {"Ctrl+/": "Ctrl+/ or #"}
PALETTE_NAME_W = 44  # the commands column: longer names push their key out
SAVE_DELAY_MS = 500  # settings are written this long after the last change


class PalettesPart:
    """Mixed into `App` (browsers, palettes, bookmarks); uses its tabs, backend and settings."""

    # --- browsers and help -------------------------------------------------------

    def _load_presets(self) -> None:
        """Presets and macros from their files (built-in ones, then one's own)."""
        language = self.backend.language
        if hasattr(language, "presets"):
            language.presets = sounds.load(self.config_dir / "presets")
        language.macros = macros.load([macros.BUILTIN_DIR, self.macro_dir])

    def show_browser(self, tab: str | None = None) -> None:
        """The browser at a tab, or (F2) at the one it showed last."""
        if self.browser is None or not self.browser.open:
            self.browser = Browser(self, self.theme)
            self.keep_on_top("browser")
            self.window_keys(self.browser.window)  # Ctrl+., F-keys, Ctrl+S here too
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
        tab.insert_snippet(f"{name} >> {synth_code(synth)}{template}")

    def save_preset(self, name: str | None = None, effects_only: bool = False) -> bool:
        """Keep the sound of the player line at the cursor as a preset of its
        synth: its keywords but notes and rhythm (sounds.py). `effects_only`:
        its effects, a preset of any synth (`:name`)."""
        tab = self.tab
        code = tab.get_text() if tab is not None else ""
        call = sounds.find(code, tab.cursor_line) if tab is not None else None
        if call is None:
            self.say("put the cursor on a player line")
            return False
        effects = getattr(self.backend.language, "effect_params", lambda: ())()
        sound = sounds.of_line(code, call, set(effects))
        synth = call.synth
        if effects_only:
            sound, synth = {k: v for k, v in sound.items() if k in effects}, sounds.EFFECTS
        if not sound:
            self.say("no effects in this line" if effects_only else "no sound in this line")
            return False
        if name is None:
            title = "Save effects as :name" if effects_only else f"Save preset of {synth}"
            name = prompts.ask_text(self.root, title, "name", self.theme, ok="save")
        if not name or not name.strip():
            return False
        try:
            name = sounds.save(self.config_dir / "presets", synth, name, sound)
        except OSError as exc:
            self._failed("preset not saved", exc)
            return False
        self._load_presets()
        if self.browser is not None and self.browser.open:
            self.browser.show_synths()
        self.say(f"saved: :{name}" if effects_only else f"preset saved: {synth} ♪ {name}")
        return True

    def save_effects(self) -> bool:
        return self.save_preset(effects_only=True)

    def choose_preset(self) -> None:
        """The presets of the line's synth in a palette; one picked replaces
        the line's sound."""
        tab = self.tab
        call = sounds.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        if call is None:
            self.say("put the cursor on a player line")
            return
        found = getattr(self.backend.language, "presets", {}).get(call.synth, {})
        if not found:
            self.say(f"no presets for {call.synth}: Code > Presets > Save preset…")
            return
        entries = [(f"{name}   {sounds.text(sound)}", sound) for name, sound in found.items()]
        self._open_palette(f"Preset for {call.synth}", entries, self._put_sound)

    def _put_sound(self, sound: dict) -> None:
        if self.tab is not None:
            self.tab.text.focus_set()
            self.tab.put_sound(sound)

    def synth_to_keyboard(self, synth: str, preset: str | None = None) -> None:
        """The live keyboard (opened if need be) plays this synth and preset."""
        window = self.show_keyboard()
        if window is not None:
            window.choose(synth, preset)
            self.say(f"keyboard: {synth}{':' + preset if preset else ''}")

    def put_preset(self, synth: str, name: str) -> bool:
        """From the browser: into the player line at the cursor, if it plays
        `synth`; False otherwise."""
        tab = self.tab
        call = sounds.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        sound = getattr(self.backend.language, "presets", {}).get(synth, {}).get(name)
        if call is None or call.synth != synth or not sound:
            return False
        self._put_sound(sound)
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
        rows: list[tuple[str, str, Callable]] = []  # name, key, command

        def add(menu: str, items: list) -> None:
            for item in items:
                if item is None:
                    continue
                if len(item) == 2:
                    add(menu, item[1])
                elif item[3] not in (self.command_palette, self.key_palette):
                    label, accelerator, _, command = item
                    key = (
                        KEY_ALTERNATIVES.get(accelerator, accelerator) if keys_only else accelerator
                    )
                    rows.append((f"{menu}: {label.rstrip('…')}", key, command))

        for menu, items in self._commands():
            add(menu, items)

        def flip(variable, then):  # a check entry of the menus
            return lambda: (variable.set(not variable.get()), then())

        # the menu entries made outside _commands (checks, the session menu)
        panel = [
            ("View: Console", "F4", self.toggle_console),
            ("View: OSC stream", "Shift+F4", self.toggle_osc),
            ("View: Clear console", "", self.clear_log),
            ("View: Full screen", "F11", self.toggle_fullscreen),
            ("View: Toolbar", "", flip(self.show_toolbar, self.set_toolbar)),
            ("View: Player switches in the margin", "",
             flip(self.show_player_strip, self._player_strip_toggled)),
            ("Run: Restart engine", "Ctrl+Shift+R ×2", self.restart_engine),
            ("Run: Keep engine running on quit", "",
             flip(self.keep_runtime, self._keep_runtime_toggled)),
            ("Session: Host session", "", self.host_dialog),
            ("Session: Join session", "", self.join_dialog),
            ("Session: Remove guest", "", self.remove_guest),
            ("Session: Leave session", "", self.leave_session),
        ]  # fmt: skip
        rows += panel
        if keys_only:  # two columns: the key, as wide as the longest, and the command
            rows = [row for row in rows if row[1]]
            width = max((len(key) for _name, key, _c in rows), default=0)
            entries = [(f"{key:<{width}}  {name}", command) for name, key, command in rows]
        else:  # the command, then its key in a column of its own
            width = min(PALETTE_NAME_W, max((len(name) for name, _k, _c in rows), default=0))
            entries = [(f"{name:<{width}}  {key}".rstrip(), command) for name, key, command in rows]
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

    # --- macros -------------------------------------------------------------------

    def macro_palette(self) -> None:
        """All macros; one chosen is typed at the cursor, Tab does the rest."""
        language = self.backend.language
        entries = [(f"{f}   {d}", t) for f, t, d in getattr(language, "fixed_macros", list)()]
        for name, sound in getattr(language, "presets", {}).get(sounds.EFFECTS, {}).items():
            entries.append((f":{name}   {sounds.text(sound)}", f":{name}"))
        entries += [(f":{m.trigger}   {m.description}", f":{m.head}") for m in language.macros]
        self._open_palette("Macros", entries, self._type_macro)

    def _type_macro(self, text: str) -> None:
        if self.tab is not None:
            self.tab.text.insert("insert", text)
            self.tab.text.focus_set()

    def new_macro(self, name: str | None = None) -> EditorTab | None:
        """A macro file of one's own, opened: saving it is all it takes."""
        if name is None:
            name = prompts.ask_text(self.root, "New macro", "name", self.theme, ok="create")
        if not name or not name.strip():
            return None
        try:
            path = macros.create(self.macro_dir, name)
        except OSError as exc:
            self._failed("macro not created", exc)
            return None
        return self._open_macro(path)

    def import_amsynth(self, dirs=None) -> int:
        """amsynth's banks, where it is installed, as presets of `jc_amsyn`; how
        many (0: none found)."""
        from . import amsynth_import

        files = amsynth_import.banks(dirs or amsynth_import.BANK_DIRS)
        if not files:
            self.say("amsynth: no banks found (is amsynth installed?)", error=True)
            return 0
        try:
            _path, count = amsynth_import.write(self.config_dir / "presets", files)
        except OSError as exc:
            self._failed("amsynth banks not imported", exc)
            return 0
        self._load_presets()
        if self.browser is not None and self.browser.open:
            self.browser.show_synths()
        self.say(f"jc_amsyn: {count} presets from {len(files)} banks · p1 >> jc_amsyn:name")
        return count

    def check_synths(self, again: bool = False) -> bool:
        """Each synth with a .scd rendered offline and looked at (synth_check):
        NaN, far too loud, direct current, no sound. Those checked before
        come from the cache; `again` checks all anew. In a thread, at low
        priority; the browser marks what it finds. False if it cannot run."""
        from . import library, synth_check
        from .backends.renardo import sclang as sc

        if getattr(self, "_checking_synths", False):
            return True
        files = {name: path for name, path in
                 (getattr(self.backend.language, "synth_files", None) or {}).items()
                 if name not in library.NOT_INSTRUMENTS}  # fmt: skip
        sclang = sc.find_sclang(str((self.settings.get("engine") or {}).get("sclang") or ""))
        if not files or not sclang:
            return False
        self._checking_synths = True
        infos = getattr(self.backend.language, "synth_info", None) or {}
        weigh = {name for name in files if "load" not in infos.get(name, {})}  # one's own
        post = self.backend.post

        def run() -> None:
            from . import setup_check

            try:
                if again:
                    synth_check.forget(files)
                version = self._sc_versions.get(sclang) if hasattr(self, "_sc_versions") else None
                if version is None:
                    version = setup_check.sc_version(sclang) or ""
                    self._sc_versions = {sclang: version}
                say = lambda text: post("log", {"level": "normal", "text": f"caw: {text}"})  # noqa: E731
                found = synth_check.check(files, sclang, sc_version=version, say=say,
                                          weigh=weigh)  # fmt: skip
            except Exception as exc:  # the check must never get in the way
                post("log", {"level": "normal", "text": f"caw: synth check: {exc!r}"})
                found = {}
            post("call", {"fn": self._synths_checked, "arg": found})

        threading.Thread(target=run, name="synth-check", daemon=True).start()
        return True

    def check_synths_again(self) -> None:
        if self.check_synths(again=True):
            self.say("checking all synths: about a minute, the log says when")
        else:
            self.say("synth check: needs the engine and SuperCollider", error=True)

    def _synths_checked(self, found: dict) -> None:
        self._checking_synths = False
        self.synth_problems = {name: r for name, r in found.items() if r.problems}
        self.synth_loads = {name: r.load for name, r in found.items() if r.load is not None}
        if self.browser is not None and self.browser.open:
            self.browser.show_synths()

    def _keyboard_synth(self, name: str) -> None:
        """The keyboard plays another synth; one the check found wrong with is said."""
        self.backend.keyboard_synth(name)
        warning = self.synth_warning(name)
        if warning:
            self.say(f"⚠ {warning}", error=True)

    def synth_warning(self, name: str) -> str:
        """`noquarter: NaN or Inf …` if the synth check found something."""
        found = (getattr(self, "synth_problems", None) or {}).get(name)
        return f"{name}: {found.text()}" if found is not None else ""

    def _synth_tables(self) -> dict[int, list[float]]:
        """What JamCoder's synths read from the server: the DX7 voices
        (the engine asks at each start, from its own thread)."""
        from . import dx7

        voices = dx7.table(self.config_dir)
        if not voices:  # jc_fmsyn would be silent; called in the backend's thread: no Tk here
            hint = "caw: jc_fmsyn has no voices yet: Help > Check setup"
            self.backend.post("log", {"level": "normal", "text": hint})
        return {dx7.BUFFER: voices}

    def import_dx7_folder(self) -> tuple[int, int]:
        """DX7 cartridges in a folder of one's choice and below."""
        if self.not_as_guest("DX7 import"):
            return (0, 0)
        from . import dialogs, dx7

        start = next((d for d in dx7.CARTRIDGE_DIRS if d.is_dir()), Path.home())
        folder = dialogs.open_directory(self.root, start, title="DX7 cartridges (.syx, .dx7)")
        if not folder:
            return 0, 0
        return self.import_dx7(dx7.cartridges([Path(folder)]))

    def import_dx7(self, files=None) -> tuple[int, int]:
        """DX7 cartridges (.syx, .dx7) as voices of `jc_fmsyn`: `files`, or
        those where hexter and Dexed keep theirs. (added, in all)"""
        if self.not_as_guest("DX7 import"):
            return (0, 0)
        from . import dx7

        if files is None:
            files = dx7.cartridges()
        if not files:
            self.say("DX7: no cartridges found: Import DX7 folder…", error=True)
            return 0, 0
        try:
            added, count = dx7.import_files(self.config_dir, files)
        except OSError as exc:
            self._failed("DX7 cartridges not imported", exc)
            return 0, 0
        self._load_presets()
        self.backend.load_table(dx7.BUFFER, dx7.table(self.config_dir))
        if self.browser is not None and self.browser.open:
            self.browser.show_synths()
        self.say(f"jc_fmsyn: {added} new voices, {count} in all · p1 >> jc_fmsyn:name")
        return added, count

    def edit_presets(self) -> None:
        """Pick a synth (the cursor line's first) and open the file of its
        own presets; for one with built-in presets only, a copy of them."""
        found = getattr(self.backend.language, "presets", {})
        tab = self.tab
        call = sounds.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        synths = sorted(found)
        if call is not None:  # the line's synth first, with presets yet or not
            synths = [call.synth] + [s for s in synths if s != call.synth]
        own = self.config_dir / "presets"
        entries = []
        for synth in synths:
            names = ", ".join(found.get(synth, {})) or "none yet"
            mine = (own / f"{synth}.json").exists()
            label = f"{':' if synth == sounds.EFFECTS else ''}{synth}   {names}"
            entries.append(
                (
                    label + ("" if mine or not found.get(synth) else "   (built-in: edits a copy)"),
                    synth,
                )
            )
        self._open_palette("Edit presets", entries, self._edit_presets)

    def _edit_presets(self, synth: str) -> EditorTab | None:
        try:
            tab = self.open_file(sounds.own_file(self.config_dir / "presets", synth))
        except OSError as exc:
            self._failed("presets not opened", exc)
            return None
        if tab is not None:
            self.say("presets: a name set to null hides a built-in one; save to use them")
        return tab

    def edit_macro(self) -> None:
        """Pick a macro file and open it; a built-in one is copied first."""
        own = self.macro_dir.resolve()
        entries = []
        for macro in macros.load([macros.BUILTIN_DIR, self.macro_dir]):
            mine = macro.path is not None and macro.path.parent.resolve() == own
            label = f":{macro.trigger}" + ("" if mine else "   (built-in: edits a copy)")
            entries.append((label, macro))
        presets = self.config_dir / "presets" / f"{sounds.EFFECTS}.json"
        entries.append((":effects   (the file of your effects presets)", presets))
        self._open_palette("Edit macro", entries, self._edit_macro)

    def _edit_macro(self, macro) -> EditorTab | None:
        try:
            if isinstance(macro, Path):
                if not macro.exists():
                    documents.write_file(macro, "{}\n")
                return self.open_file(macro)
            return self._open_macro(macros.own_copy(macro, self.macro_dir))
        except OSError as exc:
            self._failed("macro not opened", exc)
            return None

    def _open_macro(self, path: Path) -> EditorTab | None:
        tab = self.open_file(path)
        if tab is not None:
            self.say("macro: {name} in the trigger takes a value; save to use it")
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
