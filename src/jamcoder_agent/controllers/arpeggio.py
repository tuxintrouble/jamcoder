"""The keyboard's arpeggiator: held keys played one after another, in step
with Renardo's clock.

Every step lies on the clock's grid, on whole multiples of the step from
beat 0, as a Player with that `dur` would play them; the first key waits for
the next one (pressed just after a step, it still plays that one). Each
step goes out a little ahead with the time it is to be heard, so it lands
exactly on the grid. That is also why a Player made from it can take over
without a seam (`phase` says which note falls on which step).

    jckey.arp.on = True
    jckey.arp.set(pattern="up-down", rate="1/16", octaves=2, gate=0.5, swing=0.2)
    jckey.arp.set(pattern="trance")   # one of RIFFS: a ready-made figure
    jckey.arp.latch = True            # the chord plays on when the keys are let go

Runs inside the Renardo process; standard library only.
"""

from __future__ import annotations

import math
import random
import threading
import time
from collections.abc import Callable
from typing import Any

# Figures of 4, 8 or 16 steps, each step as (key, octaves up). They
# are built on three keys, low to high: 0 is the lowest. `_riff` says what
# they make of fewer and of more keys.
RIFFS: dict[str, tuple[tuple[int, int], ...]] = {
    # a bass in octaves that walks up the chord
    "disco": ((0, 0), (0, 1), (0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)),
    # low, high, middle, high: a piano's left hand
    "alberti": ((0, 0), (2, 0), (1, 0), (2, 0)),
    # 1 5 8 10 12 and back: wide broken chords
    "ballad": ((0, 0), (2, 0), (0, 1), (1, 1), (2, 1), (1, 1), (0, 1), (2, 0)),
    # 3 + 3 + 2 steps, each group from the lowest key
    "tresillo": ((0, 0), (1, 0), (2, 0), (0, 0), (1, 0), (2, 0), (0, 0), (1, 0)),
    # the lowest key on every second step, a line above it
    "pedal": ((0, 0), (1, 0), (0, 0), (2, 0), (0, 0), (0, 1), (0, 0), (2, 0)),
    # two keys up, one back, through two octaves
    "zigzag": ((0, 0), (2, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 1), (2, 1)),
    # threes falling from the octave against the beat, a turn at the end
    "trance": (
        (0, 1), (2, 0), (1, 0), (0, 1), (2, 0), (1, 0), (0, 1), (2, 0),
        (1, 0), (0, 1), (2, 0), (1, 0), (0, 1), (2, 0), (0, 0), (1, 0),
    ),
    # mostly the lowest key, with leaps to its octave
    "acid": (
        (0, 0), (0, 0), (0, 1), (0, 0), (1, 0), (0, 0), (0, 1), (2, 0),
        (0, 0), (0, 0), (0, 1), (0, 0), (2, 0), (0, 1), (1, 0), (0, 1),
    ),
}  # fmt: skip
PATTERNS = ("up", "down", "up-down", "random", "played", "chord", *RIFFS)
# beats a step lasts; coarse to fine, the order a knob goes through them
RATES = {
    "1/4": 1.0,
    "1/4T": 2 / 3,
    "1/8": 0.5,
    "1/8T": 1 / 3,
    "1/16": 0.25,
    "1/16T": 1 / 6,
    "1/32": 0.125,
}
VELOCITIES = ("played", "fixed")
FIXED_VELOCITY = 100
MIN_GATE = 0.05  # of a step: shorter would click
GATHER_SECONDS = 0.03  # the keys of a chord never go down quite together
LOOKAHEAD_SECONDS = 0.05  # a step goes out this early, with its time to sound
WAIT_SECONDS = 0.05  # the longest the thread sleeps without looking again
LATE_SECONDS = 0.05  # a step later than this is skipped (a jump of the clock)

Step = tuple[tuple[int, ...], tuple[int, ...]]  # (notes, velocities) of one step


