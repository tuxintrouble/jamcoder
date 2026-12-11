"""When the panels at an edge (console, controller) show and hide by themselves.
Pure logic: the app measures where the pointer is and asks here."""

from __future__ import annotations

EDGE = 24  # pixels above the status line that still count as the bottom edge
DWELL = 0.2  # seconds at the edge before the panels come up
LINGER = 0.6  # seconds away from them before they go again
SIDE_EDGE = 40  # pixels at the right edge; the editor's scrollbar in it does not count
EDGES = ("bottom", "right")  # each hides its panels on its own
CONSOLE_HEIGHT = 160
CONSOLE_WIDTH = 420
SIDES = ("right", "bottom")  # where the console is docked
OSC_SIDES = ("bottom", "right", "window")  # where the OSC stream shows
CONSOLE_DEFAULT, OSC_DEFAULT = "bottom", "right"  # a first start: the log below, OSC aside
CONSOLE_MIN, CONSOLE_MAX = 40, 2000


class AutoHide:
    """Panels come up when the pointer rests at their edge, and go when
    it has left them for a moment."""

    def __init__(self, dwell: float = DWELL, linger: float = LINGER) -> None:
        self.dwell, self.linger = dwell, linger
        self.revealed = False
        self._since: float | None = None  # at the edge, or away, since then

    def reset(self) -> None:
        self.revealed, self._since = False, None

    def update(self, at_edge: bool, over_panels: bool, now: float, held: bool = False) -> bool:
        """`held`: something in the panels is in use (it has the keyboard)."""
        if not self.revealed:
            if not at_edge:
                self._since = None
            elif self._since is None:
                self._since = now
            if self._since is not None and now - self._since >= self.dwell:
                self.revealed, self._since = True, None
        elif at_edge or over_panels or held:
            self._since = None
        else:
            if self._since is None:
                self._since = now
            if now - self._since >= self.linger:
                self.revealed, self._since = False, None
        return self.revealed


def auto_hide_from(settings: dict) -> dict[str, bool]:
    """Which edges hide their panels; the one switch of earlier versions
    ("auto_hide") counts for both."""
    old = bool(settings.get("auto_hide", False))
    return {edge: bool(settings.get(f"auto_hide_{edge}", old)) for edge in EDGES}


def console_side(value) -> str:
    return value if value in SIDES else CONSOLE_DEFAULT


def osc_side(value) -> str:
    return value if value in OSC_SIDES else OSC_DEFAULT


def console_height(value, total: int = 0, default: int = CONSOLE_HEIGHT) -> int:
    """A stored console height (or width) as usable pixels; it leaves room
    for the editor."""
    try:
        height = int(value)
    except (TypeError, ValueError):
        height = default
    height = min(max(height, CONSOLE_MIN), CONSOLE_MAX)
    return min(height, max(CONSOLE_MIN, total - 80)) if total > 0 else height
