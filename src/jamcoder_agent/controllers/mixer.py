"""Mixer strips, the part every controller with strips shares (runs in the
Renardo process): the nanoKONTROL2's channels (nanokontrol2.py) and the
columns of a pad controller (launch_grid.py).

A strip is bound to a player or a Group, in code (`ctrl[3].bind(d1)`,
`ctrl.strips(d1, b1)`) or by the IDE (`auto`). Its fader sets the player's
volume through `amplify`, without anything in the player's line; mute,
pan, and starting and stopping now or at the bar work the same everywhere.
Renardo is imported only when needed, so the IDE's offline backend can use
a pad controller without it. Never raises into Renardo.
"""

from __future__ import annotations

import weakref

from . import members, name_of

_mixers: weakref.WeakSet = weakref.WeakSet()  # controllers with strips


def register(mixer) -> None:
    """A controller whose `mixer_strips()` the `>>` hook looks at."""
    _mixers.add(mixer)
    install_player_hook()


def say(level: int, text: str) -> None:
    """The log; nanokontrol2 puts its own (with its log level) here."""
    if level <= 1:
        print(text, flush=True)


def _player():
    try:
        from renardo_lib.runtime import Player
    except Exception:
        return None
    return Player


def _clock():
    from renardo_lib.runtime import Clock

    return Clock


def _is_player(thing) -> bool:
    """A Renardo Player that has run (not an EmptyPlayer); without Renardo
    (tests, the IDE's offline backend) anything."""
    Player = _player()
    return Player is None or type(thing) is Player


def install_player_hook():
    """Remembers the statement of every `player >> ...`, so that a strip can
    later start the player again exactly the same way, and attaches the
    strips bound to it (a player that had never run gets its fader now)."""
    Player = _player()
    if Player is None or getattr(Player, "_nk_hooked", False):
        return
    original = Player.__rshift__
    Player._nk_last_proxy = {}

    def hooked(self, other):
        result = original(self, other)
        try:  # our part must never get in the way of the player
            Player._nk_last_proxy[id(self)] = other
            for mixer in list(_mixers):
                for strip in mixer.mixer_strips():
                    for one in (strip, *strip.group):  # a group's players too
                        if one.player is self:
                            one.attach(getattr(other, "kwargs", None))
        except Exception as exc:
            say(0, f"[mixer] {exc!r}")
        return result

    Player.__rshift__ = hooked
    Player._nk_hooked = True


def unschedule(player):
    """Removes pending calls of a stopped player from the clock.

    After stop(), Renardo leaves the next scheduled call in the queue. If the
    player is started again before that, it would otherwise run twice.
    """
    try:
        for block in list(_clock().queue.data):
            if player in block.items:
                for i, level in enumerate(block.events):
                    block.events[i] = [q for q in level if q.obj is not player]
                block.items.pop(player, None)
    except Exception as exc:
        say(0, f"[mixer] clock queue not cleaned up: {exc}")


