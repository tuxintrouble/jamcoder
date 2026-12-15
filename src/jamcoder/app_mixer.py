"""The mixer view (Shift+F6, in the player view's place) in the app: the
launch tab's columns go to the backend as strips, the `mixer` event comes
back and is drawn.

Volume and pan go to the backend's mixer (through `amplify`, nothing in the
code); mute and solo are the editor's (`player_action`); a click on a
strip's name shows that player in the player view.
"""

from __future__ import annotations

import time
import tkinter as tk

from .mixer_panel import MixerPanel, master_column

MIXER_TICK_MS = 200  # how often the columns are looked at
LEVEL_FRESH = 0.3  # seconds a player's level counts without a new one: then silence
STEPS_AGAIN_SECONDS = 5.0  # the devices hear what their arrows move this often


class MixerViewPart:
    """Mixed into `App`; uses its tabs, backend, pane and player states."""

    mixer_view: MixerPanel | None = None
    _mix_sent: tuple | None = None
    _steps_sent: tuple = (None, 0.0)  # (launcher, mixer) and when they went
    _mix_columns: list | None = None  # as the last `mixer` event had them
    _mix_bank: int = 0  # the bank a device chose last
    _mix_width: int = 8  # how many strips that device's bank has
    _pad_page: int | None = None  # the pad controller's page of columns

    def _close_mixer_view(self) -> None:
        if self.mixer_view is not None:
            self._unplace_view(self.mixer_view)
            self.mixer_view = None

    def _open_mixer_view(self) -> None:
        """The mixer under the editor, where the player view was."""
        self._view_mode = "mixer"
        self.mixer_view = MixerPanel(
            self._view_parent(),
            self.theme,
            self.backend.mixer_input,
            self._mix_player,
            self._mix_focus,
            lambda: self.fit_control_view(self.mixer_view),
            self.show_control_view,
            self.learn_master,
            own_master=False,
        )
        self.attach_master(self.mixer_view)
        self.mixer_view.on_code = self.jump_to_player
        self._place_view(self.mixer_view)
        self._show_master()
        self._mix_sent = None  # the columns once more, for the fresh view
        self.mixer_view.colours = self.track_hex()
        self.mixer_view.show(self._mix_columns or [], self.player_states)
        self.mixer_view.grow = self.settings.get("mixer_layout", "grow") != "pages"
        self.mixer_view.set_bank(self._mix_bank, self._mix_width, self._device_in("mixer"))
        self._pv_refresh_now()  # the frame on the player at the cursor

    def show_mixer(self, columns: list, master: dict | None = None) -> None:
        """The backend's `mixer` event."""
        self._mix_columns = list(columns)
        if isinstance(master, dict):
            self._mix_master = master
            self._show_master()
        self.mixer_players_changed()
        self.player_view_follow()  # its volume fader is the player's strip

    _master_box: tk.Frame | None = None  # the one master of the views, and its strip
    _master_one = None

    def attach_master(self, view) -> None:
        """The master at the right of every view, always in the same place:
        one for all views, made in the place they take turns in (the slot
        under the editor, or their window) and lent to the view shown
        (seat_master), so that switching views does not draw it anew."""
        if view is None or getattr(view, "master_strip", None) is not None:
            return
        place = view.master
        box = self._master_box
        if box is None or not box.winfo_exists() or box.master is not place:
            if box is not None and box.winfo_exists():
                box.destroy()
            box = self._master_box = tk.Frame(place, bg=self.theme["panel"])
            self._master_spot = None  # a new place: measured anew
            self._master_one = master_column(
                box,
                self.theme,
                lambda unit: self.backend.mixer_input(0, "master", unit),
                self.learn_master,
                lambda pan: self.backend.mixer_input(0, "master_pan", pan),
            )
        view.master_strip = self._master_one
        self._show_master()

    _master_spot: tuple[int, int] | None = None  # (gap to the right edge, top) in its place

    def seat_master(self, view) -> None:
        """The views' master over `view`, where its master_holder is: placed
        once at a fixed spot of the place the views take turns in, so a
        switch neither lays it out nor draws it anew; the holder only keeps
        the room free. On top of the view, which was made after it."""
        box = self._master_box
        if box is None or not box.winfo_exists() or view is None:
            return
        holder = getattr(view, "master_holder", None)
        if holder is None or not holder.winfo_exists():
            return
        holder.configure(width=box.winfo_reqwidth())
        holder.pack_propagate(False)
        spot = self._master_spot
        if spot is not None:
            self._place_master(spot)
        self.root.after_idle(lambda: self._measure_master(holder))

    def _place_master(self, spot: tuple[int, int]) -> None:
        box = self._master_box
        if box is None or not box.winfo_exists():
            return
        gap, top = spot
        box.place(relx=1.0, x=-gap, y=top, anchor="ne", relheight=1.0, height=-top)
        box.lift()

    def _measure_master(self, holder, tries: int = 40) -> None:
        """Where the holder is in the place: the master's spot (once, and
        again should the views' padding ever differ). Not laid out yet: soon."""
        box = self._master_box
        if box is None or not box.winfo_exists() or not holder.winfo_exists():
            return
        if not holder.winfo_ismapped() or holder.winfo_height() <= 1:
            if tries > 0:
                self.root.after(25, lambda: self._measure_master(holder, tries - 1))
            return
        place = box.master
        gap = (
            place.winfo_rootx() + place.winfo_width() - holder.winfo_rootx() - holder.winfo_width()
        )
        spot = (gap, holder.winfo_rooty() - place.winfo_rooty())
        if spot != self._master_spot:
            self._master_spot = spot
            self._place_master(spot)

    def hide_master(self, hidden: bool) -> None:
        """A folded view shows its head only: the master goes with the rest."""
        box = self._master_box
        if box is None or not box.winfo_exists():
            return
        if hidden:
            box.place_forget()
        elif self._master_spot is not None:
            self._place_master(self._master_spot)

    def _master_strips(self) -> list:
        views = (self.mixer_view, self.player_view, self.fixed_view, self.launcher_view)
        strips = [v.master_strip for v in views if v is not None and v.master_strip is not None]
        return list({id(s): s for s in strips}.values())

    def _show_master(self) -> None:
        master = getattr(self, "_mix_master", None) or {}
        for strip in self._master_strips():
            strip.show(master.get("level", 1.0), master.get("source", ""), master.get("pan", 0.0))

    def learn_master(self, on: bool) -> None:
        """The master's right click: the next control moved moves the master
        (True), or none does (False). Kept in the settings for the next start."""
        if not on:
            self.settings["master_source"] = ""
            self.backend.master_source("")
            self.say("master: no control")
            return
        if not self.backend.capabilities.controller:
            self.say("no controller")
            return
        self.say("move a knob or fader for the master (Esc cancels)")
        self._learning = "master"  # Esc in the editor cancels it (tab_escape)

        def learned(found: dict | None) -> None:
            if self._learning == "master":
                self._learning = None
            if found is None:
                self.say("no control moved")
                return
            # the device names it ("jckey.cc(7)", "apf[2]", "jcmidi.cc(21)")
            code = found.get("control") or f"jcmidi.cc({found.get('number')})"
            self.settings["master_source"] = code
            self.backend.master_source(code)
            self.say(f"master: {code}")

        self.backend.controller_learn(learned, self._controller_name or None)

    def master_restore(self) -> None:
        """A runtime came: the master's control as the settings remember it."""
        code = str(self.settings.get("master_source") or "")
        if code:
            self.backend.master_source(code)

    def device_bank(self, first: int, width: int | None = None) -> None:
        """A device reaches the strips from `first` (0-based) on, `width` of
        them: the mixer shows its bank (its dot in the device's colour) or,
        side by side, a frame round them."""
        self._mix_bank = first
        if width:
            self._mix_width = int(width)
        if self.mixer_view is not None:
            colour = self._device_in("mixer") or self.device_colour("")
            self.mixer_view.set_bank(first, self._mix_width, colour)

    def mixer_players_changed(self) -> None:
        if self.mixer_view is not None:
            states = dict(self._states(self.launch_tab))
            for name in self.muted_names:  # M dimmed: muted, not playing
                states.setdefault(name, {"muted": True, "stopped": True})
            self.mixer_view.colours = self.track_hex()
            self.mixer_view.show(self._mix_columns or [], states)

    def _mixer_tick(self) -> None:
        """Always, view or not: the shared mixer's strips are the launch tab's
        columns, for the devices' faders too (with their strips bound in code)."""
        if self._closed:
            return
        try:
            tab = self.launch_tab
            if tab is not None:
                grid = self._view_grid(tab)
                members = {k: list(v) for k, v in grid.members.items()}
                sent = (tuple(grid.columns), tuple((k, tuple(v)) for k, v in members.items()))
                if sent != self._mix_sent:
                    self._mix_sent = sent
                    self.backend.mixer_columns(list(grid.columns), members)
            # the devices' arrows and bank buttons: a page or a column (again now and
            # then: a Renardo started anew or a device plugged in hears it too)
            steps = (self.settings.get("launcher_step") or "column",
                     self.settings.get("mixer_step") or "page")  # fmt: skip
            now = time.monotonic()
            if steps != self._steps_sent[0] or now - self._steps_sent[1] > STEPS_AGAIN_SECONDS:
                self._steps_sent = (steps, now)
                self.backend.device_steps(*steps)
            # the meters: only while a view with strips is there
            views = (self.mixer_view, self.player_view, self.fixed_view, self.launcher_view,
                     self.looper_window)  # fmt: skip
            wanted = any(view is not None for view in views)  # the master's meter too
            if self._views_folded and self.looper_window is None:
                wanted = False  # folded to its head: no meter in sight
            if wanted != getattr(self, "_levels_wanted", False):
                self._levels_wanted = wanted
                self.backend.watch_levels(wanted)
            self._show_levels()  # what got no new value falls to silence
        except Exception as exc:  # the mixer must not stop the window
            self.log(f"caw: mixer: {exc!r}")
        self.root.after(MIXER_TICK_MS, self._mixer_tick)

    def levels_event(self, levels: dict) -> None:
        """The agent's `levels`: {player: [peak, rms]}."""
        now = time.monotonic()
        heard = getattr(self, "_levels", None)
        if heard is None:
            heard = self._levels = {}
        for name, values in (levels or {}).items():
            try:
                heard[str(name)] = ([float(values[0]), float(values[1])], now)
            except (TypeError, ValueError, IndexError):
                continue
        self._show_levels()

    def _show_levels(self) -> None:
        now = time.monotonic()
        heard = getattr(self, "_levels", {})
        fresh = {n: v for n, (v, at) in heard.items() if now - at < LEVEL_FRESH}
        self.show_input_level(fresh)
        if self.mixer_view is not None:
            self.mixer_view.show_levels(fresh)
        if self.player_view is not None:
            self.player_view.show_levels(fresh)
        master = fresh.get("@master") or [0.0, 0.0]
        for view in (self.player_view, self.launcher_view):  # the mixer shows its own
            if view is not None and view.master_strip is not None:
                view.master_strip.bar.show(*master[:2])

    def _mix_player(self, name: str, action: str) -> None:
        if action == "cue":  # at the next bar if it plays
            cued = name in self.cued_names
            self.backend.cue([name], not cued)
            self.say(f"{name}: {'main' if cued else 'cue'}")
            return
        self._sound(self.launch_tab, "player_action", player=name, action=action)
        self.say(f"{name} {action}")

    def jump_to_player(self, name: str) -> None:
        """A strip's ↳: the cursor to the block the player plays (the tab
        that ran it), else to its first statement in the tab shown."""
        found = None
        for tab in [self.tab, *self.tabs]:
            if tab is not None and name in self._clips(tab):
                found = (tab, self._clips(tab)[name])
                break
        if found is None and self.tab is not None:
            line = next((p.line for p in self.tab.players if p.name == name), None)
            found = (self.tab, line) if line is not None else None
        if found is None:
            self.say(f"{name}: not in the code")
            return
        tab, line = found
        if tab is not self.tab and tab in self.tabs:
            self.notebook.select(self.tabs.index(tab))
        tab.text.mark_set("insert", f"{line}.0")
        tab.text.see("insert")
        tab.text.focus_set()

    def _mix_focus(self, name: str) -> None:
        """A strip's name: the player view shows that player, in the mixer's place."""
        self._pv_name = name
        tab = self.tab
        self._pv_cursor = (tab, tab.cursor_line) if tab is not None else None
        self._close_mixer_view()
        if self.player_view is None:
            self._open_player_view()
        else:
            self._pv_refresh_now()
