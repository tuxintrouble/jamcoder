"""Note times without the clock thread's delay (see renardo-internals.md,
"Zeitstempel der Noten schwanken").

Renardo's clock thread measures the beat, then starts a thread for the block
of events due; that thread stamps the block with
`time.time() + latency - beat_dur(beat - block.beat)`. Everything between
the beat's measurement and that `time.time()` (starting the thread, waiting
for the GIL, load) moves the block late by up to several milliseconds, from
block to block differently. A loop restarted on such a block stumbles at the
seam; live input dips.

Here the block gets a beat measured right before its stamp, by the same
formula as `TempoClock._now()` (without changing the clock): the stamp is
then the block's own time within microseconds. Renardo's code does the rest
as before. With a TimeVar as bpm, Renardo counts the beat up step by step;
there it stays as it is.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


def beat_now(clock: Any, now: float | None = None) -> float | None:
    """The beat at this moment, as `TempoClock._now()` reckons it for a fixed
    bpm; None for a TimeVar bpm (counted up step by step there)."""
    if not isinstance(clock.bpm, (int, float)):
        return None
    now = time.time() if now is None else now
    elapsed = now + float(clock.nudge) + float(clock.hard_nudge) - clock.bpm_start_time
    return float(clock.bpm_start_beat) + elapsed * clock.get_bpm() / 60.0


def install(clock: Any, report: Callable[[BaseException], None]) -> bool:
    """Put the hook in the clock; False if this Renardo has no such method."""
    run_block = getattr(clock, "_TempoClock__run_block", None)
    if run_block is None:
        return False
    failed = []

    def smoothed(block: Any, beat: Any) -> Any:
        if not failed:
            try:
                fresh = beat_now(clock)
                if fresh is not None:
                    beat = fresh
            except Exception as exc:  # Renardo's own beat then, from now on
                failed.append(exc)
                report(exc)
        return run_block(block, beat)

    clock._TempoClock__run_block = smoothed
    return True
