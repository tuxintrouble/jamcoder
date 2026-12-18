"""A whole theme from a recipe of a few colours, without Tk.

A recipe is a mode (dark or light), a contrast (normal or high) and one to
three colours: the accent (knobs, focus, what is active), optionally the
ground (the tint of backgrounds and panels) and a second accent (selection).
Of a colour the maker takes the hue and roughly the chroma; lightness comes
from the role and the mode. Then every pair that must be read is held to a
least contrast, so no recipe can make the IDE unreadable.

Meaning colours (error, ok, warning, cue) keep their hues; an accent close
to red or green moves error or ok a little aside, or a red knob would look
like an error.

The numbers are measured on the hand-made dark theme: the dark recipe gives
it back almost exactly (tests/test_theme_maker.py).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from .colour_math import contrast, distance, from_oklch, hue_gap, oklch, readable
from .theme import SIGNAL, colour

MODES = ("dark", "light")
CONTRASTS = ("normal", "high")

# chroma of the dark theme's seeds: a seed this vivid gives the roles their
# measured chroma, a greyer one less, a more vivid one a little more
ACCENT_CHROMA = 0.157
SECOND_CHROMA = 0.12
TINT_CAP = 0.04  # a ground no more vivid than this: large areas stay calm
MOST = 1.3  # how much more vivid than measured a vivid seed makes a role

# the neutral ladder: lightness of each grey role per mode and contrast
NEUTRAL = {
    #               bg     panel  cur    scroll gutter muted  comment param  fg
    ("dark", "normal"): (0.240, 0.201, 0.270, 0.334, 0.492, 0.649, 0.551, 0.762, 0.925),
    ("light", "normal"): (0.985, 0.943, 0.955, 0.863, 0.704, 0.540, 0.655, 0.439, 0.269),
    ("dark", "high"): (0.130, 0.090, 0.210, 0.440, 0.740, 0.850, 0.790, 0.920, 1.000),
    ("light", "high"): (1.000, 0.950, 0.925, 0.700, 0.480, 0.380, 0.430, 0.250, 0.120),
}
NEUTRAL_ROLES = (
    "bg", "panel", "current_line", "scroll", "gutter", "muted", "comment", "param", "fg",
)  # fmt: skip
# how much of the ground's tint each grey takes
TINT = {"bg": 1.0, "panel": 0.8, "current_line": 1.1, "scroll": 1.6,
        "gutter": 1.7, "muted": 1.5, "comment": 2.3, "param": 2.0, "fg": 0.0}  # fmt: skip


@dataclass(frozen=True)
class Role:
    """A coloured role: its source ("accent", "second" or a fixed hue in
    degrees), the hue's offset from the source, and lightness and chroma in
    dark and in light mode."""

    source: str | float
    dark: tuple[float, float]
    light: tuple[float, float]
    offset: float = 0.0


ROLES = {
    "knob": Role("accent", (0.0, 0.157), (0.0, 0.157)),  # lightness 0: the seed's own
    "knob_dim": Role("accent", (0.544, 0.086), (0.807, 0.096), 8.4),
    "note": Role("accent", (0.416, 0.065), (0.922, 0.089), 17.6),
    "select": Role("second", (0.377, 0.053), (0.868, 0.045)),
    "flash": Role("second", (0.410, 0.059), (0.855, 0.056), -1.3),
    "pending": Role(98.3, (0.385, 0.047), (0.924, 0.072)),
    "error": Role(26.7, (0.693, 0.197), (0.557, 0.206)),
    "error_bg": Role(15.0, (0.279, 0.040), (0.936, 0.026)),
    "ok": Role(149.5, (0.806, 0.136), (0.524, 0.140)),
    "warn": Role(82.3, (0.825, 0.097), (0.554, 0.117)),
    "cue": Role(234.5, (0.775, 0.135), (0.536, 0.138)),
}
SYNTAX = {
    "string": Role(133.0, (0.768, 0.110), (0.528, 0.141)),
    "number": Role(63.8, (0.727, 0.095), (0.568, 0.138)),
    "keyword": Role(318.2, (0.694, 0.164), (0.524, 0.211)),
    "builtin": Role(206.3, (0.723, 0.092), (0.547, 0.091)),
    "renardo": Role(245.3, (0.730, 0.121), (0.557, 0.172)),
    "player": Role("accent", (0.825, 0.097), (0.554, 0.116), 10.6),
    "synth": Role(17.0, (0.671, 0.145), (0.547, 0.181)),
}
# the hues that carry a meaning and step aside for an accent close to them
MEANING = {"error": "error", "error_bg": "error", "ok": "ok"}
ASIDE = 30.0  # degrees an accent keeps them away
TOKENS_APART = 0.07  # least difference of two syntax colours (dark has 0.077)
VIVID = 0.06  # an accent below this chroma is grey enough to leave them

# least contrast against the background, normal and high
TEXT = (4.5, 7.0)
MAIN_TEXT = (7.0, 12.0)
QUIET_TEXT = (3.0, 4.5)  # comments, line numbers
MARK = (3.0, 4.5)  # knobs: no text, but must be seen
LIT_CHROMA = 0.13  # a knob's ring at least this vivid: it lights, whatever the accent
LIT_DARK = 0.72  # and on a dark theme at least this light,
LIT_LIGHT = (0.70, 2.4)  # on a light one at most this light, against white at least 2.4:1
FG_ON = (4.5, 7.0)  # the text over a highlight (selection, a sounding note)
TEXT_ON = ("select", "flash", "note", "pending", "error_bg", "current_line")
APART = 0.025  # least difference of the surfaces next to bg


@dataclass(frozen=True)
class Recipe:
    accent: str
    ground: str | None = None
    second: str | None = None
    mode: str = "dark"
    contrast: str = "normal"

    @classmethod
    def from_dict(cls, data: dict) -> Recipe | None:
        """The recipe in a theme file, or None if it holds none."""
        accent = colour(data.get("accent"))
        if accent is None:
            return None
        mode = data.get("mode") if data.get("mode") in MODES else "dark"
        level = data.get("contrast") if data.get("contrast") in CONTRASTS else "normal"
        return cls(accent, colour(data.get("ground")), colour(data.get("second")), mode, level)

    def as_dict(self) -> dict:
        out = {"mode": self.mode, "contrast": self.contrast, "accent": self.accent}
        out.update({k: v for k, v in (("ground", self.ground), ("second", self.second)) if v})
        return out


DARK = Recipe("#f0a020", "#1e1f24", "#5b78b8")


@dataclass
class Made:
    """A made theme and what the maker had to change to keep it readable."""

    theme: dict
    notes: list[str] = field(default_factory=list)


def _strength(seed: str, reference: float) -> float:
    return min(MOST, oklch(seed)[1] / reference)


def _second(recipe: Recipe) -> str:
    if recipe.second:
        return recipe.second
    lightness, chroma, hue = oklch(recipe.accent)
    return from_oklch(0.62, max(chroma, VIVID) * SECOND_CHROMA / ACCENT_CHROMA, hue + 193.7)


def _aside(hue: float, accent: tuple[float, float, float]) -> float:
    """`hue` moved away from a vivid accent's hue it is too close to."""
    _, chroma, other = accent
    if chroma < VIVID or hue_gap(hue, other) >= ASIDE:
        return hue
    up = (other + ASIDE) % 360
    down = (other - ASIDE) % 360
    return min((up, down), key=lambda h: hue_gap(h, hue))


