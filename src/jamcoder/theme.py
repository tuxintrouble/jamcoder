"""Colours and fonts. Themes are JSON files: the built-in ones in `themes/`,
the user's own in `~/.config/jamcoder/themes/`. A theme may leave keys
out; they come from the dark theme. A theme with an "accent" is a recipe:
theme_maker.py makes all its colours from a few.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# Code, values and numbers in a monospace font; menus, labels and dialogs in
# a proportional one. Linux asks fontconfig, which puts its sans or monospace
# in for a font that is not there; macOS and Windows have their own.
if sys.platform == "darwin":
    FONT_FAMILY, UI_FONT_FAMILY = "Menlo", "Helvetica Neue"
elif sys.platform == "win32":
    FONT_FAMILY, UI_FONT_FAMILY = "Consolas", "Segoe UI"
else:
    FONT_FAMILY, UI_FONT_FAMILY = "DejaVu Sans Mono", "Cantarell"
UI_FONT_SIZE = 10
UI_SIZES = (90, 100, 110, 125, 150, 175, 200)  # per cent, Settings › General › UI size
_scale = 1.0


def set_scale(root, percent) -> float:
    """The whole UI `percent` as large: fonts through Tk's scaling (they are
    in points), fixed sizes in pixels through `px`. Returns the factor."""
    global _scale
    try:
        percent = int(percent)
    except (TypeError, ValueError):
        percent = 100
    _scale = (percent if percent in UI_SIZES else 100) / 100
    base = getattr(root, "_jc_scaling", None)
    if base is None:  # Tk's own, from the screen: kept, the factor goes on top
        base = root._jc_scaling = float(root.tk.call("tk", "scaling"))
    root.tk.call("tk", "scaling", base * _scale)
    return _scale


def px(pixels: float) -> int:
    """A size in pixels at the UI size (`set_scale`)."""
    return round(pixels * _scale)


BUILTIN_DIR = Path(__file__).parent / "themes"
DEFAULT = "dark"


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("theme must be a JSON object")
    return data


SIGNAL = {
    "led_on": "#ff4a3d",
    "led_off": "#3d3e42",  # an unlit pad or LED
    "meter_ok": "#4fdc72",
    "meter_warn": "#ffd23f",
    "meter_clip": "#ff3b30",
}  # what lights as on a device: the same in every theme, a theme cannot change it
DARK: dict = {**_read(BUILTIN_DIR / "dark.json"), **SIGNAL}


_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\Z")


def colour(value) -> str | None:
    """`value` as #rrggbb, or None if it is no such colour. Names like
    "white" are not taken: the code mixes colours and needs the numbers."""
    if not isinstance(value, str) or not _HEX.match(value):
        return None
    if len(value) == 4:
        value = "#" + "".join(c * 2 for c in value[1:])
    return value.lower()


def _colours(given: dict, defaults: dict, prefix: str, rejected: list[str]) -> dict:
    out = dict(given)
    for key, default in defaults.items():
        if not (isinstance(default, str) and default.startswith("#")) or key not in given:
            continue
        clean = colour(given[key])
        if clean is None:
            rejected.append(prefix + key)
        out[key] = clean or default
    return out


def merged(theme: dict, rejected: list[str] | None = None) -> dict:
    """`theme` over the dark defaults, so a partial theme is complete. A value
    that is no #rrggbb colour is replaced by the default and named in `rejected`."""
    rejected = [] if rejected is None else rejected
    plain = {k: v for k, v in theme.items() if k != "syntax"}
    out = {**DARK, **_colours(plain, DARK, "", rejected)}
    syntax = theme.get("syntax")
    syntax = _colours(
        syntax if isinstance(syntax, dict) else {}, DARK["syntax"], "syntax.", rejected
    )
    out["syntax"] = {**DARK["syntax"], **syntax}
    out.update(SIGNAL)
    out.pop("visuals", None)  # colours of the projection's visuals, which are gone
    if not isinstance(out.get("image"), str):
        out["image"] = ""
    return out


