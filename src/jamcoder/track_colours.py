"""The colours of the tracks (players, groups, blocks of code) without Tk.

Settings give rules in Python, a colour and its names or patterns:

    green = ["d*", "drums", "cy", "h*", "bd", "k*", "s*"]

The first rule a name matches gives its colour. Names no rule gives one get
a colour not taken yet, in the order they come in the text, the most
different hues first: the same set has the same colours each time. A block
marked with a colour (`# [red]`) shows it on its own pad; the track keeps
its colour.

Colours are names, so that grid controllers can light them too (their
palettes know these names, see jamcoder_agent/controllers/launch_grid.py).
On screen they are PALETTE, as on the device, in every theme: they are
content, not looks.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from fnmatch import fnmatchcase
from functools import lru_cache

# twelve hues about 30 degrees apart, alike in brightness on a dark background
PALETTE = {
    "red": "#e8553f",
    "orange": "#f0962e",
    "yellow": "#e8d44d",
    "lime": "#a6d841",
    "green": "#4fc861",
    "mint": "#45d6a4",
    "cyan": "#45c8dc",
    "sky": "#5aaaf5",
    "blue": "#6077f5",
    "purple": "#a26ef0",
    "magenta": "#dc5ed6",
    "pink": "#f2779f",
    "white": "#d8d8d8",
}
SCREEN = PALETTE  # on screen as on the devices' pads, whatever the theme


ALIASES = {
    "violet": "purple",
    "rose": "pink",
    "turquoise": "mint",
    "gray": "white",
    "grey": "white",
}
# who gets which free colour first: neighbours far apart on the colour wheel,
# and the colours that mean something in the app (green plays, yellow waits,
# orange is a value, red is danger) last
AUTO_ORDER = (
    "cyan", "magenta", "lime", "purple", "mint", "pink", "sky", "blue",
    "red", "yellow", "green", "orange",
)  # fmt: skip
NAMES = tuple(PALETTE)

Rule = tuple[tuple[str, ...], str]

# What a new installation starts with (settings, page colours, "presets"):
# a colour for each kind of track, found by how players are usually named;
# none of the colours that mean something in the app (green, yellow, orange, red).
PRESETS = """\
# The first rule a name matches gives its colour. Patterns as in a shell:
# * any text, ? one character, [0-9] one digit. Others get a free colour.

# drums
cyan = ["d[0-9]*", "drum*", "k[0-9]*", "kick*", "bd*", "sd*", "sn*",
         "hh*", "h[0-9]*", "oh*", "cy*", "cl*", "cp*", "rim*", "tom*", "perc*"]
# loops (before the leads: "lo" is a loop, "l1" a lead)
sky = ["lo", "lo[0-9]*", "loop*", "br[0-9]*", "break*"]
# pads and chords
mint = ["p[0-9]*", "pad*", "ch[0-9]*", "chord*"]
# leads and melodies
magenta = ["l[0-9]*", "lead*", "m[0-9]*", "mel*", "arp*"]
# basses
purple = ["b[0-9]*", "bass*"]
# sound effects and one-shots
white = ["fx", "fx[0-9]*", "sfx*", "f[0-9]*", "x[0-9]*", "hit*", "riser*"]
"""


def colour_name(word: str) -> str | None:
    """A colour's name as the palette has it, or None."""
    word = word.strip().lower()
    word = ALIASES.get(word, word)
    return word if word in PALETTE else None


def hex_of(colour: str, default: str = "") -> str:
    """#rrggbb of a colour name as a mark on screen ("" or an unknown name:
    `default`)."""
    return SCREEN.get(colour_name(colour) or "", default) if colour else default


@lru_cache(maxsize=8)
def parse_rules(text: str) -> tuple[Rule, ...]:
    """The rules of the settings' text: Python assignments, a colour each,

        green = ["d*", "drums", "bd"]
        blue = "b*"

    read, not run (ast); what is no such assignment is skipped (`bad_lines`)."""
    return tuple(rule for rule, _line in _read(text) if rule is not None)


def _read(text: str) -> list[tuple[Rule | None, int]]:
    """(rule, line) for each statement; None for one that is no rule."""
    try:
        tree = ast.parse(str(text or ""))
    except SyntaxError as error:
        return [(None, error.lineno or 1)]
    found = []
    for node in tree.body:
        rule = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            colour = colour_name(target.id) if isinstance(target, ast.Name) else None
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                value = None
            if isinstance(value, str):
                value = [value]
            if (
                colour
                and isinstance(value, (list, tuple))
                and all(isinstance(v, str) for v in value)
            ):
                patterns = tuple(v.strip() for v in value if v.strip())
                rule = (patterns, colour) if patterns else None
        found.append((rule, node.lineno))
    return found


def bad_lines(text: str) -> list[int]:
    """The lines (1-based) of the settings' text that hold no rule: Python
    that does not parse, or an assignment to no colour or not of names."""
    return [line for rule, line in _read(text) if rule is None]


def rule_colour(name: str, rules: Iterable[Rule]) -> str | None:
    """The colour of the first rule `name` matches (`d*`, `drums`)."""
    for patterns, colour in rules:
        if any(fnmatchcase(name, pattern) for pattern in patterns):
            return colour
    return None


def assign(
    names: Iterable[str], rules: Iterable[Rule], taken: Iterable[str] = ()
) -> dict[str, str]:
    """{name: colour} for `names` in their order: by the rules, the others
    each a colour no other name has (nor a block's mark, `taken`), while
    there are free ones; then the least used, so neighbours still differ
    where they can."""
    rules = tuple(rules)
    order = list(dict.fromkeys(n for n in names if n))
    colours = {n: c for n in order if (c := rule_colour(n, rules))}
    used = {c: 0 for c in AUTO_ORDER}
    for colour in [*colours.values(), *taken]:
        if colour in used:
            used[colour] += 1
    for name in order:
        if name in colours:
            continue
        colour = min(AUTO_ORDER, key=lambda c: used[c])  # the first of the least used
        colours[name] = colour
        used[colour] += 1
    return colours
