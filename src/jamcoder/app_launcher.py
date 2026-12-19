"""The part of the main window that launches marked blocks and clips: Alt+1 …
Alt+0, and a launcher controller such as the APC mini (see `launcher` for
the logic and docs/manual.md for how it is used)."""

from __future__ import annotations

from . import launcher, track_colours
from .blocks import Block, find_block
from .editor import EditorTab
from .editor_shared import CLIP_MARK
from .launcher_panel import LauncherPanel

GRID_KINDS = ("grid",)  # grid controllers (launch_grid.py)
LAUNCH_TICK_MS = 120  # how often the grid's lights are worked out


class LauncherPart:
    """Mixed into `App`; uses its tabs, backend, status line and settings."""

    @property
    def launch_tab(self) -> EditorTab | None:
        """The tab the launcher plays: the current one."""
        return self.tab

    def _grid(self, tab: EditorTab, device: str | None = None) -> launcher.Grid:
        """The tab's grid as a controller has it (`device`, by default the one
        chosen): its strips bound in code (`apc[3].bind(drums)`) at their
        place, the rest from the text."""
        found = self._controller_states.get(device) if device is not None else None
        state = found or self._controller_state or {}
        bound = state.get("bound") or {}
        fixed = {**self._jcmix_fixed()}  # jcmix binds for every device; the device's own first
        fixed.update({int(k): str(v) for k, v in bound.items() if str(k).isdigit() and v})
        return launcher.grid(tab.get_text(), tab.players, fixed)

    def _jcmix_fixed(self) -> dict[int, str]:
        """{column: name} that `jcmix.strips(…)` / `jcmix[3].bind(…)` bound."""
        bound = getattr(self, "_jcmix_bound", None) or {}
        return {int(k): str(v) for k, v in bound.items() if str(k).isdigit() and v}

    def mixer_bound(self, bound: dict) -> None:
        """What jcmix binds in code, from the agent's mixer event."""
        self._jcmix_bound = dict(bound)

    def _view_grid(self, tab: EditorTab) -> launcher.Grid:
        """The grid the views show (launcher, mixer): a grid controller's, with
        its strips bound in code, else the text's as it maps by itself."""
        if (self._controller_state or {}).get("kind") in GRID_KINDS:
            return self._grid(tab)  # the one chosen
        pads = [n for n, s in self._controller_states.items() if s.get("kind") in GRID_KINDS]
        if pads:
            return self._grid(tab, pads[0])
        return launcher.grid(tab.get_text(), tab.players, self._jcmix_fixed())

    def track_colours(self, tab: EditorTab | None = None, grid=None) -> dict[str, str]:
        """{player, group or a code block's label: colour name}: by the rules
        of the settings, the rest free in text order (track_colours.py). A
        colour in a block's mark is that clip's alone, never its player's."""
        tab = tab or self.launch_tab
        if tab is None:
            return {}
        grid = grid if grid is not None else self._view_grid(tab)
        names = [c for c in grid.columns if c not in (launcher.CODE, launcher.GAP)]
        names += [p.name for p in tab.players]
        names += [clip.label for clip in grid.clips if not clip.players]
        rules = track_colours.parse_rules(str(self.settings.get("track_colours") or ""))
        marked = [clip.colour for clip in grid.clips if clip.colour]
        colours = track_colours.assign(names, rules, marked)
        ran = self._clips(tab)
        for name, members in grid.members.items():  # a group without a rule: as its member ran
            first = next((m for m in members if m in ran), None)
            if first is not None and not track_colours.rule_colour(name, rules):
                colours[name] = colours.get(first, colours.get(name, ""))
        return colours

    def _dim_elsewhere(self) -> None:
        """In the gutter, the strips of a running player are dimmed on the
        lines of blocks it does not play from: the block it ran last stays lit."""
        tab = self.tab
        if tab is None or tab.plain:
            return
        ran, states = self._clips(tab), self._states(tab)
        text = tab.get_text()
        key = (id(tab), text, tuple((p.name, p.line) for p in tab.players), tuple(ran.items()),
               tuple(sorted(states)))  # fmt: skip
        if key == getattr(self, "_elsewhere_key", None):
            return
        self._elsewhere_key = key
        lines = set()
        for player in tab.players:
            if player.name in states and player.name in ran:
                block = find_block(text, player.line)
                if block is not None and block.first_line != ran[player.name]:
                    lines.add(player.line)
        tab.set_elsewhere(lines)

    def _paint_block_colours(self) -> None:
        """The editor's blocks in their colours (the line left of the code),
        worked out again only when text, rules or what ran changed."""
        tab = self.tab
        if tab is None:
            return
        if tab.plain or not self.settings.get("block_colours", True):
            tab.set_block_colours({})
            return
        text = tab.get_text()
        players = tuple((p.name, p.line) for p in tab.players)  # the lint may come after the text
        key = (
            id(tab),
            text,
            players,
            self.settings.get("track_colours"),
            tuple(self._clips(tab).items()),
        )
        if key == getattr(self, "_block_colours_key", None):
            return
        self._block_colours_key = key
        grid = launcher.grid(text, tab.players)  # every block, as the text maps it
        colours = self.track_colours(tab, grid)
        lines = {}
        for clip in grid.clips:
            colour = track_colours.hex_of(self._clip_colour(clip, colours))
            if colour:
                for first, last in clip.blocks:
                    lines.update(dict.fromkeys(range(first, last + 1), colour))
        tab.set_block_colours(lines)

    def track_hex(self, tab: EditorTab | None = None) -> dict[str, str]:
        """track_colours as #rrggbb."""
        return {n: track_colours.hex_of(c) for n, c in self.track_colours(tab).items()}

    @staticmethod
    def _clip_colour(clip, colours: dict[str, str]) -> str:
        """A pad's colour: its block's mark, else its (first) player's, else
        its label's (a block of code)."""
        return clip.colour or colours.get(clip.players[0] if clip.players else clip.label, "")

    def launch(self, number: int, other: bool = False, now: bool = False) -> None:
        """Alt+1 … Alt+0: the block marked `# [number]`, as Ctrl+Enter would run
        it. `other` (Shift, the device's shift button) does the other thing:
        stop instead of run again, or the reverse. A block with players waits
        for the bar (see `launch_quantize`); `now` runs it at once all the same."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()  # the players as the text is now
        slot = launcher.slots(tab.get_text(), tab.players).get(number)
        if slot is None:
            self.say(f"slot {number}: empty")
            return
        self._fire(tab, slot, other, now)

    def launch_clip(
        self, column: int, row: int, other: bool = False, device: str | None = None
    ) -> None:
        """A pad of the grid: the clip in that place."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        clip = (self._grid(tab, device) if device else self._view_grid(tab)).at(column, row)
        if clip is None and column in self.armed_columns and not other:
            self.loop_rec(slot=(column, row))  # an armed column: the looper records there
            return
        if clip is None:
            self.say(f"pad {column} {row}: empty")
            return
        plays = launcher.clip_state(clip, self._states(tab), self._clips(tab)) != "off"
        self._fire(tab, clip, other, plays=plays)

    def launch_scene(self, row: int, other: bool = False, device: str | None = None) -> None:
        """A scene button: every clip of the row, together at the bar; with
        `other` their players stop."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        grid = self._grid(tab, device) if device else self._view_grid(tab)
        clips = grid.row(row)
        if not clips:
            self.say(f"scene {row}: empty")
            return
        if other:
            names = {name for clip in clips for name in clip.players}
            self.cancel_waiting(tab, names)
            for name in sorted(names & set(self._states(tab))):
                self._stop_player(tab, name)
            self.say(f"scene {row}: stop")
            return
        for clip in clips:
            for block in self._blocks_of(tab, clip):
                self._run_block(tab, block, self.launch_quantize(clip))
        if grid.scenes:  # as in Ableton: what the scene has no block for stops
            playing = {name for clip in clips for name in clip.players}
            kept = grid.keeps.get(row, frozenset())
            columns = {p for n in range(1, len(grid.columns) + 1) for p in grid.players_of(n)}
            self.cancel_waiting(tab, columns - playing - kept)
            for name in sorted(columns & set(self._states(tab)) - playing - kept):
                self._stop_player(tab, name)
        self._launch_follow(tab, clips[0])
        self.say(f"scene {row} {grid.scene_names.get(row, '')}".rstrip())

    def launch_track(self, column: int, other: bool = False, device: str | None = None) -> None:
        """A track button: stop the column's player (at the bar); with
        `other` mute or unmute it."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        grid = self._grid(tab, device) if device else self._view_grid(tab)
        names = grid.players_of(column)
        if not names:
            return
        title = grid.columns[column - 1]
        if other:
            for name in names:
                self._sound(tab, "player_action", player=name, action="mute")
            self.say(f"{title} mute")
            return
        playing = [name for name in names if name in self._states(tab)]
        cancelled = self.cancel_waiting(tab, names)  # launched, the bar not yet there
        for name in playing:
            self._stop_player(tab, name)
        if cancelled and not playing:
            self.say(f"{title}: start cancelled")
        elif playing:
            bar = self.backend.capabilities.quantized_execute
            self.say(f"{title} stop" + (" at the bar" if bar else ""))

    def launch_soft(self, column: int, action: str, device: str | None = None) -> None:
        """A track button in the device's soft-key mode: "solo", "mute",
        "select" (the player view on it) or "arm" (a free pad records)."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        grid = self._grid(tab, device) if device else self._view_grid(tab)
        names = grid.players_of(column)
        if action == "arm":  # as in Ableton: a free pad of an armed column records
            self.armed_columns = self.armed_columns ^ {column}
            on = column in self.armed_columns
            self.say(f"column {column} " + ("armed: a free pad records" if on else "not armed"))
            return
        if not names:
            return
        title = grid.columns[column - 1]
        if action == "mute":
            self.launch_track(column, True, device)
        elif action == "solo":  # Renardo solos one player: the column's first
            self._sound(tab, "player_action", player=names[0], action="solo")
            self.say(f"{title} solo")
        elif action == "select":
            self.device_nav({"action": "focus", "column": names[0]})

    def launch_buttons(self, tab: EditorTab, grid) -> dict:
        """What a device's stop and scene buttons light: {"tracks": {column:
        ["playing", "muted", "solo", "focus", "armed"]}, "scenes": [rows playing]}."""
        states = self._states(tab)
        tracks: dict[str, list[str]] = {str(c): ["armed"] for c in self.armed_columns}
        for number in range(1, len(grid.columns) + 1):
            names = grid.players_of(number)
            flags = []
            if any(n in states for n in names):
                flags.append("playing")
            if names and all(
                n in self.muted_names or (states.get(n) or {}).get("muted") for n in names
            ):
                flags.append("muted")
            if any((states.get(n) or {}).get("solo") for n in names):
                flags.append("solo")
            if self._pv_name and self._pv_name in names:
                flags.append("focus")
            if flags:
                tracks[str(number)] = tracks.get(str(number), []) + flags
        current = self._clips(tab)
        rows = sorted({c.row for c in grid.clips
                       if launcher.clip_state(c, states, current) == "playing"})  # fmt: skip
        return {"tracks": tracks, "scenes": rows}

    def _stop_player(self, tab: EditorTab, name: str) -> None:
        bar = self.backend.capabilities.quantized_execute
        self._sound(tab, "player_action", player=name, action="stop_at_bar" if bar else "stop")

    @staticmethod
    def _blocks_of(tab: EditorTab, item) -> list[Block]:
        """The code of a slot or a clip: one block, or a group's in a scene."""
        ranges = getattr(item, "blocks", ((item.first_line, item.last_line),))
        return [Block(a, b, tab.text.get(f"{a}.0", f"{b}.end")) for a, b in ranges]

    def _fire(self, tab, item, other: bool, now: bool = False, plays: bool | None = None) -> None:
        """Run or stop a slot's or clip's block, as `launcher.action` says."""
        states = self._states(tab)
        mode = self.settings.get("launcher_mode")
        mode = mode if mode in launcher.MODES else "rerun"
        blocks = self._blocks_of(tab, item)
        waits = any("pending" in tab.text.tag_names(f"{b.first_line}.0") for b in blocks)
        if waits and (other or mode == "toggle") and self.cancel_waiting(tab, item.players):
            self.say(f"{item.label}: start cancelled")  # pressed again before the bar
            return
        one_shot = all(launcher.at_once(block.code) for block in blocks)
        if one_shot and not other:  # a sampler's pad: every press fires, at once,
            mode, plays = "rerun", False  # also while the last one still counts as playing
        what = launcher.action(item, states, mode, other, plays)
        if what == "none":
            self.say(f"{item.label}: not playing")
            return
        at_once = now or (what != "stop" and one_shot)
        quantize = "now" if at_once else self.launch_quantize(item)
        self._launch_follow(tab, item)
        if what == "stop":
            action = "stop_at_bar" if quantize == "bar" else "stop"
            for name in launcher.running(item, states):
                self._sound(tab, "player_action", player=name, action=action)
            self.say(f"{item.label}: stop" + (" at the bar" if quantize == "bar" else ""))
            return
        for block in blocks:
            self._run_block(tab, block, quantize)

    def launch_quantize(self, item) -> str:
        """ "bar" for a block with players, "now" for one without. A new player
        waits for the bar by itself (Renardo's Player.update), but a change to
        one that plays would land on its next note and a stop at once; at the
        bar, switches pressed together land together, as in a clip launcher.
        Code without players (Clock.bpm, Scale.default) should act at once."""
        if not item.players or not self.backend.capabilities.quantized_execute:
            return "now"
        return "bar"

    def _launch_follow(self, tab: EditorTab, item) -> None:
        """With follow "cursor" (the default) the editor goes to the block, as
        if one had clicked there, and the projection with it; else only the
        projection may (its settings, *follows*). The block flashes in any case."""
        if self.settings.get("launcher_follow", "cursor") != "cursor":
            self.focus_stage(tab, item.first_line, "launch")  # the projection may go there
            return
        if tab is not self.tab:
            self.notebook.select(self.tabs.index(tab))
        tab.text.tag_remove("sel", "1.0", "end")
        tab.text.mark_set("insert", f"{item.first_line}.0")
        tab.text.see(f"{item.last_line}.0")
        tab.text.see("insert")

    # --- which clip plays ------------------------------------------------------------

    def _note_clips(self, tab: EditorTab, block: Block) -> None:
        """A block ran (from anywhere): for each of its players, remember the
        block it is in now, so the grid lights that clip."""
        try:
            text = tab.get_text()
            for player in tab.current_players():  # not the last lint's: it may be behind
                if block.first_line <= player.line <= block.last_line:
                    self._ran_in = {**self._ran_in, player.name: tab}  # its mix counts (mixer)
                    found = find_block(text, player.line)
                    if found is not None:
                        tab.text.mark_set(CLIP_MARK + player.name, f"{found.first_line}.0")
        except Exception as exc:  # only the lights depend on it
            self.log(f"caw: launcher: {exc!r}")

    @staticmethod
    def _clips(tab: EditorTab) -> dict[str, int]:
        """{player: first line of the block it ran last}."""
        found = {}
        for mark in tab.text.mark_names():
            if str(mark).startswith(CLIP_MARK):
                found[str(mark)[len(CLIP_MARK) :]] = int(tab.text.index(mark).split(".")[0])
        return found

    # --- the controller --------------------------------------------------------------

    launcher_view: LauncherPanel | None = None
    armed_columns: frozenset[int] = frozenset()  # rec arm: a free pad there records
    _launcher_shown: tuple | None = None  # what the launcher view shows

    def _open_launcher_view(self) -> None:
        """The launch tab's grid under the editor, without a device."""
        self._view_mode = "launcher"
        self.launcher_view = LauncherPanel(
            self._view_parent(), self.theme, self._launch_event, self.view_tab
        )
        self.launcher_view.on_resize = lambda: self.fit_control_view(self.launcher_view)
        self.attach_master(self.launcher_view)
        self._place_view(self.launcher_view)
        self._launcher_shown = None
        self._show_launcher_view()

    def _close_launcher_view(self) -> None:
        if self.launcher_view is not None:
            self._unplace_view(self.launcher_view)
            self.launcher_view = None

    def _grid_areas(self) -> list[tuple[int, int, int, int, str]]:
        """What each connected pad device shows of the grid, in its colour."""
        areas = []
        for name, state in (self._controller_states or {}).items():
            layout, offset = state.get("layout") or {}, state.get("offset")
            if state.get("kind") != "grid" or not state.get("connected") or not offset:
                continue
            columns, rows = int(layout.get("columns") or 8), int(layout.get("rows") or 8)
            left, top = int(offset[0]) + 1, int(offset[1]) + 1
            areas.append((left, top, columns, rows, self.device_colour(name)))
        return areas

    def _grid_areas_changed(self) -> None:
        if self.launcher_view is not None:
            self.launcher_view.set_areas(self._grid_areas())

    def _show_launcher_view(self) -> None:
        if self.launcher_view is None:
            return
        self.launcher_view.set_areas(self._grid_areas())
        columns, lights = self.launch_view(None)
        colours = self.track_hex()
        shown = (tuple(columns), tuple(map(tuple, lights)), tuple(sorted(colours.items())))
        if shown != self._launcher_shown:
            self._launcher_shown = shown
            self.launcher_view.show_grid(columns, lights, colours)
            tab = self.launch_tab
            if tab is not None:  # the scene buttons' names, from `# [scene name]`
                self.launcher_view.scene_names = self._view_grid(tab).scene_names

    def _launch_event(self, payload: dict) -> None:
        """A press on a launcher controller (from the agent or the panel)."""
        other = bool(payload.get("other"))
        device = payload.get("device") or None
        action = str(payload.get("action") or "stop")
        if payload.get("pad"):
            column, row = payload["pad"]
            self.launch_clip(int(column), int(row), other, device)
        elif payload.get("scene"):
            self.launch_scene(int(payload["scene"]), other, device)
        elif payload.get("track") and action != "stop" and not other:
            self.launch_soft(int(payload["track"]), action, device)
        elif payload.get("track"):
            self.launch_track(int(payload["track"]), other, device)
        elif payload.get("stop_all"):  # the launcher view: every column at the bar
            tab = self.launch_tab
            columns = self._view_grid(tab).columns if tab is not None else []
            for number, name in enumerate(columns, start=1):
                if name and name != "-":
                    self.launch_track(number, False, device)

    def launch_view(self, device: str | None = None) -> tuple[list[str], list[list]]:
        """The launch tab's grid as a controller shows it: the columns'
        players and a light per pad, [column, row, state, colour, label]."""
        tab = self.launch_tab
        if tab is None:
            return [], []
        grid = self._grid(tab, device) if device is not None else self._view_grid(tab)
        self._view_members = dict(grid.members)  # for the tick: a group's players
        states, current = self._states(tab), self._clips(tab)
        colours = self.track_colours(tab, grid)
        text = tab.text
        lights = []
        for clip in grid.clips:
            pending = any("pending" in text.tag_names(f"{a}.0") for a, _ in clip.blocks)
            error = any(text.tag_nextrange("error", f"{a}.0", f"{b}.end") for a, b in clip.blocks)
            state = launcher.clip_state(clip, states, current, pending, error)
            shown = "clip" if state == "off" else state
            colour = self._clip_colour(clip, colours)
            lights.extend([c, clip.row, shown, colour, clip.label] for c in clip.span)
        return grid.columns, lights

    def _launcher_tick(self) -> None:
        """While a launcher controller is there: send it the grid when it changed."""
        if self._closed:
            return
        try:
            self._show_launcher_view()
            self._paint_block_colours()
            self._dim_elsewhere()
            for name, state in list(self._controller_states.items()):
                if state.get("kind") not in GRID_KINDS:
                    self._lights_sent.pop(name, None)
                    continue
                columns, lights = self.launch_view(name)
                members = getattr(self, "_view_members", {})
                tab = self.launch_tab
                buttons = (self.launch_buttons(tab, self._grid(tab, name or None))
                           if tab is not None else {})  # fmt: skip
                dim = str(self.settings.get("pad_idle") or "dim")
                sent = (tuple(columns), tuple(map(tuple, lights)), repr(buttons), dim)
                if (sent, members) != self._lights_sent.get(name):
                    self._lights_sent[name] = (sent, members)
                    self.backend.launcher(
                        columns,
                        [light[:4] for light in lights],
                        name or None,
                        {k: list(v) for k, v in members.items()},
                        buttons,
                        dim,
                    )
        except Exception as exc:  # the lights must not stop the window
            self.log(f"caw: launcher: {exc!r}")
        self.root.after(LAUNCH_TICK_MS, self._launcher_tick)
