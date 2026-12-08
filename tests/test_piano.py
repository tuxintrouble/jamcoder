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
    assert piano.clamp_octave(99) == 6 and piano.clamp_octave(-5) == 2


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
