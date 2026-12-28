"""Trying other synths on a player line, heard on the player itself.

Code > Try synths (Ctrl+Alt+H) opens the sound picker: moving through it plays
each synth or preset on the line's player at once, the text stays as it is;
Enter writes the one chosen into this line or into every line of the player,
Esc plays the line as it was again (or stops the player if it was not playing).

The quick way: Alt+Up/Down with the cursor on the synth's name puts the next
synth of the same role into the line and plays it; Enter keeps it, Esc brings
the old line back. Moving on keeps it too (it is in the text, Ctrl+Z takes it
out)."""

from __future__ import annotations

from dataclasses import dataclass

from . import audition, sounds
from .blocks import Block
from .sound_picker import SoundPicker, Value

HEAR_DELAY_MS = 150  # moving fast through the list plays only where it rests


@dataclass
class Trial:
    tab: object
    player: str
    first: int  # the statement's first line
    original: str  # the statement as it was
    was_running: bool
    played: bool = False
    lines: int = 1  # how many lines the statement has now (the quick way)
    now: str = ""  # the statement as the quick way last wrote it


class AuditionPart:
    """Mixed into `App`."""

    _trial: Trial | None = None  # the sound picker's
    _quick: Trial | None = None  # Alt+Up/Down's
    _hear_job: str | None = None
    sound_picker: SoundPicker | None = None

    # --- shared --------------------------------------------------------------------

    def _statement(self, tab, first: int, lines: int) -> str:
        return "\n".join(tab.get_text().split("\n")[first - 1 : first - 1 + lines])

    def _same_statement(self, trial: Trial) -> bool:
        """The player's statement is still where and what the trial took it
        to be: nobody typed into it, no line came above it."""
        if trial.tab not in self.tabs:
            return False
        call = sounds.find(trial.tab.get_text(), trial.first)
        return call is not None and call.player == trial.player and call.line == trial.first

    def _trial_at(self, tab, line: int) -> Trial | None:
        call = sounds.find(tab.get_text(), line) if tab is not None else None
        if call is None:
            return None
        text = "\n".join(tab.get_text().split("\n")[call.line - 1 : call.end_line])
        running = call.player in self._states(tab)
        return Trial(tab, call.player, call.line, text, running, lines=text.count("\n") + 1)

    def _unheard(self, synth: str, names: list[str]) -> list[str]:
        language = self.backend.language
        return (
            list(language.unheard_names(synth, names)) if hasattr(language, "unheard_names") else []
        )

    def _variant(self, trial: Trial, synth: str, preset: str | None) -> str | None:
        """The statement as it was, with `synth` (and the preset)."""
        sound = getattr(self.backend.language, "presets", {}).get(synth, {}).get(preset or "", None)
        found = audition.candidate(trial.original, 1, synth, sound, self._unheard)
        return found[2] if found else None

    def _play_variant(self, trial: Trial, code: str) -> None:
        tab = trial.tab
        ids = tab.slider_ids(trial.first, trial.first + trial.original.count("\n"))
        language = self.backend.language
        if ids:
            code = language.with_slider_ids(code, ids)
        self.backend.execute(code, trial.first)
        trial.played = True

    def _restore(self, trial: Trial) -> None:
        """The player as before: the old line again, or stopped (also when
        its tab has been closed meanwhile)."""
        if not trial.played:
            return
        if trial.was_running and trial.tab not in self.tabs:
            self.backend.execute(trial.original, trial.first)
        elif trial.was_running:
            self._play_variant(trial, trial.original)
        else:
            self.backend.execute(f"try:\n    {trial.player}.stop()\nexcept NameError:\n    pass")

    def _synths(self) -> tuple[list[str], dict]:
        language = self.backend.language
        return self.backend.live_synths(), getattr(language, "synth_info", {}) or {}

    # --- the sound picker ----------------------------------------------------------

    def try_synths(self) -> None:
        if self.not_as_guest("try synths"):
            return
        tab = self.tab
        trial = self._trial_at(tab, tab.cursor_line) if tab is not None else None
        if trial is None:
            self.say("put the cursor on a player line")
            return
        current = sounds.find(tab.get_text(), trial.first).synth
        if not audition.instrument(current):
            self.say(f"{trial.player} plays samples ({current}) · try synths: synth lines only")
            return
        self._quick_done()
        if self.sound_picker is not None:
            self.sound_picker.cancel()
        synths, infos = self._synths()
        if current not in synths:
            synths = [current, *synths]
        presets = getattr(self.backend.language, "presets", {}) or {}
        lines = audition.player_lines(tab.get_text(), trial.player)
        self._trial = trial
        self.sound_picker = SoundPicker(
            self.root, self.theme, f"Sound for {trial.player}",
            lambda query, open_: audition.rows(synths, infos, presets, current, query, open_),
            self._picker_hear, self._picker_keep, self._picker_cancel,
            lambda value: self._variant(trial, *value) or "",
            lines=max(1, len(lines)), player=trial.player,
        )  # fmt: skip
        self.window_keys(self.sound_picker.window)  # Ctrl+. stops what it plays too

    def _picker_hear(self, value: Value) -> None:
        if self._hear_job is not None:
            self.root.after_cancel(self._hear_job)
        self._hear_job = self.root.after(HEAR_DELAY_MS, lambda: self._picker_play(value))

    def _picker_play(self, value: Value) -> None:
        self._hear_job = None
        trial = self._trial
        if trial is None:
            return
        if trial.tab not in self.tabs:  # closed meanwhile: the player as before
            if self.sound_picker is not None:
                self.sound_picker.cancel()
            return
        code = self._variant(trial, *value)
        if code is not None:
            self._play_variant(trial, code)
            self.say(f"{trial.player}: {value[0]}{':' + value[1] if value[1] else ''}")

    def _picker_end(self) -> Trial | None:
        if self._hear_job is not None:
            self.root.after_cancel(self._hear_job)
            self._hear_job = None
        trial, self._trial, self.sound_picker = self._trial, None, None
        return trial

    def _picker_cancel(self) -> None:
        trial = self._picker_end()
        if trial is None:
            return
        self._restore(trial)
        self.say(f"{trial.player}: sound as before")
        if trial.tab in self.tabs:
            trial.tab.text.focus_set()

    def _picker_keep(self, value: Value, all_lines: bool) -> None:
        """The sound into this line or into every line of the player (one
        undo step); the player plays what the text says."""
        trial = self._picker_end()
        if trial is None:
            return
        if not self._same_statement(trial):
            self._restore(trial)
            self.say(f"{trial.player}: the line has moved or changed · nothing kept")
            return
        tab, (synth, preset) = trial.tab, value
        sound = getattr(self.backend.language, "presets", {}).get(synth, {}).get(preset or "", None)
        text = tab.get_text()
        targets = audition.player_lines(text, trial.player) if all_lines else [trial.first]
        changed = 0
        for line in sorted(targets, reverse=True):  # from the bottom: lines above stay put
            found = audition.candidate(tab.get_text(), line, synth, sound, self._unheard)
            if found is None:
                continue
            first, last, new = found
            tab._replace(f"{first}.0", f"{last}.end", new, merge=changed > 0)
            changed += 1
        tab.lint_now()
        name = f"{synth}{':' + preset if preset else ''}"
        call = sounds.find(tab.get_text(), trial.first)
        if call is not None and (trial.played or trial.was_running):
            block = "\n".join(tab.get_text().split("\n")[call.line - 1 : call.end_line])
            self._run_block(tab, Block(call.line, call.end_line, block), flash=False)
        where = f"{changed} lines" if all_lines else "this line"
        self.say(f"{trial.player}: {name} ({where})")
        tab.text.focus_set()

    def trials_gone(self, tab) -> None:
        """`tab` is closed: a picker trying synths on it ends as Esc would."""
        trial = self._trial
        if trial is not None and trial.tab is tab and self.sound_picker is not None:
            self.sound_picker.cancel()
        if self._quick is not None and self._quick.tab is tab:
            self._quick = None

    # --- the quick way: Alt+Up/Down on the synth's name ----------------------------

    def step_synth(self, tab, line: int, direction: int) -> bool:
        """The next synth of the same role in the line, heard at once. False
        if the line has no player."""
        if self._guest(tab):
            return False
        quick = self._quick
        if quick is not None and (
            quick.tab is not tab
            or not self._in_quick(quick, line)
            or not self._quick_untouched(quick)
        ):
            self._quick_done()
            quick = None
        if quick is None:
            quick = self._trial_at(tab, line)
            if quick is None:
                return False
            self._quick = quick
        call = sounds.find(tab.get_text(), quick.first)
        if call is None:
            self._quick = None
            return False
        if not audition.instrument(call.synth):
            self._quick = None
            self.say(f"{quick.player} plays samples ({call.synth}) · try synths: synth lines only")
            return True
        synths, infos = self._synths()
        synth = audition.next_synth(synths, infos, call.synth, direction)
        if synth is None:
            return True
        new = self._variant(quick, synth, None)
        if new is None:
            return True
        self._put_quick(quick, new)
        self.say(f"{quick.player}: {synth} · Enter keep · Esc back")
        return True

    def _in_quick(self, quick: Trial, line: int) -> bool:
        return quick.first <= line < quick.first + quick.lines

    def _quick_untouched(self, quick: Trial) -> bool:
        """The statement is as Alt+Up/Down left it: typing into it since
        keeps what is there, Enter and Esc are the editor's again."""
        return quick.tab in self.tabs and (
            self._statement(quick.tab, quick.first, quick.lines) == quick.now
        )

    def _put_quick(self, quick: Trial, new: str) -> None:
        """`new` in the place of the statement, the cursor on the synth's
        name, the player playing it."""
        tab = quick.tab
        last = quick.first + quick.lines - 1
        tab._replace(f"{quick.first}.0", f"{last}.end", new, merge=quick.played)
        quick.lines = new.count("\n") + 1
        quick.now = new
        span = audition.synth_span(new.split("\n")[0])
        if span is not None:
            tab.text.mark_set("insert", f"{quick.first}.{span[0]}")
        tab.lint_now()
        self._run_block(tab, Block(quick.first, quick.first + quick.lines - 1, new), flash=False)
        quick.played = True

    def _quick_done(self) -> None:
        """Keep what Alt+Up/Down put there."""
        self._quick = None

    def sound_trial_key(self, tab, key: str) -> bool:
        """Enter or Escape in the editor while Alt+Up/Down tries synths:
        keep, or the line as it was. False when nothing is being tried there."""
        quick = self._quick
        if (
            quick is None
            or quick.tab is not tab
            or not self._in_quick(quick, tab.cursor_line)
            or not self._quick_untouched(quick)
        ):
            self._quick = None
            return False
        self._quick = None
        if key == "Return":
            self.say(f"{quick.player}: kept")
            return True
        last = quick.first + quick.lines - 1
        tab._replace(f"{quick.first}.0", f"{last}.end", quick.original, merge=True)
        tab.lint_now()
        if quick.was_running:
            block = Block(quick.first, quick.first + quick.original.count("\n"), quick.original)
            self._run_block(tab, block, flash=False)
        else:
            self.backend.execute(f"try:\n    {quick.player}.stop()\nexcept NameError:\n    pass")
        self.say(f"{quick.player}: sound as before")
        return True
