"""Bouncing in the app: Tools > Bounce… opens the bounce window for the
players of the selection, else of the block at the cursor. The agent
records; its `bounce` events move the window's progress, and the status line
says how a bounce ended also when the window was closed meanwhile."""

from __future__ import annotations

from . import bouncing, dialogs, recording
from .app_looper import PLAYER_PREFIX as LOOP_PREFIX
from .blocks import find_block
from .bounce_window import BounceWindow

DEFAULT_BOUNCE_PATH = "loops"  # the settings' default too


class BouncePart:
    """Mixed into `App`."""

    bounce_window: BounceWindow | None = None

    def _bounce_range(self, tab) -> tuple[int, int]:
        """The selected lines, else the block at the cursor (else its line)."""
        text = tab.text
        if text.tag_ranges("sel"):
            first = int(text.index("sel.first").split(".")[0])
            last_index = text.index("sel.last")
            last = int(last_index.split(".")[0])
            if last > first and last_index.endswith(".0"):
                last -= 1
            return first, last
        block = find_block(tab.get_text(), tab.cursor_line)
        if block is None:
            return tab.cursor_line, tab.cursor_line
        return block.first_line, block.last_line

    def open_bounce(self) -> BounceWindow | None:
        if self.not_as_guest("bounce"):
            return None
        tab = self.tab
        if tab is None:
            return None
        first, last = self._bounce_range(tab)
        text = tab.get_text()
        found = tab.language.players(text)
        players = bouncing.players_in(found, first, last)
        code = bouncing.lines_of(found, text, first, last)  # for those that do not play
        if self.bounce_window is not None:  # anew, for these players
            self.bounce_window.close()
        self.bounce_window = BounceWindow(
            self.root, self.theme, players,
            lambda how, reply: self.backend.bounce("plan", reply, **how),
            lambda how, reply: self.backend.bounce("start", reply, code=code, **how),
            lambda: self.backend.bounce("cancel"),
            lambda: self._beat_now(), self._bounce_closed,
            path=self._bounce_path(),
            choose_file=lambda folder, name: dialogs.save_file(
                self.bounce_window.window, folder or None, name,
                [("WAV", "*.wav")], ".wav", "Bounce to",
            ),
            free_player=self._bounce_player,
        )  # fmt: skip
        self.keep_on_top("bounce")
        self.window_keys(self.bounce_window.window)
        return self.bounce_window

    def _bounce_path(self) -> str:
        """Where a new bounce goes: the pack's folder or character chosen last,
        never a folder of save as… (one from before that rule included)."""
        path = str(self.settings.get("bounce_path") or DEFAULT_BOUNCE_PATH)
        return DEFAULT_BOUNCE_PATH if bouncing.own_folder(path) else path

    def _bounce_player(self) -> str:
        """The player the copied line plays the file on: l1, l2, … not used yet."""
        tab = self.tab
        used = set(self.player_states) | ({p.name for p in tab.players} if tab else set())
        return recording.free_player(used, LOOP_PREFIX)

    def _bounce_closed(self) -> None:
        window = self.bounce_window
        if window is not None:
            path = window.path.get().strip()
            if bouncing.own_folder(path):  # save as… is for that bounce only
                path = DEFAULT_BOUNCE_PATH
            if path and path != self.settings.get("bounce_path", DEFAULT_BOUNCE_PATH):
                self.settings["bounce_path"] = path  # where the next one goes
                self._save_settings_soon()
        self.bounce_window = None

    def bounce_event(self, payload: dict) -> None:
        """A `bounce` event: to the window, and its end to the status line."""
        if self.bounce_window is not None:
            self.bounce_window.event(payload)
        state = payload.get("state")
        if state == "done":
            self.say(f"bounced: {payload.get('path', '')}")
        elif state == "silent":
            self.say("bounce: nothing played, no file written")
        elif state == "failed":
            self.say(f"bounce: {payload.get('reason', 'failed')}", error=True)
        elif state == "cancelled":
            self.say("bounce cancelled")
