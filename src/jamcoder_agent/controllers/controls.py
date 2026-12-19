"""Controls read in code: a knob or fader as values for Renardo (runs in the
Renardo process).

`Control` is one knob, fader or button of any device (`jcmidi.cc(21)`, a
`Controller`'s knobs, a grid controller's free faders); its readings
(`.f()`, `.hz()`, `.i()`, `.amp()`, `.pan()`, `.oct()`, `.deg()`,
`.choice()`) are `MappedVar`s, Renardo TimeVars that follow the control.
`StateVar` holds a mixer's volume. Never raises into Renardo.
"""

import math
import weakref
from typing import Any

from renardo_lib.TimeVar import TimeVar

from . import members, name_of

LOG_LEVELS = {"quiet": 0, "normal": 1, "verbose": 2, "debug": 3}
#   quiet    errors only
#   normal   errors, actions (start/stop, mute, tempo …) and
#            movements of controls that drive something
#   verbose  also the other controls
#   debug    also every incoming MIDI message
_log_state = {"level": 1}


def _log(level: int, message: str):
    if level <= _log_state["level"]:
        # flush=True: in Pulsardo (pipe mode) Python would otherwise buffer the
        # output, and messages from the MIDI thread would show up much later.
        print(message, flush=True)


def _level_value(level) -> int:
    if isinstance(level, str) and level.strip().isdigit():
        level = int(level)
    if isinstance(level, str):
        if level not in LOG_LEVELS:
            raise ValueError(f"Unknown log level {level!r}. Possible: {', '.join(LOG_LEVELS)}")
        return LOG_LEVELS[level]
    return max(0, min(3, int(level)))


# ============================================================================
# Value containers
# ============================================================================


class _Literal(str):
    """A string that Renardo's Pattern does not split into characters.

    Renardo splits every value with `type(x) is str` and more than one
    character into a sequence of characters ("saw" -> "s", "a", "w").
    A subclass of str does not pass that check.
    """


def _wrap(value):
    return _Literal(value) if type(value) is str else value


class StateVar(TimeVar):
    """Renardo TimeVar holding exactly one value, with .value to read/set it.

    Renardo's var() has no .value. Strings are stored whole and returned
    by .value as a plain str.
    """

    def __init__(self, value):
        super().__init__([_wrap(value)])

    @property
    def value(self):
        current = self.now()
        return str(current) if isinstance(current, str) else current

    @value.setter
    def value(self, new_value):
        self.update([_wrap(new_value)])


def _same_callback(old, new) -> bool:
    """The same function, defined again: same object, same name, or (for
    lambdas, which have no name of their own) the same code."""
    if old is new:
        return True
    name = getattr(new, "__name__", "<lambda>")
    if name != "<lambda>":
        return getattr(old, "__name__", None) == name
    return getattr(old, "__code__", old) == getattr(new, "__code__", new)


class MappedVar(TimeVar):
    """A control, converted into an output format.

    Renardo reads the value again for every note. Until the control has been
    moved, the start value (default) applies.
    """

    def __init__(self, control, func, default, label, inverse=None):
        super().__init__([0])
        self._inverse = inverse  # value -> 0..1, to show the start value in the GUI
        # Own names, so nothing clashes with Renardo's TimeVar attributes (func, ...)
        self.control = control
        self._map_func = func
        self._map_default = default
        self.label = label
        self._callbacks = []
        self._failed = False
        self._good = default  # last value that could be computed
        self._last = self._compute()

    def _compute(self):
        # Runs inside the clock and the MIDI thread: a mapping that fails keeps
        # its last value, it must never stop a player or the controller.
        raw = self.control.raw
        if raw is None:
            return self._map_default
        try:
            value = self._map_func(raw)
        except Exception as exc:
            if not self._failed:
                self._failed = True
                _log(
                    0, f"[controls] {self.label}: {type(exc).__name__}: {exc} (keeps {self._good})"
                )
            return self._good
        self._good = value
        return value

    def now(self, time=None):
        self.current_value = self._compute()
        return self.current_value

    @property
    def value(self):
        return self._compute()

    def on_change(self, func):
        """Calls `func(new_value)` whenever the converted value changes.

        For everything Renardo does not read again for every note: swapping a
        synth, changing a melody, switching a sample pattern.
        """
        # Live code runs the same line again and again: the callback is
        # replaced then, on this mapping and on older ones of the control.
        for mapping in list(self.control._watchers):
            mapping._callbacks = [f for f in mapping._callbacks if not _same_callback(f, func)]
            if not mapping._callbacks and mapping is not self:
                self.control._watchers.remove(mapping)
        self._callbacks.append(func)
        if not any(mapping is self for mapping in self.control._watchers):
            self.control._watchers.append(self)
        return self

    def _notify(self):
        new = self._compute()
        if new == self._last:
            return
        self._last = new
        for func in self._callbacks:
            try:
                func(new)
            except Exception as exc:
                _log(0, f"[controls] error in on_change ({self.label}): {exc}")

    def default_norm(self):
        """Position (0..1) that corresponds to the start value, or None."""
        if self._inverse is None:
            return None
        try:
            return max(0.0, min(1.0, float(self._inverse(self._map_default))))
        except Exception:
            return None

    def value_text(self) -> str:
        value = self._compute()
        if isinstance(value, float):
            if abs(value) >= 100:
                return f"{value:.0f}"
            if abs(value) >= 10:
                return f"{value:.1f}"
            return f"{value:.2f}"
        return repr(value)


