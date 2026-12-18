"""One spacing grid and two type sizes for the views (mixer, player view,
launcher; audit U23, U24), so they look calm side by side.

Spacing steps of 8 px: `PAD` inside a view and between its parts, `GROUP`
between groups (banks, pages), `TIGHT` inside one control (stacked
buttons). Vertically the heads take half a step (`HALF`): the views stay
low, the code comes first.

Two sizes: `HEAD_FONT` for what names a thing (the view, a player, a strip,
a column, the S R M letters), `VALUE_FONT` for values and labels, which are
dimmed (theme "muted").
"""

from __future__ import annotations

from .theme import FONT_FAMILY, UI_FONT_FAMILY

PAD = 8
GROUP = 16
HALF = 4
TIGHT = 2
HEAD_FONT = (UI_FONT_FAMILY, 10, "bold")
VALUE_FONT = (FONT_FAMILY, 8)
SIGN_FONT = (FONT_FAMILY, 13)  # the strip's ↳ and ▤: signs read small at the type sizes
