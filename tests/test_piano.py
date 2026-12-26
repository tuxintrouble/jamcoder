import pytest

from jamcoder import piano


def test_names_and_computer_keys():
    assert piano.note_name(60) == "C4" and piano.note_name(61) == "C#4"
    assert piano.note_name(36) == "C2"
    assert piano.note_for("a", 4) == 60 and piano.note_for("A", 4) == 60  # with Shift too
    assert piano.note_for("w", 4) == 61 and piano.note_for("k", 4) == 72
    assert piano.note_for("z", 3) == piano.note_for("y", 3) == 56  # QWERTZ and QWERTY
    assert piano.note_for("odiaeresis", 4) == 76
    assert piano.note_for("q", 4) is None and piano.note_for("Left", 4) is None
    assert piano.clamp_octave(99) == 7 and piano.clamp_octave(-5) == 0


def test_layout_spans_the_keyboard():
    keys = piano.layout()
    assert keys[0] == (36, False, 0.0) and keys[-1][0] == 96
    whites = [k for k in keys if not k[1]]
    assert len(keys) == 61 and len(whites) == 36
    assert dict((n, x) for n, _, x in keys)[61] == pytest.approx(
        0.7 + 7 * 2
    )  # C#4, two octaves above C2
    with pytest.raises(ValueError):
        piano.layout(37, 60)
    shown = piano.labels(4)
    assert shown[60] == "A" and shown[68] == "Z" and shown[76] == "Ö" and len(shown) == 17
    assert piano.labels(4, piano.default_letters("en_US.UTF-8"))[76] == ";"
    assert piano.default_letters("de_DE.UTF-8")[8] == "Z"


def test_the_keys_shown_follow_the_octave():
    assert piano.first_shown(4) == piano.FIRST  # C2 to C7
    assert piano.first_shown(2) == 12 and piano.first_shown(0) == 0
    for octave in range(piano.LOWEST, piano.HIGHEST + 1):
        first = piano.first_shown(octave)
        keys = piano.labels(octave)
        assert first <= min(keys) and max(keys) <= first + piano.SPAN <= 127


def test_degree_is_what_renardo_plays():
    assert piano.degree(60) == "0"
    assert piano.degree(62) == "1"
    assert piano.degree(72) == "7"
    assert piano.degree(59) == "-1"
    assert piano.degree(61) == "0.5"
    assert piano.degree(66) == "3.5"
    assert piano.degree(49) == "-6.5"  # between C3 (-7) and D3 (-6)
    assert piano.degree(58) == "-1.5"
    assert piano.degree(36) == "-14"


MINOR = [0, 2, 3, 5, 7, 8, 10]


def test_degree_in_other_scales_and_roots():
    assert piano.degree(63, MINOR) == "2" and piano.degree(64, MINOR) == "2.5"
    assert piano.degree(59, MINOR) == "-0.5"  # B3: between Bb3 (-1) and C4 (0)
    assert piano.degree(62, MINOR, 2) == "0"  # D minor: D4 is 0
    assert piano.degree(61, MINOR, 2) == "-0.5"
    assert piano.degree(65, [0, 2, 4, 7, 9]) == "2.33"  # F in major pentatonic
    assert piano.degree(61, [5, 0]) == "1"  # not a scale: chromatic
    assert piano.in_scale(65) and not piano.in_scale(66)
    assert piano.in_scale(65, MINOR, 2) and not piano.in_scale(66, MINOR, 2)
    assert piano.is_root(62, MINOR, 2) and piano.is_root(50, MINOR, 2)
    assert not piano.is_root(60, MINOR, 2)
    assert piano.root_name(2) == "D" and piano.root_name(0.5) == "0.5"


def test_a_key_outside_ascii_is_known_by_what_it_types():
    assert piano.key_name("??", "ö") == "odiaeresis" and piano.key_name("??", "Ö") == "odiaeresis"
    assert piano.note_for(piano.key_name("??", "ö"), 4) == 76  # E5, past P
    assert piano.key_name("a", "a") == "a" and piano.key_name("Left", "") == "Left"
    assert piano.key_name("x", "x") == "x"  # no note: stays as it is


def test_keys_count_by_where_they_lie():
    assert piano.position(38) == 0 and piano.position(47) == 16  # A, and right of L
    assert piano.position(29) == 8  # Z on QWERTZ, Y on QWERTY: the same key
    assert piano.position(52) is None and piano.position(None) is None
    assert piano.learned("ö") == "Ö" and piano.learned(";") == ";"
    assert piano.learned("") is None and piano.learned(" ") is None
