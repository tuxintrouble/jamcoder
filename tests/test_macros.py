"""Macro files and chord names (no Tk)."""

from fractions import Fraction

from jamcoder import chords, macros

LIN = "# lin: a sweep\n# trigger: :lin:{lo}-{hi}/{bars}\nlinvar([{lo}, {hi}], ${1:{bars}})\n"


def test_a_macro_file():
    macro = macros.parse_file("x", LIN)
    assert (macro.name, macro.description, macro.trigger) == (
        "lin",
        "a sweep",
        "lin:{lo}-{hi}/{bars}",
    )
    assert macro.head == "lin:"
    assert macros.parse_file("x", "# a: b\nprint()") is None  # no trigger: no macro


def test_match_and_fill():
    macro = macros.parse_file("x", LIN)
    found = macros.match([macro], "lpf=:lin:-5-0.5/16")
    assert found[1] == 4 and found[2] == {"lo": "-5", "hi": "0.5", "bars": "16"}
    assert macros.fill(macro.body, found[2]) == "linvar([-5, 0.5], ${1:16})"
    assert macros.match([macro], "lpf=lin:1-2/3") is None  # without : it is code
    assert macros.match([macro], "a:lin:1-2/3") is None
    assert macros.fill("{a} {b} {}", {"a": "1"}) == "1 {b} {}"


def test_own_files_replace_built_in_ones(tmp_path):
    own = macros.create(tmp_path, "lin")
    assert "trigger: lin{value}" in own.read_text()
    found = {m.name: m for m in macros.load([macros.BUILTIN_DIR, tmp_path])}
    assert found["lin"].path == own and "euclid" in found
    copy = macros.own_copy(found["euclid"], tmp_path / "mine")
    assert macros.parse_file("euclid", copy.read_text()).trigger == "e{hits}/{steps}"


def test_chords():
    major = [0, 2, 4, 5, 7, 9, 11]
    assert chords.text(":Am7", major) == "(5, 7, 9, 11)"
    assert chords.text("C", major) == "(0, 2, 4)"
    assert chords.text("D", major) == "(1, 3.5, 5)"  # F# lies between F and G
    assert chords.degrees("G7", major, root=7) == [0, 2, 4, Fraction(11, 2)]  # F: below F#
    assert chords.text("Bbmaj7", major)[0] == "("
    assert chords.text("H7", major) is None