class MixerStrip:
    """One strip of a controller: what it is bound to (a player or a group),
    its volume (`vol`, through the player's `amplify`), `pan`, `mute`, and
    starting and stopping its player now or at the bar."""

    tag = "[strip]"  # how the log names its device
    code = "ctrl"  # how the log names it in code: ctrl[3].bind(...)

    def __init__(self, index: int, start_vol: float = 0.8, var=None, controls=("amp", "pan")):
        """`var` makes the values (a TimeVar with .value); `controls`: what
        it sets on its player, "amp" (amplify) and "pan"."""
        if var is None:
            from .nanokontrol2 import StateVar as var
        self._var = var
        self.controls = tuple(controls)
        self.gain = 1.0  # a master fader's share: amp = vol * gain
        self.index = index  # 0-based, internal
        self.number = index + 1  # 1-based, as nk[number] and in the console
        # The nanoKONTROL2 does not report its fader positions at startup,
        # hence an audible start value instead of 0.
        self.vol = self._var(float(start_vol))  # Fader: 0.0 .. 1.0
        self.pan = self._var(0.0)  # knob: -1.0 .. +1.0
        self.mute = self._var(False)
        self.amp = self._var(float(start_vol))  # volume incl. mute -> amp=nk[i].amp
        self.player = None
        self.definition = None
        self.by_code = False  # bound in code, not by auto (NanoKontrol2(auto=True))
        self.group: list[MixerStrip] = []  # bound to a Group: a channel per player
        self._pending_until = None  # bar at which a start/stop is pending

    def bind(self, player, definition=None, by_code=True):
        """Binds the channel to a player or a Group (S, M, R, fader and knob
        then act on all its players).

        definition: what the player should play if it has never run –
        either a synth statement like `pluck([0, 2], dur=1/2)` or a function
        that starts the player.
        """
        self.player = player
        self.definition = definition
        self.by_code = by_code
        self.group = []
        if player is not None and members(player) != [player]:
            for one in members(player):
                sub = type(self)(self.index, var=self._var, controls=self.controls)
                sub.vol, sub.pan, sub.mute, sub.amp = self.vol, self.pan, self.mute, self.amp
                sub.bind(one, by_code=by_code)
                self.group.append(sub)
            return self
        try:
            last = getattr(_player(), "_nk_last_proxy", {}).get(id(player))
            self.attach(getattr(last if last is not None else definition, "kwargs", None))
        except Exception as exc:  # binding still works for S and R
            say(0, f"{self.label} fader and knob not attached: {exc!r}")
        return self

    def attach(self, kwargs=None):
        """Makes fader, M and knob work for the bound player without anything
        in its line: the fader (and M) scale its volume through `amplify`,
        the knob sets `pan`. A line that already uses `nk[i].amp` or names
        `amplify` or `pan` itself keeps what it says."""
        if self.group:
            for sub in self.group:
                sub.attach()
            return
        player, kwargs = self.player, dict(kwargs or {})
        # A player that has never run is not a Player yet (Renardo's
        # EmptyPlayer); its first `>>` attaches it through the hook.
        if not _is_player(player):
            return
        uses_amp = any(value is self.amp for value in kwargs.values())
        if "amp" in self.controls and not uses_amp and "amplify" not in kwargs:
            player.amplify = self.amp
        if "pan" in self.controls and "pan" not in kwargs:
            player.pan = self.pan

    def update_amp(self):
        self.amp.value = 0.0 if self.mute.value else float(self.vol.value) * self.gain

    # ---- State --------------------------------------------------------------

    @property
    def label(self) -> str:
        return f"{self.tag} {self.number}"

    def _name(self):
        return name_of(self.player) or "?"

    @property
    def playing(self) -> bool:
        if self.group:
            return any(sub.playing for sub in self.group)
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
        if self.group:
            return any(sub.stop_pending for sub in self.group)
        return self.playing and bool(self.player.stopping)

    @property
    def pending(self) -> bool:
        """True while a start or stop at the bar is pending."""
        if self.group:
            return any(sub.pending for sub in self.group)
        if self._pending_until is None:
            return False
        if _clock().now() >= self._pending_until:
            self._pending_until = None
            return False
        return True

    def _no_player(self) -> bool:
        if self.player is None:
            say(1, f"{self.label} no player – {self.code}[{self.number}].bind(...)")
            return True
        return False

    def _proxy(self):
        proxy = getattr(_player(), "_nk_last_proxy", {}).get(id(self.player))
        if proxy is None and self.definition is not None and not callable(self.definition):
            proxy = self.definition
        return proxy

    # ---- Stopping -----------------------------------------------------------

    def stop_now(self):
        if self.group:
            for sub in self.group:
                sub.stop_now()
            return
        if self._no_player() or not self.playing:
            return
        self.player.stop()
        self._pending_until = None
        say(1, f"{self.label} {self._name()} stopped")

    def stop_at_bar(self):
        if self.group:
            for sub in self.group:
                sub.stop_at_bar()
            return
        if self._no_player() or not self.playing:
            return
        self.player.stop(1)
        self._pending_until = self.player.stop_point
        say(1, f"{self.label} {self._name()} stops at bar")

    def cancel_stop(self):
        if self.group:
            for sub in self.group:
                sub.cancel_stop()
            return
        if self.stop_pending:
            self.player.stopping = False
            self._pending_until = None
            say(1, f"{self.label} {self._name()} stop cancelled")

    # ---- Starting -----------------------------------------------------------

    def _launch(self, proxy, now: bool):
        unschedule(self.player)
        if now:
            # quantise=False: starts on the next step instead of the next bar
            immediate = type(proxy)(proxy.name, proxy.degree, {**proxy.kwargs, "quantise": False})
            immediate.mod = proxy.mod
            immediate.methods = list(proxy.methods)
            self.player >> immediate
            _player()._nk_last_proxy[id(self.player)] = proxy  # remember the original
        else:
            self.player >> proxy

    def start(self, now: bool = True):
        if self.group:  # each player as it last ran
            for sub in self.group:
                sub.start(now)
            return
        if self._no_player():
            return
        if self.playing:
            self.cancel_stop()
            return
        proxy = self._proxy()
        if proxy is None and callable(self.definition):
            # The function starts the player itself (at the next bar)
            unschedule(self.player)
            self.definition()
            proxy = self._proxy()
            if not now or proxy is None:
                self._pending_until = _clock().next_bar()
                say(1, f"{self.label} {self._name()} starts at bar")
                return
            self.player.stop()
        if proxy is None:
            say(
                1,
                f"{self.label} {self._name()} has no definition – "
                f"{self.code}[{self.number}].bind({self._name()}, pluck(...))",
            )
            return
        if now:
            self._launch(proxy, now=True)
            self._pending_until = None
            say(1, f"{self.label} {self._name()} started")
        else:
            self._pending_until = _clock().next_bar()
            self._launch(proxy, now=False)
            say(1, f"{self.label} {self._name()} starts at bar")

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
            for one in self.group or [self]:
                one.player.stop()
                unschedule(one.player)
                one._pending_until = None
            say(1, f"{self.label} {self._name()} start cancelled")
        elif self.playing:
            self.stop_at_bar()
        else:
            self.start(now=False)