def names(user_dir: Path | None = None) -> list[str]:
    """Built-in themes first (dark leading), then the user's, by name."""
    builtin = sorted(p.stem for p in BUILTIN_DIR.glob("*.json"))
    builtin.sort(key=lambda name: name != DEFAULT)
    user = sorted(p.stem for p in Path(user_dir).glob("*.json")) if user_dir else []
    return builtin + [name for name in user if name not in builtin]


def load(name: str, user_dir: Path | None = None, rejected: list[str] | None = None) -> dict:
    """The theme called `name`; a user file wins over a built-in one.

    An unknown or broken theme gives the dark theme, a bad colour the dark
    theme's colour (its key goes into `rejected`): looks must never keep the
    IDE from starting.
    """
    for directory in (user_dir, BUILTIN_DIR):
        if directory is None:
            continue
        try:
            return merged(made(_read(Path(directory) / f"{name}.json")), rejected)
        except OSError:  # not in this folder
            continue
        except ValueError:  # there, but no theme (a typo in the JSON): say so
            if rejected is not None:
                rejected.append(f"{name}.json")
            continue
    return merged({})


def made(data: dict) -> dict:
    """A recipe (accent, mode …) made into its theme; a hand-made theme as it is."""
    from .theme_maker import Recipe, make

    recipe = Recipe.from_dict(data)
    return data if recipe is None else {**make(recipe).theme, "image": data.get("image", "")}


def blend(colour: str, other: str, amount: float) -> str:
    """`colour` moved towards `other`: 0 gives `colour`, 1 gives `other`."""
    amount = max(0.0, min(1.0, amount))
    a = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b, strict=True))


def keys(theme: dict) -> tuple[str, str]:
    """A keyboard's (white, black) keys: the lighter and the darker of the
    theme's text and background, so the keys are no negative on a light theme."""
    from .colour_math import luminance

    fg, bg = theme["fg"], theme["bg"]
    return (fg, bg) if luminance(fg) >= luminance(bg) else (bg, fg)


def faded_white(theme: dict, amount: float) -> str:
    """A white key outside the scale: towards the panel on a dark theme, a
    little towards the black keys on a light one (its panel is near white)."""
    white, black = keys(theme)
    if white == theme["fg"]:
        return blend(white, theme["panel"], amount)
    return blend(white, black, amount * 0.35)


def edge(theme: dict) -> str:
    """A hairline between two parts of the window: seen, not noticed."""
    return blend(theme["panel"], theme["fg"], 0.10)


