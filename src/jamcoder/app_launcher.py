"""The part of the main window that launches marked blocks and clips: Alt+1 …
Alt+0, and a launcher controller such as the APC mini (see `launcher` for
the logic and docs/manual.md for how it is used)."""

from __future__ import annotations

import time
from dataclasses import replace

from . import launcher, sequence, track_colours
from .blocks import Block, find_block
from .editor import EditorTab
from .editor_shared import CLIP_MARK
from .launcher_panel import LauncherPanel
from .sequence_panel import SequencePanel

GRID_KINDS = ("grid",)  # grid controllers (launch_grid.py)
LAUNCH_TICK_MS = 120  # how often the grid's lights are worked out
SEQUENCE_TICK_MS = 40  # the sequence's line, while the arrangement plays
SEQUENCE_SETTLE = 0.4  # seconds the text rests before the sequence view is made anew


class LauncherPart:
    """Mixed into `App`; uses its tabs, backend, status line and settings."""

    _launch_at: float | None = None  # while an after's target is sent: the beat it starts
    afters: dict = {}  # {id: the agent's `after` event "set"}, those waiting
    sequence_view: SequencePanel | None = None
    _plan_key: tuple = ()  # what the plan was made from: text, bar
    _plan: sequence.Plan | None = None
    _plan_seen: tuple = ()  # the newest text the view has seen, and since when
    _sequence_shown: tuple | None = None  # what the view shows: (columns, colours)
    _plan_offset: float | None = None  # plan beat minus clock beat, while the chain runs
    arranging = False  # the arrangement plays: after() hands over; else blocks run by hand

    _handing_over = False  # a step started, its after not yet set
    paused_at: float | None = None  # ‖: the bar on the plan where ▶ goes on

    def play_sequence(self, node: tuple = (), skip: float = 0.0) -> None:
        """▶: the arrangement plays, from its first step (or `node`, `skip`
        beats into it) at the next bar; from now on each after() hands over
        by itself. A step without after is the end: by hand again."""
        tab = self.launch_tab
        plan = self.sequence_plan()
        if tab is None or plan.empty:
            self.say("sequence: no after(…) in this text")
            return
        if not node and self.paused_at is not None:  # ▶ after ‖: on from there
            found = sequence.step_at(plan, self.paused_at, self._bar_beats())
            if found is not None:
                node, skip = found[0].node, found[1]
        self.paused_at = None
        node = node or plan.start
        mark = next(m for m in plan.marks if m.node == node)
        if self.arranging:
            self.backend.arrange(False)  # from somewhere else: what waited goes
        self.arranging = True
        self.backend.arrange(True, skip)  # before the blocks: the agent counts them
        self._launch_node(tab, node)
        bar = self._bar_beats()
        next_bar = (self._clock_beat(heard=False) // bar + 1) * bar  # where Renardo starts it
        self._plan_offset = mark.beat + skip - next_bar
        if sequence.has_after(plan, node):
            self._handing_over = True
            into = f" bar {int(skip // bar) + 1}" if skip else ""
            self.say(f"sequence: play · {mark.name}{into}")
        else:
            self._end_sequence()
        self._show_sequence_view()

    def seek_sequence(self, beat: float) -> None:
        """A click on the time: the arrangement plays on from that bar."""
        found = sequence.step_at(self.sequence_plan(), beat, self._bar_beats())
        if found is not None:
            self.play_sequence(found[0].node, found[1])

    def _launch_node(self, tab: EditorTab, node: tuple) -> None:
        kind, where = node
        if kind == "scene":
            self.launch_scene(where, tab=tab, follow=False)
            return
        clip = next((c for c in self._view_grid(tab).clips if c.first_line == where), None)
        for block in self._blocks_of(tab, clip) if clip is not None else []:
            self._run_block(tab, block, self._quantize_follow_up(clip))

    def _end_sequence(self) -> None:
        """The plan has run (a last step without after, a stop) or broke off:
        back to playing by hand, so that no after surprises a loop later."""
        if self.arranging:
            self.leave_sequence()
            self.say("sequence: end · blocks run by hand")

    def _check_sequence_end(self) -> None:
        """An after went by hand (a block run again, its players stopped):
        with nothing waiting the arrangement has broken off."""

        def check() -> None:
            if self.arranging and not self.afters and not self._handing_over:
                self._end_sequence()

        self.root.after(300, check)  # an after cancelled is often followed by the next one

    def pause_sequence(self) -> None:
        """‖: everything stops; ▶ goes on with all its clips from the bar
        where the music was."""
        if not self.arranging:
            return
        plan = self.sequence_plan()
        now = self.sequence_now(plan)
        found = sequence.step_at(plan, now, self._bar_beats()) if now is not None else None
        self.stop_all()  # leaves the arrangement too
        self.paused_at = found[0].beat + found[1] if found is not None else None
        bar = int(self.paused_at // self._bar_beats()) + 1 if self.paused_at is not None else 0
        self.say(f"sequence: pause · bar {bar}" if bar else "sequence: pause")
        self._show_sequence_view()

    def leave_sequence(self) -> None:
        """By hand again (stop all, panic, the plan's end): what plays plays
        on, what an after planned goes; ▶ starts from the beginning."""
        self.paused_at = None
        if not self.arranging:
            return
        self.arranging = False
        self._handing_over = False
        self.backend.arrange(False)
        self._plan_offset = None
        self._show_sequence_view()

    def toggle_sequence(self) -> None:
        """Ctrl+Shift+F8 and the sequence view's button."""
        if self.arranging:
            self.pause_sequence()
        else:
            self.play_sequence()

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
        marked += [c for clip in grid.clips for _p, c, _label in clip.lines if c]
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
        grid = self._grid(tab, device) if device else self._view_grid(tab)
        clip = grid.at(column, row)
        if clip is None and column in self.armed_columns and not other:
            self.loop_rec(slot=(column, row))  # an armed column: the looper records there
            return
        if clip is None:
            self.say(f"pad {column} {row}: empty")
            return
        mine = replace(clip, players=launcher.pad_players(grid, clip, column))
        plays = launcher.clip_state(mine, self._states(tab), self._clips(tab)) != "off"
        # a block of several players: the pad starts its own player's lines
        part = launcher.pad_part(grid, clip, column, tab.get_text(), tab.players)
        self._fire(tab, part, other, plays=plays)

    def launch_scene(
        self, row: int, other: bool = False, device: str | None = None, tab=None, follow=True
    ) -> None:
        """A scene button: every clip of the row, together at the bar; with
        `other` their players stop. `tab`: another than the current one (an
        after's); `follow`: the editor goes to the scene."""
        tab = tab or self.launch_tab
        if tab is None:
            return
        tab.lint_now()
        grid = self._grid(tab, device) if device else self._view_grid(tab)
        clips = grid.row(row)
        own = grid.scene_afters.get(row)  # the scene's own after: a scene of it alone too
        if not clips and own is None:
            self.say(f"scene {row}: empty")
            return
        if other:
            names = {name for clip in clips for name in clip.players}
            self.cancel_waiting(tab, names)
            for name in sorted(names & set(self._states(tab))):
                self._stop_player(tab, name)
            self.say(f"scene {row}: stop")
            return
        # every block of the scene from the top, also one whose pads a lower
        # block of the same players took: the lower one sounds, as in the text
        for first, last, players in grid.scene_blocks.get(row) or [
            (a, b, c.players) for c in clips for a, b in c.blocks
        ]:
            item = launcher.Slot(0, first, last, 0, "", players)
            block = self._blocks_of(tab, item)[0]
            self._run_block(tab, block, self._quantize_follow_up(item))
        if own is not None:  # the scene's own after, last: it counts the whole scene
            players = list(dict.fromkeys(p for clip in clips for p in clip.players))
            block = self._blocks_of(tab, launcher.Slot(0, *own, 0, "", ()))[0]
            source = launcher.with_scene_players(block.code, players)
            # at the bar with the scene's blocks (also when the first column has
            # none), else they would take it for gone before it counts
            quantize = "bar" if self.backend.capabilities.quantized_execute else "now"
            self._run_block(tab, block, quantize, flash=False, source=source)
        if grid.scenes:  # as in Ableton: what the scene has no block for stops
            playing = {name for clip in clips for name in clip.players}
            playing |= {n for _a, _b, names in grid.scene_blocks.get(row, ()) for n in names}
            kept = grid.keeps.get(row, frozenset())
            columns = {p for n in range(1, len(grid.columns) + 1) for p in grid.players_of(n)}
            self.cancel_waiting(tab, columns - playing - kept)
            for name in sorted(columns & set(self._states(tab)) - playing - kept):
                self._stop_player(tab, name)
        if follow:
            self._launch_follow(tab, clips[0] if clips else launcher.Slot(0, *own, 0, "", ()))
        name = grid.scene_names.get(row, "")
        self.say(f"scene {row} {name}".rstrip())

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

    def _quantize_follow_up(self, item) -> str:
        """An after's target waits for its beat, with players or without."""
        if self._launch_at is not None and self.backend.capabilities.quantized_execute:
            return "bar"
        return self.launch_quantize(item)

    # --- after: what a block starts next ---------------------------------------------

    def after_event(self, payload: dict) -> None:
        """The agent's `after`: "set" waits (for the counter), "due" starts
        the target at its beat, "stopped" says so; "cancelled" only goes."""
        key, state = payload.get("id"), payload.get("state")
        afters = dict(self.afters)
        if state == "set":
            afters[key] = payload
            self._handing_over = False
        else:
            afters.pop(key, None)
        if state in ("cancelled", "stopped"):  # by hand, or the chain's end: no line
            self._plan_offset = None
        self.afters = afters
        self.show_after_count()
        players = ", ".join(payload.get("players") or [])
        if state == "due":
            self._after_due(payload)
        elif state == "stopped" and players:
            self.say(f"{players}: stop (after)")
        if state == "stopped":
            self._end_sequence()
        elif state == "cancelled":
            self._check_sequence_end()

    def _after_due(self, payload: dict) -> None:
        """Half a bar before the end: the target, read from the text now, sent
        to start on the beat. The editor stays where you are."""
        players = [str(p) for p in payload.get("players") or []]
        ran = [self._ran_in.get(p) for p in players]
        tab = next((t for t in ran if t in self.tabs), None) or self.launch_tab
        if tab is None or tab.plain:
            return
        tab.lint_now()
        scene, player = payload.get("scene"), payload.get("player")
        kind, found = launcher.follow_up(self._view_grid(tab), scene, player)
        if kind is None:
            self.say(f"after: {found}", error=True)
            self._end_sequence()
            return
        self._launch_at = float(payload.get("beat") or payload.get("end") or 0) or None
        try:
            if kind == "scene":
                self.launch_scene(found, tab=tab, follow=False)
            else:
                for block in self._blocks_of(tab, found):
                    self._run_block(tab, block, self._quantize_follow_up(found))
                self.say(f"{found.label} (after)")
        finally:
            self._launch_at = None
        node = ("scene", found) if kind == "scene" else ("clip", found.first_line)
        if sequence.has_after(self.sequence_plan(), node):
            self._handing_over = True
        else:  # the last step: it plays on, by hand
            self._end_sequence()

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
        tab = self.launch_tab
        names, scene_colours = {}, {}
        if tab is not None:  # the scene buttons: `# [scene name colour]`
            grid = self._view_grid(tab)
            names = dict(grid.scene_names)
            scene_colours = {
                row: track_colours.hex_of(colour) for row, colour in grid.scene_colours.items()
            }
        shown = (
            tuple(columns), tuple(map(tuple, lights)), tuple(sorted(colours.items())),
            tuple(sorted(names.items())), tuple(sorted(scene_colours.items())),
        )  # fmt: skip
        if shown != self._launcher_shown:
            self._launcher_shown = shown
            self.launcher_view.show_grid(columns, lights, colours)
            self.launcher_view.set_scenes(names, scene_colours)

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
        text, source = tab.text, tab.get_text()
        lights = []
        for clip in grid.clips:
            pending = any("pending" in text.tag_names(f"{a}.0") for a, _ in clip.blocks)
            error = any(text.tag_nextrange("error", f"{a}.0", f"{b}.end") for a, b in clip.blocks)
            colour = self._clip_colour(clip, colours)
            for c in clip.span:  # a block of several players: each pad by its own player
                mine, label, tint = clip, clip.label, colour
                if clip.split:  # its own line's label and colour, its player's
                    mine = replace(clip, players=launcher.pad_players(grid, clip, c))
                    part = launcher.pad_part(grid, clip, c, source, tab.players)
                    label, tint = part.label, self._clip_colour(part, colours)
                tint = grid.scene_colours.get(clip.row) or tint  # the scene's colour wins
                state = launcher.clip_state(mine, states, current, pending, error)
                shown = "clip" if state == "off" else state
                lights.append([c, clip.row, shown, tint, label])
        if self.afters:  # the counter, the target blinking in the last run
            lights = launcher.with_afters(grid, lights, self.afters.values(), self._beat_now())
        return grid.columns, lights

    def show_after_count(self) -> None:
        """The counters in the status line, beside the clock (empty: gone)."""
        var = getattr(self, "status_after", None)
        if var is not None:
            afters = self.afters.values()
            text = launcher.after_text(afters, self._beat_now()) if afters else ""
            if var.get() != text:
                var.set(text)

    def _bar_beats(self) -> float:
        clock = getattr(self, "_clock_state", None) or {}
        return float(clock.get("beats_per_bar") or 4)

    def _open_sequence_view(self) -> None:
        self._view_mode = "sequence"
        self.sequence_view = SequencePanel(
            self._view_parent(), self.theme, self.view_tab, self.jump_to_line,
            self.toggle_sequence, self.seek_sequence,
        )  # fmt: skip
        self.sequence_view.on_resize = lambda: self.fit_control_view(self.sequence_view)
        if self._sequence_zoom is not None:  # changed by hand: kept
            self.sequence_view.zoom, self.sequence_view.fitting = self._sequence_zoom, False
        self.sequence_view.on_zoom = self._keep_sequence_zoom
        self._place_view(self.sequence_view)
        self._show_sequence_view()

    _sequence_zoom: int | None = None  # None: the whole plan in sight

    def _keep_sequence_zoom(self, zoom: int | None) -> None:
        self._sequence_zoom = zoom

    def _close_sequence_view(self) -> None:
        if self.sequence_view is not None:
            self._unplace_view(self.sequence_view)
            self.sequence_view = None

    def jump_to_line(self, line: int) -> None:
        """The cursor to `line` of the tab the launcher plays, in sight."""
        tab = self.launch_tab
        if tab is None:
            return
        text = tab.text
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", f"{line}.0")
        text.see("insert")
        text.focus_set()

    def sequence_plan(self) -> sequence.Plan:
        """The chain of the current text's `after`s (made again when the text,
        the players the linter found in it, or the meter change)."""
        tab = self.launch_tab
        if tab is None or tab.plain:
            return sequence.Plan()
        text, bar = tab.get_text(), self._bar_beats()
        key = (text, bar, repr(tab.players))  # the players come with the lint, a bit later
        if self._plan is None or self._plan_key != key:
            grid = self._view_grid(tab)
            tints = self.track_colours(tab)
            rows = text.splitlines()

            def colour(clip, column: str) -> str:  # the column's own, unless a mark says
                own = clip.line_mark(column)[0] if clip.lines else ""
                scene = grid.scene_colours.get(clip.row, "")  # the heading's wins
                return (scene or own or clip.colour or tints.get(column)
                        or self._clip_colour(clip, tints))  # fmt: skip

            self._plan = sequence.plan(grid, lambda a, b: "\n".join(rows[a - 1 : b]), colour, bar)
            self._plan_key = key
        return self._plan

    def _typing(self) -> bool:
        """The text of the launcher's tab changed less than SEQUENCE_SETTLE
        ago: Enter after Enter must not wait for the view to be made anew."""
        tab = self.launch_tab
        if tab is None or self._plan is None or self._sequence_shown is None:
            return False
        key = (id(tab), tab.get_text(), self._bar_beats(), repr(tab.players))
        now = time.monotonic()
        if not self._plan_seen or self._plan_seen[0] != key:
            self._plan_seen = (key, now)
        return now - self._plan_seen[1] < SEQUENCE_SETTLE

    def _show_sequence_view(self) -> None:
        view = self.sequence_view
        if view is None:
            return
        tab = self.launch_tab
        if self._typing():  # as it was, only the line where the music is moves on
            plan = self._plan
            columns, colours = self._sequence_shown
        else:
            plan = self.sequence_plan()
            grid = self._view_grid(tab) if tab is not None and not tab.plain else None
            used = {s.column for s in plan.segments}
            columns = [c for c in (grid.columns if grid else []) if c in used]
            colours = self.track_hex(tab) if tab is not None else {}
            self._sequence_shown = (columns, colours)
        now = self.sequence_now(plan)
        view.set_playing(self.arranging)
        view.show(columns, colours, plan, self.paused_at if now is None else now, self._bar_beats())

    def sequence_now(self, plan: sequence.Plan) -> float | None:
        """Where the music is on the plan. A running after says it; between
        one after being due and the next one's block starting (and in a last
        step without after) the line goes on with the clock, while players
        play, up to the plan's end."""
        beat = self._beat_now()
        now = sequence.now_at(plan, self.afters.values(), beat) if self.afters else None
        if now is not None:
            self._plan_offset = now - beat
            return now
        if self._plan_offset is None or not self.player_states or not self.arranging:
            self._plan_offset = None
            return None
        guess = beat + self._plan_offset
        if guess > plan.end:
            self._plan_offset = None
            return None
        return guess

    _clock_at = 0.0  # time.monotonic() of the last clock event

    def _clock_beat(self, heard: bool) -> float:
        """The clock's beat now (bar 1, beat 0 is beat 0), between its events
        (one a beat) from the time since the last; `heard`: `latency` later,
        as the sound comes (the clock runs ahead of it)."""
        clock = getattr(self, "_clock_state", None) or {}
        per_bar = int(clock.get("beats_per_bar") or 4)
        beat = float((int(clock.get("bar") or 1) - 1) * per_bar + int(clock.get("beat") or 0))
        bpm = float(clock.get("bpm") or 0)
        if bpm <= 0 or not self._clock_at:
            return beat
        per_second = bpm / 60
        beat += min(time.monotonic() - self._clock_at, 1.5 / per_second) * per_second
        if heard:
            beat -= float(clock.get("latency") or 0) * per_second
        return max(0.0, beat)

    def _beat_now(self) -> float:
        """The beat that is heard now."""
        return self._clock_beat(heard=True)

    def _launcher_tick(self) -> None:
        """While a launcher controller is there: send it the grid when it changed."""
        if self._closed:
            return
        try:
            self.show_after_count()
            self._show_sequence_view()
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

    def _sequence_tick(self) -> None:
        """The line where the music is, smooth while the arrangement plays."""
        if self._closed:
            return
        try:
            if self.arranging and self.sequence_view is not None:
                self._show_sequence_view()
        except Exception as exc:  # the line must not stop the window
            self.log(f"caw: sequence: {exc!r}")
        self.root.after(SEQUENCE_TICK_MS, self._sequence_tick)
