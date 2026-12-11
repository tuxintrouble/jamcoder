"""Korg nanoKONTROL2 as a live coding controller for Renardo.

Two modes, switched with CYCLE (LED on = parameter mode):

All numbering starts at 1: channels nk[1]..nk[32], knobs nkp[1]..nkp[32],
faders nkf[1]..nkf[32]; the console shows Ch1-Ch32, P1-P8, F1-F8, Bk1-Bk4, Pg1-Pg4.

TRACK ◀ ▶ pages in both modes, separately: in mixer mode it switches the bank
of 8 channels (Bk1: nk[1..8], Bk2: nk[9..16] …), in parameter mode the page.

Mixer mode (4 banks of 8 channels)
    Faders 1-8  volume      -> nk[n].vol / nk[n].amp
    Knobs 1-8   panning     -> nk[n].pan
    S           stop / start the player immediately (LED on = stopped)
    M           mute on/off (LED on = muted)
    R           stop / start the player at the next bar
                (LED on while the change is pending; press again = cancel)

Parameter mode (4 pages, switch pages with TRACK ◀ ▶)
    Knobs 1-8   page 1: nkp[1..8], page 2: nkp[9..16] …  ->  e.g. nkp[1].hz(200, 8000)
    Faders 1-8  page 1: nkf[1..8], page 2: nkf[9..16] …  ->  e.g. nkf[1].f(0, 1)
    S / M / R   as in mixer mode

Transport (reassign with nk.on_button(name, function)):
    PLAY  start all bound players at the bar   STOP  stop all immediately
    REC   record the keyboard (with the IDE)   ◀◀ / ▶▶  tempo -1 / +1 BPM
    MARKER SET  overview of the current page   MARKER ◀ / ▶  unassigned

Console: MARKER SET shows what the knobs and faders control right now (with
player and parameter, e.g. "→ l1.lpf"); nk.bindings() shows all pages and channels.
Amount of output: nk.log = "quiet" | "normal" (default) | "verbose" | "debug"

So that S and R know which player belongs to which channel:
    nk[1].bind(d1)
To let S/R start a player that has never run, pass its definition:
    nk[7].bind(p1, pluck([0, 2, 4], dur=1/2, amp=nk[7].amp))   # or a function

The LEDs only work if "LED Mode: External" is set on the device.

On-screen controller: a tkinter window mirrors the device. With the hardware
connected it shows its state; without it, or alongside it, its faders, knobs
and buttons work just like the real ones. Each strip shows the bound player and
what its knob and fader control. The hardware can be plugged in at any time.

Inside JamCoder the same controller is a panel of the IDE (fed by
`snapshot()`, driven through `set_control()` and `press()`), so the window
stays closed there. NanoKontrol2(gui=True) or nk.show_gui() opens it anyway;
NanoKontrol2(gui=False) never opens it.
"""

import math
import threading
import time
import weakref

import mido
from renardo_lib.runtime import Clock, Player
from renardo_lib.TimeVar import TimeVar

from . import find_port, hosted_default, preferred_port, recording, show, toggle_recording

# ============================================================================
# Logging
# ============================================================================

LOG_LEVELS = {"quiet": 0, "normal": 1, "verbose": 2, "debug": 3}
#   quiet    errors only
#   normal   errors, actions (start/stop, mute, mode, tempo …) and
#            movements of linked controls (mixer and parameter mode)
#   verbose  also unlinked controls
#   debug    also every incoming MIDI message
_log_state = {"level": 1}
DISPLAY_SECONDS = 0.05  # how often LEDs follow the players without input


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
    moved in parameter mode, the start value (default) applies.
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
                _log(0, f"[nk] {self.label}: {type(exc).__name__}: {exc} (keeps {self._good})")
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
                _log(0, f"[nk] error in on_change ({self.label}): {exc}")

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

    def describe(self):
        return f"{self.label}={self.value_text()}"


# ============================================================================
# Controls in parameter mode: nkp[...] and nkf[...]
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
    """A knob or fader in parameter mode. `raw` is 0.0..1.0 or None.
    `number` is its 1-based number in nkp[...] / nkf[...]."""

    def __init__(self, prefix: str, number: int):
        self.prefix = prefix
        self.number = number
        self.raw: float | None = None
        self._mappings: list = []  # weak references, for the overview
        self._watchers: list = []  # mappings with on_change

    def __repr__(self):
        raw = "untouched" if self.raw is None else f"{self.raw:.2f}"
        return f"<{self.prefix}[{self.number}] {raw}>"

    def _map(self, func, default, label, inverse=None):
        mapping = MappedVar(self, func, default, label, inverse)
        self._mappings = [ref for ref in self._mappings if ref() is not None]
        self._mappings.append(weakref.ref(mapping))
        return mapping

    def live_mappings(self):
        return [m for m in (ref() for ref in self._mappings) if m is not None]

    def _set(self, raw: float):
        self.raw = raw
        for mapping in list(self._watchers):
            mapping._notify()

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
# Mixer channel: nk[1]..nk[32] (8 strips times 4 banks)
# ============================================================================


def _player_name(player) -> str:
    """Name of a player (d1, l1, …) without triggering Renardo's attribute magic."""
    d = getattr(player, "__dict__", {})
    return d.get("id") or d.get("name") or "?"


