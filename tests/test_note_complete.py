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


def test_where_the_numbers_of_the_list_are():
    before, after = "p1 >> pluck([0, (2, 4), -1.5, ", "7], dur=2)"
    found = nc.spots(before, after)
    text = before + after
    assert [text[s.start : s.end] for s in found] == ["0", "2", "4", "-1.5", "7"]
    assert [s.degree for s in found] == [0, 2, 4, F(-3, 2), 7]
    assert [text[slice(*s.chord)] if s.chord else "" for s in found] == [
        "",
        *["(2, 4)"] * 2,
        "",
        "",
    ]
    # a chord not closed yet; code behind the cursor ends it
    found = nc.spots("p1 >> pluck(P[0, (2, 4", ", var([5])])")
    assert [s.degree for s in found] == [0, 2, 4] and found[-1].chord is not None
    assert nc.spots("p1 >> pluck([0, 2], dur=[1, ") == []


def test_the_note_argument_whatever_it_holds():
    before, after = "p1 >> pluck(P[0, (2, 4), [5, 7]] + [0, ", "1], dur=1/2)"
    found = nc.argument(before, after)
    text = before + after
    assert found.code(text) == "P[0, (2, 4), [5, 7]] + [0, 1]" and not found.pure
    assert text[slice(*found.base)] == "[0, (2, 4), [5, 7]]"
    assert [text[slice(*item)] for item in found.items] == ["0", "(2, 4)", "[5, 7]"]
    assert nc.argument("p1 >> pluck([0, 2", "])").pure
    assert nc.argument("p1 >> pluck(P[0, 2]", ")").pure
    assert nc.argument("p1 >> pluck([0, 2], dur=", "1)") is None  # past the notes
    assert nc.argument("p1 >> pluck(dur=[1, ", "2])") is None  # a keyword
    assert nc.argument("p1 >> pluck(var([0, 2], 4) + ", "1)").base is not None
    assert nc.argument('d1 >> play("x', '")') is None
