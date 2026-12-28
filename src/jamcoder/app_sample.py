"""The sample editor in the app (Shift+F8): opened on a `loop(…)` line, it
shows the file Renardo plays for it; elsewhere it asks for a file. *apply*
writes the cut into that line (a running player hears it at once: its
statement runs again) or, for a file opened, into a new player."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import audio_file, capture, dialogs, recording
from . import sample_edit as se
from .blocks import Block, find_block
from .sample_window import SampleWindow

SOUNDS_KEPT = 32
PLAYER_PREFIX = "s"  # a new player for a file: s1, s2, …
SOUND_TYPES = [("sounds", "*.wav *.aif *.aiff *.flac *.mp3 *.ogg"), ("all", "*")]


class SampleEditorPart:
    """Mixed into `App`."""

    sample_window: SampleWindow | None = None
    _sounds: dict = {}  # noqa: RUF012 - path -> Sound or None: the same files for every window
    # (tab, player or "", line, path, name): where *apply* writes, which file
    _sample_target: tuple | None = None

    def open_sample_editor(self) -> None:
        if self.not_as_guest("sample editor"):
            return
        tab = self.tab
        call = se.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        if call is None:
            self.open_sample_file()
            return
        self.say(f"sample editor: {call.name} …")
        self.backend.find_sample(call.name, lambda path: self._sample_found(tab, call, path))

    def sound_of(self, path: str, on_done: Callable) -> None:
        """The outline of a file for a card, read once, not in this thread."""
        if path in self._sounds:
            on_done(self._sounds[path])
            return

        def got(sound) -> None:
            while len(self._sounds) >= SOUNDS_KEPT:
                self._sounds.pop(next(iter(self._sounds)))
            self._sounds[path] = sound
            on_done(sound)

        def read() -> None:
            try:
                sound = audio_file.read(path, capture.ffmpeg())
            except (audio_file.SoundError, OSError):
                sound = None  # a guest has the host's path, not the file
            self.post("call", {"fn": got, "arg": sound})

        threading.Thread(target=read, name="ide-sound-read", daemon=True).start()

    def open_sample_file(self) -> None:
        """A sound file from disk; *apply* makes a new player of it."""
        if self.not_as_guest("sample editor"):
            return
        start = self.backend.sample_pack() or str(Path.home())
        parent = self.sample_window.window if self.sample_window else self.root
        path = dialogs.open_file(parent, start, SOUND_TYPES, "Open a sound")
        if path:
            self.open_sample_path(path)

    def open_sample_path(self, path: str) -> None:
        if self.not_as_guest("sample editor"):
            return
        name = se.name_for(path, [self.backend.sample_pack()])
        self._sample_found(self.tab, None, path, name)

    def _sample_found(self, tab, call: se.LoopCall | None, path: str, name: str = "") -> None:
        if not path:
            self.say(
                f"sample editor: no file for {call.name!r}" if call else "sample editor: no file"
            )
            return

        def read() -> None:  # a long file takes a moment: not in the GUI thread
            try:
                sound = audio_file.read(path, capture.ffmpeg())
            except audio_file.SoundError as exc:
                self.post("call", {"fn": self.say, "arg": f"sample editor: {exc}"})
                return
            self.post("call", {"fn": self._sample_read, "arg": (tab, call, path, name, sound)})

        threading.Thread(target=read, name="ide-sample-read", daemon=True).start()

    def _sample_read(self, found: tuple) -> None:
        tab, call, path, name, sound = found
        if tab is not None and tab not in self.tabs:
            return
        bpm = self._sample_bpm()
        cut = se.cut_of(call, sound.seconds, bpm)
        name = call.name if call is not None else name
        player = call.player if call is not None else ""
        self._sample_target = (tab, player, call.line if call else 0, path, name)
        if self.sample_window is None:
            self.sample_window = SampleWindow(
                self.root, self.theme, self._sample_apply, self._sample_play, self._sample_loop,
                self._sample_stop, self.open_sample_file, self._sample_closed, self._sample_save,
            )  # fmt: skip
            self.keep_on_top("sample")
            self.window_keys(self.sample_window.window)
        stretch = call is not None and call.synth == "stretch"
        self.sample_window.show(name, sound, cut, player, stretch=stretch)
        self.sample_window.window.lift()
        self.say(f"sample editor: {player or 'new player'} · {name}")

    def _sample_bpm(self) -> float:
        return float((getattr(self, "_clock_state", None) or {}).get("bpm") or 120.0)

    def _sample_call(self) -> tuple | None:
        """(tab, the statement) *apply* writes into: where it was, else
        wherever that player's loop line went; None if it has none."""
        if self._sample_target is None:
            return None
        tab, player, line, *_ = self._sample_target
        if not player or tab not in self.tabs:
            return None
        text = tab.get_text()
        call = se.find(text, line)
        if call is None or call.player != player:
            lines = text.split("\n")
            starts = [n for n, s in enumerate(lines, 1) if s.lstrip().startswith(f"{player} >>")]
            call = next((c for n in starts if (c := se.find(text, n)) and c.player == player), None)
        return (tab, call) if call is not None else None

    def _sample_apply(self, cut: se.Cut) -> None:
        """*apply*: the cut into its player's line (run again if it plays),
        or a new player below the cursor's block (run)."""
        found = self._sample_call()
        tab, player, _, path, name = self._sample_target
        if found is None:
            tab = self.tab
            if tab is None or tab.plain:
                self.say("sample editor: no tab for its player")
                return
            used = {p.name for p in tab.players} | set(self.player_states)
            player = recording.free_player(used, PLAYER_PREFIX)
            synth = "stretch" if self.sample_window.stretch.get() else "loop"
            line = self._insert_statement(tab, se.statement(player, name, cut, synth))
            self._sample_target = (tab, player, line, path, name)
            self.sample_window.show_target(player)
            self.say(f"sample editor: {player} plays {name}")
            return
        tab, call = found
        synth = "stretch" if self.sample_window.stretch.get() else "loop"
        first, last, new = se.write(tab.get_text(), call, cut, name, synth)
        tab._replace(f"{first}.0", f"{last}.end", new)
        tab.lint_now()
        self._sample_target = (tab, call.player, first, path, name)
        if call.player in self.player_states:  # it plays: it hears the cut at once
            end = first + new.count("\n")
            self._run_block(tab, Block(first, end, new), flash=False)
        self.say(f"{call.player}: " + ", ".join(f"{k}={v}" for k, v in se.args_of(cut).items()))

    def _insert_statement(self, tab, code: str, run: bool = True) -> int:
        """`code` below the cursor's block (or on its empty line), run (unless
        `run` is False); its line."""
        text = tab.text
        block = find_block(tab.get_text(), tab.cursor_line)
        if block is not None:
            text.mark_set("insert", f"{block.last_line}.end")
            text.insert("insert", "\n\n" + code)
        elif text.get("insert linestart", "insert lineend").strip():
            text.mark_set("insert", "insert lineend")
            text.insert("insert", "\n" + code)
        else:
            text.mark_set("insert", "insert linestart")
            text.insert("insert", code)
        text.see("insert")
        tab.lint_now()
        line = int(text.index("insert").split(".")[0])
        found = find_block(tab.get_text(), line) if run else None
        if found is not None:
            self._run_block(tab, found)
        return line

    _sample_job: str | None = None  # the next step of ▶

    def _sample_loop(self, cut: se.Cut) -> None:
        """▶: the cut's steps one after another, round and round until ■ (a
        step a timer away, so a preview may wobble a few ms; the player won't)."""
        self._sample_stop()
        steps = [(*step, back) for step, back in zip(se.steps_of(cut), cut.backs, strict=True)]
        if not steps or self._sample_target is None:
            return
        beat_seconds = 60.0 / self._sample_bpm()
        self._sample_step(steps, 0, time.monotonic(), beat_seconds, cut.start)

    def _sample_step(self, steps: list, k: int, t0: float, beat_seconds: float,
                     start: float) -> None:  # fmt: skip
        """Step `k` of ▶; a round's playhead sweeps the cut from `start` once
        its first step is heard (the agent says when: Renardo's latency, and
        the way there)."""
        self._sample_job = None
        window = self.sample_window
        if window is None or self._sample_target is None:
            return
        index = k % len(steps)
        whole = [(start, sum(beats for _, beats, _ in steps))]
        passed = sum(beats for _, beats, _ in steps[:index]) * beat_seconds  # into the round

        def heard(at: float) -> None:
            if window is self.sample_window and self._sample_job is not None:
                window.show_playhead(whole, beat_seconds, at - time.time() - passed)

        beat, beats, back = steps[index]
        if beat is not None:
            path, stretch = self._sample_target[3], window.stretch.get()
            first = index == 0 or all(b is None for b, _, _ in steps[:index])
            self.backend.play_file(path, pos=beat, sus=beats, tempo=window.cut.tempo,
                                   stretch=stretch, on_start=heard if first else None,
                                   back=back)  # fmt: skip
        t0 += beats * beat_seconds
        wait = max(1, round((t0 - time.monotonic()) * 1000))
        self._sample_job = self.root.after(wait, self._sample_step, steps, k + 1, t0,
                                           beat_seconds, start)  # fmt: skip

    def _sample_stop(self) -> None:
        if self._sample_job is not None:
            self.root.after_cancel(self._sample_job)
            self._sample_job = None
        self.backend.stop_preview()

    def _sample_play(self, pos: float, beats: float, where: float | None = None,
                     back: bool = False) -> None:  # fmt: skip
        """One slice (from beat `pos` of the file, `back`: backwards); the
        playhead shows it at `where` (the step it plays at), once it is heard."""
        if self._sample_target is None or self.sample_window is None:
            return
        self._sample_stop()
        window = self.sample_window
        here = pos if where is None else where

        def heard(at: float) -> None:
            if window is self.sample_window:
                window.show_playhead([(here, beats)], 60.0 / self._sample_bpm(), at - time.time())

        cut = self.sample_window.cut
        tempo = cut.tempo if cut is not None else 0.0
        self.backend.play_file(self._sample_target[3], pos=pos, sus=beats, tempo=tempo,
                               on_start=heard, back=back)  # fmt: skip

    def _sample_save(self, cut: se.Cut) -> None:
        """save…: the cut as it plays into a WAV file; the window then shows
        that file, and *apply* puts it into the player."""
        if self._sample_target is None:
            return
        source = Path(self._sample_target[3])
        pack = self.backend.sample_pack()
        folder = source.parent if os.access(source.parent, os.W_OK) else Path(pack or Path.home())
        path = dialogs.save_file(
            self.sample_window.window,
            str(folder),
            f"{source.stem}_{'trim' if cut.slices <= 1 else 'cut'}.wav",
            [("WAV", "*.wav")],
            extension=".wav",
            title="Save the cut",
        )  # fmt: skip, the desktop's own dialog, as everywhere
        if path:
            self.save_sample_cut(cut, path)

    def save_sample_cut(self, cut: se.Cut, path: str) -> None:
        source, ffmpeg = self._sample_target[3], capture.ffmpeg()

        def save() -> None:  # a long file takes a moment: not in the GUI thread
            try:
                sound = audio_file.pcm(source, ffmpeg)
                audio_file.write_wav(path, sound, audio_file.render(sound, se.seconds_of(cut)))
                saved = audio_file.read(path, ffmpeg)
            except (audio_file.SoundError, OSError) as exc:
                self.post("call", {"fn": self.say, "arg": f"sample editor: not saved: {exc}"})
                return
            self.post("call", {"fn": self._sample_saved, "arg": (path, saved, cut.tempo)})

        threading.Thread(target=save, name="ide-sample-save", daemon=True).start()

    def _sample_saved(self, found: tuple) -> None:
        path, sound, tempo = found
        if self.sample_window is None or self._sample_target is None:
            return
        tab, player, line, _, _ = self._sample_target
        name = se.name_for(path, [self.backend.sample_pack()])
        self._sample_target = (tab, player, line, path, name)
        beats = sound.seconds * tempo / 60.0
        self.sample_window.show(name, sound, se.Cut(beats, tempo, 0.0, beats), player,
                                dirty=bool(player))  # fmt: skip
        self.say(f"sample editor: saved {name}" + (" · apply puts it in" if player else ""))

    def _sample_closed(self) -> None:
        self.sample_window = None
        self._sample_target = None
