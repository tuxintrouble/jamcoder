"""The level meters' scale, for the strips and the pictures in the editor (no Tk)."""

from __future__ import annotations

import math

FLOOR = -60.0  # dB at the bar's foot
CLIP = 0.999  # a peak from here on clips
# dB -> height up the bar, as DAW meters: the top spread out, where it matters
METER_SCALE = ((FLOOR, 0.0), (-24.0, 0.3), (-12.0, 0.55), (0.0, 1.0))


def unit_of_db(db: float) -> float:
    for (lo_db, lo), (hi_db, hi) in zip(METER_SCALE, METER_SCALE[1:], strict=False):
        if db <= hi_db:
            return lo + (hi - lo) * (max(db, lo_db) - lo_db) / (hi_db - lo_db)
    return 1.0


def meter_unit(level: float) -> float:
    """0..1 up the bar for a level (0..1 amplitude), on the meter's dB scale."""
    if level <= 0:
        return 0.0
    return unit_of_db(20 * math.log10(level))


def level_of(levels: dict[str, list[float]], names: list[str]) -> tuple[float, float]:
    """(peak, rms) of a strip: a group's as measured together ("d1+d2"), or
    the loudest of its players while nobody has measured that."""
    names = [name for name in names if name]  # a view without a player
    found = [levels["+".join(names)]] if "+".join(names) in levels else []
    found = found or [levels[name] for name in names if name in levels]
    return max((v[0] for v in found), default=0.0), max((v[1] for v in found), default=0.0)