def _reachable(item, found: set[int], depth: int = 0) -> None:
    """Ids of everything `_contains` would look at inside `item`."""
    found.add(id(item))
    if depth > 6:
        return
    if isinstance(item, TimeVar):
        d = item.__dict__
        dependency = d.get("dependency")
        if dependency is not None:
            _reachable(dependency, found, depth + 1)
        data = getattr(d.get("values"), "data", None)
        if isinstance(data, list):
            for x in data:
                _reachable(x, found, depth + 1)
        return
    data = getattr(item, "data", None)
    if isinstance(data, (list, tuple)):
        for x in data:
            _reachable(x, found, depth + 1)


def _contains(item, target, depth: int = 0) -> bool:
    """True if `target` is inside `item` – directly, in a pattern or in an
    expression like `nkp[1].f() * 2`."""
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


def _install_player_hook():
    """Remembers the statement of every `player >> ...`, so that S and R can
    later start the player again exactly the same way."""
    if getattr(Player, "_nk_hooked", False):
        return
    original = Player.__rshift__
    Player._nk_last_proxy = {}

    def hooked(self, other):
        result = original(self, other)
        try:  # our part must never get in the way of the player
            Player._nk_last_proxy[id(self)] = other
            nk = NanoKontrol2._active
            for channel in nk.channels if nk is not None else ():
                if channel.player is self:
                    channel.attach(getattr(other, "kwargs", None))
        except Exception as exc:
            _log(0, f"[nk] {exc!r}")
        return result

    Player.__rshift__ = hooked
    Player._nk_hooked = True


def _unschedule(player):
    """Removes pending calls of a stopped player from the clock.

    After stop(), Renardo leaves the next scheduled call in the queue. If the
    player is started again before that, it would otherwise run twice.
    """
    try:
        for block in list(Clock.queue.data):
            if player in block.items:
                for i, level in enumerate(block.events):
                    block.events[i] = [q for q in level if q.obj is not player]
                block.items.pop(player, None)
    except Exception as exc:
        _log(0, f"[nk] clock queue not cleaned up: {exc}")


class NanoChannel:
    """One mixer channel: a strip of the device in one of its banks."""

    def __init__(self, index: int, start_vol: float = 0.8):
        self.index = index  # 0-based, internal
        self.number = index + 1  # 1-based, as nk[number] and in the console
        # The nanoKONTROL2 does not report its fader positions at startup,
        # hence an audible start value instead of 0.
        self.vol = StateVar(float(start_vol))  # Fader: 0.0 .. 1.0
        self.pan = StateVar(0.0)  # knob: -1.0 .. +1.0
        self.mute = StateVar(False)
        self.amp = StateVar(float(start_vol))  # volume incl. mute -> amp=nk[i].amp
        self.player = None
        self.definition = None
        self._pending_until = None  # bar at which a start/stop is pending

    def bind(self, player, definition=None):
        """Binds the channel to a player.

        definition: what the player should play if it has never run –
        either a synth statement like `pluck([0, 2], dur=1/2)` or a function
        that starts the player.
        """
        self.player = player
        self.definition = definition
        try:
            last = getattr(Player, "_nk_last_proxy", {}).get(id(player))
            self.attach(getattr(last if last is not None else definition, "kwargs", None))
        except Exception as exc:  # binding still works for S and R
            _log(0, f"[nk] Ch{self.number} fader and knob not attached: {exc!r}")
        return self

    def attach(self, kwargs=None):
        """Makes fader, M and knob work for the bound player without anything
        in its line: the fader (and M) scale its volume through `amplify`,
        the knob sets `pan`. A line that already uses `nk[i].amp` or names
        `amplify` or `pan` itself keeps what it says."""
        player, kwargs = self.player, dict(kwargs or {})
        # A player that has never run is not a Player yet (Renardo's
        # EmptyPlayer); its first `>>` attaches it through the hook.
        if type(player) is not Player:
            return
        uses_amp = any(value is self.amp for value in kwargs.values())
        if not uses_amp and "amplify" not in kwargs:
            player.amplify = self.amp
        if "pan" not in kwargs:
            player.pan = self.pan

    def update_amp(self):
        self.amp.value = 0.0 if self.mute.value else float(self.vol.value)

    # ---- State --------------------------------------------------------------

    def _name(self):
        return _player_name(self.player)

    @property
    def playing(self) -> bool:
        return self.player is not None and bool(self.player.isplaying)

    @property
    def lights(self) -> tuple[bool, bool, bool]:
        """S, M and R as the device lights them: S = stopped or stopping,
        M = muted, R = a start or stop waits for the bar."""
        bound = self.player is not None
        return (
            bound and (not self.playing or self.stop_pending),
            bool(self.mute.value),
            bound and (self.stop_pending or self.pending),
        )

    @property
    def stop_pending(self) -> bool:
        return self.playing and bool(self.player.stopping)

    @property
    def pending(self) -> bool:
        """True while a start or stop at the bar is pending."""
        if self._pending_until is None:
            return False
        if Clock.now() >= self._pending_until:
            self._pending_until = None
            return False
        return True

    def _no_player(self) -> bool:
        if self.player is None:
            _log(1, f"[nk] Ch{self.number} no player – nk[{self.number}].bind(...)")
            return True
        return False

    def _proxy(self):
        proxy = getattr(Player, "_nk_last_proxy", {}).get(id(self.player))
        if proxy is None and self.definition is not None and not callable(self.definition):
            proxy = self.definition
        return proxy

    # ---- Stopping -----------------------------------------------------------

    def stop_now(self):
        if self._no_player() or not self.playing:
            return
        self.player.stop()
        self._pending_until = None
        _log(1, f"[nk] Ch{self.number} {self._name()} stopped")

    def stop_at_bar(self):
        if self._no_player() or not self.playing:
            return
        self.player.stop(1)
        self._pending_until = self.player.stop_point
        _log(1, f"[nk] Ch{self.number} {self._name()} stops at bar")

    def cancel_stop(self):
        if self.stop_pending:
            self.player.stopping = False
            self._pending_until = None
            _log(1, f"[nk] Ch{self.number} {self._name()} stop cancelled")

    # ---- Starting -----------------------------------------------------------

    def _launch(self, proxy, now: bool):
        _unschedule(self.player)
        if now:
            # quantise=False: starts on the next step instead of the next bar
            immediate = type(proxy)(proxy.name, proxy.degree, {**proxy.kwargs, "quantise": False})
            immediate.mod = proxy.mod
            immediate.methods = list(proxy.methods)
            self.player >> immediate
            Player._nk_last_proxy[id(self.player)] = proxy  # remember the original
        else:
            self.player >> proxy

    def start(self, now: bool = True):
        if self._no_player():
            return
        if self.playing:
            self.cancel_stop()
            return
        proxy = self._proxy()
        if proxy is None and callable(self.definition):
            # The function starts the player itself (at the next bar)
            _unschedule(self.player)
            self.definition()
            proxy = self._proxy()
            if not now or proxy is None:
                self._pending_until = Clock.next_bar()
                _log(1, f"[nk] Ch{self.number} {self._name()} starts at bar")
                return
            self.player.stop()
        if proxy is None:
            _log(
                1,
                f"[nk] Ch{self.number} {self._name()} has no definition – "
                f"nk[{self.number}].bind({self._name()}, pluck(...))",
            )
            return
        if now:
            self._launch(proxy, now=True)
            self._pending_until = None
            _log(1, f"[nk] Ch{self.number} {self._name()} started")
        else:
            self._pending_until = Clock.next_bar()
            self._launch(proxy, now=False)
            _log(1, f"[nk] Ch{self.number} {self._name()} starts at bar")

    # ---- Buttons ------------------------------------------------------------

    def toggle_now(self):
        """S: stop immediately or start immediately."""
        if self.playing:
            self.stop_now()
        else:
            self.start(now=True)

    def toggle_at_bar(self):
        """R: stop or start at the bar; a pending change is cancelled."""
        if self.stop_pending:
            self.cancel_stop()
        elif self.playing and self.pending:
            # start still pending -> cancel
            self.player.stop()
            _unschedule(self.player)
            self._pending_until = None
            _log(1, f"[nk] Ch{self.number} {self._name()} start cancelled")
        elif self.playing:
            self.stop_at_bar()
        else:
            self.start(now=False)


