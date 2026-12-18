"""How long the piece goes on: bars and minutes since the first player, and
bars since the last change (status line); no Tk.

A change is what one plays: a block run, a player started, stopped, muted or
soloed. Faders, knobs and effects are none.
"""

from __future__ import annotations

from collections.abc import Callable

TIP = "since the first player: bars, minutes · Δ bars since the last change"


class PieceTime:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock  # seconds, steady
        self._bar: int | None = None  # the bar playing now
        self._began: tuple[int, float] | None = None  # (bar, second) of the first player
        self._changed = 0  # the bar of the last change
        self._states: dict[str, tuple[bool, bool]] = {}
        self._muted: frozenset[str] = frozenset()

    def tick(self, payload: dict) -> None:
        """A beat of the clock."""
        bar = payload.get("bar")
        if not isinstance(bar, int):
            return
        if self._bar is None or bar < self._bar:  # the first, or a clock set back
            lost = 0 if self._bar is None else self._bar - bar
            self._changed = bar if self._bar is None else self._changed - lost
            if self._began is not None:
                first, second = self._began
                self._began = (bar if self._bar is None else first - lost, second)
        self._bar = bar

    def change(self) -> None:
        if self._bar is not None:
            self._changed = self._bar

    def players(self, states: dict[str, dict], muted) -> None:
        """The players that play, and the names muted while they do not."""
        found = {n: (bool(s.get("muted")), bool(s.get("solo"))) for n, s in states.items()}
        muted = frozenset(muted)
        everyone = {n for n, (m, _s) in found.items() if m} | muted
        before = {n for n, (m, _s) in self._states.items() if m} | self._muted
        solo = {n for n, (_m, s) in found.items() if s}
        if (
            found.keys() != self._states.keys()
            or everyone != before
            or solo != {n for n, (_m, s) in self._states.items() if s}
        ):
            self.change()
        if not found:
            self._began = None
        elif self._began is None:
            self._began = (self._bar or 0, self._clock())
        self._states, self._muted = found, muted

    def reset(self) -> None:
        """The engine is gone."""
        self._bar = self._began = None
        self._states, self._muted = {}, frozenset()

    def now(self) -> dict[str, int]:
        """{"bars", "seconds", "since"}; all 0 while nothing plays."""
        if self._began is None or self._bar is None:
            return {"bars": 0, "seconds": 0, "since": 0}
        bar, second = self._began
        return {
            "bars": max(0, self._bar - bar),
            "seconds": max(0, int(self._clock() - second)),
            "since": max(0, self._bar - self._changed),
        }


def text(piece: dict) -> str:
    """ "32 bars  1:04  Δ 8"."""
    try:
        bars, seconds, since = (int(piece.get(k) or 0) for k in ("bars", "seconds", "since"))
    except (TypeError, ValueError):
        return ""
    hours, minutes = seconds // 3600, seconds // 60 % 60
    time = f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}"
    return f"{bars} bar{'' if bars == 1 else 's'}  {time}  Δ {since}"
