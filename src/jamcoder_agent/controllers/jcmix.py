"""The mixer without a device (runs in the Renardo process): a strip per
launcher column, for the IDE's mixer view.

Its strips are the columns the IDE sends (`set_columns`), as on a pad
controller. Nothing happens to a player until a strip is touched: then its
volume goes through `amplify` and its pan through `pan`, as on a device
(mixer.py). A player that a device's strip already mixes is that strip's:
the view moves that strip, so device and view never pull against each
other. Mute and solo are the editor's (runtime.player_action). Never raises
into Renardo.
"""

from __future__ import annotations

import threading

from ..protocol import FADER_UNITY, fader_gain
from . import mixer as _mixers
from . import name_of
from .mixer import MixerStrip

STRIPS = 64  # four banks of 16 (a device file may say 16 columns), eight of 8


class ViewStrip(MixerStrip):
    """A strip that leaves its player alone until it is moved (`live`)."""

    live = False

    def attach(self, kwargs=None):
        if self.live:
            super().attach(kwargs)

    def go_live(self, kwargs=None) -> None:
        self.live = True
        for sub in self.group:
            sub.live = True
        self.attach(kwargs)


class Mix:
    def __init__(self, var=None, strips: int = STRIPS) -> None:
        if var is None:
            from .controls import StateVar as var
        self.strips = [ViewStrip(i, 1.0, var=var) for i in range(strips)]
        for strip in self.strips:
            strip.tag, strip.code = "[mixer] strip", "jcmix"
        self.names: list[str] = [""] * strips
        self._kept: dict[str, tuple[float, float]] = {}  # name: (vol, pan), column or not
        self.gain = 1.0  # every strip's volume times this (stays 1: the master is the output's)
        self.master_level = FADER_UNITY  # the master fader's place, 0..1 (0 dB here)
        self.on_master = None  # the runtime's: scales the server's output (meters.py)
        self.master_pan = 0.0  # the output's balance, -1 .. 1
        self.on_master_pan = None  # the runtime's: pans the server's output
        self._lock = threading.RLock()
        _mixers.register(self)

    # --- what the `>>` hook looks at (mixer.py) -------------------------------------

    def mixer_strips(self) -> list:
        """The strips no device mixes (they attach only once moved)."""
        return [s for s in self.strips if s.live and not self.owner(s)]

    def owner(self, strip: MixerStrip) -> MixerStrip | None:
        """A device's strip that mixes the same player or group, if any."""
        if strip.player is None:
            return None
        for device in list(_mixers._mixers):
            if not isinstance(device, Mix):  # devices only: mixers ask each other forever
                found = _mixing(device, strip.player)
                if found is not None:
                    return found
        return None

    # --- the columns -----------------------------------------------------------------

    def set_columns(self, names: list[str], players: list) -> None:
        """The launcher's columns ("" for none) and their players or groups.
        A name keeps its level and pan when its column moves, or comes back."""
        count = len(self.strips)
        with self._lock:
            for name, strip in zip(self.names, self.strips, strict=True):
                if name and strip.live:
                    self._kept[name] = (strip.vol.value, strip.pan.value)
            self.names = (list(names) + [""] * count)[:count]
            found = (list(players) + [None] * count)[:count]
            for name, strip, player in zip(self.names, self.strips, found, strict=True):
                if player is None:
                    strip.player, strip.group = None, []
                    strip.live = False
                elif strip.player is not player:
                    strip.live = False
                    strip.renew()  # the player before keeps its volume
                    strip.bind(player, by_code=False)
                    level = self._kept.get(name, (FADER_UNITY, 0.0))  # else as written
                    strip.vol.value, strip.pan.value = level
                    strip.gain = self.gain
                    strip.update_amp()
                    if name in self._kept and self.owner(strip) is None:
                        self._live(strip)

    def levels(self, levels: dict[str, tuple[float, float]]) -> None:
        """{name: (vol, pan)}: the mix of a set. A name without a column gets
        its level when the column comes."""
        with self._lock:
            for name, (vol, pan) in levels.items():
                vol, pan = max(0.0, min(1.0, float(vol))), max(-1.0, min(1.0, float(pan)))
                self._kept[name] = (vol, pan)
                for index, column in enumerate(self.names):
                    if column == name:
                        self.set(index, "vol", vol)
                        self.set(index, "pan", pan)

    @staticmethod
    def _live(strip: ViewStrip) -> None:
        last = getattr(_mixers._player(), "_jc_last_proxy", {}).get(id(strip.player))
        strip.go_live(getattr(last, "kwargs", None))

    # --- input from the view ---------------------------------------------------------

    def _target(self, index: int) -> MixerStrip:
        """The strip a move acts on: a device's, or this one, attached now."""
        strip = self.strips[index]
        owner = self.owner(strip)
        if owner is not None:
            return owner
        if not strip.live:
            self._live(strip)
        return strip

    def set(self, index: int, kind: str, value: float) -> None:
        """ "vol" 0 … 1 or "pan" -1 … 1 of strip `index` (0-based)."""
        with self._lock:
            if not 0 <= index < len(self.strips) or self.strips[index].player is None:
                return
            strip = self._target(index)
            if kind == "vol":
                strip.vol.value = max(0.0, min(1.0, float(value)))
                strip.update_amp()
            elif kind == "pan":
                strip.pan.value = max(-1.0, min(1.0, float(value)))

    def master(self, value: float) -> None:
        """The master fader: the whole output times `value`, after every
        player (meters.py), so also what no strip mixes."""
        self.master_level = max(0.0, min(1.0, float(value)))
        hook = self.on_master
        if hook is not None:
            try:
                hook(fader_gain(self.master_level))
            except Exception as exc:  # the sound goes on as it was
                print(f"[jcmix] master: {exc!r}", flush=True)

    def pan_master(self, value: float) -> None:
        """The master's pan knob: the output's balance, -1 (left) .. 1."""
        self.master_pan = max(-1.0, min(1.0, float(value)))
        hook = self.on_master_pan
        if hook is not None:
            try:
                hook(self.master_pan)
            except Exception as exc:  # the sound goes on as it was
                print(f"[jcmix] master pan: {exc!r}", flush=True)

    def press(self, index: int, button: str) -> None:
        """ "S" stop / start now, "R" at the bar."""
        with self._lock:
            if not 0 <= index < len(self.strips) or self.strips[index].player is None:
                return
            strip = self.owner(self.strips[index]) or self.strips[index]
            if button == "S":
                strip.toggle_now()
            elif button == "R":
                strip.toggle_at_bar()

    # --- what the view shows -----------------------------------------------------------

    def snapshot(self) -> list[dict]:
        """A dict per column that has a name: its name, the players in it,
        volume, pan, whether it plays, stops or waits for the bar, and the
        device whose strip mixes it ("" for none)."""
        out = []
        with self._lock:
            for index, (name, strip) in enumerate(zip(self.names, self.strips, strict=True)):
                if not name:
                    continue
                shown = self.owner(strip) or strip
                bound = strip.player is not None
                out.append(
                    {
                        "strip": index + 1,
                        "name": name,
                        "players": [name_of(p.player) for p in strip.group] or [name],
                        "vol": float(shown.vol.value),
                        "pan": float(shown.pan.value),
                        "playing": bound and strip.playing,
                        "stopping": bound and strip.stop_pending,
                        "pending": bound and strip.pending,
                        "device": shown.tag if shown is not strip else "",
                    }
                )
        return out


def _mixing(device, player) -> MixerStrip | None:
    """The strip of `device` that mixes `player`; a broken device mixes nothing."""
    try:
        strips = list(device.mixer_strips())
    except Exception:
        return None
    return next((s for s in strips if s.player is player and "amp" in s.controls), None)


_shared: Mix | None = None


def shared(var=None) -> Mix:
    """The one mixer the view and every device in a mixer role share. `var`
    makes its values the first time (tests and the IDE's offline backend
    have no Renardo)."""
    global _shared
    if _shared is None:
        _shared = Mix(var=var)
    return _shared
