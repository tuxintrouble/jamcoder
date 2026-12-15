from jamcoder.page_bar import dots
from jamcoder.param_picker import matches


def test_the_dots_fill_the_shown_page_and_mark_the_devices():
    assert dots(1, 3, 0) == [("○", True), ("●", False), ("○", False)]
    assert dots(0, 1, None) == [("●", False)]


def test_the_search_finds_what_begins_with_it_first():
    items = ["amp", "lpf", "lpr", "hpf", "chop", "slide"]
    assert matches(items, "lp") == ["lpf", "lpr"]
    assert matches(items, "") == items
    many = ["b1.lpf", "b1.room", "p1.lpf", "p1.echo"]
    assert matches(many, "lpf") == ["b1.lpf", "p1.lpf"]
    assert matches(many, "b1 ") == ["b1.lpf", "b1.room"]
    assert matches(many, "p1 lp") == ["p1.lpf"]
    assert matches(["hpf", "pshift"], "p") == ["pshift", "hpf"]  # begins with it first
