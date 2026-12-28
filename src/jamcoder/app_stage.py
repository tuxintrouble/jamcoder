"""The stage in the app: projection, themes, snapshots (scenes.py) and the block history."""

from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path

from . import (
    dialogs,
    documents,
    prompts,
    scenes,
    stage,
    theme_dialog,
)
from . import theme as themes
from .blocks import find_block
from .keyboard_window import KeyboardWindow
from .projection import Projection
from .record_window import RecordWindow
from .settings_dialog import ProjectionDialog


class StagePart:
    """Mixed into `App` (stage); uses its tabs, backend and settings."""

    record_window: RecordWindow | None = None

    # --- Tools > Recording: the session recording in a window --------------------

    def toggle_record_window(self) -> None:
        """Shift+F12: the window opens and closes; a recording runs on without it."""
        if self.not_as_guest("recording"):
            return
        if self.record_window is not None:
            self.record_window.close()
        else:
            self.open_record_window()

    def open_record_window(self) -> None:
        if self.not_as_guest("recording"):
            return
        if self.record_window is not None:
            self.record_window.window.deiconify()
            self.record_window.window.lift()
            return
        settings = self.settings
        values = {
            key: settings.get(key) for key in ("record_kind", "record_folder", "record_format")
        }
        self.record_window = RecordWindow(
            self.root, self.theme, values, self._record_state,
            on_start=lambda kind, name: self.recorder.start(kind, name),
            on_stop=self.recorder.stop, on_change=self._record_values,
            choose_folder=lambda now: dialogs.open_directory(
                self.record_window.window, now or None, "Recordings"
            ),
            on_close=self._record_window_closed,
        )  # fmt: skip
        self.keep_on_top("record")
        self.window_keys(self.record_window.window)

    def _record_state(self) -> tuple[str | None, float, str]:
        recorder = self.recorder
        seconds = time.monotonic() - recorder.started if recorder.kind else 0.0
        return recorder.kind, seconds, str(recorder.last or "")

    def _record_values(self, values: dict) -> None:
        self.settings.update(values)
        self._save_settings()

    def _record_window_closed(self) -> None:
        self.record_window = None

    # --- stage: projection, themes, scenes, block history -------------------------

    @property
    def theme_dir(self) -> Path:
        return self.config_dir / "themes"

    @property
    def scene_dir(self) -> Path:
        return self.config_dir / "scenes"

    stage_focus: stage.Focus | None = None  # a launch or a control move to show

    def projection_editor(self, tab) -> tuple:
        """The editor's state as the projection follows it: its cursor line
        and the lines in view."""
        return (tab.cursor_line, tab.view_lines())

    def focus_stage(self, tab, line: int, kind: str) -> None:
        """Something the audience should see happened at `line` ("launch":
        a pad started its block; "controls": a control moved its value); the
        projection shows it while its settings say so, until the editor moves."""
        try:
            self.stage_focus = stage.Focus(tab, line, kind, self.projection_editor(tab))
        except tk.TclError:  # the tab is gone
            self.stage_focus = None

    def toggle_projection(self) -> None:
        if self.projection is not None:
            self.projection.close()
            return
        self.projection = Projection(self, self.theme, self._projection_closed, self.look)
        if self.tab is not None:
            self.tab.text.focus_set()

    def projection_key(self) -> None:
        """F5: opens the projection at once; closing it on stage wants a
        second press within 2 s (the menu entry goes through at once)."""
        if self.projection is None:
            self.toggle_projection()
            return
        now = time.monotonic()
        if now - getattr(self, "_projection_asked", -9.0) < 2.0:
            self._projection_asked = -9.0
            self.projection.close()
        else:
            self._projection_asked = now
            self.say("again (F5): close the projection")

    def projection_fullscreen(self) -> None:
        """Fullscreen on and off; opens the projection if it is closed."""
        if self.projection is None:
            self.toggle_projection()
            self.projection.set_fullscreen(True)
        else:
            self.projection.toggle_fullscreen()
        self.say("projection fullscreen" if self.projection.fullscreen else "projection window")

    def _projection_closed(self) -> None:
        self.projection = None

    @property
    def look(self) -> stage.Look:
        """The projection's settings; a theme's own picture is the default."""
        stored = self.settings.get("projection")
        return stage.look_from(stored if stored else {"image": self.theme.get("image")})

    def projection_settings(self) -> ProjectionDialog:
        if not self._raised(self.projection_dialog):
            self.projection_dialog = ProjectionDialog(
                self.root,
                self.look,
                self.set_look,
                self.theme,
                tabs=lambda: [t.document.name for t in self.tabs],
                presets=self.settings.get("projection_presets"),
                save_presets=self._save_look_presets,
                theme_names=themes.names(self.theme_dir),
            )
        return self.projection_dialog

    def _raised(self, dialog) -> bool:
        """Bring a dialog that is still open to the front. A second one of
        its kind would start from old values and write them over the first's."""
        try:
            if dialog is None or not dialog.window.winfo_exists():
                return False
            if isinstance(dialog.window, tk.Toplevel):
                dialog.window.deiconify()
                dialog.window.lift()
                dialog.window.focus_set()
            else:  # docked: its keys work while it has the focus
                getattr(dialog, "canvas", dialog.window).focus_set()
        except tk.TclError:
            return False
        return True

    def _save_look_presets(self, presets: dict) -> None:
        self.settings["projection_presets"] = presets
        self._save_settings_soon()

    def set_look(self, look: stage.Look) -> None:
        self.settings["projection"] = look.as_dict()
        if self.projection is not None:
            self.projection.set_look(look)
        self._save_settings_soon()  # a slider sends this for every step

    def show_theme_maker(self, state: dict | None = None) -> None:
        """Tools › Theme…: a theme from a few colours (theme_dialog.py)."""
        if state is None:
            name = self.theme_name.get()
            state = theme_dialog.new_state(
                theme_dialog.recipe_of(name, self.theme_dir),
                theme_dialog.starting_name(name, self.theme_dir),
                name,
                stage.own_picture(stage.look_from(self.settings.get("projection")).image),
            )
        self.theme_maker = theme_dialog.ThemeMaker(
            self.root, self.theme, self.theme_dir, self._theme_made, state
        )

    def _theme_made(self, name: str, state: dict) -> None:
        """The maker applied, saved or took back a theme: switch to it, and
        open the maker again unless it is done (the switch closes it)."""
        self.set_theme(name)
        if not state.get("done"):
            self.show_theme_maker(state)

    def set_theme(self, name: str) -> None:
        """Switch colours by building the window again; the sound is not touched.

        Text, cursor and block history survive, the undo history does not.
        """
        rejected: list[str] = []
        theme = themes.load(name, self.theme_dir, rejected)  # before anything is torn down
        self.leave_session()  # the session's tab is about to be rebuilt
        kept = [
            (
                t.document,
                t.get_text(),
                t.text.index("insert"),
                t.document.backed_up,
                t.history,
                t.bookmarks(),
            )
            for t in self.tabs
        ]
        current = self.notebook.index("current") if self.tabs else 0
        status = (self.status_msg.get(), self.status_clock.get(), self.status_conn.get())
        projecting = self.projection is not None
        fullscreen = projecting and self.projection.fullscreen
        controls = self._control_view_shown()
        self._drop_osc()  # built again with the window, if it is on
        windows = [w for w in (self.keyboard_window,) if w is not None]
        reopen = [type(w) for w in windows]
        for window in windows:  # properly: the OSC stream stops, held notes end
            window.close()
        self._close_tool_windows()
        for child in self.root.winfo_children():
            child.destroy()
        self.tabs = []
        self.browser, self.palette, self.projection = None, None, None
        self.player_view = self.mixer_view = self.launcher_view = None  # gone with the window
        self.sequence_view = None
        self._views_win = None  # their own window too
        self._pv_height = None  # measured again in the new colours
        self.theme = theme
        self.theme_name.set(name)
        try:
            self._build()
        except (tk.TclError, ValueError, KeyError, TypeError) as exc:
            # never leave an empty window: the texts live only in `kept` now
            for child in self.root.winfo_children():
                child.destroy()
            self.tabs = []
            self.theme, name, problem = themes.merged({}), themes.DEFAULT, exc
            self.theme_name.set(name)
            self._build()
            self.log(f"caw: theme not usable ({problem}), back to {name}\n")
        for document, text, cursor, backed_up, history, marked in kept:
            tab = self._add_tab(document, text, dirty=document.dirty)
            document.backed_up = backed_up
            tab.history = history
            tab.set_bookmarks(marked)
            tab.text.mark_set("insert", cursor)
            tab.text.see(cursor)
        if kept:
            self.notebook.select(current)
        for var, value in zip(
            (self.status_msg, self.status_clock, self.status_conn), status, strict=True
        ):
            var.set(value)
        self.conn_label.configure(fg=self.theme[self._conn_colour()])
        self._show_load()
        if projecting:
            self.toggle_projection()
            self.projection.set_fullscreen(fullscreen)
        if KeyboardWindow in reopen:
            self.show_keyboard()
        if controls:  # the player view, the mixer or the launcher, as it was
            self.toggle_player_view()
        self.settings["theme"] = name
        if self._save_settings():
            self.say(f"theme {name}")
        self._report_theme(rejected)

    def _close_tool_windows(self) -> None:
        """The editors' and tools' windows go with the old colours: closed
        as their ✕ closes them (else the app would hold on to dead windows
        and could not open them again); a preview playing in one stops."""
        for window, player in ((self.piano_window, "_jcroll"), (self.beat_window, "_jcbeat")):
            if window is not None and window.playing:
                self.backend.execute(f"try:\n    {player}.stop()\nexcept NameError:\n    pass")
        self._previews_stopped()
        for attr, closed in (
            ("piano_window", self._piano_closed),
            ("beat_window", self._beat_closed),
            ("sample_window", self._sample_closed),
            ("looper_window", self._looper_closed),
            ("record_window", self._record_window_closed),
        ):
            if getattr(self, attr, None) is not None:
                closed()

    def _report_theme(self, rejected: list[str]) -> None:
        files = [r for r in rejected if r.endswith(".json")]
        colours = [r for r in rejected if not r.endswith(".json")]
        if files:
            self.log(f"caw: theme file unreadable, dark theme used: {', '.join(files)}\n")
        if colours:
            self.log(f"caw: theme colours must be #rrggbb, ignored: {', '.join(colours)}\n")

    def save_scene(self) -> None:
        tab = self.tab
        if tab is None:
            return
        try:
            scene = scenes.save_scene(self.scene_dir, tab.document.name, tab.get_text())
        except OSError as exc:
            self._failed("snapshot not saved", exc)
            return
        self.say(f"snapshot saved: {scene.label}")

    def scene_palette(self) -> None:
        entries = [(scene.label, scene) for scene in scenes.list_scenes(self.scene_dir)]
        if not entries:
            self.say("no snapshots yet (Ctrl+Alt+S)")
            return
        self._open_palette(
            "Snapshots",
            entries,
            self.open_scene,
            {"F2": self.rename_scene, "Delete": self.delete_scene},
            "Enter open · F2 rename · Del delete",
        )

    def rename_scene(self, scene: scenes.Scene) -> None:
        name = prompts.ask_text(self.root, "Rename snapshot", "name", self.theme, scene.name)
        if name and name.strip():
            try:
                scene = scenes.rename_scene(scene, name)
            except OSError as exc:
                self._failed("snapshot not renamed", exc)
            else:
                self.say(f"snapshot: {scene.label}")
        self.scene_palette()

    def delete_scene(self, scene: scenes.Scene) -> None:
        text = f"Delete the snapshot {scene.label}?"
        if prompts.choose(self.root, "Delete snapshot", text, ["delete", "cancel"], self.theme) == (
            "delete"
        ):
            try:
                scenes.delete_scene(scene)
            except OSError as exc:
                self._failed("snapshot not deleted", exc)
            else:
                self.say(f"snapshot deleted: {scene.label}")
        if scenes.list_scenes(self.scene_dir):
            self.scene_palette()

    def open_scene(self, scene: scenes.Scene) -> None:
        """A snapshot comes back as a new unsaved tab; nothing is overwritten."""
        try:
            text = documents.read_file(scene.path)
        except OSError as exc:
            self._failed("cannot open", exc)
            return
        self._add_tab(self._untitled(), text, dirty=True)
        self.say(f"snapshot: {scene.label}")

    def block_version(self, direction: int) -> None:
        tab = self.tab
        block = find_block(tab.get_text(), tab.cursor_line) if tab is not None else None
        if block is None:
            return
        code = tab.history.step(block.code, direction)
        if code is None:
            self.say("no older version" if direction < 0 else "no newer version")
            return
        tab.replace_block(block, code)
        self.say("older version" if direction < 0 else "newer version")