def sequence(keys: list[tuple[int, int]], pattern: str, octaves: int = 1) -> list[Step]:
    """The steps the held `keys` ((note, velocity), in the order pressed)
    make. "random" gives the steps of "up" to pick from. Every other pattern
    plays through, then again an octave higher, for each of the `octaves`;
    "down" and "up-down" run over all of them in one go."""
    octaves = max(1, int(octaves))
    if not keys:
        return []
    if pattern == "chord":
        ordered = sorted(keys)
        return [
            (tuple(n + 12 * o for n, _ in ordered), tuple(v for _, v in ordered))
            for o in range(octaves)
        ]
    if pattern in RIFFS:
        figure = _riff(sorted(keys), RIFFS[pattern])
        return [((n + 12 * o,), (v,)) for o in range(octaves) for n, v in figure]
    ordered = list(keys) if pattern == "played" else sorted(keys)
    up = [((n + 12 * o,), (v,)) for o in range(octaves) for n, v in ordered]
    if pattern == "down":
        return up[::-1]
    if pattern == "up-down":
        return up + up[-2:0:-1]  # the top and the bottom only once
    return up


def _riff(
    keys: list[tuple[int, int]], figure: tuple[tuple[int, int], ...]
) -> list[tuple[int, int]]:
    """The (note, velocity) steps `figure` makes of `keys`, low to high.

    Only notes of the chord sound. Two keys: the third is the lowest an
    octave up (C G: C G C'). One: it is the second, too (C C C'). More than
    three: the figure plays again for the next two, over the same lowest
    key, until every key had its turn (C E G B: C E G, then C E B)."""
    low, upper = keys[0], keys[1:]
    top = (low[0] + 12, low[1])
    if not upper:
        hands = [[low, low, top]]
    elif len(upper) == 1:
        hands = [[low, *upper, top]]
    else:  # the last pair may take a key again: C E G B ends on E B
        pairs = [(i, (i + 1) % len(upper)) for i in range(0, len(upper), 2)]
        hands = [[low, *sorted((upper[i], upper[j]))] for i, j in pairs]
    return [(hand[key][0] + 12 * o, hand[key][1]) for hand in hands for key, o in figure]


def rate_beats(rate: str) -> float:
    return RATES.get(str(rate), 0.25)


def rate_from(value: float) -> str:
    """A knob (0..1) as a step: turned up, faster."""
    names = list(RATES)
    return names[min(len(names) - 1, int(max(0.0, min(1.0, value)) * len(names)))]


def gate_from(value: float) -> float:
    return round(MIN_GATE + (1.0 - MIN_GATE) * max(0.0, min(1.0, value)), 2)


