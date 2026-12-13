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

from . import launcher
from . import player_params as pp
from .editor import EditorTab
from .player_panel import PlayerPanel
from .view_tabs import VIEWS

REFRESH_MS = 60  # the view follows the cursor at most this often
FOLLOW_MS = 100  # how often knobs on a var or a pattern ask for the value
VIEW_SHARE = 0.6  # the most of the window a view takes by itself (the launcher, many rows)
PAGING = ("page_prev", "page_next", "track_prev", "track_next")  # a device's ◀ ▶ buttons


class PlayerViewPart:
    """Mixed into `App`; uses its tabs, backend, pane and status line."""

    player_view: PlayerPanel | None = None
    _pv_height: int | None = None  # the room both views take, see _control_height
    _view_mode: str = "player"  # what F6 opens: "player" or "mixer"
    _pv_name: str = ""  # the focused player
    _pv_cursor: tuple | None = None  # (tab, line) of the cursor when last looked at
    _pv_pages: dict | None = None  # player -> page shown
    _pv_at: tuple = ()  # (player, parameter) the cursor was in last
    _pv_layouts: dict | None = None  # synth -> pp.Layout
    _pv_kept: dict | None = None  # (player, synth) -> pp.Kept: controls keep their places
    _pv_written: set | None = None  # (player, parameter) a control wrote into the code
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
            self._close_control_views()
        else:
            self.show_control_view(self._view_mode)

    def toggle_view(self, name: str) -> None:
        """F6 the mixer, F7 the player view, F8 the launcher: shown, or away
        if it is shown already (one place under the editor)."""
        if self._control_view_shown() and self._view_mode == name:
            self._close_control_views()
        else:
            self.show_control_view(name)

    def _control_view_shown(self) -> bool:
        views = (self.player_view, self.mixer_view, self.fixed_view, self.launcher_view)
        return any(v is not None for v in views)

    def _close_control_views(self, keep_window: bool = False) -> None:
        self._close_player_view()
        self._close_fixed_view()
        self._close_mixer_view()
        self._close_launcher_view()
        if not keep_window:
            self._drop_views_window()

    def show_control_view(self, name: str, again: bool = False) -> None:
        """One of the three views in its place: under the editor, or in a
        window of their own (settings, in a window: views). `again`: the
        place changed, the window too."""
        self._close_control_views(keep_window=not again)
        opened = {
            "mixer": self._open_mixer_view,
            "fixed": self._open_fixed_view,
            "launcher": self._open_launcher_view,
        }.get(name, self._open_player_view)
        opened()

    # --- where the views go: under the editor or in a window ----------------------

    _views_win: tk.Toplevel | None = None

    def _views_window_wanted(self) -> bool:
        return bool(self.settings.get("views_window", False))

    def _views_in_window(self) -> bool:
        window = self._views_win
        return window is not None and bool(window.winfo_exists())

    def _view_parent(self) -> tk.Misc:
        """The parent of a view: the pane under the editor, or the window."""
        if not self._views_window_wanted():
            return self.pane
        if not self._views_in_window():
            window = self._views_win = tk.Toplevel(self.root, bg=self.theme["panel"])
            window.title("JamCoder · views")
            window.geometry(str(self.settings.get("views_geometry") or "1100x280"))
            window.protocol("WM_DELETE_WINDOW", self._close_control_views)
            for sequence, command in self._panel_keys():  # F6–F8 and the rest here too
                window.bind(sequence, lambda e, c=command: (c(), "break")[1])
        return self._views_win

    def _place_view(self, panel) -> None:
        """Put a view made on `_view_parent()` where it belongs."""
        if panel.master is self.pane:
            below = self._dock_shown("bottom")
            self.pane.insert(self.docks["bottom"] if below else "end", panel, weight=0)
            self.root.after_idle(lambda: self.fit_control_view(panel))
        else:
            panel.pack(fill="both", expand=True)

    def _unplace_view(self, panel) -> None:
        if panel.master is self.pane:
            self.pane.forget(panel)
        panel.destroy()

    def _drop_views_window(self) -> None:
        window, self._views_win = self._views_win, None
        if window is not None and window.winfo_exists():
            self.settings["views_geometry"] = window.geometry()
            window.destroy()

    def fit_control_view(self, panel) -> None:
        """Player view and mixer take the same room under the editor: as high
        as the higher of the two wants, so switching moves nothing."""
        if self._closed or panel is None:
            return
        self.pane.update_idletasks()
        panes = list(self.pane.panes())
        if str(panel) not in panes or panel.winfo_height() <= 1:
            return
        index = panes.index(str(panel))
        if index > 0:
            high = self._control_height()
            wanted = getattr(panel, "wanted_height", None)
            if wanted is not None:  # the launcher grows with its rows, to a limit
                limit = int(self.pane.winfo_height() * VIEW_SHARE)
                high = max(high, min(wanted(), limit))
            sash = self.pane.sashpos(index - 1)
            self.pane.sashpos(index - 1, max(0, sash - (high - panel.winfo_height())))

    def _control_height(self) -> int:
        """The higher of the two views, measured once on dummies off screen."""
        if self._pv_height is None:
            from .mixer_panel import MixerPanel

            none = lambda *args: None  # noqa: E731
            player = PlayerPanel(self.root, self.theme, none, none, none, none, none)
            mixer = MixerPanel(self.root, self.theme, none, none, none, None, none)
            mixer.show([{"strip": 1, "name": "x", "players": ["x"], "vol": 1, "pan": 0}], {})
            self.root.update_idletasks()
            self._pv_height = max(player.winfo_reqheight(), mixer.winfo_reqheight())
            player.destroy()
            mixer.destroy()
        return self._pv_height

    def switch_control_view(self) -> None:
        """Shift+F6: the next view, mixer → player view → fixed → launcher → mixer."""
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
        self.backend.device_mode("instrument")  # the device's controls: this player
        self.player_view = PlayerPanel(
            self._view_parent(),
            self.theme,
            self._pv_param,
            self._pv_volume,
            self._pv_switch,
            self._pv_page,
            self.show_control_view,
            self._pv_pan,
        )
        self.player_view.on_learn = self._pv_learn
        self.player_view.on_sort = self.sort_controls
        self.player_view.on_fix = self._pv_to_fixed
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
            layouts[key] = pp.layout(args, known, info)
        return layouts[key]

    def _pv_options(self) -> pp.Options:
        settings = self.settings
        return pp.Options(
            outside=bool(settings.get("pv_outside", True)),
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
        written = {n for p, n in self._pv_written or () if p == call.name}
        done = pp.arrange(
            catalogue,
            self._pv_code_names(tab, call.name),
            self._pv_options(),
            kept.get(key),
            frozenset(written),
        )
        kept[key] = done.kept
        return done

    def sort_controls(self) -> None:
        """Sort the player view's controls anew, as the code is now."""
        self._pv_kept, self._pv_written = {}, set()
        self.say("controls sorted as in the code")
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
        """(call, number, pages, synth, effects) of the focused player's page, or None."""
        call = self._pv_call(tab)
        if call is None:
            return None
        layout = self._pv_arranged(tab, call)
        pages = self._pv_pages = self._pv_pages or {}
        at = (call.name, self._pv_param_at(tab, call))
        if at != self._pv_at:  # the cursor went into a parameter: its page
            self._pv_at = at
            page = layout.page_of(at[1]) if at[1] else None
            if page is not None:
                pages[call.name] = page
        number = pages.get(call.name, 0) % layout.pages
        synth, effects = layout.page(number)
        return call, number, layout.pages, synth, effects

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
        call, number, page_count, _synth, _effects = found
        layout = self._pv_arranged(tab, call)
        view.set_mixed(self._pv_options().order == "code")
        view.focus = self._pv_at[1] if self._pv_at and self._pv_at[0] == call.name else ""

        line_texts: dict[int, str] = {}

        def entry(param):
            value, movable = pp.current(call, param)
            kind = ""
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
        pages = [row(e) + row(s) for s, e in (layout.page(n) for n in range(page_count))]
        view.show(
            f"{call.name} · {call.synth}{mark}",
            (number, page_count),
            pages,
            column,
            strip_state,
            self.track_hex(tab).get(call.name, ""),
            layout.outside_from,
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
        self.backend.player_values(name, attrs, lambda values: self._pv_heard(name, values))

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
        if name not in call.values:  # the control's own value: its control stays put
            self._pv_written = self._pv_written or set()
            self._pv_written.add((call.name, name))
        self._write_param(tab, call, name, value)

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
            return
        last = new.split("\n")[-1]  # appended, maybe on a line of its own
        number_col = (start if "\n" not in new else 0) + last.index("=") + 1
        tab.set_param(line, start, end, new, number_col, line + new.count("\n"))
        self.say(f"{call.name}.{name} = {pp.text(value)}")

    def _pv_learn(self, name: str) -> None:
        """*learn* on a control: the parameter goes into the line if it is not
        there, then MIDI learn (Ctrl+L) on its number: the next knob or fader
        moved holds it (`jcmidi.cc(21).hz(…)`), whatever the device's mode."""
        call = self._pv_call(self.tab)
        if call is not None and name not in call.values:  # written: its control stays put
            self._pv_written = self._pv_written or set()
            self._pv_written.add((call.name, name))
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
        return float(column.get("vol", 1)) if column is not None else None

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
            self.backend.mixer_input(int(column["strip"]), "pan", pan)

    def _pv_volume(self, unit: float) -> None:
        """The volume fader (slot 1): the player's strip of the mixer, its
        `amplify`; the synth's own `amp` is a knob."""
        call = self._pv_call(self.tab)
        column = self._pv_column(call.name) if call is not None else None
        if column is None:
            self.say(f"{call.name}: no mixer strip" if call is not None else "no player")
            return
        column["vol"] = unit  # shown at once; the mixer event confirms it
        self.backend.mixer_input(int(column["strip"]), "vol", unit)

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
        """The instrument device's pages have so many columns (its device file)."""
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
            view = {"instrument": "player"}.get(str(payload.get("mode")), str(payload.get("mode")))
            if view in VIEWS and not (self._control_view_shown() and self._view_mode == view):
                self.show_control_view(view)
        elif payload.get("mode") == "fixed" and action in PAGING:  # the fixed pages
            self._fx_turn(-1 if action in ("page_prev", "track_prev") else 1)
        elif action in ("track_prev", "track_next") and tab is not None:
            self._pv_step_player(tab, -1 if action == "track_prev" else 1)
        elif action in ("page_prev", "page_next"):
            self._pv_page(-1 if action == "page_prev" else 1)
        elif action == "focus" and tab is not None:  # jcpar.focus(b1)
            self._pv_name = str(payload.get("column") or "")
            self._pv_cursor = (tab, tab.cursor_line)  # holds till the cursor moves
            if not self._control_view_shown():
                self.show_control_view("player")
            self._pv_refresh_now()
        elif action == "page_to" and self._pv_name:  # jcpar.page(2)
            pages = self._pv_pages = self._pv_pages or {}
            pages[self._pv_name] = max(0, int(payload.get("column") or 1) - 1)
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

    def _pv_page(self, step: int) -> None:
        pages = self._pv_pages = self._pv_pages or {}
        if self._pv_name:
            pages[self._pv_name] = pages.get(self._pv_name, 0) + step
        try:
            self._pv_refresh_now()
        except tk.TclError:
            pass