# ============================================================================
# The controller
# ============================================================================


class NanoKontrol2:
    PAGES = 4
    _active = None  # the controller created last; a new one replaces it

    FADER_CCS = list(range(0, 8))  # 0..7
    KNOB_CCS = list(range(16, 24))  # 16..23
    SOLO_CCS = list(range(32, 40))  # S: 32..39
    MUTE_CCS = list(range(48, 56))  # M: 48..55
    REC_CCS = list(range(64, 72))  # R: 64..71

    TRACK_PREV_CC = 58
    TRACK_NEXT_CC = 59
    CYCLE_CC = 46
    BUTTON_CCS = {
        "play": 41,
        "stop": 42,
        "rew": 43,
        "ff": 44,
        "rec": 45,
        "marker_set": 60,
        "marker_prev": 61,
        "marker_next": 62,
    }

    TAKEOVER_TOLERANCE = 3 / 127  # how close a control has to be to the current value
    PRINT_INTERVAL = 0.2  # seconds between console outputs
    LED_REFRESH = 0.1  # seconds between LED refreshes

    def __init__(
        self,
        port_name: str | None = None,
        start_vol: float = 0.8,
        soft_takeover: bool = True,
        log="normal",
        auto_start: bool = True,
        gui: bool | None = None,
    ):
        _install_player_hook()

        # Running the set again creates a new controller: close the old one
        # (MIDI input and window), so only one is active.
        previous = NanoKontrol2._active
        if previous is not None and previous is not self:
            try:
                previous.close()
            except Exception as exc:
                _log(0, f"[nk] could not close the previous controller: {exc}")
        NanoKontrol2._active = self
        show(self)  # the IDE's panel shows the controller created last

        self.channels = [NanoChannel(i, start_vol) for i in range(8 * self.PAGES)]
        self._knobs = [Control("nkp", i + 1) for i in range(8 * self.PAGES)]
        self._faders = [Control("nkf", i + 1) for i in range(8 * self.PAGES)]
        self.knobs = _Bank(self._knobs, "nkp")  # nkp[1] .. nkp[32]
        self.faders = _Bank(self._faders, "nkf")  # nkf[1] .. nkf[32]
        self.param_mode = False
        self.page = 0  # parameter mode page (0-based)
        self.bank = 0  # mixer mode bank (0-based), separate from the page
        self.soft_takeover = soft_takeover
        self.log = log

        # Soft takeover per physical control: 0-7 knobs, 8-15 faders.
        # At startup the control position applies immediately.
        self._caught = [True] * 16
        self._last_pos: list[float | None] = [None] * 16
        self._hinted = [False] * 16

        self._buttons: dict[str, object] = {
            "play": self.start_all,
            "stop": self.stop_all,
            "rec": self.record_keyboard,
            "rew": lambda: self.nudge_bpm(-1),
            "ff": lambda: self.nudge_bpm(+1),
            "marker_set": self.overview,
            "marker_prev": None,
            "marker_next": None,
        }
        self._taps: list[float] = []
        self._button_help = dict(self.BUTTON_HELP)

        self._dirty: dict[str, Control] = {}
        self._last_print = 0.0
        self._last_led_refresh = 0.0

        self._port_name = port_name
        self._out = None
        self._led_state: dict[int, bool] = {}
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()  # MIDI thread and GUI thread share the state
        self.connected = False  # hardware currently connected?
        self._target_index: dict[int, list[str]] | None = None  # during one snapshot
        self.port = ""  # name of the MIDI input in use

        self._learn = None  # waiting for a control to be moved, see learn()
        self._texts: list = []  # label texts for snapshot(), see there
        self._texts_at = 0.0
        self._texts_key = None

        if gui is None:
            gui = not hosted_default()  # inside the IDE its panel replaces the window
        self.gui = _new_gui(self) if gui else None
        if self.gui is not None:
            self.gui.start()
        if auto_start:
            self.start()

    def __getitem__(self, n: int) -> NanoChannel:
        """Channel n, counted from 1: nk[1] .. nk[32]."""
        if isinstance(n, slice) or not 1 <= n <= len(self.channels):
            raise IndexError(f"nk[{n}] does not exist – valid: 1 to {len(self.channels)}")
        return self.channels[n - 1]

    @property
    def log(self) -> str:
        """Log level: "quiet", "normal", "verbose" or "debug" (also 0-3)."""
        level = _log_state["level"]
        return next(name for name, value in LOG_LEVELS.items() if value == level)

    @log.setter
    def log(self, level):
        _log_state["level"] = _level_value(level)

    # ---------------------------------------------------------- Assignment

    BUTTON_HELP = {
        "play": "start all",
        "stop": "stop all",
        "rec": "record keys",
        "rew": "BPM −1",
        "ff": "BPM +1",
        "marker_set": "show mapping",
        "marker_prev": "unassigned",
        "marker_next": "unassigned",
    }

    def on_button(self, name: str, func, label: str | None = None):
        """Reassigns a transport/marker button. Names: play, stop, rew,
        ff, rec, marker_set, marker_prev, marker_next. None = no function.
        `label` is shown as the button's tooltip in the on-screen controller."""
        if name not in self._buttons:
            raise KeyError(f"Unknown button {name!r}. Possible: {', '.join(self._buttons)}")
        self._buttons[name] = func
        if label:
            self._button_help[name] = label
        elif func is None:
            self._button_help[name] = "unassigned"
        else:
            fname = getattr(func, "__name__", "")
            self._button_help[name] = fname if fname and fname != "<lambda>" else "custom"
        return func

    def button_help(self, name: str) -> str:
        """Description of a transport/marker button (for tooltips)."""
        return self._button_help.get(name, "")

    # ------------------------------------------------------ Default actions

    def start_all(self):
        """Starts all bound, stopped players at the next bar."""
        for ch in self.channels:
            if ch.player is not None and not ch.playing:
                ch.start(now=False)

    def stop_all(self):
        """Stops all bound players immediately."""
        for ch in self.channels:
            if ch.player is not None:
                ch.stop_now()

    def nudge_bpm(self, delta: float):
        Clock.bpm = max(20.0, float(Clock.bpm) + delta)
        _log(1, f"[nk] {float(Clock.bpm):g} BPM")

    def record_keyboard(self):
        """REC: start or stop recording the keyboard (LivePlay); the IDE pastes
        the take as a player. The LED is on during count-in and recording."""
        if not toggle_recording():
            _log(1, "[nk] REC records the keyboard inside the IDE")

    def tap_tempo(self):
        now = time.monotonic()
        if self._taps and now - self._taps[-1] > 2.0:
            self._taps = []
        self._taps = (self._taps + [now])[-5:]
        if len(self._taps) < 2:
            _log(1, "[nk] Tap …")
            return
        intervals = [b - a for a, b in zip(self._taps, self._taps[1:], strict=False)]
        bpm = round(60.0 / (sum(intervals) / len(intervals)), 1)
        Clock.bpm = bpm
        _log(1, f"[nk] Tap {bpm:g} BPM")

    # ------------------------------------------------------ Showing targets

    def _players(self):
        """All running players plus those bound to channels (including stopped ones)."""
        seen, out = set(), []
        candidates = list(getattr(Clock, "playing", [])) + [ch.player for ch in self.channels]
        for p in candidates:
            if p is not None and id(p) not in seen:
                seen.add(id(p))
                out.append(p)
        return out

    def targets(self, var) -> list[str]:
        """List of player parameters that `var` is attached to, e.g. ['l1.lpf']."""
        index = self._target_index
        if index is not None:  # one pass over the players for many controls
            return list(index.get(id(var), ()))
        found = []
        for p in self._players():
            attrs = p.__dict__.get("attr") or {}
            for name, value in list(attrs.items()):
                if _contains(value, var):
                    found.append(f"{_player_name(p)}.{name}")
        return found

    def _build_target_index(self) -> dict[int, list[str]]:
        """id of everything inside a player parameter -> ['l1.lpf', ...]."""
        index: dict[int, list[str]] = {}
        for p in self._players():
            attrs = p.__dict__.get("attr") or {}
            for name, value in list(attrs.items()):
                ids: set[int] = set()
                _reachable(value, ids)
                target = f"{_player_name(p)}.{name}"
                for i in ids:
                    index.setdefault(i, []).append(target)
        return index

    def _describe_mapping(self, mapping) -> str:
        targets = self.targets(mapping)
        callbacks = [getattr(f, "__name__", "function") for f in mapping._callbacks]
        where = []
        if targets:
            where.append(_short(targets))
        if callbacks:
            where.append("on_change " + ", ".join(callbacks))
        return f"{mapping.describe()} → {'; '.join(where)}" if where else mapping.describe()

    def _describe_control(self, control) -> str:
        maps = control.live_mappings()
        used = [m for m in maps if m._callbacks or self.targets(m)]
        if not used:
            return "-"
        return " | ".join(self._describe_mapping(m) for m in used)

    def _strip_channel(self, i: int) -> "NanoChannel":
        """Channel shown on strip i (0-7) in the current mixer bank."""
        return self.channels[self.bank * 8 + i]

    def _describe_mixer(self, slot: int, ch: "NanoChannel | None" = None) -> str:
        if ch is None:
            ch = self._strip_channel(slot % 8)
        if slot < 8:
            label, var, value = "pan", ch.pan, f"{float(ch.pan.value):+.2f}"
        else:
            label, var, value = "vol", ch.amp, f"{float(ch.vol.value):.2f}"
        targets = self.targets(var)
        return f"{label} {value} → {_short(targets)}" if targets else f"{label} {value}"

    def overview(self):
        """Shows what the knobs and faders control in the current mode (and on the current page)."""
        if self.param_mode:
            head = f"Param Pg{self.page + 1}/{self.PAGES}"
        else:
            head = f"Mixer Bk{self.bank + 1}/{self.PAGES}"
        lines = [f"[nk] {head}"]
        for kind, slot0, controls in (("P", 0, self._knobs), ("F", 8, self._faders)):
            for i in range(8):
                if self.param_mode:
                    c = controls[self.page * 8 + i]
                    lines.append(
                        f"  {kind}{i + 1} {c.prefix}[{c.number}] {self._describe_control(c)}"
                    )
                else:
                    ch = self._strip_channel(i)
                    lines.append(f"  {kind}{i + 1} Ch{ch.number} {self._describe_mixer(slot0 + i)}")
        print("\n".join(lines), flush=True)

    def bindings(self):
        """Shows all links: channels and all pages of parameter mode."""
        lines = ["[nk] Mixer"]
        for ch in self.channels:
            if ch.player is None and not (self.targets(ch.amp) or self.targets(ch.pan)):
                continue
            player = _player_name(ch.player) if ch.player is not None else "-"
            lines.append(
                f"  Bk{ch.index // 8 + 1} Ch{ch.number} {player:<4} "
                f"{self._describe_mixer(8, ch)} | {self._describe_mixer(0, ch)}"
            )
        lines.append("[nk] Param")
        found = False
        for kind, controls in (("P", self._knobs), ("F", self._faders)):
            for c in controls:
                desc = self._describe_control(c)
                if desc != "-":
                    found = True
                    lines.append(
                        f"  Pg{(c.number - 1) // 8 + 1} {kind}{(c.number - 1) % 8 + 1} "
                        f"{c.prefix}[{c.number}] {desc}"
                    )
        if not found:
            lines.append("  -")
        print("\n".join(lines), flush=True)

    # ---------------------------------------------------------- Mode & page

    def toggle_mode(self):
        self.param_mode = not self.param_mode
        self._release_all()
        self._set_led(self.CYCLE_CC, self.param_mode)
        _log(
            1,
            f"[nk] Param Pg{self.page + 1}" if self.param_mode else f"[nk] Mixer Bk{self.bank + 1}",
        )
        self._refresh_channel_leds(force=True)

    def step_page(self, delta: int):
        """TRACK ◀ ▶: page in parameter mode, bank of channels in mixer mode."""
        if self.param_mode:
            self.page = (self.page + delta) % self.PAGES
            first = self.page * 8 + 1
            _log(1, f"[nk] Pg{self.page + 1}: nkp/nkf[{first}-{first + 7}]")
        else:
            self.bank = (self.bank + delta) % self.PAGES
            first = self.bank * 8 + 1
            _log(1, f"[nk] Bk{self.bank + 1}: Ch{first}-{first + 7}")
        self._release_all()
        self._refresh_channel_leds(force=True)

    def _release_all(self):
        self._caught = [False] * 16
        self._last_pos = [None] * 16
        self._hinted = [False] * 16

    # ------------------------------------------------------- Soft Takeover

    def _target_norm(self, slot: int) -> float | None:
        """Current value controlled by control `slot`, normalised to 0..1."""
        i = slot % 8
        if not self.param_mode:
            ch = self._strip_channel(i)
            if slot < 8:
                return (float(ch.pan.value) + 1.0) / 2.0
            return float(ch.vol.value)
        controls = self._knobs if slot < 8 else self._faders
        return controls[self.page * 8 + i].raw

    def _display_norm(self, slot: int):
        """(position 0..1 or None, untouched?) for the GUI. In parameter mode every
        page keeps its own positions; a control never moved shows its start value."""
        value = self._target_norm(slot)
        if value is not None or not self.param_mode:
            return value, False
        control = (self._knobs if slot < 8 else self._faders)[self.page * 8 + slot % 8]
        for mapping in reversed(control.live_mappings()):
            norm = mapping.default_norm()
            if norm is not None:
                return norm, True
        return None, True

    def _may_change(self, slot: int, norm: float) -> bool:
        last = self._last_pos[slot]
        self._last_pos[slot] = norm
        if not self.soft_takeover or self._caught[slot]:
            return True
        target = self._target_norm(slot)
        if target is None:
            self._caught[slot] = True
            return True
        close = abs(norm - target) <= self.TAKEOVER_TOLERANCE
        crossed = last is not None and (last - target) * (norm - target) <= 0
        if close or crossed:
            self._caught[slot] = True
            return True
        if not self._hinted[slot]:
            self._hinted[slot] = True
            kind = "P" if slot < 8 else "F"
            _log(1, f"[nk] {kind}{slot % 8 + 1} picks up at {target:.0%}")
        return False

    # ------------------------------------------------------------ MIDI input

    def _handle_cc(self, cc: int, value: int):  # noqa: C901
        norm = max(0.0, min(1.0, value / 127.0))
        pressed = value > 0

        # Controls
        if cc in self.KNOB_CCS or cc in self.FADER_CCS:
            is_knob = cc in self.KNOB_CCS
            i = (self.KNOB_CCS if is_knob else self.FADER_CCS).index(cc)
            slot = i if is_knob else 8 + i
            if self._learn is not None:
                # before soft takeover, which would hide the movement, and
                # without applying it: learning must not change the sound
                self._learned(slot)
                return
            if not self._may_change(slot, norm):
                return
            self._apply_control(slot, norm)
            return

        # Channel buttons react to presses
        if cc in self.SOLO_CCS:
            if pressed:
                self._strip_channel(self.SOLO_CCS.index(cc)).toggle_now()
                self._refresh_channel_leds(force=True)
            return
        if cc in self.MUTE_CCS:
            if pressed:
                self.toggle_mute(self._strip_channel(self.MUTE_CCS.index(cc)))
            return
        if cc in self.REC_CCS:
            if pressed:
                self._strip_channel(self.REC_CCS.index(cc)).toggle_at_bar()
                self._refresh_channel_leds(force=True)
            return

        # Mode and pages
        if cc == self.CYCLE_CC:
            if pressed:
                self.toggle_mode()
            return
        if cc in (self.TRACK_PREV_CC, self.TRACK_NEXT_CC):
            if pressed:
                self.step_page(-1 if cc == self.TRACK_PREV_CC else 1)
            return

        # Transport and marker buttons: LED lit while pressed
        for name, button_cc in self.BUTTON_CCS.items():
            if cc == button_cc:
                self._set_led(cc, pressed)
                func = self._buttons.get(name)
                if pressed and func is not None:
                    func()
                return

    def _learned(self, slot: int):
        """Answers a pending learn with the control that moved."""
        func, self._learn = self._learn, None
        try:
            func("knob" if slot < 8 else "fader", self.page * 8 + slot % 8 + 1)
        except Exception as exc:
            _log(0, f"[nk] error in learn: {exc}")

    def _apply_control(self, slot: int, norm: float):
        """Sets what control `slot` (0-7 knobs, 8-15 faders) drives in the current mode."""
        i = slot % 8
        if self._learn is not None:  # a control moved on screen (set_control)
            self._learned(slot)
        if self.param_mode:
            control = (self._knobs if slot < 8 else self._faders)[self.page * 8 + i]
            control._set(norm)
            self._dirty[f"{control.prefix}{control.number}"] = control
        else:
            ch = self._strip_channel(i)
            if slot < 8:
                ch.pan.value = norm * 2.0 - 1.0
            else:
                ch.vol.value = norm
                ch.update_amp()
            self._dirty[f"mix{slot}-{ch.index}"] = (slot, ch)

    # ----------------------------------------------------------- GUI input

    def gui_control(self, slot: int, norm: float):
        """A knob/fader moved on screen. Applies directly (no soft takeover);
        the hardware control then has to pick up the new value."""
        with self._lock:
            self._apply_control(slot, max(0.0, min(1.0, norm)))
            self._caught[slot] = False
            self._last_pos[slot] = None
            self._hinted[slot] = False

    def gui_button(self, cc: int, pressed: bool):
        """A button clicked on screen – handled exactly like the hardware button."""
        with self._lock:
            self._handle_cc(cc, 127 if pressed else 0)

    # ------------------------------------------------- Mirror in JamCoder

    TEXT_INTERVAL = 0.4  # seconds between label refreshes (finding targets costs more)

    def button_names(self) -> dict:
        """Every button by name: s1-s8, m1-m8, r1-r8, cycle, track_prev,
        track_next and the transport/marker names of on_button()."""
        names = {
            "cycle": self.CYCLE_CC,
            "track_prev": self.TRACK_PREV_CC,
            "track_next": self.TRACK_NEXT_CC,
            **self.BUTTON_CCS,
        }
        for letter, ccs in (("s", self.SOLO_CCS), ("m", self.MUTE_CCS), ("r", self.REC_CCS)):
            for i, cc in enumerate(ccs):
                names[f"{letter}{i + 1}"] = cc
        return names

    def press(self, name: str, pressed: bool = True):
        """A button pressed (or released) by name – same as the hardware button."""
        names = self.button_names()
        if name not in names:
            raise KeyError(f"Unknown button {name!r}")
        self.gui_button(names[name], pressed)

    def set_control(self, kind: str, strip: int, norm: float):
        """Knob or fader of strip 1-8 moved to `norm` (0..1), as on screen."""
        if kind not in ("knob", "fader") or not 1 <= int(strip) <= 8:
            raise ValueError(f"No control {kind!r} {strip!r}")
        self.gui_control((0 if kind == "knob" else 8) + int(strip) - 1, float(norm))

    def learn(self, func):
        """Calls `func(kind, number)` once for the next knob or fader that is moved
        (hardware or on screen): "knob"/"fader" and its number in nkp[...] /
        nkf[...] on the current parameter page. None cancels."""
        with self._lock:
            self._learn = func

    def snapshot(self) -> dict:
        """Everything a mirror of the device needs, as plain data.

        Strip, page and bank numbers are 1-based. Control values are 0..1 or
        None (never moved, no start value)."""
        with self._lock:
            # Mixer texts are cheap. Parameter texts search all players for
            # their targets, so they are reused for a moment (per page).
            key = (self.param_mode, self.page, self.bank)
            now = time.monotonic()
            fresh = now - self._texts_at < self.TEXT_INTERVAL
            if not (self.param_mode and fresh and self._texts_key == key):
                if self.param_mode:
                    self._target_index = self._build_target_index()
                try:
                    self._texts = [self._gui_texts(i) for i in range(8)]
                finally:
                    self._target_index = None
                self._texts_at, self._texts_key = now, key
            strips = []
            for i in range(8):
                ch = self._strip_channel(i)
                bound = ch.player is not None
                ktext, ftext, klinked, flinked = self._texts[i]
                controls = []
                for slot, text, linked in ((i, ktext, klinked), (8 + i, ftext, flinked)):
                    value, untouched = self._display_norm(slot)
                    controls.append(
                        {
                            "value": None if value is None else round(float(value), 3),
                            "untouched": bool(untouched),
                            "text": text,
                            "linked": bool(linked),
                        }
                    )
                strips.append(
                    {
                        "channel": ch.number,
                        "player": _player_name(ch.player) if bound else "",
                        "knob": controls[0],
                        "fader": controls[1],
                        **dict(zip("smr", map(bool, ch.lights), strict=True)),
                    }
                )
            return {
                "device": "nanoKONTROL2",
                "connected": bool(self.connected),
                "port": self.port,
                "mode": "param" if self.param_mode else "mixer",
                "page": self.page + 1,
                "bank": self.bank + 1,
                "pages": self.PAGES,
                "strips": strips,
                "buttons": dict(self._button_help),
                "recording": recording(),
                "groups": [],
                "bindings": {
                    _player_name(ch.player): ch.number
                    for ch in self.channels
                    if ch.player is not None
                },
            }

    def show_gui(self):
        """Opens the on-screen controller (again)."""
        if self.gui is None:
            self.gui = _new_gui(self)
        self.gui.start()

    def _gui_texts(self, i: int):
        """Texts for strip i (0-based): knob text, fader text, knob linked, fader linked."""
        if not self.param_mode:
            ch = self._strip_channel(i)
            bound = ch.player is not None
            knob = f"pan {float(ch.pan.value):+.2f}"
            fader = f"vol {float(ch.vol.value):.2f}" + ("  mute" if ch.mute.value else "")
            return knob, fader, bound, bound
        texts = []
        for controls in (self._knobs, self._faders):
            c = controls[self.page * 8 + i]
            used = [m for m in c.live_mappings() if m._callbacks or self.targets(m)]
            if not used:
                texts.append((f"{c.prefix}[{c.number}]\n–", False))
                continue
            m = used[-1]
            targets = self.targets(m)
            params = {t.split(".", 1)[1] for t in targets}
            if len(targets) > 2 and len(params) == 1:
                where = f"{params.pop()} · {len(targets)} players"
            elif targets:
                where = _short(targets, 2)
            else:
                where = "→ " + ", ".join(getattr(f, "__name__", "function") for f in m._callbacks)
            texts.append((f"{where}\n= {m.value_text()}", True))
        return texts[0][0], texts[1][0], texts[0][1], texts[1][1]

    def _flush_prints(self):
        if not self._dirty:
            return
        if _log_state["level"] < 1:
            self._dirty.clear()
            return
        now = time.monotonic()
        if now - self._last_print < self.PRINT_INTERVAL:
            return
        self._last_print = now
        for item in self._dirty.values():
            if isinstance(item, tuple):
                # Mixer controls: with a target from "normal", without one only at "verbose"
                slot, ch = item
                desc = self._describe_mixer(slot, ch)
                _log(1 if "→" in desc else 2, f"[nk] Ch{ch.number} {desc}")
                continue
            desc = self._describe_control(item)
            if desc == "-":
                # unlinked control: only at "verbose"
                _log(2, f"[nk] {item.prefix}[{item.number}] {item.raw:.2f}")
            else:
                _log(1, f"[nk] {item.prefix}[{item.number}] {desc}")
        self._dirty.clear()

    # ------------------------------------------------------------------ LEDs

    def _set_led(self, cc: int, on: bool, force: bool = False):
        """Switches an LED; only sends when its state changes."""
        if self._out is None:
            return
        if not force and self._led_state.get(cc) == on:
            return
        try:
            self._out.send(mido.Message("control_change", control=cc, value=127 if on else 0))
            self._led_state[cc] = on
        except Exception as exc:
            _log(0, f"[nk] LED error (CC {cc}): {exc}")

    def sync_leds(self):
        """Brings all LEDs up to date."""
        self._led_state.clear()
        self._refresh_channel_leds(force=True)
        self._set_led(self.CYCLE_CC, self.param_mode, force=True)

    def channel_of(self, player):
        """The channel `player` is bound to, or None."""
        return next((ch for ch in self.channels if ch.player is player), None)

    def toggle_mute(self, ch):
        """M of a channel, from the device, the panel or the IDE (Ctrl+M on a
        bound player): the volume goes through `amp`, the LED follows."""
        ch.mute.value = not ch.mute.value
        ch.update_amp()
        self._refresh_channel_leds(force=True)
        _log(1, f"[nk] Ch{ch.number} mute {'on' if ch.mute.value else 'off'}")

    def _refresh_channel_leds(self, force: bool = False):
        """S: on = stopped. R: on while a change at the bar is pending.
        Runs regularly so that changes made in code (e.g. Clock.clear()) show up too."""
        now = time.monotonic()
        if not force and now - self._last_led_refresh < self.LED_REFRESH:
            return
        self._last_led_refresh = now
        for i in range(8):
            s, m, r = self._strip_channel(i).lights  # LEDs follow the current bank
            self._set_led(self.SOLO_CCS[i], s)
            self._set_led(self.MUTE_CCS[i], m)
            self._set_led(self.REC_CCS[i], r)
        self._set_led(self.BUTTON_CCS["rec"], recording())

    # ------------------------------------------------------------ MIDI ports

    def _find_port(self, names) -> str | None:
        return find_port(list(names), self._port_name or preferred_port() or "nanokontrol")

    def start(self):
        """Reads the hardware in a thread; waits for the device while it is missing."""
        old = self._thread
        if old is not None and old.is_alive():
            if not self._stop_event.is_set():
                return
            old.join(0.5)  # stop() just before: the old loop has its own event and ends
        stop = self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(stop,), daemon=True, name="nanokontrol2"
        )
        self._thread.start()

    def _idle(self, stop: threading.Event, seconds: float):
        """Wait without hardware, but keep console output going."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and not stop.is_set():
            try:
                with self._lock:
                    self._flush_prints()
            except Exception as exc:
                _log(2, f"[nk] display: {type(exc).__name__}: {exc}")
            stop.wait(0.05)

    def _run(self, stop: threading.Event):
        """Find the port, read it until it is gone, repeat. Never ends on an error."""
        missing_reported = False
        failed_port = None  # report a port that keeps failing only once
        while not stop.is_set():
            try:
                port = self._find_port(mido.get_input_names())
            except Exception as exc:
                if not missing_reported:
                    _log(0, f"[nk] MIDI not available: {exc}")
                missing_reported = True
                port = None
            if not port:
                if not missing_reported:
                    hint = " – use the on-screen controller" if self.gui is not None else ""
                    _log(1, f"[nk] nanoKONTROL2 not connected{hint}; plug it in any time")
                    missing_reported = True
                self._idle(stop, 2.0)
                continue
            missing_reported = False
            try:
                self._read_port(port, stop)
                failed_port = None
            except Exception as exc:
                if port != failed_port:
                    _log(0, f"[nk] MIDI port error: {exc}")
                    failed_port = port
                else:
                    _log(3, f"[nk] MIDI port error again: {exc}")
            finally:
                self._close_ports()
            self._idle(stop, 1.0 if failed_port is None else 2.0)

    def _read_port(self, port: str, stop: threading.Event):
        """Read one input port until it disappears, another is chosen or `stop`."""
        out_name = self._find_port(mido.get_output_names())
        if out_name:
            try:
                self._out = mido.open_output(out_name)
                self._led_state.clear()
                self.sync_leds()
            except Exception as exc:
                _log(0, f"[nk] LED output not available: {exc}")
                self._out = None
        wake = threading.Event()

        def on_message(msg):  # in mido's MIDI thread, right when a message arrives
            _log(3, f"[nk] MIDI {msg}")
            if msg.type != "control_change":
                return
            # An error in one message must not end the input
            try:
                with self._lock:
                    self._handle_cc(msg.control, msg.value)
            except Exception as exc:
                _log(0, f"[nk] error at CC {msg.control}={msg.value}: {exc}")
            wake.set()  # show its effect (prints, LEDs) at once

        with mido.open_input(port, callback=on_message):
            self.connected = True
            self.port = port
            _log(1, f"[nk] connected: {port}")
            next_check = time.monotonic() + 2.0
            while not stop.is_set():
                try:
                    with self._lock:
                        self._flush_prints()
                        self._refresh_channel_leds()
                except Exception as exc:
                    _log(2, f"[nk] display: {type(exc).__name__}: {exc}")
                if time.monotonic() >= next_check:
                    # unplugged? -> back to waiting for the device
                    next_check = time.monotonic() + 2.0
                    names = mido.get_input_names()
                    if port not in names:
                        _log(1, "[nk] nanoKONTROL2 disconnected")
                        return
                    if self._find_port(names) != port:  # another one was chosen
                        _log(1, "[nk] switching MIDI port")
                        return
                # player state (LEDs) is looked at 20 times a second, input wakes it
                wake.wait(DISPLAY_SECONDS)
                wake.clear()

    def _close_ports(self):
        self.connected = False
        self.port = ""
        out, self._out = self._out, None
        if out is not None:
            try:
                out.close()
            except Exception as exc:
                _log(3, f"[nk] closing LED output: {exc}")

    def stop(self):
        """Stops reading the hardware (the window stays)."""
        self._stop_event.set()

    def close(self):
        """Stops reading the hardware and closes the window."""
        self.stop()
        if self.gui is not None:
            self.gui.wait_closed(1.0)


def _new_gui(nk):
    """The on-screen controller. Its module (the only one here that knows
    tkinter) is loaded when someone asks for the window, not before."""
    from .nanokontrol2_gui import Gui

    return Gui(nk)