def make(recipe: Recipe) -> Made:
    made = Made({"syntax": {}, "image": ""})
    out, syntax, notes = made.theme, made.theme["syntax"], made.notes
    high = recipe.contrast == "high"
    pick = 1 if high else 0
    light = recipe.mode == "light"

    ground_l, tint, ground_h = oklch(recipe.ground) if recipe.ground else (0, 0.0, 0.0)
    tint = min(tint, TINT_CAP) * (0.5 if high else 1.0)
    for role, lightness in zip(NEUTRAL_ROLES, NEUTRAL[(recipe.mode, recipe.contrast)], strict=True):
        value = from_oklch(lightness, tint * TINT[role], ground_h)
        (syntax if role in ("comment", "param") else out)[role] = value
    if light:  # dark text takes a little of the tint, as light.json does
        out["fg"] = from_oklch(NEUTRAL[(recipe.mode, recipe.contrast)][-1], tint, ground_h)

    accent = oklch(recipe.accent)
    second = _second(recipe)
    seeds = {
        "accent": (accent, _strength(recipe.accent, ACCENT_CHROMA)),
        "second": (oklch(second), _strength(second, SECOND_CHROMA)),
    }

    def coloured(name: str, role: Role) -> str:
        lightness, chroma = role.light if light else role.dark
        if isinstance(role.source, str):
            (seed_l, _, seed_h), strength = seeds[role.source]
            hue, chroma = seed_h + role.offset, chroma * strength
            if not lightness:  # the seed's own lightness (the knob)
                lightness = seed_l
        else:
            hue = role.source
            if name in MEANING:
                hue = _aside(hue, accent)
            if high:
                chroma *= 1.2
        return from_oklch(lightness, chroma, hue)

    for name, role in ROLES.items():
        out[name] = coloured(name, role)
    for name, role in SYNTAX.items():
        syntax[name] = coloured(name, role)

    if accent[1] >= 0.03:  # a grey accent stays grey
        out["knob"] = _lit(out["knob"], light)
    _readable(out, syntax, pick, notes, recipe.accent, light)
    out.update(SIGNAL)
    _tokens_apart(syntax, out["bg"], TEXT[pick])
    return made


def _lit(colour: str, light: bool) -> str:
    """A knob's ring that lights like an LED: vivid, and light on a dark theme."""
    lightness, chroma, hue = oklch(colour)
    lightness = min(lightness, LIT_LIGHT[0]) if light else max(lightness, LIT_DARK)
    return from_oklch(lightness, max(chroma, LIT_CHROMA), hue)