def apply_widgets(style, theme: dict, font, prefix: str = "") -> None:
    """Flat ttk styles for buttons, fields and the like, in the theme's colours.
    Takes a ttk.Style; nothing here imports Tk. `prefix` ("Preview.") makes
    styles of their own, for widgets in other colours than the app's."""
    panel, bg, fg = theme["panel"], theme["bg"], theme["fg"]
    raised = blend(panel, fg, 0.12)  # a button's face
    edge = theme["scroll"]
    style.configure(prefix + "Panel.TFrame", background=panel)
    style.configure(prefix + "TLabel", background=panel, foreground=fg, font=font)
    # a style named A.B takes what it leaves out from B, not from prefix + B:
    # so each names its colours itself
    style.configure(prefix + "Muted.TLabel", background=panel, foreground=theme["muted"])
    style.configure(prefix + "Heading.TLabel", background=panel, foreground=theme["muted"],
                    font=(font[0], font[1], "bold"))  # fmt: skip
    style.configure(
        prefix + "TButton",
        background=raised,
        foreground=fg,
        font=font,
        padding=(12, 5),
        borderwidth=1,  # an edge: buttons side by side stay apart
        relief="solid",
        focuscolor=raised,
        bordercolor=blend(panel, fg, 0.38),
        lightcolor=raised,
        darkcolor=raised,
    )
    hot = [("pressed", theme["flash"]), ("active", theme["select"])]
    style.map(prefix + "TButton", **{k: hot for k in ("background", "lightcolor", "darkcolor")})
    style.map(prefix + "TButton", bordercolor=[("active", theme["knob"])])
    style.map(prefix + "TButton", focuscolor=hot, foreground=[("disabled", theme["muted"])])
    style.configure(prefix + "Small.TButton", padding=(10, 3), width=0)
    # a switch of two or three (the piano roll's degrees · keys): as the views' tabs,
    # the one chosen filled, the others plain, no frame
    style.configure(prefix + "Switch.Toolbutton", background=theme["bg"], foreground=fg,
                    borderwidth=0, relief="flat", padding=(8, 2), font=font)  # fmt: skip
    style.map(prefix + "Switch.Toolbutton",
              background=[("selected", fg), ("active", theme["bg"])],
              foreground=[("selected", theme["bg"]), ("disabled", theme["muted"])],
              relief=[("selected", "flat")])  # fmt: skip
    accent = {k: theme["select"] for k in ("background", "bordercolor", "lightcolor", "darkcolor")}
    style.configure(prefix + "Accent.TButton", focuscolor=theme["select"], foreground=fg,
                    font=font, **accent)  # fmt: skip
    bright = [("pressed", theme["flash"]), ("active", blend(theme["select"], fg, 0.15))]
    style.map(prefix + "Accent.TButton", **{k: bright for k in accent})
    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(
            prefix + name,
            background=panel,
            foreground=fg,
            font=font,
            focuscolor=panel,
            indicatorbackground=bg,
            indicatorforeground=bg,
            upperbordercolor=edge,
            lowerbordercolor=edge,
            indicatormargin=(0, 0, 8, 0),
            padding=(0, 2),
        )
        style.map(
            prefix + name,
            background=[("active", panel)],
            indicatorbackground=[("selected", theme["knob"]), ("active", edge)],
            indicatorforeground=[("selected", panel)],
            upperbordercolor=[("selected", theme["knob"])],
            lowerbordercolor=[("selected", theme["knob"])],
        )
    field = {
        "fieldbackground": bg,
        "foreground": fg,
        "bordercolor": edge,
        "lightcolor": bg,
        "darkcolor": bg,
        "insertcolor": fg,
        "selectbackground": theme["select"],
        "selectforeground": fg,
        "padding": (6, 4),
    }
    style.configure(prefix + "TEntry", **field)
    style.configure(prefix + "Compact.TEntry", padding=(3, 0))  # rows close together
    style.map(prefix + "TEntry", bordercolor=[("focus", theme["knob"])], lightcolor=[("focus", bg)])
    style.configure(prefix + "TCombobox", background=raised, arrowcolor=fg, arrowsize=14, **field)
    style.map(
        prefix + "TCombobox",
        fieldbackground=[("readonly", bg)],
        foreground=[("readonly", fg)],
        selectbackground=[("readonly", bg)],
        selectforeground=[("readonly", fg)],
        bordercolor=[("focus", theme["knob"])],
        background=[("active", theme["select"])],
    )
    style.configure(prefix + "TSpinbox", background=raised, arrowcolor=fg, arrowsize=12, **field)
    style.map(
        prefix + "TSpinbox",
        bordercolor=[("focus", theme["knob"])],
        background=[("active", theme["select"])],
    )
    style.configure(
        prefix + "Horizontal.TScale",
        background=theme["knob"],
        troughcolor=bg,
        bordercolor=bg,
        lightcolor=bg,
        darkcolor=bg,
        gripcount=0,
        sliderlength=16,
    )
    style.map(prefix + "Horizontal.TScale", background=[("active", fg)])
    style.configure(prefix + "TSeparator", background=edge)
    style.configure(prefix + "Grip.TFrame", background=edge)


def combobox_colours(root, theme: dict, font) -> None:
    """The drop-down list of a combobox is a plain Tk listbox: colour it too."""
    for key, value in (
        ("background", theme["bg"]),
        ("foreground", theme["fg"]),
        ("selectBackground", theme["select"]),
        ("selectForeground", theme["fg"]),
        ("font", font),
    ):
        root.option_add(f"*TCombobox*Listbox.{key}", value)
