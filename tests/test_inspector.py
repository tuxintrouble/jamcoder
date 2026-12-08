import pytest

from jamcoder import inspector
from jamcoder.inspector import expression_at, roll

LINE = 'p1 >> pluck([0, 2, (4, 6)], dur=PDur(3, 8), amp=var([1, 0.5], 4)).every(4, "stutter")  # x'


@pytest.mark.parametrize(
    ("needle", "expected"),
    [
        ("2, (4", "[0, 2, (4, 6)]"),
        ("6)]", "[0, 2, (4, 6)]"),
        ("PDur", "PDur(3, 8)"),
        ("3, 8", "PDur(3, 8)"),
        ("0.5", "var([1, 0.5], 4)"),
        ('"stutter"', '"stutter"'),
        ("p1", 'pluck([0, 2, (4, 6)], dur=PDur(3, 8), amp=var([1, 0.5], 4)).every(4, "stutter")'),
    ],
)
def test_expression_at_picks_the_argument(needle, expected):
    assert expression_at(LINE, LINE.index(needle) + 1) == expected


def test_expression_at_other_lines():
    assert expression_at('d1 >> play("x-(o[--])", sample=2)', 14) == '"x-(o[--])"'
    assert expression_at("notes = [0, 2, 4]  # mine", 10) == "[0, 2, 4]"
    assert expression_at("notes = P[0, 2, 4] + 2", 3) == "P[0, 2, 4] + 2"
    assert expression_at("p1 >> pluck([0, 2", 15) == "[0, 2"  # still being typed
    assert expression_at("P[0, 2].stutter(2)", 0) == "P[0, 2].stutter(2)"
    assert expression_at("p1 >> pluck(x == 1, y)", 13) == "x == 1"


def test_literal_for_the_offline_backend():
    assert inspector.literal("[0, 2, (4, 6)]", 5) == {
        "kind": "list",
        "values": [0, 2, [4, 6], 0, 2],
        "length": 3,
    }
    assert inspector.literal('"x-o"', 4)["values"] == ["x", "-", "o", "x"]
    assert inspector.literal("3") == {"kind": "int", "values": [3], "length": None}
    assert inspector.literal("[]")["values"] == []
    with pytest.raises(ValueError):
        inspector.literal("PDur(3, 8)")


def test_summary():
    result = {"kind": "Pattern", "values": [0, 0.75, [4, 6], None, "x"], "length": 6}
    assert inspector.summary("P[0]", result) == "P[0]   Pattern, length 6\n0  0.75  (4, 6)  ·  x"
    timed = {"kind": "TimeVar", "values": [0, 3], "length": 2, "dur": [4]}
    assert inspector.summary("var([0, 3], 4)", timed).startswith(
        "var([0, 3], 4)   TimeVar, length 2, dur 4\n"
    )


def test_roll_places_high_values_at_the_top():
    bars = roll([0, 4, [0, 2], None, "x"], 100, 50)
    assert len(bars) == 4  # the chord gives two bars, rest and character none
    low, high, chord_low, chord_mid = bars
    assert (low[0], low[2]) == (1, 19) and (high[0], high[2]) == (21, 39)
    assert high[1] == 0 and low[3] == 50 and high[1] < chord_mid[1] < low[1]
    assert chord_low[1] == low[1] and chord_low[0] == 41


def test_roll_without_numbers_or_with_one_value():
    assert roll(["x", "-", None], 100, 50) == []
    assert roll([], 100, 50) == []
    (bar,) = roll([3], 100, 50)
    assert 0 <= bar[1] < bar[3] <= 50
    assert roll([True], 100, 50) == []
