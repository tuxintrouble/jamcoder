"""A colour per device, for the marks of what it works (the page bar's dot,
K3 / F3 on the controls, the dot on its mode's tab).

The settings (page *devices*, *colours*) may name them:
`orange = nano, sky = apc` gives a device whose name holds "nano" (any
case) orange. The others get DEFAULT in the order they came, skipping
colours already named."""

from __future__ import annotations

from .track_colours import SCREEN as PALETTE
from .track_colours import colour_name

DEFAULT = ("orange", "sky", "magenta", "lime", "yellow", "mint")


def parse(text: str) -> list[tuple[str, str]]:
    """`orange = nano, sky = apc` as [(colour, word)]; what is no colour is left out."""
    out = []
    for part in str(text or "").split(","):
        colour, _, word = part.partition("=")
        name = colour_name(colour.strip())
        if name and word.strip():
            out.append((name, word.strip().lower()))
    return out


def colour_of(device: str, order: list[str], rules: list[tuple[str, str]]) -> str:
    """The colour (#rrggbb) of `device`; `order` the devices as they came."""
    for colour, word in rules:
        if word in device.lower():
            return PALETTE[colour]
    named = {c for c, _w in rules}
    free = [c for c in DEFAULT if c not in named] or list(DEFAULT)
    unnamed = [d for d in order if not any(w in d.lower() for _c, w in rules)]
    at = unnamed.index(device) if device in unnamed else len(unnamed)
    return PALETTE[free[at % len(free)]]