def _readable(
    out: dict, syntax: dict, pick: int, notes: list[str], accent: str, light: bool = False
) -> None:
    """Hold every pair that must be read to its least contrast."""
    bg = out["bg"]

    def hold(where: dict, key: str, ratio: float, against: str = bg) -> None:
        before = where[key]
        where[key] = readable(before, against, ratio)
        if where[key] != before and key == "knob":
            notes.append("accent made " + ("darker" if _darker(where[key], before) else "lighter")
                         + " to stay readable")  # fmt: skip

    hold(out, "fg", MAIN_TEXT[pick])
    for key in ("muted", "error", "ok", "warn", "cue"):
        hold(out, key, TEXT[pick])
    hold(out, "gutter", QUIET_TEXT[pick])
    lit = LIT_LIGHT[1] if light and not pick else MARK[pick]  # a vivid ring on white
    hold(out, "knob", lit)
    hold(out, "knob_dim", QUIET_TEXT[0])
    for key in syntax:
        hold(syntax, key, QUIET_TEXT[pick] if key == "comment" else TEXT[pick])
    for key in ("muted",):  # also on the panels
        hold(out, key, TEXT[pick], out["panel"])
    for key in TEXT_ON:  # the highlight gives way, not the text
        out[key] = _under(out[key], out["fg"], FG_ON[pick], bg)
    for key in ("current_line", "panel"):
        if distance(out[key], bg) < APART:
            out[key] = _apart(out[key], bg)
    if oklch(accent)[1] < 0.03:
        notes.append("accent is grey: knobs stay grey")


def _tokens_apart(syntax: dict, bg: str, ratio: float) -> None:
    """A syntax colour of fixed hue that came too close to the player colour
    (which follows the accent) turns away from it, at most 60 degrees either
    way, to where it is far enough from all the others and still reads."""
    player = syntax["player"]
    for name, role in SYNTAX.items():
        if role.source == "accent" or distance(syntax[name], player) >= TOKENS_APART:
            continue
        others = [v for k, v in syntax.items() if k not in (name, "comment", "param")]
        lightness, chroma, hue = oklch(syntax[name])

        def nearest(value: str, others: list[str] = others) -> float:
            return min(distance(value, other) for other in others)

        tries = [
            readable(from_oklch(lightness, chroma, hue + way * step), bg, ratio)
            for step in range(5, 61, 5)
            for way in (1, -1)
        ]
        good = [value for value in tries if nearest(value) >= TOKENS_APART]
        syntax[name] = good[0] if good else max(tries, key=nearest)


def _darker(one: str, other: str) -> bool:
    return oklch(one)[0] < oklch(other)[0]


def _under(surface: str, text: str, ratio: float, bg: str) -> str:
    """A highlight under `text`, moved towards the background until the text
    on it reads."""
    if contrast(surface, text) >= ratio:
        return surface
    lightness, chroma, hue = oklch(surface)
    target = oklch(bg)[0]
    for step in range(1, 41):
        moved = from_oklch(lightness + (target - lightness) * step / 40, chroma, hue)
        if contrast(moved, text) >= ratio:
            return moved
    return from_oklch(target, chroma, hue)


def _apart(surface: str, bg: str) -> str:
    """A surface that came too close to bg, moved off it the way it lies."""
    lightness, chroma, hue = oklch(surface)
    ground = oklch(bg)[0]
    way = -1 if lightness < ground or ground > 0.9 else 1
    for step in range(1, 30):
        moved = from_oklch(lightness + way * step * 0.005, chroma, hue)
        if distance(moved, bg) >= APART:
            return moved
    return surface


# --- recipes as files ---------------------------------------------------------


def file_name(name: str) -> str:
    """`name` as a theme's file name (without .json): letters, digits, spaces,
    - and _ kept, anything else a dash; "" if nothing is left."""
    cleaned = "".join(c if c.isalnum() or c in " -_" else "-" for c in name.strip())
    return cleaned.strip(" -")


def save(directory: Path, name: str, recipe: Recipe) -> Path:
    path = Path(directory) / f"{file_name(name)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recipe.as_dict(), indent=2) + "\n", encoding="utf-8")
    return path


def read(path: Path) -> Recipe | None:
    """The recipe in a file, or None (no file, no JSON, a hand-made theme)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return Recipe.from_dict(data) if isinstance(data, dict) else None


def starting(name: str, directory: Path | None, builtin: Path) -> Recipe:
    """What the maker starts from for the theme called `name`: its recipe;
    for a hand-made theme the dark recipe, in the theme's mode."""
    for folder in (directory, builtin):
        if folder is not None and (Path(folder) / f"{name}.json").is_file():
            recipe = read(Path(folder) / f"{name}.json")
            if recipe is not None:
                return recipe
            try:
                data = json.loads((Path(folder) / f"{name}.json").read_text(encoding="utf-8"))
                light = oklch(colour(data.get("bg")) or "#000000")[0] > 0.6
            except (OSError, ValueError, AttributeError):
                light = False
            return replace(DARK, mode="light" if light else "dark")
    return DARK
