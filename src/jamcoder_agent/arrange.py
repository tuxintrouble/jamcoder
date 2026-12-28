"""`after(times=4, scene="verse", player=d1)`: what a block starts when it
has played so many times (no Renardo import; runtime.py gives the clock).

A block that runs collects the players it starts with `>>` and the `after`
calls in it (`Block`). When it has run, `Arranger.close` plans them. A block
with only an `after` under a scene heading is the scene's: the IDE runs it
with the scene and names the scene's players (`scene_players`), which count
as the block's.

- `bars` counts bars, as a plan of the piece does.
- `times` counts runs of the block's longest player. A run lasts until all
  of the player's lists come round together (`run_length`); a player whose
  notes or durations are random or a `var` has no fixed run, and a block
  whose players have none counts bars.
- The end is that many runs after the block's start, on the next bar line
  if it falls between two (as a pad waits for the bar).
- Half a bar before the end the IDE hears `due` and starts the target (a
  scene, a player's block, or both) at the end. One target, never a list:
  an arrangement plays the same each time.
  Without a target the block's players stop at the end.

Only while the arrangement plays (`Arranger.on`, the IDE's play / pause):
by hand (Ctrl+Enter, the launcher) blocks run without their `after`.

An `after` goes when its block runs again, when another block starts one
of its players, when all its players have stopped by the time it is due,
with `after()` in its block, and with stop all or panic (`clear`).
"""

from __future__ import annotations

import itertools
import math
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

MAX_STEPS = 4096  # a run longer than this many events counts bars
EPSILON = 1e-6


@dataclass
class Block:
    """What a block started and asked for while it ran."""

    started: list[str] = field(default_factory=list)
    asked: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Pending:
    id: int
    players: tuple[str, ...]
    times: int
    run: float | None  # beats of one run; None: bars
    start: float
    end: float
    scene: str | None
    player: str | None
    whole: bool = False  # a scene's own after: its blocks starting with it leave it be

    def event(self, state: str, **more: Any) -> dict[str, Any]:
        return {"id": self.id, "state": state, "players": list(self.players),
                "times": self.times, "run": self.run, "start": self.start, "end": self.end,
                "scene": self.scene, "player": self.player, **more}  # fmt: skip


def run_length(lengths: Iterable[int], durs: list[Any], fixed: bool = True) -> float | None:
    """Beats of one run: the steps till all lists (their `lengths`, the
    durations' among them) come round together, each as long as its
    duration (a `rest` by its `.dur`). None without a fixed run."""
    if not fixed or not durs:
        return None
    steps = math.lcm(*[n for n in lengths if n > 0], len(durs))
    if steps > MAX_STEPS:
        return None
    total = 0.0
    for i in range(steps):
        beats = _beats(durs[i % len(durs)])
        if beats is None or beats < 0:
            return None
        total += beats
    return total if total > 0 else None


def _beats(item: Any) -> float | None:
    item = getattr(item, "dur", item)  # rest(1/2)
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        try:
            return float(item)
        except (TypeError, ValueError):
            return None
    return float(item)


def end_beat(start: float, times: int, run: float | None, bar: float) -> float:
    """Where `times` runs from `start` end, on a bar line (bars from 0)."""
    end = start + times * (run if run is not None else bar)
    return math.ceil(end / bar - EPSILON) * bar


def name_of(target: Any) -> str | None:
    """A player's name: `d1` (a Renardo Player) or "d1"; None for none."""
    if target is None:
        return None
    if isinstance(target, str):
        return target or None
    found = getattr(target, "__dict__", {}).get("id")
    return str(found) if found is not None else str(target)