# ============================================================================
# Controls: a knob, fader or button of any device
# ============================================================================


class _Bank:
    """1-based access to the controls: bank[1] .. bank[len(bank)]."""

    def __init__(self, items, name: str):
        self._items = items
        self._name = name

    def __getitem__(self, n: int):
        if isinstance(n, slice) or not 1 <= n <= len(self._items):
            raise IndexError(f"{self._name}[{n}] does not exist – valid: 1 to {len(self._items)}")
        return self._items[n - 1]

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)


def _mid(lo, hi):
    return lo + (hi - lo) / 2


class Control:
    """A knob, fader or button read in code. `raw` is 0.0..1.0 or None.
    `number` is its 1-based number (`jcmidi.cc(21)`: 21, `apf[3]`: 3);
    `name` how code names it, when it is not `prefix[number]`."""

    def __init__(self, prefix: str, number: int, name: str = ""):
        self.prefix = prefix
        self.number = number
        self.name = name or f"{prefix}[{number}]"
        self.raw: float | None = None
        self._mappings: list = []  # weak references, for the overview
        self._watchers: list = []  # mappings with on_change
        self.held = False  # a button or pad down (a CC from the middle up)
        self._toggles = False  # every press switches raw between 0 and 1
        self._on_press: Any = None
        self._on_release: Any = None
        self.help = ""  # what a press does, for the log

    def __repr__(self):
        raw = "untouched" if self.raw is None else f"{self.raw:.2f}"
        return f"<{self.name} {raw}>"

    def _map(self, func, default, label, inverse=None):
        mapping = MappedVar(self, func, default, label, inverse)
        self._mappings = [ref for ref in self._mappings if ref() is not None]
        self._mappings.append(weakref.ref(mapping))
        return mapping

    def live_mappings(self):
        return [m for m in (ref() for ref in self._mappings) if m is not None]

    def _set(self, raw: float):
        pressed = raw >= 0.5
        edge = pressed != self.held
        self.held = pressed
        if not self._toggles:
            self.raw = raw
        elif edge and pressed:
            self.raw = 0.0 if self.raw else 1.0
        elif self.raw is None:
            self.raw = 0.0
        for mapping in list(self._watchers):
            mapping._notify()
        func = (self._on_press if pressed else self._on_release) if edge else None
        if func is not None:
            try:
                func()
            except Exception as exc:  # the next press tries again
                _log(0, f"[controls] {self.name}: {exc!r}")

    # ---- Buttons and pads: something to do ----------------------------------

    def acts(self) -> bool:
        """It has something to do when pressed."""
        return self._on_press is not None or self._on_release is not None or self._toggles

    def press(self, func, label: str | None = None):
        """`func()` on every press; None takes it away. Running the line
        again replaces it."""
        self._on_press = func
        self.help = label if label is not None else getattr(func, "__name__", "") or ""
        return self

    def release(self, func):
        """`func()` when the button or pad is let go."""
        self._on_release = func
        return self

    def toggle(self, on: bool = True):
        """Every press switches it on or off (raw 1 or 0), for `.on()` and
        the like: `room=jcmidi.cc(42).toggle().f(0, 0.6)`."""
        self._toggles = bool(on)
        return self

    def mute(self, player):
        """Mutes the player (or group) and lets it sound again, press by press."""
        state: dict[str, Any] = {"saved": None}  # amplify of each, while muted

        def switch():
            if state["saved"] is None:
                state["saved"] = {
                    id(one): one.__dict__.get("attr", {}).get("amplify", 1)
                    for one in members(player)
                }
                for one in members(player):
                    one.amplify = 0
            else:
                for one in members(player):
                    one.amplify = state["saved"].get(id(one), 1)
                state["saved"] = None

        return self.press(switch, f"mute {_player_name(player)}")

    def solo(self, player):
        """Only this player sounds, press by press (Renardo's `solo`)."""

        def switch():
            solo = getattr(getattr(player, "metro", None), "solo", None)
            player.solo(0 if solo is not None and player in solo else 1)

        return self.press(switch, f"solo {_player_name(player)}")

    def start(self, player, bar: bool = False):
        """Stops a player that plays and starts one that does not, as it
        last ran; at once, or with `bar=True` at the next bar (the mixer's
        S and R)."""

        def switch():
            strip = _strip(player)
            strip.toggle_at_bar() if bar else strip.toggle_now()

        return self.press(switch, f"start {_player_name(player)}")

    def stop(self, player, bar: bool = False):
        """Stops the player, at once or at the next bar."""

        def stop():
            strip = _strip(player)
            strip.stop_at_bar() if bar else strip.stop_now()

        return self.press(stop, f"stop {_player_name(player)}")

    # ---- Output formats ---------------------------------------------------

    def f(self, lo=0.0, hi=1.0, default=None):
        """Float, linear from lo to hi. Start: middle."""
        lo, hi = float(lo), float(hi)
        default = _mid(lo, hi) if default is None else default
        return self._map(
            lambda r: lo + r * (hi - lo),
            default,
            f"f({lo:g},{hi:g})",
            lambda d: (d - lo) / (hi - lo) if hi != lo else 0.0,
        )

    def _int(self, name, lo, hi, default):
        """Integer from lo to hi; i(), oct() and deg() differ only in name and range."""
        lo, hi = int(lo), int(hi)
        return self._map(
            lambda r: lo + int(round(r * (hi - lo))),
            default,
            f"{name}({lo},{hi})",
            lambda d: (d - lo) / (hi - lo) if hi != lo else 0.0,
        )

    def i(self, lo=0, hi=127, default=None):
        """Integer from lo to hi. Start: middle."""
        if default is None:
            default = int(round(_mid(int(lo), int(hi))))
        return self._int("i", lo, hi, default)

    def hz(self, lo=20.0, hi=20000.0, default=None):
        """Frequency, exponential (even to the ear). For lpf, hpf etc."""
        lo, hi = float(lo), float(hi)
        # An exponential curve cannot start at 0: with lo=0 the control gives 0
        # (effect off) at the very bottom and runs from 20 Hz above that.
        base = lo if lo > 0 else min(20.0, hi / 2) if hi > 0 else 1.0
        top = hi if hi > base else base
        default = (base * top) ** 0.5 if default is None else default

        def curve(r):
            if lo <= 0 and r <= 0:
                return 0.0
            return base * (top / base) ** r

        def inverse(d):
            if d <= base or top <= base:
                return 0.0
            return math.log(d / base) / math.log(top / base)

        return self._map(curve, default, f"hz({lo:g},{hi:g})", inverse)

    def amp(self, hi=1.0, default=0.5):
        """Volume with a curve (finer at low levels), 0 to hi."""
        hi = float(hi)
        return self._map(
            lambda r: hi * r * r,
            default,
            f"amp({hi:g})",
            lambda d: math.sqrt(max(d, 0.0) / hi) if hi else 0.0,
        )

    def pan(self, default=0.0):
        """Panning from -1 (left) to 1 (right)."""
        return self._map(lambda r: -1.0 + 2.0 * r, default, "pan()", lambda d: (d + 1.0) / 2.0)

    def oct(self, lo=3, hi=7, default=5):
        """Octave, integer."""
        return self._int("oct", lo, hi, default)

    def deg(self, lo=-7, hi=7, default=0):
        """Scale degree, integer."""
        return self._int("deg", lo, hi, default)

    def choice(self, options, default=None):
        """One entry of a list; the control range is split evenly."""
        options = list(options)
        if not options:
            raise ValueError("choice() needs at least one entry")
        default = options[0] if default is None else default

        def pick(r):
            return options[min(int(r * len(options)), len(options) - 1)]

        def inverse(d):
            return (options.index(d) + 0.5) / len(options) if d in options else 0.0

        return self._map(pick, default, f"choice({len(options)})", inverse)

    def on(self, default=False):
        """On/off: on from the middle of the range."""
        return self._map(lambda r: r >= 0.5, default, "on()", lambda d: 0.75 if d else 0.25)


