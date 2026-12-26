"""The keyboard's arpeggiator in the app: its row in the keyboard, Alt+F9 to
switch it on and off, "→ code" (Alt+Shift+F9) to put the arpeggio held
into the editor as a player, and knobs that move its step and gate.

The arpeggiator itself runs in the agent (controllers/arpeggio.py), so it
plays from a MIDI keyboard as from the window. Its settings are kept for
the next start; on goes off with each start."""

from __future__ import annotations

from . import arp_code, note_complete, recording
from . import piano_edit as pe

PLAYER_PREFIX = "a"  # a1, a2, …
CHORD_PREFIX = "k"  # a chord taken from the keyboard: as a take, k1, k2, …
AGENT_KEYS = ("on", "pattern", "rate", "octaves", "gate", "swing", "velocity", "latch")


class ArpPart:
    """Mixed into `App`."""

    _arp_was_on: bool = False

    def arp_prefs(self) -> dict:
        return dict(self.settings.get("arp") or {})

    def arp_changed(self, settings: dict) -> None:
        """The keyboard's arp row changed: to the runtime, and kept."""
        self.settings["arp"] = {k: v for k, v in settings.items() if k != "on"}
        self._save_settings_soon()
        on = bool(settings.get("on"))
        sources = None
        if on and not self._arp_was_on:  # the knobs it had, again
            sources = dict(self.settings.get("arp_sources") or {}) or None
        self._arp_was_on = on
        self.backend.keyboard_arp({k: settings[k] for k in AGENT_KEYS if k in settings}, sources)

    def arp_restore(self) -> None:
        """The keyboard opens: an arpeggiator that is off gets the settings
        kept from last time (one that plays keeps its own)."""
        if ((self._keyboard_state or {}).get("arp") or {}).get("on"):
            return
        prefs = {k: v for k, v in self.arp_prefs().items() if k in AGENT_KEYS and k != "on"}
        if prefs:
            self.backend.keyboard_arp(prefs)

    def toggle_arp(self) -> None:
        """Alt+F9: the arpeggiator on or off, with the keyboard window or
        without (it plays from the MIDI keyboard all the same)."""
        if self.not_as_guest("arpeggiator"):
            return
        if not self.backend.capabilities.keyboard:
            self.say(f"{self.backend.name}: no keyboard")
            return
        window = self.keyboard_window
        if window is not None:
            window.toggle_arp()
            on = window.arp_on.get()
        else:
            on = not bool(((self._keyboard_state or {}).get("arp") or {}).get("on"))
            self.arp_changed({**self.arp_prefs(), "on": on})
        self.say("arpeggio on" if on else "arpeggio off")

    def arp_learn(self, key: str, on: bool) -> None:
        """A knob for the step ("rate") or the gate, or none."""
        if self.not_as_guest("MIDI learn"):
            return
        name = "step" if key == "rate" else key
        sources = self.settings.setdefault("arp_sources", {})
        if not on:
            sources.pop(key, None)
            self._save_settings_soon()
            self.backend.keyboard_arp(None, {key: ""})
            self.say(f"arpeggio {name}: no knob")
            return
        if not self.backend.capabilities.controller:
            self.say("no controller")
            return
        self.say(f"move a knob for the arpeggio's {name} (Esc cancels)")
        self._learning = "arp"

        def learned(found: dict | None) -> None:
            if self._learning == "arp":
                self._learning = None
            if found is None:
                self.say("no control moved")
                return
            code = found.get("control") or f"jcmidi.cc({found.get('number')})"
            sources[key] = code
            self._save_settings_soon()
            self.backend.keyboard_arp(None, {key: code})
            self.say(f"arpeggio {name}: {code}")

        self.backend.controller_learn(learned, self._controller_name or None)

    def arp_to_code(self) -> None:
        """The arpeggio held now as a player after the cursor's block. With
        "take over" it runs at once and plays on from its first beat, where
        the arpeggio stops; with "only insert" it waits for Ctrl+Enter."""
        tab = self.tab
        state = self._keyboard_state or {}
        arp = state.get("arp") or {}
        if tab is None or tab.plain:
            self.say("arpeggio: no tab for its code")
            return
        used = {p.name for p in tab.players} | set(self.player_states)
        name = recording.free_player(used, PLAYER_PREFIX)
        window = self.keyboard_window
        synth = state.get("synth") or (window.synth.get() if window is not None else "pluck")
        fx = self.keyboard_effects(synth)
        code = recording.with_fx(arp_code.player_code(arp, name, synth), fx)
        if not code:
            self.say("arpeggio: hold some keys first")
            return
        take_over = self.arp_prefs().get("to_code", "take over") == "take over"
        self._insert_statement(tab, code, run=take_over)
        if not take_over:
            self.say(f"{name}: Ctrl+Enter plays it")
            return

        def handed(answer: dict) -> None:
            if answer.get("beat") is None:
                self.say(f"{name} plays; the arpeggio did not stop")
            else:
                self.say(f"{name} plays the arpeggio from beat {answer['beat']:g}")

        self.backend.keyboard_arp(None, None, name, handed)

    def chord_to_code(self) -> None:
        """The keys held now as a chord in the code: in the note list at the
        cursor (in the line's scale, root and octave), else as a new player
        below the cursor's block (in the clock's), with the live effects."""
        tab = self.tab
        state = self._keyboard_state or {}
        transpose = int(state.get("transpose") or 0)
        notes = sorted({int(n) + transpose for n in state.get("pressed") or ()})
        if not notes:
            self.say("chord: hold some keys first")
            return
        if tab is None or tab.plain:
            self.say("chord: no tab for its code")
            return
        text, line = tab.text, tab.cursor_line
        before = text.get(f"{max(1, line - 20)}.0", "insert")
        after = note_complete.statement_after(text.get("insert", f"{line + 20}.0 lineend"))
        found = note_complete.context(before, after)
        steps, root, octave = self.note_scale(found.scale if found else None)
        if found is not None:
            root = found.root if found.root is not None else root
            octave = found.octave if found.octave is not None else octave
        degrees = [pe.degree_of_midi(n, steps, root, octave) for n in notes]
        chord = pe.chord_text(degrees)
        if found is not None:
            tab._replace("insert", "insert", chord_insert(before, chord, after))
            tab.text.focus_set()
            self.say(f"chord {chord}")
            return
        used = {p.name for p in tab.players} | set(self.player_states)
        name = recording.free_player(used, CHORD_PREFIX)
        window = self.keyboard_window
        synth = state.get("synth") or (window.synth.get() if window is not None else "pluck")
        head = f"{name} >> {recording.synth_code(synth)}([{chord}], dur=4)"
        code = recording.with_fx(head, self.keyboard_effects(synth))
        self._insert_statement(tab, code, run=False)
        self.say(f"{name}: the chord {chord}; Ctrl+Enter plays it")

    def arp_take_code(self, take: dict, name: str, synth: str, grid: float) -> str:
        """A recording with the arpeggio: its notes, or short."""
        arp = take.get("arp") or {}
        if self.arp_prefs().get("record") == "short":
            return arp_code.compact_code(take, name, synth)
        return recording.to_code(take, name, synth, float(arp.get("rate") or grid))


def chord_insert(before: str, chord: str, after: str = "") -> str:
    """What goes in at the cursor of a note list: `(0, 2, 4)`; inside an open
    `(` its notes alone; a comma before it after a note, after it before one."""
    depth, opener = 0, ""
    for char in reversed(before):
        if char in ")]":
            depth += 1
        elif char in "([":
            if not depth:
                opener = char
                break
            depth -= 1
    if opener == "(" and chord.startswith("("):
        chord = chord[1:-1]
    last = before.rstrip()[-1:]
    chord = chord if last in ("[", "(", ",", "") else f", {chord}"
    following = after.lstrip(" ")[:1]
    return f"{chord}, " if following and (following.isdigit() or following in "(-.") else chord
