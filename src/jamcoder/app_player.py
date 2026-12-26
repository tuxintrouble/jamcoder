"""The player view (F6) in the app: which player it shows, and what its
controls do to the code and the sound.

The view follows the cursor: a line of a player statement makes that player
the focused one; elsewhere the last one stays (as Bitwig keeps its device).
A move writes the number into the player's line (or appends `name=value`)
and a running player hears it at once, as from Alt+Up.
"""

from __future__ import annotations

import re
import tkinter as tk

from jamcoder_agent.protocol import FADER_UNITY

from . import device_colours, launcher
from . import player_params as pp
from .editor import EditorTab
from .param_picker import Picker
from .player_panel import PlayerPanel
from .view_style import FONT_FAMILY, VALUE_FONT
from .view_tabs import VIEWS, device_badges, mark_tabs, view_tabs
from .widgets import Tooltip

FOLD_FONT = (FONT_FAMILY, 14, "bold")  # the head's ▾ / ▴: to be hit at a glance
REFRESH_MS = 60  # the view follows the cursor at most this often
FOLLOW_MS = 100  # how often knobs on a var or a pattern ask for the value
PAGING = ("page_prev", "page_next", "track_prev", "track_next")  # a device's ◀ ▶ buttons


class PlayerViewPart:
    """Mixed into `App`; uses its tabs, backend, pane and status line."""

    player_view: PlayerPanel | None = None
    _pv_height: int | None = None  # the room both views take, see _control_height
    _view_room: int | None = None  # the room under the editor as last left (a sash moved)
    _view_mode: str = "player"  # what F6 opens: "player" or "mixer"
    _pv_name: str = ""  # the focused player
    _pv_cursor: tuple | None = None  # (tab, line) of the cursor when last looked at
    _pv_pages: dict | None = None  # player -> the first column a device works (pp.SLOTS a page)
    _pv_screen: dict | None = None  # player -> the page on screen (turned there, or by the device)
    _device_modes: dict | None = None  # device -> its mode, as its events tell
    _device_order: list | None = None  # the devices in the order they came (their colours)
    _pv_at: tuple = ()  # (player, parameter) the cursor was in last
    _pv_layouts: dict | None = None  # synth -> pp.Layout
    _pv_kept: dict | None = None  # (player, synth) -> pp.Kept: controls keep their places
    _pv_job: str | None = None
    _pv_follow: tuple | None = None  # (player, [attrs]) whose knobs follow their values
    _pv_asking = False  # a player_values request is out
    _pv_sent: tuple | None = None  # the instrument page the devices have
    _pv_moves: dict | None = None  # device moves not written yet, the last of each control

    def toggle_player_view(self) -> None:
        """F6: the views under the editor, or away; they open as they were
        last, the player view, the mixer or the launcher (one place, Shift+F6
        goes on to the next)."""
        if self._control_view_shown():
            self._fold_or_close()
        else:
            self.show_control_view(self._view_mode)

    def toggle_view(self, name: str) -> None:
        """F6 the mixer, F7 the player view, F8 the launcher: shown, or
        folded to its head (its tabs stay) if it is shown already."""
        if self._control_view_shown() and self._view_mode == name:
            self._fold_or_close()
        else:
            self.show_control_view(name)

    def view_tab(self, name: str) -> None:
        """A tab in the views' head: another view, or the one shown opened
        again when the views are folded to their head."""
        if name == self._view_mode and self._control_view_shown():
            if self._views_folded:
                self.fold_views(False)
            return
        self.show_control_view(name)

    def toggle_views(self) -> None:
        """Ctrl+Alt+V: the view under the editor folds or unfolds; none: the last one."""
        self.toggle_view(self._view_mode or "mixer")

    def _control_view_shown(self) -> bool:
        views = (self.player_view, self.mixer_view, self.fixed_view, self.launcher_view,
                 self.sequence_view)  # fmt: skip
        return any(v is not None for v in views)

    def _close_control_views(self, keep_window: bool = False) -> None:
        self._close_player_view()
        self._close_fixed_view()
        self._close_mixer_view()
        self._close_launcher_view()
        self._close_sequence_view()
        if not keep_window:
            self._drop_views_window()

    _views_folded = False  # the view shows only its head: title and tabs
    _folded_parts: list = []  # (widget, pack options) taken away while folded

    def _fold_or_close(self) -> None:
        """Under the editor the view folds and unfolds; in its own window it goes."""
        panel = self._shown_view()
        if panel is not None and self._docked(panel):
            self.fold_views(not self._views_folded)
        else:
            self._close_control_views()

    def _shown_view(self):
        views = (self.player_view, self.mixer_view, self.fixed_view, self.launcher_view,
                 self.sequence_view)  # fmt: skip
        return next((v for v in views if v is not None), None)

    def fold_views(self, fold: bool) -> None:
        """The head's arrow: the view down to its head at the window's lower
        edge (its tabs stay), or up again."""
        panel = self._shown_view()
        if panel is None or not self._docked(panel) or fold == self._views_folded:
            return
        head = getattr(panel, "head", None)
        if fold:
            parts = [w for w in panel.pack_slaves() if w is not head]
            self._folded_parts = [(w, w.pack_info()) for w in parts]
            for widget in parts:
                widget.pack_forget()
        else:
            for widget, options in self._folded_parts:
                options = {k: v for k, v in options.items() if k != "in"}
                if widget.winfo_exists():
                    widget.pack(**options)
            self._folded_parts = []
        self._views_folded = fold
        self.hide_master(fold)
        self._remember_views()
        self._show_fold(panel)
        self.root.after_idle(lambda: self.fit_control_view(panel))

    def _show_fold(self, panel) -> None:
        """The arrow in the middle of the view's head."""
        head = getattr(panel, "head", None)
        if head is None or not self._docked(panel):
            return
        arrow = getattr(panel, "fold_arrow", None)
        if arrow is None or not arrow.winfo_exists():
            arrow = panel.fold_arrow = tk.Label(
                head, bg=self.theme["panel"], fg=self.theme["fg"], font=FOLD_FONT,
                cursor="hand2", padx=8,
            )  # fmt: skip
            arrow.place(relx=0.5, rely=0.5, anchor="center")
            arrow.bind("<Button-1>", lambda e: self.fold_views(not self._views_folded))
            Tooltip(arrow, lambda: "show" if self._views_folded else "fold", self.theme,
                    VALUE_FONT)  # fmt: skip
        arrow.configure(text="▴" if self._views_folded else "▾")

    def _remember_views(self) -> None:
        """For the next start: the view shown and whether it is folded."""
        self.settings["views"] = {"view": self._view_mode, "folded": self._views_folded}

    def restore_views(self) -> None:
        """At the start: the view of last time, folded or not (only once one
        was used; under the editor, a window of views is opened by hand)."""
        last = self.settings.get("views")
        if not isinstance(last, dict) or self._views_window_wanted():
            return
        self.show_control_view(str(last.get("view") or "mixer"))
        if last.get("folded"):
            self.root.after_idle(lambda: self.fold_views(True))

    def show_control_view(self, name: str, again: bool = False) -> None:
        """One of the three views in its place: under the editor, or in a
        window of their own (settings, in a window: views). `again`: the
        place changed, the window too."""
        shown = self._shown_view()
        docked = shown is not None and self._docked(shown) and not self._views_folded
        if docked and shown.winfo_height() > 1:  # the next view takes the same room
            self._view_room = shown.winfo_height()
        old = None
        if shown is not None and self._docked(shown) and not again:
            # it stays in sight while the next is built in the same slot under
            # the editor, then gives way: nothing else on screen moves
            old = shown
            self._forget_view_attribute(old)
        self._view_holder = old
        try:
            self._close_control_views(keep_window=not again)
            opened = {
                "mixer": self._open_mixer_view,
                "controls": self._open_fixed_view,
                "launcher": self._open_launcher_view,
                "sequence": self._open_sequence_view,
            }.get(name, self._open_player_view)
            opened()
        finally:
            self._view_holder = None
            if old is not None:
                old.destroy()

    def _forget_view_attribute(self, panel) -> None:
        """The app no longer knows `panel` as its view (it goes soon)."""
        for attribute in ("player_view", "mixer_view", "fixed_view", "launcher_view",
                          "sequence_view"):  # fmt: skip
            if getattr(self, attribute, None) is panel:
                setattr(self, attribute, None)

    # --- where the views go: under the editor or in a window ----------------------

    _views_win: tk.Toplevel | None = None

    def _views_window_wanted(self) -> bool:
        return bool(self.settings.get("views_window", False))

    def _views_in_window(self) -> bool:
        window = self._views_win
        return window is not None and bool(window.winfo_exists())

    _view_slot: tk.Frame | None = None  # under the editor: the views take turns in it

    def _docked(self, panel) -> bool:
        """`panel` is a view under the editor (not in a window of its own)."""
        slot = self._view_slot
        return slot is not None and panel is not None and panel.master is slot

    def _view_parent(self) -> tk.Misc:
        """The parent of a view: the slot under the editor, or the window.
        One slot for all views: switching swaps what is in it, and the
        panes around it (editor, console, docks) are not laid out anew."""
        if not self._views_window_wanted():
            slot = self._view_slot
            if slot is None or not slot.winfo_exists():
                slot = self._view_slot = tk.Frame(self.pane, bg=self.theme["panel"])
            return slot
        if not self._views_in_window():
            window = self._views_win = tk.Toplevel(self.root, bg=self.theme["panel"])
            window.title("JamCoder · views")
            window.geometry(str(self.settings.get("views_geometry") or "1100x280"))
            window.protocol("WM_DELETE_WINDOW", self._close_control_views)
            self.keep_on_top("views")
            for sequence, command in self._panel_keys():  # F6–F8 and the rest here too
                window.bind(sequence, lambda e, c=command: (c(), "break")[1])
        return self._views_win

    def _place_view(self, panel) -> None:
        """Put a view made on `_view_parent()` where it belongs."""
        self._mark_tabs(panel)
        if self._docked(panel):
            slot = self._view_slot
            holder = getattr(self, "_view_holder", None)
            if holder is not None and holder.winfo_exists():
                holder.pack_forget()  # the view before gives way in the same slot
            panel.pack(fill="both", expand=True)
            self.seat_master(panel)
            if str(slot) not in self.pane.panes():
                keyboard = self.keyboard_window
                if keyboard is not None and str(keyboard.window) in self.pane.panes():
                    where = keyboard.window  # above the docked keyboard
                else:
                    where = self.docks["bottom"] if self._dock_shown("bottom") else "end"
                self.pane.insert(where, slot, weight=0)
            self.root.after_idle(lambda: self.fit_control_view(panel))
        else:
            panel.pack(fill="both", expand=True)
            self.seat_master(panel)
        self.keyboard_tabs()
        self._views_folded, self._folded_parts = False, []  # a view comes open
        self._show_fold(panel)
        self._remember_views()

    def _unplace_view(self, panel) -> None:
        slot = self._view_slot
        docked = self._docked(panel)
        panel.destroy()
        if docked and slot is not None and not slot.winfo_children():
            if str(slot) in self.pane.panes():
                self.pane.forget(slot)  # no view: the editor takes the room
            slot.destroy()
            self._view_slot = None
        self.root.after_idle(self.keyboard_tabs)

    def keyboard_tabs(self) -> None:
        """The docked keyboard carries the view tabs while no view is there to."""
        keyboard = getattr(self, "keyboard_window", None)
        bar = getattr(keyboard, "view_bar", None)
        if self._closed or bar is None or not bar.winfo_exists():
            return
        for child in bar.winfo_children():
            child.destroy()
        if not self._control_view_shown():
            view_tabs(bar, self.theme, VALUE_FONT, "", self.view_tab)

    def _drop_views_window(self) -> None:
        window, self._views_win = self._views_win, None
        if window is not None and window.winfo_exists():
            self.settings["views_geometry"] = window.geometry()
            window.destroy()

    def fit_control_view(self, panel) -> None:
        """All views take the same room under the editor, so switching moves
        nothing: as the one before left it (its sash moved by hand), at first
        as high as the highest of them wants. A launcher with more rows scrolls."""
        if self._closed or panel is None:
            return
        slot = self._view_slot
        if not self._docked(panel) or not panel.winfo_exists():
            return
        self.pane.update_idletasks()
        panes = list(self.pane.panes())
        if str(slot) not in panes or slot.winfo_height() <= 1:
            return
        index = panes.index(str(slot))
        if index > 0:
            high = self._view_room or self._control_height()
            if self._views_folded:  # its head only, at the window's lower edge
                high = panel.winfo_reqheight()
            sash = self.pane.sashpos(index - 1)
            self.pane.sashpos(index - 1, max(0, sash - (high - slot.winfo_height())))

    def _control_height(self) -> int:
        """The highest of the views (the launcher grows past it), measured
        once on dummies off screen: every view at least this high."""
        if self._pv_height is None:
            from .fixed_panel import FixedPanel
            from .mixer_panel import MixerPanel

            none = lambda *args: None  # noqa: E731
            player = PlayerPanel(self.root, self.theme, none, none, none, none, none)
            mixer = MixerPanel(self.root, self.theme, none, none, none, None, none)
            mixer.show([{"strip": 1, "name": "x", "players": ["x"], "vol": 1, "pan": 0}], {})
            dummies = [player, mixer]
            try:
                dummies.append(FixedPanel(self.root, self.theme, none, none, none))
            except TypeError:  # its arguments changed: the other two still count
                pass
            from .mixer_panel import master_column

            for dummy in dummies:  # with the master, as on screen
                if getattr(dummy, "master_strip", None) is None and hasattr(dummy, "master_holder"):
                    dummy.master_strip = master_column(dummy.master_holder, self.theme, none)
            self.root.update_idletasks()
            self._pv_height = max(d.winfo_reqheight() for d in dummies)
            for dummy in dummies:
                dummy.destroy()
        return self._pv_height

    def switch_control_view(self) -> None:
        """Shift+F6: the next view, mixer → player → controls → launcher → sequence → mixer."""
        shown = self._view_mode if self._control_view_shown() else None
        if shown is None:
            self.show_control_view("mixer" if self._view_mode == "player" else "player")
            return
        self.show_control_view(VIEWS[(VIEWS.index(shown) + 1) % len(VIEWS)])

    def _close_player_view(self) -> None:
        if self.player_view is not None:
            self._unplace_view(self.player_view)
            self.player_view = None

    def _open_player_view(self) -> None:
        self._view_mode = "player"
        self.player_view = PlayerPanel(
            self._view_parent(),
            self.theme,
            self._pv_param,
            self._pv_volume,
            self._pv_switch,
            self._pv_page,
            self.view_tab,
            self._pv_pan,
        )
        self.player_view.on_learn = self._pv_learn
        self.player_view.on_sort = self.sort_controls
        self.player_view.on_all = self.toggle_pv_all
        self.player_view.set_all(bool(self.settings.get("pv_all")))
        self.player_view.on_fix = self._pv_to_fixed
        self.player_view.on_remove = self._pv_remove
        self.player_view.on_add = self._pv_add
        self.player_view.on_go = self._pv_go
        self.player_view.on_code = lambda: self._pv_name and self.jump_to_player(self._pv_name)
        self.attach_master(self.player_view)
        self._place_view(self.player_view)
        self._pv_refresh_now()

    def player_view_follow(self) -> None:
        """The cursor moved or a player changed: show the right one, soon,
        and tell the devices what their controls stand for now (also with
        the view closed: a device in the instrument role needs it)."""
        if self._pv_job is not None:
            return
        self._pv_job = self.root.after(REFRESH_MS, self._pv_refresh_now)

    # --- which player and what it says ----------------------------------------------

    def _pv_call(self, tab: EditorTab | None):
        """The focused player's statement as it is now (PlayerCall), or None."""
        if tab is None:
            return None
        language, text = tab.language, tab.get_text()
        line = tab.cursor_line
        moved = (tab, line) != self._pv_cursor  # a click on a strip holds till the cursor moves
        self._pv_cursor = (tab, line)
        call = language.player_call(text, line)
        if call is not None and (moved or call.name == self._pv_name or not self._pv_name):
            self._pv_name = call.name
            return call
        found = next((p for p in language.players(text) if p.name == self._pv_name), None)
        return language.player_call(text, found.line) if found is not None else None

    def _pv_layout(self, tab: EditorTab, synth: str) -> pp.Layout:
        """Kept per synth until Renardo's lists arrive or change."""
        layouts = self._pv_layouts = self._pv_layouts or {}
        language = tab.language
        info = getattr(language, "params", {})
        known = getattr(language, "effect_params", lambda: [])() or list(info)
        args = language.synth_params(synth)
        key = (synth, len(args), len(known))
        if key not in layouts:
            own = getattr(language, "params_of", lambda synth: info)(synth)
            layouts[key] = pp.layout(args, known, own)
        return layouts[key]

    def _pv_options(self) -> pp.Options:
        settings = self.settings
        return pp.Options(
            order=settings.get("pv_order") if settings.get("pv_order") in pp.ORDERS else "split",
            fill=settings.get("pv_fill") if settings.get("pv_fill") in pp.FILLS else "rows",
            exclude=pp.exclude_names(settings.get("pv_exclude", " ".join(pp.DEFAULT_EXCLUDE))),
        )

    def _pv_arranged(self, tab: EditorTab, call) -> pp.Arranged:
        """The player's controls: what its code names first, in that order,
        the rest behind; a control placed once keeps its place (pp.arrange)."""
        kept = self._pv_kept = self._pv_kept if self._pv_kept is not None else {}
        key = (call.name, call.synth)
        catalogue = self._pv_layout(tab, call.synth)
        names = self._pv_code_names(tab, call.name)
        if self.settings.get("pv_all"):  # the synth's other parameters too, behind the code's
            names += [p.name for p in catalogue.synth if p.name not in names]
        done = pp.arrange(catalogue, names, self._pv_options(), kept.get(key))
        kept[key] = done.kept
        return done

    def sort_controls(self) -> None:
        """Sort the player view's controls anew, as the code is now."""
        self._pv_kept = {}
        self.say("controls sorted as in the code")
        self.player_view_follow()

    def toggle_pv_all(self) -> None:
        """The synth's parameters the line does not name shown too, or not;
        moving one writes it into the line. Kept for the next start."""
        on = not self.settings.get("pv_all")
        self.settings["pv_all"] = on
        self._save_settings_soon()
        self._pv_kept = {}  # the code's first again, then the rest
        if self.player_view is not None:
            self.player_view.set_all(on)
        self.say("every parameter of the synth" if on else "the code's parameters")
        self.player_view_follow()

    @staticmethod
    def _pv_code_names(tab: EditorTab, name: str) -> list[str]:
        """The parameters the code gives the player, in the order of the text:
        its calls (`d1 >> pluck(lpf=…)`) and its lines (`d1.room = 0.5`)."""
        text, language = tab.get_text(), tab.language
        found: list[tuple[int, list[str]]] = []
        for player in language.players(text):
            if player.name == name:
                call = language.player_call(text, player.line)
                if call is not None:
                    found.append((player.line, list(call.values)))
        pattern = rf"^[ \t]*{re.escape(name)}\.(\w+)\s*=(?!=)"
        found.extend(
            (text.count("\n", 0, m.start()) + 1, [m.group(1)])
            for m in re.finditer(pattern, text, re.MULTILINE)
        )
        found.sort(key=lambda item: item[0])
        return [n for _line, names in found for n in names]

    def _pv_strip(self, tab: EditorTab, name: str) -> pp.Param:
        return pp._reference(name, getattr(tab.language, "params", {}), None)

    def _pv_page_now(self, tab: EditorTab | None):
        """(call, number, pages, synth, effects) of the page a device works
        for the focused player, or None."""
        call = self._pv_call(tab)
        if call is None:
            return None
        layout = self._pv_arranged(tab, call)
        screen = self._pv_screen = self._pv_screen or {}
        at = (call.name, self._pv_param_at(tab, call))
        if at != self._pv_at:  # the cursor went into a parameter: its page, on screen
            self._pv_at = at
            page = layout.page_of(at[1]) if at[1] else None
            if page is not None:
                screen[call.name] = page
        first = (self._pv_pages or {}).get(call.name, 0) % (layout.pages * pp.SLOTS)
        synth, effects = self._pv_window(layout, first)
        return call, first // pp.SLOTS, layout.pages, synth, effects

    @staticmethod
    def _pv_window(layout: pp.Arranged, first: int) -> tuple[list, list]:
        """(synth, effects) of the pp.SLOTS columns from `first` on, across
        a page's end; None where a column has nothing."""
        synth, effects = [], []
        for column in range(first, first + pp.SLOTS):
            page, place = divmod(column, pp.SLOTS)
            faders, knobs = layout.page(page) if page < layout.pages else ((), ())
            synth.append(faders[place] if place < len(faders) else None)
            effects.append(knobs[place] if place < len(knobs) else None)
        return synth, effects

    def _pv_first(self, name: str) -> int:
        return (self._pv_pages or {}).get(name, 0)

    def _pv_grow(self) -> bool:
        return self.settings.get("player_layout", "grow") != "pages"

    def _pv_screen_page(self, name: str, count: int) -> int:
        default = self._pv_first(name) // pp.SLOTS
        return (self._pv_screen or {}).get(name, default) % count

    def device_colour(self, device: str) -> str:
        """A device's colour (#rrggbb): the settings' (*devices*, *colours*), or
        the next of device_colours.DEFAULT in the order the devices came."""
        rules = device_colours.parse(self.settings.get("device_colours", ""))
        return device_colours.colour_of(device, self._device_order or [], rules)

    def _device_in(self, mode: str) -> str:
        """The colour of the first device in `mode`, "" if none is."""
        found = next((d for d, m in (self._device_modes or {}).items() if m == mode), None)
        return self.device_colour(found) if found is not None else ""

    def _device_marks(self) -> dict[str, list[str]]:
        """{view: [the colours of the devices in its mode]}."""
        marks: dict[str, list[str]] = {}
        for device, mode in (self._device_modes or {}).items():
            marks.setdefault(mode, []).append(self.device_colour(device))
        return marks

    def _mark_tabs(self, panel) -> None:
        tabs = getattr(panel, "tabs", None)
        if tabs:
            mark_tabs(tabs, self._device_marks())
        frame = getattr(panel, "devices", None)
        if isinstance(frame, tk.Frame):  # Player and Controls: which device is where
            view = "player" if isinstance(panel, PlayerPanel) else "controls"
            shown = [
                (device, self.device_colour(device), mode)
                for device, mode in (self._device_modes or {}).items()
                if mode in ("player", "controls")  # the two that share the knobs
            ]
            device_badges(frame, self.theme, panel.font, view, shown)

    def device_modes_changed(self) -> None:
        """A device came, went or changed its mode: the dots on the tabs."""
        views = (self.mixer_view, self.player_view, self.fixed_view, self.launcher_view,
                 self.sequence_view)  # fmt: skip
        for panel in views:
            if panel is not None:
                self._mark_tabs(panel)
        if self.mixer_view is not None:  # its bank's dot
            self.mixer_view.device_colour = self._device_in("mixer")
            self.mixer_view._draw()

    def device_mode_heard(self, payload: dict) -> None:
        """What a device's events tell of its mode."""
        device, mode = payload.get("device"), payload.get("mode")
        if not device or mode is None:
            return
        modes = self._device_modes = self._device_modes or {}
        order = self._device_order = self._device_order or []
        if mode and device not in order:  # its colour stays while JamCoder runs
            order.append(str(device))
        if modes.get(device) != mode:
            if mode:
                modes[device] = str(mode)
            else:  # gone
                modes.pop(device, None)
            self.player_view_follow()
            self.device_modes_changed()

    def _pv_param_at(self, tab: EditorTab, call) -> str:
        """The parameter whose `name=value` the cursor is in, or ""."""
        line, column = (int(n) for n in tab.text.index("insert").split("."))
        if not call.line <= line <= call.end_line:
            return ""
        text = tab.text.get(f"{line}.0", f"{line}.end")
        return pp.at_cursor(call, line, column, text) or ""

    def _pv_send_page(self, tab: EditorTab | None, found) -> None:
        """The devices' soft takeover: where each instrument control stands
        now, slot 1 the volume and pan; None where it may act at once."""
        name, values, page = "", {}, 0
        if found is not None:
            call, page, _pages, synth, effects = found

            def unit(param):
                if param is None:
                    return None
                value, movable = pp.current(call, param)
                return param.unit(value) if movable and value is not None else None

            name = call.name
            values = {
                "fader": [self._pv_mixer_volume(call.name)] + [unit(p) for p in synth],
                "knob": [self._pv_mixer_pan(call.name)] + [unit(p) for p in effects],
            }
        sent = (name, repr(values))
        if sent != self._pv_sent:
            self._pv_sent = sent
            self.backend.instrument_page(name, values, page=page)

    def _pv_refresh_now(self) -> None:
        self._pv_job = None
        view, tab = self.player_view, self.tab
        found = self._pv_page_now(tab) if tab is not None else None
        if self.mixer_view is not None and found is not None:
            self.mixer_view.set_focus(found[0].name)  # the strip of the player at the cursor
        try:
            self._pv_send_page(tab, found)
        except Exception as exc:  # the devices must not stop the view
            self.log(f"caw: instrument page: {exc!r}")
        self.fixed_refresh()  # the code changed, or the player: the fixed controls too
        if view is None:
            return
        if found is None:
            view.show("no player", (0, 1), [])
            return
        call, device_page, page_count, _synth, _effects = found
        layout = self._pv_arranged(tab, call)
        number = self._pv_screen_page(call.name, page_count)
        view.focus = self._pv_at[1] if self._pv_at and self._pv_at[0] == call.name else ""

        line_texts: dict[int, str] = {}
        coded = set(self._pv_code_names(tab, call.name))

        def entry(param):
            value, movable = pp.current(call, param)
            kind = "" if param.name in coded else pp.UNSET
            if not movable:
                line, start, end = call.values[param.name][1]
                if line not in line_texts:
                    line_texts[line] = tab.text.get(f"{line}.0", f"{line}.end")
                kind = pp.kind(line_texts[line][start:end])
            return param, value, movable, kind

        row = lambda params: [entry(p) for p in params] + [None] * (pp.SLOTS - len(params))  # noqa: E731
        column = self._pv_column(call.name)
        state = self._states(tab).get(call.name)
        if state is None and call.name in self.muted_names:
            strip_state = {"muted": True, "stopped": True}  # M dimmed, as in the mixer
        else:
            strip_state = state
        mark = "" if state is None else " · muted" if state.get("muted") else " · playing"
        colour = self._device_in("player")
        first = self._pv_first(call.name) % (page_count * pp.SLOTS)
        window = (first, pp.SLOTS, colour) if colour else None
        if self._pv_grow():  # every page side by side, the frame round the device's
            numbers, number = range(page_count), 0
        else:
            numbers = [number]
            if first % pp.SLOTS == 0:  # whole pages: the marks on its page say enough
                window = None
        knobs, faders = [], []
        for page in numbers:
            synth, effects = layout.page(page)
            knobs += row(effects)
            faders += row(synth)
        view.show(
            f"{call.name} · {call.synth}{mark}",
            (number, page_count),
            knobs + faders,
            column,
            strip_state,
            self.track_hex(tab).get(call.name, ""),
            (device_page if colour else None, colour),
            first_page=numbers[0],
            window=window,
            grow=self._pv_grow(),
        )
        following = list(view.locked)
        playing = state is not None and following
        self._pv_follow = (call.name, following) if playing else None
        if playing and not self._pv_asking:
            self._pv_ask()

    def _pv_ask(self) -> None:
        """Ask for the values of the knobs that follow, while there are any."""
        if self._closed or self.player_view is None or self._pv_follow is None:
            self._pv_asking = False
            return
        self._pv_asking = True
        name, attrs = self._pv_follow
        self.runtime_ask("player_values", lambda values: self._pv_heard(name, values),
                         player=name, attrs=list(attrs))  # fmt: skip

    def _pv_heard(self, name: str, values: dict) -> None:
        """Shown when the sound is heard: Renardo works a note out ahead."""
        latency = float((self._clock_state or {}).get("latency") or 0.25)
        view = self.player_view

        def show() -> None:
            if self.player_view is view and view is not None and self._pv_name == name:
                view.follow(values)

        self.root.after(int(latency * 1000), show)
        self.root.after(FOLLOW_MS, self._pv_ask)

    # --- what the controls do ---------------------------------------------------------

    def _pv_param(self, name: str, value: float) -> None:
        tab = self.tab
        call = self._pv_call(tab)
        if call is None:
            return
        self._write_param(tab, call, name, value)

    def _pv_add(self) -> None:
        """The head's "+": a list of the parameters the line does not name,
        with a search field; the one chosen goes in with its default."""
        tab, view = self.tab, self.player_view
        call = self._pv_call(tab)
        if call is None or view is None:
            self.say("no player")
            return
        rest = {p.name: p for p in self._pv_arranged(tab, call).rest}
        button = view.add_button

        def pick(name: str) -> None:
            param = rest[name]
            default = param.default if param.default is not None else param.lo
            self._write_param(tab, call, name, default)
            self._pv_at = ()  # its page comes on screen
            tab.text.focus_set()
            self.player_view_follow()

        self._pv_picker = Picker(
            view,
            self.theme,
            view.font,
            list(rest),
            pick,
            (button.winfo_rootx(), button.winfo_rooty() + button.winfo_height()),
            f"{call.name}: add",
        )

    def _pv_remove(self, name: str) -> None:
        """*remove* on a control: `name=…` out of the player's line."""
        tab = self.tab
        call = self._pv_call(tab)
        if call is None or name not in call.values:
            return
        if not self._cut_param(tab, call, name):
            self.say(f"{name}: not on one line")
            return
        tab.text.edit_separator()
        self.say(f"{call.name}.{name} removed")
        self.player_view_follow()

    def remove_unheard(self) -> None:
        """Code > Remove unused parameters: what neither the synth of the line
        nor an effect knows (the synth was changed) out of it, one undo step."""
        tab = self.tab
        if tab is None:
            return
        line = int(tab.text.index("insert").split(".")[0])
        call = tab.language.player_call(tab.get_text(), line)
        if call is None:
            self.say("no player in this line")
            return
        names, kept = tab.language.unheard(call), []
        if not names:
            self.say(f"{call.name}: nothing unused")
            return
        tab.text.edit_separator()
        tab.text.configure(autoseparators=False)
        try:
            for name in names:  # read anew each time: the places move
                now = tab.language.player_call(tab.get_text(), call.line)
                if now is None or not self._cut_param(tab, now, name):
                    kept.append(name)
        finally:
            tab.text.configure(autoseparators=True)
        tab.text.edit_separator()
        gone = len(names) - len(kept)
        rest = f", not on one line: {', '.join(kept)}" if kept else ""
        self.say(f"{call.name}: {gone} unused removed{rest}")
        self.player_view_follow()

    @staticmethod
    def _cut_param(tab: EditorTab, call, name: str) -> bool:
        """`name=…` out of the statement `call`; False if its value spans lines."""
        line, start, end = call.values[name][1]
        text = tab.text.get(f"{line}.0", f"{line}.end")
        start, end = pp.span_of(text, start, end)
        if start is None:
            return False
        left = text[:start] + text[end:]
        above = tab.text.get(f"{line - 1}.0", f"{line - 1}.end").rstrip() if line > 1 else ""
        if not left.strip():  # a line of its own: it goes
            tab.text.delete(f"{line}.0", f"{line + 1}.0")
        elif not text[:start].strip() and above.endswith(","):  # `    atk=1)`: on to the line above
            tab.text.delete(f"{line - 1}.{len(above) - 1}", f"{line}.{end}")
        else:
            tab.text.delete(f"{line}.{start}", f"{line}.{end}")
        return True

    def _write_param(self, tab: EditorTab, call, name: str, value: float) -> None:
        """`name=value` into the player statement `call` (the number replaced
        or the parameter appended); a running player hears it at once."""
        change = pp.edit(call, name, value, self._pv_indent(tab, call))
        if change is None:
            return
        line, start, end, new = change
        if start != end:  # a number replaced
            tab.set_param(line, start, end, new, start)
            self.say(f"{call.name}.{name} = {pp.text(value)}")
            self.focus_stage(tab, line, "controls")
            return
        last = new.split("\n")[-1]  # appended, maybe on a line of its own
        number_col = (start if "\n" not in new else 0) + last.index("=") + 1
        tab.set_param(line, start, end, new, number_col, line + new.count("\n"))
        self.say(f"{call.name}.{name} = {pp.text(value)}")
        self.focus_stage(tab, line + new.count("\n"), "controls")

    def _pv_learn(self, name: str) -> None:
        """*learn* on a control: the parameter goes into the line if it is not
        there, then MIDI learn (Ctrl+L) on its number: the next knob or fader
        moved holds it (`jcmidi.cc(21).hz(…)`), whatever the device's mode."""
        call = self._pv_call(self.tab)
        self._learn_param(self.tab, call, name)

    def _pv_to_fixed(self, name: str, row: str) -> None:
        """*to fixed* on a control: the focused player's `name` becomes a
        fixed control (Shift+F7), in the row it has here."""
        call = self._pv_call(self.tab)
        if call is not None:
            self.to_fixed(call.name, name, row)

    def _learn_param(self, tab: EditorTab | None, call, name: str) -> None:
        """MIDI learn on parameter `name` of the player statement `call`; it
        goes into the line with its default first if it is not there."""
        if tab is None or call is None:
            return
        if name not in call.values:
            layout = self._pv_layout(tab, call.synth)
            known = {p.name: p for p in (*layout.synth, *layout.effects)}
            param = known.get(name) or self._pv_strip(tab, name)
            self._write_param(tab, call, name, param.default)
            call = tab.language.player_call(tab.get_text(), call.line)
        entry = call.values.get(name) if call is not None else None
        if entry is None or entry[0] is None:
            self.say(f"{name}: no number to learn")
            return
        line, start, _end = entry[1]
        tab.text.mark_set("insert", f"{line}.{start}")
        self.midi_learn()

    def _pv_column(self, name: str) -> dict | None:
        """The mixer's strip (launcher column) that holds player `name`."""
        return next((c for c in self._mix_columns or [] if name in c.get("players", ())), None)

    def _pv_mixer_volume(self, name: str) -> float | None:
        column = self._pv_column(name)
        return float(column.get("vol", FADER_UNITY)) if column is not None else None

    def _pv_indent(self, tab: EditorTab, call) -> str | None:
        """How a new parameter is indented on a line of its own (setting
        "params_on_new_lines"); None: on the same line."""
        if not self.settings.get("params_on_new_lines", True):
            return None
        line = call.append[0]
        text = tab.text.get(f"{line}.0", f"{line}.end")
        lead = text[: len(text) - len(text.lstrip())]
        return lead if line != call.line else lead + "    "

    def _pv_mixer_pan(self, name: str) -> float | None:
        column = self._pv_column(name)
        return (float(column.get("pan", 0)) + 1) / 2 if column is not None else None

    def _pv_pan(self, pan: float) -> None:
        """The strip's pan knob (-1 … 1): the mixer's, as in the mixer view."""
        call = self._pv_call(self.tab)
        column = self._pv_column(call.name) if call is not None else None
        if column is not None:
            column["pan"] = pan
            self.mixer_input(int(column["strip"]), "pan", pan)

    def _pv_volume(self, unit: float) -> None:
        """The volume fader (slot 1): the player's strip of the mixer, its
        `amplify`; the synth's own `amp` is a knob."""
        call = self._pv_call(self.tab)
        column = self._pv_column(call.name) if call is not None else None
        if column is None:
            self.say(f"{call.name}: no mixer strip" if call is not None else "no player")
            return
        column["vol"] = unit  # shown at once; the mixer event confirms it
        self.mixer_input(int(column["strip"]), "vol", unit)

    def _pv_switch(self, letter: str) -> None:
        """The strip's buttons: S stop / start now, R at the bar, M mute, solo."""
        tab = self.tab
        call = self._pv_call(tab)
        player = (
            next((p for p in tab.players if call and p.name == call.name), None) if tab else None
        )
        if player is not None:
            self.tab_player(tab, player, letter)
            self.player_view_follow()

    # --- a device in the instrument role (mapped.py) ---------------------------------

    def device_instrument(self, payload: dict) -> None:
        """A device's fader or knob. A control sends a message every few
        milliseconds while it turns: only the last of each is written, once
        the window has caught up."""
        moves = self._pv_moves
        if moves is None:
            moves = self._pv_moves = {}
            self.root.after_idle(self._pv_take_moves)
        moves[(payload.get("control"), payload.get("slot"))] = payload

    def _pv_take_moves(self) -> None:
        moves, self._pv_moves = self._pv_moves or {}, None
        for payload in moves.values():
            self._pv_device_move(payload)

    def _pv_device_move(self, payload: dict) -> None:
        """Slot 1 the volume or pan, 2-8 the page's synth parameters
        (faders) or effects (knobs), as in the view."""
        tab = self.tab
        found = self._pv_page_now(tab) if tab is not None else None
        if found is None:
            return
        _call, _number, _pages, synth, effects = found
        control, slot, unit = (
            payload.get("control"),
            int(payload.get("slot") or 0),
            payload.get("value"),
        )
        if unit is None:
            return
        if slot == 1:  # the strip: the mixer's volume and pan
            if control == "fader":
                self._pv_volume(float(unit))
            else:
                self._pv_pan(float(unit) * 2 - 1)
            return
        row = synth if control == "fader" else effects
        param = row[slot - 2] if 0 <= slot - 2 < len(row) else None
        if param is not None:
            self._pv_param(param.name, param.value(float(unit)))
            self.player_view_follow()

    def device_width(self, columns: int) -> None:
        """The device's player pages have so many columns (its device file)."""
        if pp.set_columns(columns):
            self._pv_sent = None  # the device gets its values again
            self._pv_refresh_now()

    def device_nav(self, payload: dict) -> None:
        """A device's mode, track, page or focus button."""
        action, tab = payload.get("action"), self.tab
        if action == "bank":  # the device's bank: underlined in the mixer
            self.device_bank(int(payload.get("column") or 0), payload.get("width"))
            return
        if action == "width":
            self.device_width(int(payload.get("width") or pp.COLUMNS))
            return
        if action == "mode":  # the device's mode: its view
            view = {"player": "player"}.get(str(payload.get("mode")), str(payload.get("mode")))
            if view in VIEWS and not (self._control_view_shown() and self._view_mode == view):
                self.show_control_view(view)
        elif payload.get("mode") == "controls" and action in PAGING:  # the fixed pages
            self._fx_device_turn(-1 if action in ("page_prev", "track_prev") else 1)
        elif action in ("track_prev", "track_next") and tab is not None:
            self._pv_step_player(tab, -1 if action == "track_prev" else 1)
        elif action in ("page_prev", "page_next"):
            self._pv_device_page(-1 if action == "page_prev" else 1)
        elif action == "focus" and tab is not None:  # jcpar.focus(b1)
            self._pv_name = str(payload.get("column") or "")
            self._pv_cursor = (tab, tab.cursor_line)  # holds till the cursor moves
            if not self._control_view_shown():
                self.show_control_view("player")
            self._pv_refresh_now()
        elif action == "page_to" and self._pv_name:  # jcpar.page(2)
            pages = self._pv_pages = self._pv_pages or {}
            pages[self._pv_name] = max(0, int(payload.get("column") or 1) - 1) * pp.SLOTS
            (self._pv_screen or {}).pop(self._pv_name, None)  # the screen goes along
            self._pv_refresh_now()
        elif action in ("start", "start_at_bar") and tab is not None:
            player = next((p for p in tab.players if p.name == payload.get("column")), None)
            if player is not None:
                self.tab_player(tab, player, "S" if action == "start" else "R")
        elif action in ("mute", "solo"):
            column = str(payload.get("column") or "")
            members = self._column_members(column)
            for name in members if action == "mute" else members[:1]:
                self._sound(self.launch_tab, "player_action", player=name, action=action)
            self.say(f"{column} {action}")
        self.player_view_follow()

    def _column_members(self, column: str) -> list[str]:
        """The players of a launcher column (a group's, or the player)."""
        tab = self.launch_tab
        if not column or tab is None:
            return [column] if column else []
        members = launcher.grid(tab.get_text(), tab.players, {}).members
        return list(members.get(column) or [column])

    def _pv_step_player(self, tab: EditorTab, step: int) -> None:
        """Track ◀ ▶ on a device: the previous or next player of the text."""
        names = list(dict.fromkeys(p.name for p in tab.language.players(tab.get_text())))
        if not names:
            return
        here = names.index(self._pv_name) if self._pv_name in names else -step
        self._pv_name = names[(here + step) % len(names)]
        self._pv_cursor = (tab, tab.cursor_line)  # holds till the cursor moves
        self.say(self._pv_name)
        self._pv_refresh_now()

    def _pv_count(self) -> int:
        tab = self.tab
        call = self._pv_call(tab) if tab is not None else None
        return self._pv_arranged(tab, call).pages if call is not None else 1

    def _pv_page(self, step: int) -> None:
        """◀ ▶ or the wheel on screen: only the screen turns, the device keeps its page."""
        if self._pv_name:
            count = self._pv_count()
            self._pv_go(self._pv_screen_page(self._pv_name, count) + step)

    def _pv_go(self, page: int) -> None:
        """A dot or `→ n`: that page on screen."""
        if not self._pv_name:
            return
        count = self._pv_count()
        screen = self._pv_screen = self._pv_screen or {}
        screen[self._pv_name] = max(0, min(count - 1, page))
        try:
            self._pv_refresh_now()
        except tk.TclError:
            pass

    def _pv_device_page(self, step: int) -> None:
        """A device's page buttons: its page, and the screen goes along."""
        pages = self._pv_pages = self._pv_pages or {}
        if self._pv_name:
            count, first = self._pv_count(), pages.get(self._pv_name, 0)
            if self.settings.get("player_step") == "column":  # up to the last page's start
                last = (count - 1) * pp.SLOTS
                pages[self._pv_name] = max(0, min(last, first + step))
            else:
                pages[self._pv_name] = (first // pp.SLOTS + step) % count * pp.SLOTS
            (self._pv_screen or {}).pop(self._pv_name, None)
        try:
            self._pv_refresh_now()
        except tk.TclError:
            pass
