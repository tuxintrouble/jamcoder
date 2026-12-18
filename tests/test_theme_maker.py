import itertools
import json
import random

import pytest

from jamcoder.colour_math import contrast, distance, oklch
from jamcoder.theme import BUILTIN_DIR, SIGNAL
from jamcoder.theme_maker import CONTRASTS, DARK, MODES, Recipe, make


def flat(theme: dict) -> dict:
    out = {k: v for k, v in theme.items() if isinstance(v, str) and v.startswith("#")}
    out.update({"syntax." + k: v for k, v in theme["syntax"].items()})
    return out


def test_the_dark_recipe_gives_the_dark_theme_back():
    made = make(DARK)
    assert made.notes == []
    want = flat({**json.loads((BUILTIN_DIR / "dark.json").read_text()), **SIGNAL})
    got = flat(made.theme)
    assert want.keys() == got.keys()
    for key, value in want.items():
        # the line numbers come out a little lighter: they read at 3:1 now
        assert distance(value, got[key]) < (0.035 if key == "gutter" else 0.01), key
    assert got["knob"] == "#f0a020"  # the orange is the brand


def test_a_recipe_goes_to_a_file_and_back():
    recipe = Recipe("#33aa66", None, "#8844cc", "light", "high")
    assert Recipe.from_dict(recipe.as_dict()) == recipe
    assert Recipe.from_dict({"bg": "#000000"}) is None  # a hand-made theme
    odd = Recipe.from_dict({"accent": "#123456", "mode": "dim", "ground": "blue"})
    assert odd == Recipe("#123456")


def test_light_mode_darkens_a_bright_accent_and_keeps_it_vivid():
    made = make(Recipe("#f0a020", mode="light"))
    assert contrast(made.theme["knob"], made.theme["bg"]) >= 2.4
    lightness, chroma, _ = oklch(made.theme["knob"])
    assert lightness < oklch("#f0a020")[0] and chroma >= 0.13


def test_a_red_accent_moves_the_error_red_aside():
    plain = make(Recipe("#3080f0")).theme
    red = make(Recipe("#e04030")).theme
    assert oklch(plain["error"])[2] != pytest.approx(oklch(red["error"])[2], abs=5)
    assert distance(red["knob"], red["error"]) > 0.07


@pytest.mark.parametrize("seed", range(4))
def test_no_recipe_is_unreadable(seed):
    rng = random.Random(seed)

    def any_colour():
        return f"#{rng.randrange(1 << 24):06x}"

    for _ in range(60):
        recipe = Recipe(
            any_colour(),
            rng.choice([None, any_colour()]),
            rng.choice([None, any_colour()]),
            rng.choice(MODES),
            rng.choice(CONTRASTS),
        )
        theme = make(recipe).theme
        bg, fg, syntax = theme["bg"], theme["fg"], theme["syntax"]
        high = recipe.contrast == "high"
        assert contrast(fg, bg) >= (12 if high else 7), recipe
        for key in ("muted", "error", "ok", "warn", "cue"):
            assert contrast(theme[key], bg) >= (7 if high else 4.5) - 0.01, (recipe, key)
        least = 4.5 if high else (2.4 if recipe.mode == "light" else 3)  # rings light on white
        assert contrast(theme["knob"], bg) >= least - 0.01, recipe
        for key in ("select", "flash", "note", "pending", "error_bg", "current_line"):
            assert contrast(fg, theme[key]) >= (7 if high else 4.5) - 0.01, (recipe, key)
        for key, value in syntax.items():
            least = (4.5 if high else 3) if key == "comment" else (7 if high else 4.5)
            assert contrast(value, bg) >= least - 0.01, (recipe, key)
        tokens = [v for k, v in syntax.items() if k not in ("comment", "param")]
        assert min(distance(a, b) for a, b in itertools.combinations(tokens, 2)) > 0.05, recipe
        assert distance(theme["current_line"], bg) >= 0.024, recipe


def test_a_recipe_file_loads_as_a_whole_theme(tmp_path):
    from jamcoder import theme

    recipe = {"mode": "light", "accent": "#d0407a", "ground": "#e8d8cc", "image": "x.png"}
    (tmp_path / "rose.json").write_text(json.dumps(recipe))
    rejected = []
    loaded = theme.load("rose", tmp_path, rejected)
    assert rejected == [] and loaded["image"] == "x.png"
    assert loaded["bg"] == make(Recipe.from_dict(recipe)).theme["bg"]
    assert oklch(loaded["bg"])[0] > 0.9


def test_keyboard_keys_are_no_negative_on_light():
    from jamcoder import theme as themes
    from jamcoder.colour_math import luminance

    for name in ("dark", "light", "contrast"):
        t = themes.load(name)
        white, black = themes.keys(t)
        assert luminance(white) > luminance(black)
        assert luminance(themes.faded_white(t, 0.55)) > luminance(black)


def test_signals_light_the_same_in_every_theme_and_knobs_light_up():

    from jamcoder import theme as themes
    from jamcoder.colour_math import oklch
    from jamcoder.theme_maker import Recipe, make

    for name in ("dark", "light", "contrast"):
        t = themes.load(name)
        assert all(t[key] == value for key, value in themes.SIGNAL.items())
    pale = make(Recipe("#6aa3ac", "#1f373c")).theme  # a misty teal
    lightness, chroma, _ = oklch(pale["knob"])
    assert chroma >= 0.12 and lightness >= 0.71
    assert all(pale[key] == value for key, value in themes.SIGNAL.items())
    grey = make(Recipe("#808080")).theme
    assert oklch(grey["knob"])[1] < 0.03  # a grey accent stays grey
