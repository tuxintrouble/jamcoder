"""note_complete: where a note value is typed."""

from fractions import Fraction as F

from jamcoder import note_complete as nc


def test_a_note_list_being_typed():
    found = nc.context("p1 >> pluck([0, 2, ")
    assert found.used == [0, 2] and found.typed == "" and found.chord == []
    found = nc.context("p1 >> pluck([0, 4, 1")
    assert found.used == [0, 4] and found.typed == "1"
    assert nc.context("p1 >> pluck([0, -1.5, 3/2, -").used == [0, F(-3, 2), F(3, 2)]


def test_a_chord_and_p_brackets():
    found = nc.context("p1 >> pluck(P[0, (2, 4, ")
    assert found.used == [0, 2, 4] and found.chord == [2, 4]
    assert nc.context("p1 >> pluck([0, (2, 4), ").chord == []


def test_no_note_expected():
    for before in (
        "p1 >> pluck(",  # the list is not open yet
        "p1 >> pluck([0, 2], ",  # the next argument
        "p1 >> pluck([0, 2], dur=[1, ",  # a list, but of dur
        "p1 >> pluck(var([0, ",  # code
        "p1 >> pluck([0, 2])",  # closed
        'd1 >> play("x',  # samples
        "x = [0, 2, ",  # no player
    ):
        assert nc.context(before) is None, before


def test_the_lines_octave_scale_and_root():
    found = nc.context("p1 >> pluck([0, ", "2], oct=4, scale=Scale.minor, root=2)")
    assert (found.octave, found.scale, found.root) == (4, "minor", 2.0)
    assert (
        nc.statement_after("2], dur=1,\n    oct=4)\n\nd1 >> play('x')") == "2], dur=1,\n    oct=4)"
    )
