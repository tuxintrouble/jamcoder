import pytest

from jamcoder import numbers
from jamcoder.numbers import format_like, number_at, step


def test_number_at_cursor():
    line = "p1 >> pluck([0, -2], lpf=2000, amp=0.75, x=4-1, d2=3)"
    assert line[slice(*number_at(line, line.index("2000") + 2))] == "2000"
    assert line[slice(*number_at(line, line.index("2000") + 4))] == "2000"  # right behind it
    assert line[slice(*number_at(line, line.index("-2")))] == "-2"
    assert line[slice(*number_at(line, line.index("0.75") + 1))] == "0.75"
    assert line[slice(*number_at(line, line.index("4-1") + 3))] == "1"  # minus is an operator
    assert number_at(line, 1) is None  # the 1 of p1 is part of a name
    assert number_at(line, line.index("d2") + 1) is None


@pytest.mark.parametrize(
    "text, direction, fine, expected",
    [
        ("2000", 1, False, "2100"),
        ("2000", -1, True, "1990"),
        ("300", 1, False, "310"),
        ("12", -1, False, "11"),
        ("0", -1, False, "-1"),
        ("-3", 1, True, "-2"),
        ("0.5", 1, False, "0.6"),
        ("0.5", -1, True, "0.49"),
        ("0.25", 1, False, "0.35"),
        ("0.25", 1, True, "0.251"),
        ("1.0", -1, False, "0.9"),
        ("-0.1", 1, False, "0.0"),
    ],
)
def test_step(text, direction, fine, expected):
    assert step(text, direction, fine) == expected


def test_format_like():
    assert format_like(3456.7, "2000", "200", "8000") == "3457"
    assert format_like(0.4567, "0.3", "0", "1") == "0.5"
    assert format_like(0.4567, "0.30", "0", "1") == "0.46"
    assert format_like(0.4567, "0", "0", "1") == "0.46"  # small integer range: use decimals


def test_empty_value_behind_an_equals_sign():
    from jamcoder.numbers import empty_value_at

    line = "p1 >> pluck([0], lpf=, room= )"
    assert empty_value_at(line, 21) == 21  # behind lpf=
    assert empty_value_at(line, 28) == 28 and empty_value_at(line, 29) == 29  # room= and a blank
    assert empty_value_at("p1 >> pluck(lpf=", 16) == 16
    assert empty_value_at("p1 >> pluck(lpf=2000)", 16) is None  # a value follows
    assert empty_value_at("if a ==", 7) is None and empty_value_at("a +=", 4) is None
    assert empty_value_at(line, 5) is None


def test_drag_range_and_text():
    assert numbers.drag_range("0.5", (0.0, 1.0, False)) == (0.0, 1.0, False)
    assert numbers.drag_range("1.5", (0.0, 1.0, False)) == (0.0, 1.5, False)  # stays reachable
    assert numbers.drag_range("0.3", None) == (0.0, 1.0, False)
    assert numbers.drag_range("4", None) == (0.0, 8.0, False)
    assert numbers.drag_range("-2", None) == (-4.0, 4.0, False)
    assert numbers.drag_range("800", None) == (0.0, 1600.0, True)
    assert numbers.drag_text(0.4567, "0.5", 0, 1, False) == "0.46"
    assert numbers.drag_text(0.4567, "0.125", 0, 1, False) == "0.457"
    assert numbers.drag_text(1234.5, "800", 200, 8000, False) == "1234"
    assert numbers.drag_text(5.4, "5", 3, 7, True) == "5"
    assert numbers.drag_text(12.34, "10", 0, 40, False) == "12.3"


def test_a_slider_only_for_the_number_of_a_parameter():
    line = "p1 >> pluck([0, 2, 4], dur=1/2, sus=2, lpf=800, amp=0.8, room=var([0, 1]))"
    lpf = line.index("800")
    assert numbers.parameter_at(line, lpf + 1) == ("lpf", lpf, lpf + 3)  # in it
    assert numbers.parameter_at(line, lpf + 3) == ("lpf", lpf, lpf + 3)  # right behind
    assert numbers.parameter_at(line, line.index("lpf") + 1) == ("lpf", lpf, lpf + 3)  # name
    amp = line.index("0.8")
    assert numbers.parameter_at(line, amp) == ("amp", amp, amp + 3)
    assert numbers.parameter_at(line, line.index("2, 4")) is None  # a pattern's notes
    assert numbers.parameter_at(line, line.index("1/2")) is None  # a note length
    assert numbers.parameter_at(line, line.index("sus=2") + 4) is None
    zero = line.index("[0, 1]") + 1
    assert numbers.parameter_at(line, zero) == ("room", zero, zero + 1)  # a list in var(…)
    assert numbers.parameter_at(line, line.index("room") + 1) is None  # its value is no number
    assert numbers.parameter_at("p1.lpf = 2000", 10)[0] == "lpf"
    assert numbers.parameter_at("pluck(lpf=800*2)", 11) is None  # an expression
    assert numbers.parameter_at("if x == 5:", 9) is None


def test_ints_stay_ints():
    assert numbers.is_whole("800") and not numbers.is_whole("0.8")
    assert not numbers.is_whole("800.") and not numbers.is_whole("1e3")
    assert numbers.slider_step(0, 20000, True) == 200 and numbers.slider_step(2, 8, True) == 1
    assert (
        numbers.slider_step(0, 1, False) == 0.01 and numbers.slider_step(0, 1, False, True) == 0.001
    )


def test_a_slider_for_numbers_in_a_parameters_list():
    line = (
        "p1 >> pluck([0, 2], lpf=[400, 1200], amp=var([0.5, 1], 4), pan=P[-1, (0, 1)], dur=[1, 2])"
    )

    def at(text, nth=0):
        where = -1
        for _ in range(nth + 1):
            where = line.index(text, where + 1)
        return numbers.parameter_at(line, where)

    assert at("1200") == ("lpf", line.index("1200"), line.index("1200") + 4)
    assert at("400")[0] == "lpf"
    assert at("0.5")[0] == "amp"
    assert at("4)") is None  # var's time
    assert at("-1")[0] == "pan"
    assert numbers.parameter_at(line, line.index("(0, 1)") + 1)[0] == "pan"  # a chord in it
    assert at("2]") is None  # the notes: no parameter
    assert numbers.parameter_at(line, line.index("[1, 2]") + 1) is None  # dur
    assert numbers.parameter_at("lpf=[400*2, 800]", 6) is None  # an expression
    assert numbers.parameter_at('x = ["4", 5]', 10) == ("x", 10, 11)  # a string before: skipped