class Arranger:
    """The `after`s waiting. `clock()`: Renardo's clock (its meter); `schedule(fn,
    beat)`; `emit(state fields)` to the IDE; `run_of(name)`: beats of a
    player's run or None; `playing(name)`; `stop_at_bar(name)`; `report`."""

    def __init__(self, clock: Callable[[], Any],
                 schedule: Callable[[Callable[[], None], float], None],
                 emit: Callable[[dict[str, Any]], None], run_of: Callable[[str], float | None],
                 playing: Callable[[str], bool], stop_at_bar: Callable[[str], None],
                 report: Callable[[Exception], None],
                 log: Callable[[str], None] = print) -> None:  # fmt: skip
        self.clock, self.schedule, self.emit = clock, schedule, emit
        self.run_of, self.playing, self.stop_at_bar = run_of, playing, stop_at_bar
        self.report, self.log = report, log
        self.pending: dict[int, Pending] = {}
        self.on = False  # the arrangement plays; off: after() is not heeded
        self.skip = 0.0  # beats the next after counts as played (a start mid-step)
        self._ids = itertools.count(1)
        self._lock = threading.Lock()  # the clock thread and the block's thread

    def bar(self) -> float:
        """Beats per bar as Renardo's next_bar counts them."""
        meter = getattr(self.clock(), "meter", (4, 4))
        return float(meter[0]) or 4.0

    # --- a block ran ---------------------------------------------------------------

    def set_on(self, on: bool, skip: float = 0.0) -> None:
        """Play (the afters hand over) or pause (what waits goes; what plays
        plays on). `skip`: the next block's after starts that many beats in,
        as if it had played them (the IDE starts a step in the middle)."""
        self.on = bool(on)
        self.skip = max(0.0, float(skip or 0.0)) if self.on else 0.0
        if not self.on:
            self.clear()

    def close(self, block: Block, start: float) -> None:
        """The block has run from `start`: `after`s of other blocks with its
        players go, its own last `after` (if any) waits."""
        if not self.on:
            return
        started = tuple(dict.fromkeys(block.started))
        scene_of = block.asked[-1].get("scene_players") if block.asked and not started else None
        whole = bool(scene_of)  # an after in a block of its own under a scene heading
        if whole:
            started = tuple(dict.fromkeys(str(name) for name in scene_of))
        with self._lock:
            # a block without players replaces the last such after it asked for;
            # the scene's blocks, starting with its after, do not take it away
            gone = [p for p in self.pending.values()
                    if (set(p.players) & set(started)
                        and not (p.whole and not whole and abs(p.start - start) < EPSILON))
                    or (not p.players and not started and block.asked)]  # fmt: skip
            for old in gone:
                del self.pending[old.id]
        for old in gone:
            self.emit(old.event("cancelled"))
        if not block.asked:
            return
        start, self.skip = start - self.skip, 0.0  # once, for the step started mid-way
        asked = block.asked[-1]  # the last one in the block counts
        bars = asked.get("bars")
        if asked.get("times") is None and bars is None:
            return  # after(): only taken away
        if any(isinstance(asked.get(k), (list, tuple)) for k in ("scene", "player")):
            self.log("after: one scene or player, not a list")
            return
        if bars is not None:  # bars, whatever plays
            times, run = max(1, int(bars)), None
        else:
            times = max(1, int(asked["times"]))
            runs = [run for run in (self.run_of(name) for name in started) if run is not None]
            run = max(runs) if runs else None
            if started and run is None:
                self.log("after: no fixed run (random or var), counts bars")
        bar = self.bar()
        end = end_beat(start, times, run, bar)
        scene, player = asked.get("scene"), name_of(asked.get("player"))
        pending = Pending(next(self._ids), started, times, run, start, end,
                          str(scene) if scene is not None else None, player, whole)  # fmt: skip
        with self._lock:
            self.pending[pending.id] = pending
        self.emit(pending.event("set"))
        self.schedule(lambda: self._due(pending.id), end - bar / 2)

    def _due(self, key: int) -> None:
        """Half a bar before the end: the target to the IDE, or the players
        told to stop at the bar."""
        try:
            with self._lock:
                pending = self.pending.get(key)
            if pending is None:
                return
            if pending.players and not any(self.playing(p) for p in pending.players):
                self._drop(pending, "cancelled")  # stopped by hand meanwhile
                return
            if pending.scene is None and pending.player is None:
                for name in pending.players:
                    self.stop_at_bar(name)
                self._drop(pending, "stopped")
                return
            self._drop(pending, "due", beat=pending.end)
        except Exception as exc:  # the sound goes on
            self.report(exc)

    def _drop(self, pending: Pending, state: str, **more: Any) -> None:
        with self._lock:
            self.pending.pop(pending.id, None)
        self.emit(pending.event(state, **more))

    def clear(self) -> None:
        """Stop all or panic: every `after` goes."""
        with self._lock:
            gone, self.pending = list(self.pending.values()), {}
        for pending in gone:
            self.emit(pending.event("cancelled"))
