"""Colour arithmetic without Tk: OKLCH, contrast and distance.

OKLCH (Björn Ottosson's Oklab in polar form) is a colour space in which equal
steps look equal: two colours of the same L look equally bright, whatever
their hue. Themes are made in it (see theme_maker.py). Colours come and go as
"#rrggbb"; lightness L is 0..1, chroma C about 0..0.37, hue h in degrees.
"""

from __future__ import annotations

import math

Lch = tuple[float, float, float]


def _rgb(colour: str) -> tuple[float, float, float]:
    return tuple(int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, x)) * 255):02x}" for x in rgb)


def _linear(x: float) -> float:
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _gamma(x: float) -> float:
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def oklab(colour: str) -> tuple[float, float, float]:
    r, g, b = (_linear(x) for x in _rgb(colour))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _from_oklab(lightness: float, a: float, b: float) -> tuple[float, float, float]:
    """Linear sRGB, possibly outside 0..1."""
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )


def oklch(colour: str) -> Lch:
    lightness, a, b = oklab(colour)
    chroma = math.hypot(a, b)
    hue = math.degrees(math.atan2(b, a)) % 360 if chroma > 1e-4 else 0.0
    return lightness, chroma, hue


def _inside(rgb, slack: float = 1e-4) -> bool:
    return all(-slack <= x <= 1 + slack for x in rgb)


def from_oklch(lightness: float, chroma: float, hue: float) -> str:
    """The colour, its chroma lowered as far as sRGB needs: lightness and hue
    stay, so a colour too vivid for the screen keeps its brightness."""
    lightness = max(0.0, min(1.0, lightness))
    chroma = max(0.0, chroma)

    def rgb(c: float):
        h = math.radians(hue)
        return _from_oklab(lightness, c * math.cos(h), c * math.sin(h))

    if not _inside(rgb(chroma)):
        low, high = 0.0, chroma
        for _ in range(24):
            middle = (low + high) / 2
            low, high = (middle, high) if _inside(rgb(middle)) else (low, middle)
        chroma = low
    return _hex(_gamma(x) for x in rgb(chroma))


def luminance(colour: str) -> float:
    r, g, b = (_linear(x) for x in _rgb(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, other: str) -> float:
    """WCAG 2 contrast ratio, 1 (same) to 21 (black on white)."""
    a, b = sorted((luminance(one), luminance(other)))
    return (b + 0.05) / (a + 0.05)


def distance(one: str, other: str) -> float:
    """How different two colours look (Euclid in Oklab); about 0.02 is just
    seen side by side."""
    return math.dist(oklab(one), oklab(other))


def hue_gap(one: float, other: float) -> float:
    """Degrees between two hues, 0..180."""
    gap = abs(one - other) % 360
    return min(gap, 360 - gap)


def readable(colour: str, against: str, ratio: float) -> str:
    """`colour` with its lightness moved away from `against` just as far as
    needed for `ratio` (hue kept, chroma as far as the screen allows). Moves
    the other way if that way cannot get there; at worst black or white."""
    if contrast(colour, against) >= ratio:
        return colour
    lightness, chroma, hue = oklch(colour)
    ground = oklch(against)[0]
    ways = (1.0, 0.0) if lightness >= ground else (0.0, 1.0)
    for end in ways:
        if contrast(from_oklch(end, chroma, hue), against) < ratio:
            continue
        near, far = lightness, end
        for _ in range(24):  # the nearest lightness that still reads
            middle = (near + far) / 2
            if contrast(from_oklch(middle, chroma, hue), against) >= ratio:
                far = middle
            else:
                near = middle
        return from_oklch(far, chroma, hue)
    return max(("#000000", "#ffffff"), key=lambda end: contrast(end, against))
