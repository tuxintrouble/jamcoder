"""Live looping in the app: the looper window (Shift+F11) and its takes of
the audio input, in step (the agent's looper.py). In a take's last bar its
code goes into the editor and runs, so the loop plays from the first beat
after it; then its file is read and its waveform shown.

Shift+F11: opens the window; while it is open: a take starts, the one
waiting is thrown away, the one recording stops at the next bar."""

from __future__ import annotations

import math
import threading

from . import audio_file, capture, recording
from .looper_window import LooperWindow, fx_problem

PLAYER_PREFIX = "l"  # l1, l2, …
LOOP_SETTINGS = {"loop_bars": 4, "loop_channel": 1, "loop_stereo": False, "loop_click": True,
                 "loop_offset": 0, "loop_gain": 0.0, "loop_monitor": False,
                 "loop_fx": ""}  # fmt: skip


class LooperPart:
    """Mixed into `App`."""

    _loop_state: str = ""  # "", armed, recording or last_bar
    looper_window: LooperWindow | None = None
    _loop_take: dict | None = None  # the last take: sample, beats, bar, code, tab, line
    _loop_slot: tuple[int, int] | None = None  # the launcher's place for this take (rec arm)

    # --- the window ---

    def _loop_values(self) -> dict:
        return {key: self.settings.get(key, value) for key, value in LOOP_SETTINGS.items()}

    def show_looper(self) -> LooperWindow | None:
        if self.not_as_guest("looper"):
            return None
        if self.looper_window is None:
            self.looper_window = LooperWindow(
                self.root, self.theme, self._loop_values(), self._loop_input, self.loop_rec,
                self.loop_stop, self.loop_cancel, self._loop_edit, self._looper_closed,
                cue=self._cue_input if self.backend.capabilities.cue else None,
            )  # fmt: skip
            self.keep_on_top("looper")
            self.window_keys(self.looper_window.window)
            self.show_cued()
            self._loop_input(self._loop_values())
            if self._loop_take is not None:
                self.looper_window.show_take(self._loop_take, self._loop_take.get("sound"))
        self.looper_window.window.lift()
        return self.looper_window

    def _looper_closed(self) -> None:
        self.looper_window = None
        self.backend.loop_input(False)

    def _loop_input(self, values: dict) -> None:
        """The window's input settings: kept, and the input switched to them."""
        self._keep_loop_values(values)
        self.backend.loop_input(
            True, channel=int(values["loop_channel"]), stereo=bool(values["loop_stereo"]),
            gain=10 ** (float(values["loop_gain"]) / 20), monitor=bool(values["loop_monitor"]),
            fx=self._loop_fx(values),
        )  # fmt: skip

    def _loop_fx(self, values: dict | None = None) -> str:
        """The looper's effects as code; "" when none or not right."""
        text = str((values or self._loop_values()).get("loop_fx") or "").strip()
        return "" if fx_problem(text) else text

    def _keep_loop_values(self, values: dict) -> None:
        if any(self.settings.get(k) != v for k, v in values.items()):
            self.settings.update(values)
            self._save_settings_soon()

    def show_input_level(self, levels: dict) -> None:
        """The levels' "@input": into the window."""
        if self.looper_window is not None:
            peak, rms = (levels.get("@input") or [0.0, 0.0])[:2]
            self.looper_window.show_level(float(peak), float(rms))

    # --- a take ---

    def toggle_loop_record(self) -> None:
        """Shift+F11: the window first; then start, throw away (waiting) or stop."""
        if self.looper_window is None:
            self.show_looper()
        elif self._loop_state == "armed":
            self.loop_cancel()
        elif self._loop_state == "recording":
            self.loop_stop()
        else:
            self.loop_rec()

    def loop_rec(self, slot: tuple[int, int] | None = None) -> None:
        """Record a take; `slot` (column, row): its player goes to that
        place of the launcher (a free pad pressed in rec arm)."""
        if self.not_as_guest("looper"):
            return
        if self._loop_state:
            self.say("loop: one take at a time")
            return
        self._loop_slot = slot
        how = self.looper_window.values() if self.looper_window else self._loop_values()
        self._keep_loop_values(how)
        self.backend.loop_record(
            "start", bars=int(how["loop_bars"]), channel=int(how["loop_channel"]),
            stereo=bool(how["loop_stereo"]), click=bool(how["loop_click"]),
            offset=float(how["loop_offset"]),
        )  # fmt: skip
        self._loop_show("armed", "count-in" if how["loop_click"] else "waiting for the bar")

    def loop_stop(self) -> None:
        self.backend.loop_record("stop")

    def loop_cancel(self) -> None:
        self.backend.loop_record("cancel")

    def _loop_show(self, state: str, text: str) -> None:
        self._loop_state = state if state in ("armed", "recording", "last_bar") else ""
        if self.looper_window is not None:
            self.looper_window.show_state(self._loop_state, text)
        self.say(f"loop: {text}")

    def loop_event(self, payload: dict) -> None:
        """A `loop_record` event: how the take goes."""
        state = str(payload.get("state") or "")
        sample = str(payload.get("sample") or "")
        bar = float(payload.get("bar") or 4)
        if state == "armed":
            start = float(payload.get("start") or 0)
            self._loop_show(state, f"{sample} from bar {math.floor(start / bar) + 1}")
        elif state == "recording":
            self._loop_show(state, f"recording {sample}")
        elif state == "last_bar":
            beats, end = float(payload.get("beats") or 4), float(payload.get("end") or 0)
            self._loop_show(state, f"{sample}: {beats / bar:g} bars, plays next")
            late = bool(payload.get("late"))
            self._loop_play(sample, beats, end, bar, str(payload.get("path") or ""), late)
        elif state == "done":
            self._loop_show("", f"{sample} saved")
            self._loop_read()
        elif state == "failed":
            self._loop_slot = None
            self._loop_show("", str(payload.get("message") or "failed"))
        elif state == "cancelled":
            self._loop_slot = None
            self._loop_show("", f"{sample} cancelled")

    def _loop_play(self, sample: str, beats: float, end: float, bar: float, path: str,
                   late: bool = False) -> None:  # fmt: skip
        """The take's player after the cursor's block, run now: it starts at
        the next bar. Recorded into a pad's place: at the launch tab's end, marked so."""
        slot, self._loop_slot = self._loop_slot, None
        tab = self.launch_tab if slot is not None else self.tab
        if tab is None or tab.plain:
            self.say(f"loop: {sample} · no tab for its code")
            return
        used = {p.name for p in tab.players} | set(self.player_states)
        name = recording.free_player(used, PLAYER_PREFIX)
        tempo = float((getattr(self, "_clock_state", None) or {}).get("bpm") or 0) or None
        code = recording.loop_code(name, sample, beats, end, bar, tempo, steps_only=late,
                                   fx=self._loop_fx())  # fmt: skip
        if slot is not None:
            code = f"# [@{slot[0]},{slot[1]}]\n{code}"
            tab.text.mark_set("insert", "end-1c")
        self._insert_statement(tab, code)
        self._loop_take = {"sample": sample, "beats": beats, "bar": bar, "code": code,
                           "tab": tab, "player": name, "path": path}  # fmt: skip
        if self.looper_window is not None:
            self.looper_window.show_take(self._loop_take)
        self.say(f"loop: {name} plays {sample}")

    def _loop_read(self) -> None:
        """The take's file, written: its waveform into the window."""
        take = self._loop_take
        if take is None or not take.get("path"):
            return

        def read() -> None:
            try:
                sound = audio_file.read(take["path"], capture.ffmpeg())
            except audio_file.SoundError as exc:
                self.post("call", {"fn": self.log, "arg": f"caw: looper: {exc}\n"})
                return
            self.post("call", {"fn": self._loop_read_done, "arg": (take, sound)})

        threading.Thread(target=read, name="ide-loop-read", daemon=True).start()

    def _loop_read_done(self, found: tuple) -> None:
        take, sound = found
        take["sound"] = sound
        if self.looper_window is not None and take is self._loop_take:
            self.looper_window.show_take(take, sound)

    def _loop_edit(self) -> None:
        """*edit*: the sample editor on the take's line."""
        take = self._loop_take
        if take is None or take["tab"] not in self.tabs:
            return
        tab = take["tab"]
        self.notebook.select(tab)
        self.root.update_idletasks()
        lines = tab.get_text().split("\n")
        start = f"{take['player']} >>"
        line = next((n for n, s in enumerate(lines, 1) if s.lstrip().startswith(start)), None)
        if line is None:
            self.say(f"loop: no line of {take['player']}")
            return
        tab.text.mark_set("insert", f"{line}.0")
        self.open_sample_editor()
