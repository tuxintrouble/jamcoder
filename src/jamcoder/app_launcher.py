"""The part of the main window that launches marked blocks and clips: Alt+1 …
Alt+0, and a launcher controller such as the APC mini (see `launcher` for
the logic and docs/manual.md for how it is used)."""

from __future__ import annotations

from . import launcher
from .blocks import Block, find_block
from .editor import EditorTab

LAUNCH_TICK_MS = 120  # how often the grid's lights are worked out
CLIP_MARK = "clip:"  # a Tk mark per player: the block it ran last


class LauncherPart:
    """Mixed into `App`; uses its tabs, backend, status line and settings."""

    @property
    def launch_tab(self) -> EditorTab | None:
        """The tab the launcher plays: the pinned one, else the current one."""
        return self.launcher_tab if self.launcher_tab in self.tabs else self.tab

    def _grid(self, tab: EditorTab, device: str | None = None) -> launcher.Grid:
        """The tab's grid as a controller has it (`device`, by default the one
        chosen): its strips bound in code (`apc[3].bind(drums)`) at their
        place, the rest from the text if it maps automatically."""
        found = self._controller_states.get(device) if device is not None else None
        state = found or self._controller_state or {}
        bound = state.get("bound") or {}
        fixed = {int(k): str(v) for k, v in bound.items() if str(k).isdigit() and v}
        auto = state.get("auto", True) is not False
        return launcher.grid(tab.get_text(), tab.players, fixed, auto)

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
        clip = self._grid(tab, device).at(column, row)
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
        clips = self._grid(tab, device).row(row)
        if not clips:
            self.say(f"scene {row}: empty")
            return
        if other:
            names = {name for clip in clips for name in clip.players}
            for name in sorted(names & set(self._states(tab))):
                self._stop_player(tab, name)
            self.say(f"scene {row}: stop")
            return
        for clip in clips:
            code = tab.text.get(f"{clip.first_line}.0", f"{clip.last_line}.end")
            block = Block(clip.first_line, clip.last_line, code)
            self._run_block(tab, block, self.launch_quantize(clip))
        self._launch_follow(tab, clips[0])
        self.say(f"scene {row}")

    def launch_track(self, column: int, other: bool = False, device: str | None = None) -> None:
        """A track button: stop the column's player (at the bar); with
        `other` mute or unmute it."""
        tab = self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        grid = self._grid(tab, device)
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
        for name in playing:
            self._stop_player(tab, name)
        if playing:
            bar = self.backend.capabilities.quantized_execute
            self.say(f"{title} stop" + (" at the bar" if bar else ""))

    def _stop_player(self, tab: EditorTab, name: str) -> None:
        bar = self.backend.capabilities.quantized_execute
        self._sound(tab, "player_action", player=name, action="stop_at_bar" if bar else "stop")

    def _fire(self, tab, item, other: bool, now: bool = False, plays: bool | None = None) -> None:
        """Run or stop a slot's or clip's block, as `launcher.action` says."""
        states = self._states(tab)
        mode = self.settings.get("launcher_mode")
        mode = mode if mode in launcher.MODES else "rerun"
        what = launcher.action(item, states, mode, other, plays)
        if what == "none":
            self.say(f"{item.label}: not playing")
            return
        code = tab.text.get(f"{item.first_line}.0", f"{item.last_line}.end")
        at_once = now or (what != "stop" and launcher.at_once(code))
        quantize = "now" if at_once else self.launch_quantize(item)
        self._launch_follow(tab, item)
        if what == "stop":
            action = "stop_at_bar" if quantize == "bar" else "stop"
            for name in launcher.running(item, states):
                self._sound(tab, "player_action", player=name, action=action)
            self.say(f"{item.label}: stop" + (" at the bar" if quantize == "bar" else ""))
            return
        self._run_block(tab, Block(item.first_line, item.last_line, code), quantize)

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
        if one had clicked there; the block flashes in any case."""
        if self.settings.get("launcher_follow", "cursor") != "cursor":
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
            for player in tab.players:
                if block.first_line <= player.line <= block.last_line:
                    found = find_block(text, player.line)
                    if found is not None:
                        tab.text.mark_set(CLIP_MARK + player.name, f"{found.first_line}.0")
        except Exception as exc:  # only the lights depend on it
            self.log(f"ide: launcher: {exc!r}")

    @staticmethod
    def _clips(tab: EditorTab) -> dict[str, int]:
        """{player: first line of the block it ran last}."""
        found = {}
        for mark in tab.text.mark_names():
            if str(mark).startswith(CLIP_MARK):
                found[str(mark)[len(CLIP_MARK) :]] = int(tab.text.index(mark).split(".")[0])
        return found

    # --- the controller --------------------------------------------------------------

    def _launch_event(self, payload: dict) -> None:
        """A press on a launcher controller (from the agent or the panel)."""
        other = bool(payload.get("other"))
        device = payload.get("device") or None
        if payload.get("pad"):
            column, row = payload["pad"]
            self.launch_clip(int(column), int(row), other, device)
        elif payload.get("scene"):
            self.launch_scene(int(payload["scene"]), other, device)
        elif payload.get("track"):
            self.launch_track(int(payload["track"]), other, device)

    def launch_view(self, device: str | None = None) -> tuple[list[str], list[list]]:
        """The launch tab's grid as a controller shows it: the columns'
        players and a light per pad, [column, row, state, colour, label]."""
        tab = self.launch_tab
        if tab is None:
            return [], []
        grid = self._grid(tab, device)
        self._view_members = dict(grid.members)  # for the tick: a group's players
        states, current = self._states(tab), self._clips(tab)
        text = tab.text
        lights = []
        for clip in grid.clips:
            first, last = f"{clip.first_line}.0", f"{clip.last_line}.end"
            pending = "pending" in text.tag_names(first)
            error = bool(text.tag_nextrange("error", first, last))
            state = launcher.clip_state(clip, states, current, pending, error)
            shown = "clip" if state == "off" else state
            lights.extend([c, clip.row, shown, clip.colour, clip.label] for c in clip.span)
        return grid.columns, lights

    def _launcher_tick(self) -> None:
        """While a launcher controller is there: send it the grid when it changed."""
        if self._closed:
            return
        try:
            for name, state in list(self._controller_states.items()):
                if not (state.get("kind") in ("grid", "apc_mini") or state.get("auto")):
                    self._lights_sent.pop(name, None)
                    continue
                columns, lights = self.launch_view(name)
                members = getattr(self, "_view_members", {})
                sent = (tuple(columns), tuple(map(tuple, lights)))
                if (sent, members) != self._lights_sent.get(name):
                    self._lights_sent[name] = (sent, members)
                    self.backend.launcher(
                        columns,
                        [light[:4] for light in lights],
                        name or None,
                        {k: list(v) for k, v in members.items()},
                    )
                panel = self._panel_of(name)  # a tab switch shows another grid too
                if panel is not None and getattr(panel, "grid_key", None) != (name, sent):
                    panel.grid_key = (name, sent)
                    panel.show_grid(columns, lights)
        except Exception as exc:  # the lights must not stop the window
            self.log(f"ide: launcher: {exc!r}")
        self.root.after(LAUNCH_TICK_MS, self._launcher_tick)
