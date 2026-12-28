from jamcoder import track_colours as tc

RULES = """green = ["d*", "drums", "cy", "h*", "bd", "k*", "s*"]
blue = "b*"  # basses
nonsense = ["x"]
violet = ("p1",)
"""


def test_rules_are_read_from_the_settings_text():
    rules = tc.parse_rules(RULES)
    assert rules == (
        (("d*", "drums", "cy", "h*", "bd", "k*", "s*"), "green"),
        (("b*",), "blue"),
        (("p1",), "purple"),
    )
    assert tc.bad_lines(RULES) == [3]  # no colour
    assert tc.bad_lines('green = ["d1"\n') == [1]  # no Python
    assert tc.bad_lines("red = [1, 2]") == [1] and tc.bad_lines("") == []
    assert tc.rule_colour("d3", rules) == "green" and tc.rule_colour("bd", rules) == "green"
    assert tc.rule_colour("p2", rules) is None


def test_names_without_a_rule_get_a_free_colour_in_text_order():
    rules = tc.parse_rules(RULES)
    colours = tc.assign(["d1", "p2", "b1", "p3", "x1", "d2"], rules)
    assert colours["d1"] == colours["d2"] == "green" and colours["b1"] == "blue"
    assert colours["p2"] == "cyan" and colours["p3"] == "magenta" and colours["x1"] == "lime"
    assert tc.assign(["d1", "p2"], rules) == {"d1": "green", "p2": "cyan"}  # the same each time
    assert tc.assign(["p2"], rules, taken=["cyan"]) == {"p2": "magenta"}  # a mark has cyan
    # the colours that mean something in the app come last
    assert tc.AUTO_ORDER[-4:] == ("red", "yellow", "green", "orange")


def test_when_every_colour_is_taken_the_least_used_comes_again():
    names = [f"p{n}" for n in range(14)]
    colours = tc.assign(names, ())
    assert len(set(colours.values())) == 12
    assert colours["p12"] == "cyan" and colours["p13"] == "magenta"


def test_colour_names_and_their_hex():
    assert tc.colour_name(" Grey ") == "white" and tc.colour_name("teal") is None
    assert tc.hex_of("green").startswith("#") and tc.hex_of("nope", "#000000") == "#000000"
    assert tc.hex_of("") == ""


def test_marks_on_screen_are_the_pads_colours_in_every_theme():
    from jamcoder import theme as themes

    for name in ("dark", "light", "contrast"):
        themes.load(name)
        assert tc.hex_of("yellow") == tc.PALETTE["yellow"]
