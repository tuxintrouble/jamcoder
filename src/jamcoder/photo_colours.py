"""A recipe's colours suggested by a photo whose mood one likes.

The photo comes in small and smoothed (some 64 px a side: details and noise
gone, the mood left). Its pixels fall into a few groups of like colour
(k-means in Oklab, where distance is what the eye sees); each group has its
share of the picture. From the groups come, by rules:

- the ground: a large, calm group (the mood);
- the accent: the most vivid group that is not a speck;
- the second: of the other vivid groups the one whose hue is farthest from
  the accent.

`suggestions` gives several such choices, weighed differently (area against
vividness, the two accents swapped, another ground): "try again" goes to
the next. The same photo gives the same list. A photo of fog may have no
vivid group: then its suggestions have no accent, and one picks it by hand.

No Tk and no Pillow here; `load` reads the picture with either.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .colour_math import distance, from_oklch, hue_gap, oklab, oklch
from .theme_maker import VIVID

GROUPS = 8
ROUNDS = 12
SIDE = 96  # the photo's longer side, smoothed down to this (small flowers stay)
SPECK = 0.006  # a group smaller than this share is a speck, no accent (a flower is one)
SOFT = 0.035  # chroma of a soft accent, when a photo has no vivid colour
CALM = 0.08  # chroma at which a ground counts as half calm
SHINE = 0.68  # an accent from a photo at least this light (dark's orange: 0.77)
ALIKE = 0.04  # colours closer than this count as the same in a suggestion
DIM = 0.35  # a group darker than this does not lead as the accent
APART_HUE = 40.0  # degrees between accent and second at least


@dataclass(frozen=True)
class Group:
    colour: str
    share: float
    lightness: float
    chroma: float
    hue: float


@dataclass(frozen=True)
class Suggestion:
    ground: str | None
    accent: str | None
    second: str | None


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def groups(pixels: list[tuple[int, int, int]], count: int = GROUPS) -> list[Group]:
    """The photo's colour groups, largest first."""
    if not pixels:
        return []
    labs = [oklab(_hex(p)) for p in pixels]
    # start: the most common colour's neighbourhood, then each next the pixel
    # farthest from all so far: a small vivid patch gets a group of its own
    count = min(count, len(set(pixels)))
    middle = tuple(sorted(lab[d] for lab in labs)[len(labs) // 2] for d in range(3))
    centres = [min(labs, key=lambda lab: math.dist(lab, middle))]
    far = [math.dist(lab, centres[0]) for lab in labs]
    while len(centres) < count:
        pick = max(range(len(labs)), key=lambda i: far[i])
        centres.append(labs[pick])
        far = [min(f, math.dist(lab, labs[pick])) for f, lab in zip(far, labs, strict=True)]
    members: list[list[int]] = [[] for _ in centres]
    for _ in range(ROUNDS):
        members = [[] for _ in centres]
        for i, lab in enumerate(labs):
            nearest = min(range(len(centres)), key=lambda k: math.dist(lab, centres[k]))
            members[nearest].append(i)
        moved = []
        for k, found in enumerate(members):
            if not found:
                moved.append(centres[k])
                continue
            moved.append(tuple(sum(labs[i][d] for i in found) / len(found) for d in range(3)))
        if moved == centres:
            break
        centres = moved
    out = []
    for found in members:
        if not found:
            continue
        rgb = [sum(pixels[i][d] for i in found) / len(found) for d in range(3)]
        colour = _hex(rgb)
        lightness, a, b = oklab(colour)
        chroma = math.hypot(a, b)
        hue = math.degrees(math.atan2(b, a)) % 360 if chroma > 1e-4 else 0.0
        out.append(Group(colour, len(found) / len(pixels), lightness, chroma, hue))
    return sorted(out, key=lambda g: -g.share)


def light(found: list[Group]) -> bool:
    """A light photo: it suggests the light mode."""
    return sum(g.lightness * g.share for g in found) > 0.6


def _grounds(found: list[Group]) -> list[Group]:
    return sorted(found, key=lambda g: -g.share / (1 + g.chroma / CALM))


def _accents(found: list[Group], area: float) -> list[Group]:
    """Vivid groups that are no specks, the best first; `area` how much a
    group's size counts against its vividness (0: not at all). Vividness
    counts twice, and a light colour beats a dark one of the same chroma: a
    knob must shine. A photo with no vivid group but some colour (a pale
    sky) offers its most coloured groups, as soft accents."""
    for least in (VIVID, SOFT):
        vivid = [g for g in found if g.chroma >= least and g.share >= SPECK]
        if vivid:
            return sorted(vivid, key=lambda g: -(g.chroma**2 * g.share**area * (0.2 + g.lightness)))
    return []


def _second(found: list[Group], accent: Group, ground: Group | None) -> Group | None:
    """The second accent: another vivid hue, far from the accent's; in a photo
    of one hue (a teal sky) another shade of it, so the selection keeps the
    mood instead of the accent's opposite."""
    others = [
        g for g in found
        if g is not accent and g is not ground and g.share >= SPECK and g.chroma >= SOFT
    ]  # fmt: skip
    apart = [
        g for g in others if g.chroma >= VIVID * 0.8 and hue_gap(g.hue, accent.hue) >= APART_HUE
    ]
    if apart:
        return max(apart, key=lambda g: hue_gap(g.hue, accent.hue) * g.chroma * g.share**0.3)
    shades = [g for g in others if abs(g.lightness - accent.lightness) >= 0.08]
    return max(shades, key=lambda g: g.chroma * g.share**0.3) if shades else None


def shining(colour: str) -> str:
    """A colour from a dark corner of a photo, lit up: same hue, a little more
    vivid, light enough for a knob to shine as dark's orange does."""
    lightness, chroma, hue = oklch(colour)
    if lightness >= SHINE:
        return colour
    return from_oklch(SHINE, chroma * 1.25, hue)


def _could_lead(group: Group) -> bool:
    """A second accent that could be the accent itself: vivid, no speck, not
    nearly black (lit up, such a colour stays dull)."""
    return group.chroma >= VIVID and group.share >= SPECK and group.lightness >= DIM


def suggestions(found: list[Group]) -> list[Suggestion]:
    """Ways to read the photo, the likeliest first, none twice. The accent
    and the second swapped come after all the others."""
    if not found:
        return []
    grounds = _grounds(found)[:2]
    first: list[Suggestion] = []
    swapped: list[Suggestion] = []
    for ground in grounds:
        for area in (0.4, 0.15, 0.8):
            for accent in _accents(found, area)[:2]:
                if accent is ground:
                    continue
                second = _second(found, accent, ground)
                first.append(Suggestion(ground.colour, shining(accent.colour),
                                        second and second.colour))  # fmt: skip
                if second is not None and _could_lead(second):
                    swapped.append(Suggestion(ground.colour, shining(second.colour), accent.colour))
        if not _accents(found, 0.4):
            first.append(Suggestion(ground.colour, None, None))
    unique: list[Suggestion] = []
    for suggestion in first + swapped:
        if not any(_alike(suggestion, kept) for kept in unique):
            unique.append(suggestion)
    return unique


def _alike(one: Suggestion, other: Suggestion) -> bool:
    """Two suggestions one would not tell apart: each colour close to its pair."""
    for a, b in ((one.ground, other.ground), (one.accent, other.accent),
                 (one.second, other.second)):  # fmt: skip
        if (a is None) != (b is None):
            return False
        if a is not None and distance(a, b) > ALIKE:
            return False
    return True


def load(path: str | Path, root=None) -> list[tuple[int, int, int]]:
    """The photo's pixels, smoothed down to SIDE: with Pillow any picture,
    else what Tk reads itself (PNG, GIF). Raises OSError if it cannot."""
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        with Image.open(path) as picture:
            small = picture.convert("RGB")
            small.thumbnail((SIDE, SIDE), Image.Resampling.BOX)  # BOX: an average, smooth
            raw = small.tobytes()
            return [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]
    import tkinter as tk

    try:
        picture = tk.PhotoImage(master=root, file=str(path))
    except tk.TclError as error:
        raise OSError(f"cannot read {Path(path).name} (without Pillow: PNG, GIF)") from error
    step = max(1, math.ceil(max(picture.width(), picture.height()) / SIDE))
    pixels = []
    for y in range(0, picture.height(), step):
        for x in range(0, picture.width(), step):
            value = picture.get(x, y)
            if isinstance(value, str):
                value = tuple(int(v) for v in value.split())
            pixels.append(tuple(value[:3]))
    return pixels