# ============================================================================
# Players: names and what a value contains
# ============================================================================


def _strip(player):
    """A mixer strip for `player` alone, to start and stop it as the mixer
    does, without taking over its volume or pan."""
    from .mixer import MixerStrip

    strip = MixerStrip(0)
    strip.tag = "[jcmidi]"
    strip.player, strip.group = player, []
    for one in members(player) if members(player) != [player] else []:
        sub = MixerStrip(0)
        sub.tag, sub.player, sub.group = "[jcmidi]", one, []
        strip.group.append(sub)
    return strip


def _player_name(player) -> str:
    """Name of a player (d1, l1, …) or group without triggering Renardo's attribute magic."""
    return name_of(player) or "?"


def _contains(item, target, depth: int = 0) -> bool:
    """True if `target` is inside `item` – directly, in a pattern or in an
    expression like `jcmidi.cc(21).f() * 2`."""
    if item is target:
        return True
    if depth > 6:
        return False
    if isinstance(item, TimeVar):
        d = item.__dict__
        dependency = d.get("dependency")
        if dependency is not None and _contains(dependency, target, depth + 1):
            return True
        data = getattr(d.get("values"), "data", None)
        if isinstance(data, list):
            return any(_contains(x, target, depth + 1) for x in data)
        return False
    data = getattr(item, "data", None)
    if isinstance(data, (list, tuple)):
        return any(_contains(x, target, depth + 1) for x in data)
    return False


def _short(items, limit: int = 6) -> str:
    items = list(items)
    if len(items) <= limit:
        return ", ".join(items)
    return ", ".join(items[:limit]) + f" (+{len(items) - limit})"
