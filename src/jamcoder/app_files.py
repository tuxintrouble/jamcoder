"""Tabs and files in the app: open, save, close, autosave, recent files."""

from __future__ import annotations

import datetime
import re
import tkinter as tk
from pathlib import Path

from . import (
    blocks,
    bookmarks,
    dialogs,
    documents,
    launcher,
    menu_guard,
    paths,
    prompts,
    scenes,
)
from .documents import Document
from .editor import EditorTab
from .language import AUTO_CHARS
from .settings_dialog import complete_after, ruler

FILETYPES = [
    ("Python", "*.py"),
    ("Text", "*.txt *.md"),
    ("All files", "*"),
    ("SuperCollider", "*.scd"),
]


class FilesPart:
    """Mixed into `App` (tabs, files); uses its tabs, backend and settings."""

    # --- tabs and files ----------------------------------------------------------

    @property
    def tab(self) -> EditorTab | None:
        try:
            return self.tabs[self.notebook.index("current")]
        except (tk.TclError, IndexError):
            return None

    def _complete_after(self) -> int:
        return complete_after(self.settings.get("complete_after", AUTO_CHARS))

    def _add_tab(self, document: Document, text: str = "", dirty: bool = False) -> EditorTab:
        tab = EditorTab(
            self.notebook,
            document,
            self.font_size,
            self._tab_edited,
            self.theme,
            self.backend.language_for(document.path),
            self._tab_info,
            self,
        )
        tab.auto_complete = self._complete_after()
        tab.auto_pair = bool(self.settings.get("auto_pair", True))
        tab.note_heights = bool(self.settings.get("note_heights", True))
        tab.note_result = str(self.settings.get("note_result") or "layer")
        tab.set_ruler(ruler(self.settings.get("ruler", 80)))
        tab.autofold = bool(self.settings.get("autofold", False))
        tab.set_gutter(self.show_player_strip.get(), bool(self.settings.get("line_numbers", True)))
        self.configure_visuals(tab)
        tab.history = scenes.History()
        tab.set_players(self._states(tab), self.bindings)
        tab.highlighter.set_synths(s["name"] for s in self.backend.synths())
        path = document.path
        if path is not None and path.parent in (
            self.snippet_dir.resolve(),
            self.macro_dir.resolve(),
        ):
            tab.linting = False  # ${1:…} is not Python: no warnings (also after a theme change)
        tab.set_text(text, dirty=dirty)
        self._bind_keys(tab.text)
        self._bind_context_menu(tab)
        tab.bind("<<GutterSized>>", lambda e: self.root.after_idle(self._place_fold_arrows))
        self.tabs.append(tab)
        self.notebook.add(tab, text=document.title)
        self.notebook.select(tab)
        tab.text.focus_set()
        return tab

    def _tab_edited(self, tab: EditorTab) -> None:
        self.notebook.tab(tab, text=tab.document.title)

    def _tab_info(self, tab: EditorTab, text: str, warn: bool) -> None:
        """Hint or warning for the cursor position; never hides a fresh message."""
        if tab is not self.tab:
            return
        self.player_view_follow()
        if text:
            self.status_msg.set(text)
            self.msg_label.configure(fg=self.theme["warn" if warn else "muted"])
            self._info_shown = True
        elif self._info_shown:
            self.status_msg.set("")
            self._info_shown = False

    def _tab_changed(self) -> None:
        tab = self.tab
        if tab is not None:
            self.root.title(f"{tab.document.name} – JamCoder")
            tab.text.focus_set()
            self.root.after_idle(self._place_fold_arrows)

    def select_tab(self, number: int) -> None:
        """Ctrl+1 … Ctrl+9: that tab (1-based); 9 is the last, as in browsers."""
        if self.tabs:
            self.notebook.select(
                len(self.tabs) - 1 if number == 9 else min(number, len(self.tabs)) - 1
            )

    def tab_list(self) -> tk.Menu | None:
        """Every open document in a list under the tab button: reaches the tabs
        the tab bar has no room for."""
        if not self.tabs:
            return None
        theme = self.theme
        menu = tk.Menu(self.root, tearoff=0, bg=theme["panel"], fg=theme["fg"],
                       activebackground=theme["select"], activeforeground=theme["fg"])  # fmt: skip
        current = self.notebook.index("current")
        for number, tab in enumerate(self.tabs):
            mark = "● " if number == current else "   "
            label = f"{mark}{self.notebook.tab(tab, 'text').strip()}"
            menu.add_command(label=label, command=lambda t=tab: self.notebook.select(t))
        button = self.tab_list_button
        x, y = button.winfo_rootx(), button.winfo_rooty() + button.winfo_height()
        menu_guard.popup(menu, x, y)
        return menu

    def cycle_tab(self, step: int) -> None:
        if self.tabs:
            current = self.notebook.index("current")
            self.notebook.select((current + step) % len(self.tabs))

    def new_text_file(self) -> EditorTab:
        """A new tab of plain text: messages for a projection panel, notes."""
        document = self._untitled()
        document.text = True
        return self._add_tab(document, "")

    def new_synth(self) -> EditorTab | None:
        """A synth of one's own: a .scd in the synth folder, from the template;
        Ctrl+Enter loads it, and it loads with each engine start."""
        from .backends.supercollider.language import TEMPLATE

        name = prompts.ask_text(self.root, "New synth", "name (a-z, 0-9, _):", self.theme)
        name = (name or "").strip().lower()
        if not name:
            return None
        if not re.fullmatch(r"[a-z_]\w*", name):
            self.say(f"{name}: a-z, 0-9 and _, a letter first", error=True)
            return None
        if any(s["name"] == name for s in self.backend.synths()):
            self.say(f"{name}: there is such a synth already", error=True)
            return None
        folder = paths.synth_dir()
        path = folder / f"{name}.scd"
        if not path.exists():
            try:
                folder.mkdir(parents=True, exist_ok=True)
                path.write_text(TEMPLATE.format(name=name), encoding="utf-8")
            except OSError as exc:
                self._failed("cannot write", exc)
                return None
        return self.open_file(path)

    def new_file(self) -> EditorTab:
        """A new tab, starting with the header from the settings."""
        document = self._untitled()
        header = documents.header_text(
            str(self.settings.get("new_file_header") or ""),
            datetime.datetime.now(),
            str(self.settings.get("name") or ""),
            document.name,
        )
        tab = self._add_tab(document, header)
        if header:
            tab.text.mark_set("insert", "end-1c")
            tab.text.edit_reset()  # the header is not an edit to undo
        return tab

    def open_dialog(self) -> None:
        tab = self.tab
        start = tab.document.path.parent if tab and tab.document.path else Path.cwd()
        for name in dialogs.open_files(self.root, start, FILETYPES):
            self.open_file(Path(name))

    def open_file(self, path: Path) -> EditorTab | None:
        path = Path(path).resolve()
        for tab in self.tabs:
            if tab.document.path == path:
                self.notebook.select(tab)
                return tab
        try:
            document, text = documents.read_document(path)
        except OSError as exc:
            self._failed("cannot open", exc)
            return None
        current = self.tab
        if current is not None and len(self.tabs) == 1 and self._is_blank(current):
            self._forget(current)  # replace the empty start tab
        tab = self._add_tab(document, text)
        self._note_recent(path)
        tab.set_bookmarks(bookmarks.stored(self.settings, str(path)))
        self.setup_on_open(tab)
        if documents.load_backup(tab.document, text, self._backup_dir(tab.document)) is not None:
            self.say("autosave found: File > Restore autosave")
            self.log(f"caw: unsaved changes found for {path.name} (File > Restore autosave)")
        return tab

    def setup_on_open(self, tab: EditorTab) -> None:
        """A file just opened: its `# [setup]` blocks run once, now or as
        soon as the engine is there (a start with tabs reopened)."""
        if not tab.plain and launcher.setup_blocks(tab.get_text()):
            tab.setup_pending = True
            self.run_setups()

    def run_setups(self) -> None:
        """The `# [setup]` blocks of the tabs opened while there was no engine;
        a guest's sound is the host's, so it waits."""
        if not self._conn_good or self._guest():
            return
        for tab in self.tabs:
            if not tab.setup_pending:
                continue
            tab.setup_pending = False
            found = launcher.setup_blocks(tab.get_text())
            for block in found:
                self._run_block(tab, block)
            if found:
                where = ", ".join(f"line {b.first_line}" for b in found)
                self.log(f"caw: {tab.document.name}: setup ran ({where})\n")

    def _remember_tabs(self) -> None:
        """The open files and the one in front, for the next start. A guest's
        shared tab and tabs never saved are no files: left out."""
        files = [t for t in self.tabs if t.document.path and t is not self.session_tab]
        self.settings["open_tabs"] = [str(t.document.path) for t in files]
        self.settings["open_tab"] = str(self.tab.document.path) if self.tab in files else ""

    def open_at_start(self, names: list[str], reopen: bool = True) -> None:
        """The last time's tabs, then the files asked for, in front of them."""
        if reopen:
            self.reopen_tabs()
        for name in names:
            self.open_file(Path(name))

    def reopen_tabs(self) -> None:
        """The files of the last time again (settings, *reopen tabs*); one
        that is gone is named in the console."""
        paths = self.settings.get("open_tabs")
        if not self.settings.get("reopen_tabs", True) or not isinstance(paths, list):
            return
        recent = self.settings.get("recent_files")  # nothing new was opened: their order stays
        for path in map(Path, map(str, paths)):
            if path.is_file():
                self.open_file(path)
            else:
                self.log(f"caw: not reopened, gone: {path}\n")
        front = str(self.settings.get("open_tab") or "")
        for tab in self.tabs:
            if front and str(tab.document.path) == front:
                self.notebook.select(tab)
        if recent is not None:
            self.settings["recent_files"] = recent

    def _note_recent(self, path: Path) -> None:
        recent = documents.recent_files(self.settings.get("recent_files"), str(path))
        if recent != self.settings.get("recent_files"):
            self.settings["recent_files"] = recent
            self._save_settings_soon()

    def _fill_recent(self, menu: tk.Menu) -> None:
        """File > Open recent, filled when it opens: what is there right now."""
        menu.delete(0, "end")
        paths = documents.recent_files(self.settings.get("recent_files"))
        for path in paths:
            menu.add_command(label=path, command=lambda path=path: self.open_file(Path(path)))
        if not paths:
            menu.add_command(label="nothing yet", state="disabled")

    def goto_block(self, direction: int) -> None:
        tab = self.tab
        if tab is None:
            return
        line = int(tab.text.index("insert").split(".")[0])
        target = blocks.neighbour_block(tab.get_text(), line, direction)
        if target is None:
            self.say("no block further down" if direction > 0 else "no block further up")
            return
        tab.text.tag_remove("sel", "1.0", "end")
        tab.text.mark_set("insert", f"{target}.0")
        tab.text.see("insert")

    def goto_line(self) -> None:
        tab = self.tab
        if tab is None:
            return
        last = int(tab.text.index("end-1c").split(".")[0])
        answer = prompts.ask_text(self.root, "Go to line", f"line (1–{last})", self.theme, ok="go")
        line = documents.line_number(answer, last) if answer is not None else None
        if line is not None:
            tab.text.mark_set("insert", f"{line}.0")
            tab.text.see("insert")
            tab.text.focus_set()

    def _is_blank(self, tab: EditorTab) -> bool:
        return tab.document.path is None and not tab.document.dirty and not tab.get_text()

    def restore_autosave(self) -> None:
        tab = self.tab
        if tab is None:
            return
        backup = documents.load_backup(tab.document, tab.get_text(), self._backup_dir(tab.document))
        if backup is None:
            self.say("no autosave")
            return
        tab.set_text(backup, dirty=True)
        self._tab_edited(tab)
        self.say("autosave restored")

    def save(self, tab: EditorTab | None = None) -> bool:
        tab = tab or self.tab
        if tab is None:
            return False
        if tab.document.path is None:
            return self.save_as(tab)
        return self._write(tab, tab.document.path)

    def save_as(self, tab: EditorTab | None = None) -> bool:
        tab = tab or self.tab
        if tab is None:
            return False
        doc = tab.document
        name = dialogs.save_file(
            self.root,
            doc.path.parent if doc.path else Path.cwd(),
            doc.path.name if doc.path else "",
            FILETYPES if not tab.plain else [FILETYPES[1], FILETYPES[0], FILETYPES[2]],
            ".txt" if tab.plain else ".py",
            confirm=self._confirm_overwrite,
        )
        return bool(name) and self._write(tab, Path(name).resolve())

    def _confirm_overwrite(self, path: str) -> bool:
        answer = prompts.choose(
            self.root, "Save as", f"{Path(path).name} exists.", ["overwrite", "cancel"], self.theme
        )
        return answer == "overwrite"

    def _write(self, tab: EditorTab, path: Path) -> bool:
        self.write_mix(tab)
        try:
            document = tab.document
            documents.write_file(path, tab.get_text(), document.encoding, document.newline)
        except OSError as exc:
            self._failed("cannot save", exc)
            return False
        documents.remove_backup(document, self._backup_dir(document))  # old name's backup
        tab.document.path = path
        tab.mark_saved()
        tab.kind_changed(self.backend.language_for(path))  # .txt: plain text; .scd: SuperCollider
        self._tab_edited(tab)
        self._tab_changed()
        self._keep_bookmarks(tab)
        self._note_recent(path)
        if path.parent.resolve() in (
            self.macro_dir.resolve(),
            (self.config_dir / "presets").resolve(),
        ):
            self._load_presets()  # a macro or preset file: in use at once
        self.say(f"saved {path.name}")
        return True

    def _confirm_discard(self, tabs: list[EditorTab]) -> bool:
        """Ask about unsaved tabs. True = go on (saved or discarded)."""
        for tab in tabs:
            if not tab.document.dirty:
                continue
            self.notebook.select(tab)
            answer = prompts.choose(
                self.root,
                "JamCoder",
                f"Save {tab.document.name}?",
                ["save", "discard", "cancel"],
                self.theme,
            )
            if answer in (None, "cancel") or (answer == "save" and not self.save(tab)):
                return False
        return True

    def _forget(self, tab: EditorTab) -> None:
        if tab is self.session_tab:
            self.leave_session()  # the shared text goes with its tab
        documents.remove_backup(tab.document, self._backup_dir(tab.document))
        self.tabs.remove(tab)
        self.notebook.forget(tab)
        self.trials_gone(tab)  # a synth tried on it: the player as before
        tab.destroy()

    def close_tab(self, tab: EditorTab | None = None) -> None:
        tab = tab or self.tab
        if tab is None or not self._confirm_discard([tab]):
            return
        self._forget(tab)
        if not self.tabs:
            self.new_file()

    def _backup_dir(self, document: Document) -> Path:
        """Untitled documents are backed up in this IDE's own folder."""
        return self.instance.dir if document.path is None else self.autosave_dir

    def _recover_untitled(self) -> None:
        for path in self.instance.orphans():
            try:
                text = documents.read_file(path)
            except OSError:
                continue
            document = self._untitled()
            self._add_tab(document, text, dirty=True)
            document.backed_up = False
            try:  # ours now: first into our folder, then the old one goes
                documents.write_backup(document, text, self._backup_dir(document))
                self.instance.discard(path)
            except OSError:
                pass
            self.log(f"caw: recovered {document.name}\n")

    def _autosave(self) -> None:
        if self._closed:
            return
        try:
            for tab in self.tabs:
                if not tab.document.dirty or tab.document.backed_up:
                    continue  # nothing new: do not even fetch the text
                try:
                    documents.write_backup(
                        tab.document, tab.get_text(), self._backup_dir(tab.document)
                    )
                except OSError as exc:
                    self._failed("autosave failed", exc)
        except Exception as exc:  # backups must go on after any surprise
            self.log(f"caw: autosave: {exc!r}\n")
        finally:
            self._again(documents.AUTOSAVE_SECONDS * 1000, self._autosave)

    def set_font_size(self, size: int) -> None:
        self.font_size = documents.clamp_font(size)
        for tab in self.tabs:
            tab.set_font_size(self.font_size)
        self.settings["editor_font_size"] = self.font_size  # kept for the next start
        self._save_settings()
        self.say(f"font {self.font_size}")

    def _set_synths(self, synths: list[dict]) -> None:
        names = [s["name"] for s in synths]
        for tab in self.tabs:
            tab.set_synths(names)
        if self.browser is not None:  # opened before the runtime was there
            self.browser.refresh()
        if self.keyboard_window is not None:
            self.keyboard_window.synth_box.configure(values=self.backend.live_synths())
        if self.settings.get("check_synths", True):  # new or changed .scd files only
            self.check_synths()