class Arpeggiator:
    """Plays the held keys as steps. `play(notes, velocities, sus_beats,
    at, beat)` sends one step: `at` the wall time it is to be heard (0: at
    once), `beat` the beat it stands for. `clock()` gives (the beat heard
    now, beats per minute)."""

    def __init__(
        self,
        play: Callable[[tuple, tuple, float, float, float], None],
        clock: Callable[[], tuple[float, float]],
        say: Callable[[int, str], None] = lambda level, text: None,
        run: bool = True,
    ) -> None:
        """`run`: a thread of its own plays the steps (tests call `_turn`)."""
        self._play, self._clock, self._say = play, clock, say
        self._run_thread = run
        self.pattern = "up"
        self.rate = "1/16"
        self.octaves = 1
        self.gate = 0.5  # of a step
        self.swing = 0.0  # 0..1: every second step later, by up to half a step
        self.velocity = "played"
        self.latch = False
        self.controls: dict[str, Any] = {}  # "rate" / "gate" -> a Control (raw 0..1)
        self.sources: dict[str, str] = {}  # the same as code ("jckey.cc(21)")
        self._raws: dict[str, float] = {}  # what each knob said last
        self._on = False
        self._held: dict[int, int] = {}  # keys down now, in the order pressed
        self._chord: dict[int, int] = {}  # what plays
        self._ignored: set[int] = set()  # keys down when a Player took over
        self._pedal = False
        self._index = 0  # the next step of the sequence
        self._step: int | None = None  # the next step on the grid (beats / rate)
        self._fresh = False  # the first key: play it at once
        self._until = math.inf  # a Player takes over from this beat
        self._random = random.Random()
        self._cond = threading.Condition()
        self._thread: threading.Thread | None = None
        self._closed = False

    # --- settings -------------------------------------------------------------

    @property
    def on(self) -> bool:
        return self._on

    @on.setter
    def on(self, value: bool) -> None:
        with self._cond:
            self._on = bool(value)
            if not self._on:
                self._chord.clear()
                self._step = None
            self._cond.notify_all()
        if self._on:
            self._start()

    def set(self, **settings: Any) -> Arpeggiator:
        """pattern, rate, octaves, gate, swing, velocity, latch (and on)."""
        with self._cond:
            if "pattern" in settings and settings["pattern"] in PATTERNS:
                self.pattern = str(settings["pattern"])
            if "rate" in settings and settings["rate"] in RATES and settings["rate"] != self.rate:
                self.rate = str(settings["rate"])
                self._step = None  # the grid changes: the next step anew
            if "octaves" in settings:
                self.octaves = max(1, min(4, int(settings["octaves"])))
            if "gate" in settings:
                self.gate = max(MIN_GATE, min(1.0, float(settings["gate"])))
            if "swing" in settings:
                self.swing = max(0.0, min(1.0, float(settings["swing"])))
            if "velocity" in settings and settings["velocity"] in VELOCITIES:
                self.velocity = str(settings["velocity"])
            if "latch" in settings:
                self.latch = bool(settings["latch"])
                if not self.latch and not self._pedal:
                    self._chord = dict(self._held)
            self._cond.notify_all()
        if "on" in settings:
            self.on = bool(settings["on"])
        return self

    def _controlled(self) -> None:
        """Knobs bound to the step and the gate move them when they move
        (under the lock); a choice made in between holds until then."""
        rate = getattr(self.controls.get("rate"), "raw", None)
        if rate is not None and rate != self._raws.get("rate"):
            self._raws["rate"] = rate
            if rate_from(rate) != self.rate:
                self.rate, self._step = rate_from(rate), None
        gate = getattr(self.controls.get("gate"), "raw", None)
        if gate is not None and gate != self._raws.get("gate"):
            self._raws["gate"] = gate
            self.gate = gate_from(gate)

    # --- keys -----------------------------------------------------------------

    def press(self, note: int, velocity: int) -> None:
        with self._cond:
            note = int(note)
            self._ignored.discard(note)
            if not self._held and self.latch:
                self._chord.clear()  # a new chord, after all keys were let go
            self._held[note] = int(velocity)
            self._chord[note] = int(velocity)
            if len(self._chord) == 1:  # nothing played: start
                self._fresh, self._index, self._step = True, 0, None
                self._until = math.inf
            self._cond.notify_all()
        self._start()

    def release(self, note: int) -> None:
        with self._cond:
            note = int(note)
            self._held.pop(note, None)
            self._ignored.discard(note)
            if not self.latch and not self._pedal:
                self._chord.pop(note, None)
            self._cond.notify_all()

    def sustain(self, down: bool) -> None:
        """The pedal: keys let go stay in the chord until it comes up."""
        with self._cond:
            self._pedal = bool(down)
            if not self._pedal and not self.latch:
                self._chord = {n: v for n, v in self._chord.items() if n in self._held}
            self._cond.notify_all()

    def clear(self) -> None:
        """Stop the chord; keys still down stay silent until pressed again."""
        with self._cond:
            self._ignored = set(self._held)
            self._held.clear()
            self._chord.clear()
            self._step = None
            self._cond.notify_all()

    def hand_over(self, beat: float) -> None:
        """A Player plays the arpeggio from `beat` on: up to there it plays,
        then it stops."""
        with self._cond:
            self._until = float(beat)
            self._cond.notify_all()

    def ignores(self, note: int) -> bool:
        return int(note) in self._ignored

    def steps(self) -> list[Step]:
        with self._cond:
            return sequence(list(self._chord.items()), self.pattern, self.octaves)

    def snapshot(self) -> dict[str, Any]:
        with self._cond:
            self._controlled()  # a knob turned shows before the next step
            steps = sequence(list(self._chord.items()), self.pattern, self.octaves)
            # the step `index` sounds on grid step `index - phase`
            phase = self._index - self._step if self._step is not None else 0
            return {
                "on": self._on,
                "pattern": self.pattern,
                "rate": self.rate,
                "octaves": self.octaves,
                "gate": round(self.gate, 2),
                "swing": round(self.swing, 2),
                "velocity": self.velocity,
                "latch": self.latch,
                "steps": [[list(n), list(v)] for n, v in steps],
                "phase": phase,
                "sources": dict(self.sources),
            }

    # --- the steps ------------------------------------------------------------

    def _start(self) -> None:
        with self._cond:
            if self._thread is not None or self._closed or not self._run_thread:
                return
            self._thread = threading.Thread(target=self._run, name="live-arp", daemon=True)
            self._thread.start()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._chord.clear()
            self._cond.notify_all()

    def _pick(self, steps: list[Step]) -> Step:
        """The next step (under the lock)."""
        if self.pattern == "random":
            step = self._random.choice(steps)
        else:
            step = steps[self._index % len(steps)]
        self._index += 1
        if self.velocity == "fixed":
            step = (step[0], tuple(FIXED_VELOCITY for _ in step[0]))
        return step

    def _run(self) -> None:
        while True:
            try:
                if not self._turn():
                    return
            except Exception as exc:  # the next step tries again; Renardo goes on
                self._say(1, f"arpeggio: {exc!r}")
                time.sleep(WAIT_SECONDS)

    def _turn(self) -> bool:
        """One look: wait, or play a step. False: closed."""
        with self._cond:
            while not self._closed and not (self._on and self._chord):
                self._cond.wait()
            if self._closed:
                return False
            fresh = self._fresh
        if fresh:  # the first key: the rest of the chord comes with it
            time.sleep(GATHER_SECONDS)
        beat, bpm = self._clock()
        spb = 60.0 / max(bpm, 1e-6)
        with self._cond:
            if not (self._on and self._chord) or self._closed:
                return not self._closed
            self._controlled()
            rate = rate_beats(self.rate)
            steps = sequence(list(self._chord.items()), self.pattern, self.octaves)
            if self._fresh:  # the first key: on the next step of the grid, as the others
                self._fresh = False
                late = LATE_SECONDS / spb  # a key just after a step still plays it, at once
                self._step = math.ceil((beat - late) / rate - 1e-6)
                if self._step * rate < beat:
                    step = self._pick(steps)
                    play = (step, 0.0, self._step * rate)
                    self._step += 1
                else:
                    self._cond.notify_all()
                    return True  # the next look waits for it
            else:
                if self._step is None:
                    self._step = math.floor(beat / rate + 1e-6) + 1
                at_beat = self._step * rate
                if at_beat >= self._until:  # a Player has it from here
                    self._ignored |= set(self._held)
                    self._held.clear()
                    self._chord.clear()
                    self._step, self._until = None, math.inf
                    return True
                heard = at_beat + (self.swing * rate / 2 if self._step % 2 else 0.0)
                wait = (heard - beat) * spb
                if wait > LOOKAHEAD_SECONDS:
                    self._cond.wait(min(wait - LOOKAHEAD_SECONDS, WAIT_SECONDS))
                    return True
                if wait < -LATE_SECONDS:  # the clock jumped: on from now
                    self._step = math.floor(beat / rate + 1e-6) + 1
                    return True
                step = self._pick(steps)
                self._step += 1
                play = (step, time.time() + wait, at_beat)
            sus = max(MIN_GATE, self.gate) * rate
        (notes, velocities), at, at_beat = play
        self._play(notes, velocities, sus, at, at_beat)
        return True
