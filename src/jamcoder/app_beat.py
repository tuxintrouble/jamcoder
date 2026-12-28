"""The beat editor in the app (Tools > Beat editor): opened on a
`play("…")` line, it shows its play string as a grid; elsewhere an empty
grid for a new player. *apply* writes the grid into that line (a running
player hears it at once: its statement runs again) or into a new player.
▶ plays the grid on a hidden player (`_jcbeat`), from the next bar."""

from __future__ import annotations

import re

from jamcoder_agent.protocol import NOTED_HIDDEN

from . import beat_edit as be
from . import recording
from .beat_window import BeatWindow
from .blocks import Block

PLAYER_PREFIX = "d"  # a new player: d1, d2, …
PREVIEW = "_jcbeat"  # the hidden player of ▶ (a leading _: no strip; notes all the same)
assert PREVIEW in NOTED_HIDDEN
START = ("x", "o", "-")  # the tracks of an empty grid


class BeatEditorPart:
    """Mixed into `App`."""

    beat_window: BeatWindow | None = None
    _beat_target: tuple | None = None  # (tab, player or "", line): where *apply* writes

    def open_beat_editor(self) -> None:
        tab = self.tab
        call = be.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        if call is None:
            beat = be.Beat(8)
            for char in START:
                beat.track(char)
            dur, player, line = be.DEFAULT_DUR, "", tab.cursor_line if tab else 0
        else:
            values = {name: arg.value for name, arg in call.keywords.items()}
            try:
                beat = be.parse(call.pattern, values)
            except be.Unsupported as exc:
                self.say(f"beat editor: {exc}", error=True)
                return
            dur = be.dur_of(call)
            if dur is None:
                self.say("beat editor: dur is not one number here", error=True)
                return
            player, line = call.player, call.line
        self._beat_target = (tab, player, line)
        if self.beat_window is None:
            self.beat_window = BeatWindow(
                self.root, self.theme, self._beat_apply, self._beat_play, self._beat_stop,
                self._beat_closed,
                cue=self._beat_cue if self.backend.capabilities.cue else None,
                pick=self._beat_pick,
            )  # fmt: skip
            self.keep_on_top("beat")
            self.window_keys(self.beat_window.window)
        self.beat_window.show(beat, dur, player)
        self.beat_window.window.lift()
        self.say(f"beat editor: {player or 'new player'}")

    def _beat_call(self) -> tuple | None:
        """(tab, the statement) *apply* writes into: where it was, else the
        player's first `play` line; None for a new player."""
        if self._beat_target is None:
            return None
        tab, player, line = self._beat_target
        if not player or tab not in self.tabs:
            return None
        text = tab.get_text()
        call = be.find(text, line)
        if call is None or call.player != player:
            lines = text.split("\n")
            starts = [n for n, s in enumerate(lines, 1) if s.lstrip().startswith(f"{player} >>")]
            call = next((c for n in starts if (c := be.find(text, n)) and c.player == player), None)
        return (tab, call) if call is not None else None

    def _beat_apply(self, beat: be.Beat, dur: float) -> None:
        found = self._beat_call()
        if found is None:
            tab = self.tab
            if tab is None or tab.plain:
                self.say("beat editor: no tab for its player")
                return
            used = {p.name for p in tab.players} | set(self.player_states)
            player = recording.free_player(used, PLAYER_PREFIX)
            line = self._insert_statement(tab, be.statement(player, beat, dur))
            self._beat_target = (tab, player, line)
            self.beat_window.show_target(player)
            self.say(f"beat editor: {player} plays")
            return
        tab, call = found
        first, last, new = be.write(tab.get_text(), call, beat)
        if be.dur_of(call) != dur:  # dur changed in the window: into the line too
            new = _with_dur(new, call, dur)
        tab._replace(f"{first}.0", f"{last}.end", new)
        tab.lint_now()
        self._beat_target = (tab, call.player, first)
        if call.player in self.player_states:  # it plays: it hears the grid at once
            end = first + new.count("\n")
            self._run_block(tab, Block(first, end, new), flash=False)
        self.say(f"{call.player}: play({be.literal(be.to_string(beat))})")

    def beat_notes(self, items: list[dict]) -> None:
        """The step that sounds now, from the notes (already delayed by the
        latency): of ▶ while it plays, else of the player edited."""
        window = self.beat_window
        if window is None or not items:
            return
        target = self._beat_target
        name = PREVIEW if window.playing else (target[1] if target else "")
        if not name:
            return
        for item in items:
            if item.get("player") == name:
                bpm = float(self._clock_state.get("bpm") or 120)
                window.show_step(int(item.get("n") or 0), 60.0 / bpm)
                return

    def _beat_pick(self, take) -> None:
        """A track's `…`: the browser at its samples; the one chosen there
        (Enter) goes to `take(char, number)`."""

        def picked(char: str, index: int, pack: int) -> None:
            if self.beat_window is None:
                return
            take(char, index)
            self.beat_window.window.lift()
            if pack:
                self.say(f"beat editor: {char} {index} is of pack {pack}: spack={pack} in the line")

        self.show_browser("Samples")
        if self.browser is not None:
            self.browser.pick(picked)
            self.say("browser: choose a sample, enter gives it to the track")

    def _beat_cue(self, on: bool) -> None:
        """The window's cue switch: the hidden player in the headphones (at
        the next bar if it plays) or back in the hall."""
        self.backend.cue([PREVIEW], on)
        self.say(f"beat editor: {'cue' if on else 'main'}")

    def _beat_play(self, beat: be.Beat, dur: float) -> None:
        """▶ (and every change while it plays): the hidden player plays the
        grid; cued again each time (a stop takes the cue away)."""
        if self.beat_window is not None and self.beat_window.cued:
            self.backend.cue([PREVIEW], True)
        code = (
            f"try:\n    {PREVIEW}\nexcept NameError:\n    {PREVIEW} = Player({PREVIEW!r})\n"
            + self._beat_statement(beat, dur)
        )
        self.backend.execute(code)

    def _beat_statement(self, beat: be.Beat, dur: float) -> str:
        """The grid as the hidden player's statement: the line as it would be,
        with its other values (effects, sample, pan …), else a new one."""
        found = self._beat_call()
        if found is None:
            return be.statement(PREVIEW, beat, dur)
        tab, call = found
        _, _, new = be.write(tab.get_text(), call, beat)
        if be.dur_of(call) != dur:
            new = _with_dur(new, call, dur)
        return re.sub(rf"^(\s*){re.escape(call.player)}\b", rf"\g<1>{PREVIEW}", new, count=1)

    def _beat_stop(self) -> None:
        self.backend.execute(f"try:\n    {PREVIEW}.stop()\nexcept NameError:\n    pass")

    def _beat_closed(self) -> None:
        self.beat_window = None
        self._beat_target = None


def _with_dur(text: str, call: be.PlayCall, dur: float) -> str:
    """The statement's text (from `call.line`) with `dur=` set to `dur`."""
    lines = text.split("\n")
    value = be.number(dur)
    found = be.find(text, 1)  # positions anew: the string may have grown
    if found is None:
        return text
    if "dur" in found.keywords:
        a = found.keywords["dur"]
        row = a.line - 1
        lines[row] = lines[row][: a.start] + value + lines[row][a.end :]
    else:
        row, col = found.close
        lines[row - 1] = lines[row - 1][:col] + f", dur={value}" + lines[row - 1][col:]
    return "\n".join(lines)
