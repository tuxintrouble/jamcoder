"""The piano roll in the app (Tools > Piano roll): opened on a melodic
player's line (`p1 >> pluck([0, 2, 4], dur=1/2)`), it shows its notes over
time; elsewhere an empty roll for a new player. *apply* writes the notes
into that line (a running player hears them at once) or into a new player.
▶ plays the roll on a hidden player (`_jcroll`) from the next bar, with
the line's other values (oct, scale, effects)."""

from __future__ import annotations

import re
from fractions import Fraction

from jamcoder_agent.protocol import NOTED_HIDDEN

from . import pattern_eval, recording
from . import piano_edit as pe
from .blocks import Block
from .keys import breaking
from .piano_window import PianoWindow

PLAYER_PREFIX = "p"  # a new player: p1, p2, …
SYNTH = "pluck"  # a new player's synth, without a live keyboard
RESULTS_KEPT = 64  # note expressions the runtime worked out, kept
PREVIEW = "_jcroll"  # the hidden player of ▶; its notes are sent (the playhead)
assert PREVIEW in NOTED_HIDDEN


class PianoRollPart:
    """Mixed into `App`."""

    piano_window: PianoWindow | None = None
    _piano_target: tuple | None = None  # (tab, player or "", line)
    phases: dict[str, float] = {}  # player -> the beat it counts its pattern from (a take's start)

    def open_piano_roll(self) -> None:
        tab = self.tab
        call = pe.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        if call is None:
            roll = pe.Roll([], Fraction(4))
            player, line = "", tab.cursor_line if tab else 0
        else:
            try:
                roll = pe.parse(call)
            except pe.Unsupported as exc:
                self.say(f"piano roll: {exc}", error=True)
                return
            player, line = call.player, call.line
        self._piano_target = (tab, player, line)
        # notes played from now on count for step input (none reported yet: none played)
        self._piano_played = int((self._keyboard_state or {}).get("played") or 0)
        self._piano_chord: list[int] = []
        if self.piano_window is None:
            self.piano_window = PianoWindow(
                self.root, self.theme, self._piano_apply, self._piano_play, self._piano_stop,
                self._piano_closed,
                cue=self._piano_cue if self.backend.capabilities.cue else None,
                key=self._piano_key if self.backend.capabilities.keyboard else None,
                record=self.piano_record if self.backend.capabilities.keyboard else None,
                clock=lambda: self._beat_now() - self._piano_head(),
            )  # fmt: skip
            self.keep_on_top("piano")
            for widget in (self.piano_window.window, self.piano_window.canvas):
                for sequence, command in self._panel_keys():  # Ctrl+. and F-keys here too
                    widget.bind(sequence, breaking(command))
        steps, root, octave, name = self._piano_scale(call)
        self.piano_window.show(roll, player, steps, root, octave, name)
        window = self.piano_window

        def got(scales: dict) -> None:  # the scale field's; the line's own scale's steps
            if self.piano_window is window and scales:
                window.set_scales(scales)

        self.backend.fetch("scales", got)
        self.piano_window.window.lift()
        self.say(f"piano roll: {player or 'new player'}")

    def note_scale(self, name: str | None = None) -> tuple[list, float, int]:
        """(semitones, root, octave) for the note heights of the editor: the
        clock's scale, or the one the line names (if the runtime said its
        steps)."""
        state = self._clock_state
        steps = state.get("scale_steps") or [0, 2, 4, 5, 7, 9, 11]
        if name and name != state.get("scale"):
            known = getattr(self.backend.language, "scales", {}) or {}
            steps = known.get(name) or steps
        try:
            root = float(state.get("root") or 0)
        except (TypeError, ValueError):
            root = 0.0
        return list(steps), root, 5

    def note_result(self, code: str, on_done) -> None:
        """What a note expression plays: worked out here if it can be, else
        asked of the runtime (only what is safe to run while typing). Kept
        for the next key, so that typing does not ask again and again."""
        found = pattern_eval.offline(code)
        if found is not None:
            on_done(found)
            return
        kept = self._results = getattr(self, "_results", None) or {}
        if code in kept and not (kept[code] and kept[code].random):
            on_done(kept[code])
            return
        backend = self.backend
        runtime = self._guest() or getattr(backend, "connected", False)  # a guest asks the host
        if not pattern_eval.safe(code) or not runtime:
            on_done(None)
            return
        if len(kept) > RESULTS_KEPT:
            kept.clear()

        def got(reply: dict) -> None:
            kept[code] = pattern_eval.from_runtime(reply, code)
            on_done(kept[code])

        self.runtime_ask("inspect", got, code=code)

    def _piano_scale(self, call: pe.MelodyCall | None) -> tuple[list | None, float, int, str]:
        """(semitones of the line's scale, root, octave, the scale's name) for
        the rows' names: Renardo's own from the clock, unless the line sets
        another (None: asked for afterwards)."""
        state = self._clock_state
        steps, root = state.get("scale_steps") or [0, 2, 4, 5, 7, 9, 11], state.get("root") or 0
        name = str(state.get("scale") or "major")
        octave = 5
        if call is not None:
            scale = call.keywords.get("scale")
            given = scale_name(self._piano_source(call, "scale")) if scale is not None else name
            if given != name:
                steps, name = None, given  # another scale
            given = call.keywords.get("root")
            if given is not None:
                root = float(given.value) if isinstance(given.value, Fraction) else root
            oct_ = call.keywords.get("oct")
            if oct_ is not None and isinstance(oct_.value, Fraction):
                octave = int(oct_.value)
        try:
            root = float(root)
        except (TypeError, ValueError):
            root = 0.0
        return steps, root, octave, name if name.isidentifier() else ""

    def _piano_source(self, call: pe.MelodyCall, name: str) -> str:
        tab = self._piano_target[0] if self._piano_target else self.tab
        arg = call.keywords[name]
        if tab is None:
            return ""
        line = tab.get_text().split("\n")[arg.line - 1]
        return line[arg.start : arg.end]

    def _piano_call(self) -> tuple | None:
        """(tab, the statement) *apply* writes into, None for a new player."""
        if self._piano_target is None:
            return None
        tab, player, line = self._piano_target
        if not player or tab not in self.tabs:
            return None
        text = tab.get_text()
        call = pe.find(text, line)
        if call is None or call.player != player:
            lines = text.split("\n")
            starts = [n for n, s in enumerate(lines, 1) if s.lstrip().startswith(f"{player} >>")]
            call = next((c for n in starts if (c := pe.find(text, n)) and c.player == player), None)
        return (tab, call) if call is not None else None

    def _piano_apply(self, roll: pe.Roll) -> None:
        found = self._piano_call()
        if found is None:
            tab = self.tab
            if tab is None or tab.plain:
                self.say("piano roll: no tab for its player")
                return
            used = {p.name for p in tab.players} | set(self.player_states)
            player = recording.free_player(used, PLAYER_PREFIX)
            line = self._insert_statement(tab, self._new_statement(player, roll))
            self._piano_target = (tab, player, line)
            self.piano_window.show_target(player)
            self.say(f"piano roll: {player} plays")
            return
        tab, call = found
        first, last, new = pe.write(tab.get_text(), call, roll)
        tab._replace(f"{first}.0", f"{last}.end", new)
        tab.lint_now()
        self._piano_target = (tab, call.player, first)
        if call.player in self.player_states:
            end = first + new.count("\n")
            self._run_block(tab, Block(first, end, new), flash=False)
        self.say(f"{call.player}: {len(roll.notes)} notes")

    def _new_statement(self, player: str, roll: pe.Roll) -> str:
        """A new player for the roll, in the synth (and with the effects) the
        live keyboard plays: what its keys sounded like in the roll."""
        if not self.backend.capabilities.keyboard:
            return pe.statement(player, SYNTH, roll)
        window = self.keyboard_window
        synth = (self._keyboard_state or {}).get("synth") or (
            window.synth.get() if window is not None else ""
        ) or SYNTH  # fmt: skip
        return recording.with_fx(pe.statement(player, synth, roll), self.keyboard_effects(synth))

    def _piano_statement(self, roll: pe.Roll) -> str:
        """The roll as the hidden player's statement: the line's own with
        its other values, else a new one."""
        found = self._piano_call()
        if found is None:
            return self._new_statement(PREVIEW, roll)
        tab, call = found
        _, _, new = pe.write(tab.get_text(), call, roll)
        return re.sub(rf"^(\s*){re.escape(call.player)}\b", rf"\g<1>{PREVIEW}", new, count=1)

    def piano_notes(self, items: list[dict]) -> None:
        """Where the roll sounds now: from ▶'s notes while it plays, else
        from the edited player's."""
        window = self.piano_window
        if window is None or not items:
            return
        target = self._piano_target
        name = PREVIEW if window.playing else (target[1] if target else "")
        for item in items:
            if name and item.get("player") == name:
                bpm = float(self._clock_state.get("bpm") or 120)
                window.show_event(int(item.get("n") or 0), bpm / 60.0)
                return

    def _piano_key(self, note: int, on: bool) -> None:
        """A key of the roll clicked: the note on the live keyboard (which
        adds its transpose itself)."""
        transpose = int((self._keyboard_state or {}).get("transpose") or 0)
        self.backend.keyboard_note(note - transpose, 100, on)

    def piano_record(self) -> None:
        """● rec in the roll: the keyboard recorded from the next bar (with
        the roll playing, if it has notes), the take laid into the roll
        rather than into the code. Again: it stops."""
        if self.not_as_guest("keyboard recording"):
            return
        window = self.piano_window
        if not (self._keyboard_state or {}).get("recording"):
            self._roll_recording = True
            if window is not None and window.roll.notes and not window.playing:
                window.play()  # heard while playing over it
        self.backend.keyboard_record("toggle", click=self.record_click(),
                                     bars=self.record_bars())  # fmt: skip

    def piano_take(self, take: dict) -> None:
        """A take recorded from the roll: into it. On notes there it lies
        where it was played in the loop (counted from beat 0, as Renardo
        does); into an empty roll it comes as a loop of its own bars."""
        window = self.piano_window
        if window is None or not take.get("notes"):
            self.say("nothing recorded")
            return
        if window.roll.notes:
            offset = (float(take.get("start") or 0.0) - self._piano_head()) % float(
                window.roll.length
            )
            added = window.add_take(take["notes"], offset)
        else:
            take = self._trimmed(take)
            bars = Fraction(take["bars"]) * Fraction(take["beats_per_bar"]).limit_denominator(48)
            added = window.add_take(take["notes"], 0.0, bars)
        self.say(f"piano roll: {added} note{'s' if added != 1 else ''} recorded · Ctrl+Z undoes")

    def piano_keyboard(self, state: dict | None) -> None:
        """A `keyboard` event: the keys held light their rows. With step
        input on, what is played until all keys are up again is one step
        (a key, or a chord) at the frame."""
        window = self.piano_window
        if window is None or state is None:
            return
        transpose = int(state.get("transpose") or 0)
        pressed = [int(n) + transpose for n in state.get("pressed") or ()]
        window.show_pressed(pressed)
        window.show_recording(str(state.get("recording") or "") if self._roll_recording else "")
        played = int(state.get("played") or 0)
        before, self._piano_played = getattr(self, "_piano_played", None), played
        chord = getattr(self, "_piano_chord", [])
        if before is not None and played > before:
            recent = [int(n) for n in state.get("recent") or ()]  # as they sounded
            chord = [*chord, *recent[-min(played - before, len(recent)) :]]
        if chord and not pressed:  # all keys up: the step is complete
            if window.stepping.get():
                window.step_input(chord)
            chord = []
        self._piano_chord = chord

    def _piano_cue(self, on: bool) -> None:
        self.backend.cue([PREVIEW], on)
        self.say(f"piano roll: {'cue' if on else 'main'}")

    _preview_origin = 0.0  # the beat the preview (▶) counts from
    _preview_running = False  # ▶ started it and nothing stopped it since

    def _piano_head(self) -> float:
        """The beat the playhead and ● rec count from: the preview's while ▶
        plays, else the line's player's."""
        window = self.piano_window
        if window is not None and window.playing:
            return self._preview_origin
        return self._piano_origin()

    def _piano_origin(self) -> float:
        """The beat the edited player counts from (a take looped on: its
        start), which the preview, the playhead and ● rec follow too."""
        target = self._piano_target
        return float(self.phases.get(target[1], 0.0)) if target and target[1] else 0.0

    def _piano_play(self, roll: pe.Roll) -> None:
        if self.piano_window is not None and self.piano_window.cued:
            self.backend.cue([PREVIEW], True)
        target = self._piano_target

        def counted(origin: float) -> None:
            self._preview_origin = origin

        if not self._preview_running:  # starting (an edit while it plays keeps its count)
            self._preview_running = True
            if target and target[1] and target[1] in self._states(target[0]):
                origin = self._piano_origin()  # in step with the line's player
                self._preview_origin = origin
                self.backend.phase(PREVIEW, origin)
            else:  # alone: from the next bar, from its beginning, as a DAW plays a clip
                self.backend.phase(PREVIEW, 0.0, next_bar=True, on_done=counted)
        code = (
            f"try:\n    {PREVIEW}\nexcept NameError:\n    {PREVIEW} = Player({PREVIEW!r})\n"
            + self._piano_statement(roll)
        )
        self.backend.execute(code)

    def _piano_stop(self) -> None:
        """■: the preview, and the line's own player if it plays (a take
        looping on, say), stop."""
        self._preview_running = False
        self.backend.execute(f"try:\n    {PREVIEW}.stop()\nexcept NameError:\n    pass")
        target = self._piano_target
        if target and target[1] and target[1] in self._states(target[0]):
            self._sound(target[0], "player_action", player=target[1], action="stop")

    def _piano_closed(self) -> None:
        self.piano_window = None
        self._piano_target = None


def scale_name(source: str) -> str:
    """`Scale.minor` -> "minor"; anything else as it is."""
    source = source.strip()
    return source.split(".", 1)[1] if source.startswith("Scale.") else source
