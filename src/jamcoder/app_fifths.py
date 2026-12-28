"""The circle of fifths in the app (Tools > Circle of fifths): a window of its
own (fifths_window), fed with Renardo's key from the clock; *apply* sets
Scale.default and Root.default at the next bar, or `scale=`/`root=` in the
player line at the cursor."""

from __future__ import annotations

from . import fifths, piano
from . import piano_edit as pe
from .blocks import Block
from .fifths_window import FifthsWindow
from .keys import breaking


class FifthsPart:
    """Mixed into `App`."""

    fifths_window: FifthsWindow | None = None

    def open_fifths(self) -> None:
        if self._raised(self.fifths_window):
            return
        live = self.backend.capabilities.keyboard and not self._guest()
        self.fifths_window = window = FifthsWindow(
            self.root,
            self.theme,
            self._fifths_closed,
            self._fifths_apply,
            play=(lambda note, velocity, on: self.backend.keyboard_note(note, velocity, on))
            if live
            else None,
            insert=self._fifths_insert,
            scales=getattr(self.backend.language, "scales", None),
            prefs=dict(self.settings.get("fifths") or {}),
            set_prefs=self._fifths_prefs,
        )
        self.keep_on_top("fifths")
        for sequence, command in self._panel_keys():  # Ctrl+. and the F-keys here too
            window.window.bind(sequence, breaking(command))
        window.show_scale(self._clock_state)

        def got(scales: dict) -> None:
            if self.fifths_window is window and scales:
                window.set_scales(scales)

        self.backend.fetch("scales", got)
        if not live:
            window.say(f"{self.backend.name}: nothing to hear the keys on")

    def _fifths_closed(self) -> None:
        self.fifths_window = None

    def _fifths_prefs(self, prefs: dict) -> None:
        self.settings["fifths"] = prefs
        self._save_settings()

    def _fifths_steps(self, name: str) -> list:
        known = getattr(self.backend.language, "scales", {}) or {}
        if self.fifths_window is not None:
            known = {**known, **self.fifths_window.scales}
        return list(known.get(name) or piano.MAJOR)

    def _fifths_apply(self, scale: str, root: float, target: str, keep_notes: bool) -> None:
        window = self.fifths_window
        state = self._clock_state
        before = state.get("scale_steps") or list(piano.MAJOR)
        warning = fifths.shape_warning(before, self._fifths_steps(scale))
        steps = self._fifths_steps(scale)
        key = f"{fifths.name(root, steps)} {scale}"
        if target == "all":
            self.backend.execute(fifths.global_code(scale, root, steps), quantize="bar")
            text = f"all players: {key} at the next bar"
        else:
            text = self._fifths_line(scale, root, keep_notes)
            if text is None:
                return
        text += f" · ⚠ {warning}" if warning else ""
        if window is not None:
            window.say(text)
        self.say(text, error=bool(warning))

    def _fifths_line(self, scale: str, root: float, keep_notes: bool) -> str | None:
        """`scale=`, `root=` in the player line at the cursor (its notes
        written anew with `keep_notes`); a running player hears it at once."""
        window = self.fifths_window
        tab = self.tab
        call = pe.find(tab.get_text(), tab.cursor_line) if tab is not None else None
        if call is None:
            if window is not None:
                window.say("no player line at the cursor")
            return None
        old_steps, old_root, _, name = self._piano_scale(call)
        if old_steps is None:
            old_steps = self._fifths_steps(name)
        try:
            first, last, new = fifths.line_code(
                tab.get_text(), call, scale, root, keep_notes,
                old=(list(old_steps), old_root), new_steps=self._fifths_steps(scale),
            )  # fmt: skip
        except pe.Unsupported as exc:
            if window is not None:
                window.say(f"keep notes: {exc}")
            return None
        tab._replace(f"{first}.0", f"{last}.end", new)
        tab.lint_now()
        if call.player in self.player_states:
            self._run_block(tab, Block(first, first + new.count("\n"), new), flash=False)
        how = " · notes kept" if keep_notes else ""
        return f"{call.player}: {fifths.name(root, self._fifths_steps(scale))} {scale}{how}"

    def _fifths_insert(self, code: str) -> None:
        """A chord's degrees at the cursor."""
        tab = self.tab
        if tab is None or tab.plain:
            self.say("chord: no tab for its code")
            return
        tab._replace("insert", "insert", code)
        self.say(f"chord: {code}")
