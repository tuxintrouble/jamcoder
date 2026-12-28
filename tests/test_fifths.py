from jamcoder import fifths
from jamcoder import piano_edit as pe

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]
DORIAN = [0, 2, 3, 5, 7, 9, 10]
PENTA = [0, 2, 4, 7, 9]
HARMONIC = [0, 2, 3, 5, 7, 8, 11]


def test_the_ring_goes_round_in_fifths():
    assert [fifths.NAMES[p] for p in fifths.RING[:4]] == ["C", "G", "D", "A"]
    assert fifths.ring_index(5) == 11  # F, left of C


def test_a_major_scale_is_an_arc_and_harmonic_minor_is_not():
    assert fifths.is_arc(MAJOR, 0)
    assert fifths.is_arc(MAJOR, 6)  # F# major round the bottom
    assert fifths.is_arc(DORIAN, 2)  # D dorian = C major's notes
    assert fifths.is_arc(PENTA, 0)
    assert not fifths.is_arc(HARMONIC, 9)


def test_relative_and_steps_round_the_ring():
    assert fifths.relative(0, minor=False) == 9
    assert fifths.relative(9, minor=True) == 0
    assert fifths.step(0, 1) == 7
    assert fifths.step(0, -1) == 5


def test_degrees_on_the_ring():
    assert fifths.degree_label(6, MAJOR, 2) == "2"  # F# in D major
    assert fifths.degree_label(1, MAJOR, 0) == "0.5"  # C# between C and D
    assert fifths.degree_label(4, MINOR, 0) == "2.5"


def test_the_chords_of_a_major_scale():
    found = fifths.chords(MAJOR, 0)
    assert [c.numeral for c in found] == ["I", "ii", "iii", "IV", "V", "vi", "vii°"]
    assert [c.name for c in found] == ["C", "Dm", "Em", "F", "G", "Am", "Bdim"]
    assert found[4].code() == "(4, 6, 8)"
    assert fifths.chords(MINOR, 9)[0].name == "Am"


def test_no_chords_outside_seven_note_scales():
    assert fifths.chords(PENTA, 0) == []


def test_midi_notes_as_renardo_plays_them():
    assert fifths.midi_notes((0, 2, 4), MAJOR, 0) == [60, 64, 67]
    assert fifths.midi_notes((0,), MAJOR, 2) == [62]
    assert fifths.scale_run(MAJOR, 0) == [60, 62, 64, 65, 67, 69, 71, 72]


def test_shape_warning_only_when_the_number_of_degrees_changes():
    assert fifths.shape_warning(MAJOR, MINOR) == ""
    assert "7 → 5" in fifths.shape_warning(MAJOR, PENTA)


def test_global_code_uses_names():
    assert fifths.global_code("dorian", 2) == 'Scale.default = "dorian"\nRoot.default = "D"'


def edited(text, **kwargs):
    call = pe.find(text, 1)
    first, last, new = fifths.line_code(text, call, **kwargs)
    lines = text.split("\n")
    lines[first - 1 : last] = new.split("\n")
    return "\n".join(lines)


def test_the_line_keeps_its_degrees_and_gets_scale_and_root():
    text = "p1 >> pluck([0, 2, 4], dur=1/2)"
    assert edited(text, scale="minor", root=9) == (
        "p1 >> pluck([0, 2, 4], dur=1/2, scale=Scale.minor, root=9)"
    )


def test_scale_and_root_already_there_are_replaced():
    text = "p1 >> pluck([0, 2], scale=Scale.major, root=0, dur=1)"
    assert edited(text, scale="dorian", root=2) == (
        "p1 >> pluck([0, 2], scale=Scale.dorian, root=2, dur=1)"
    )


def test_keeping_the_notes_writes_the_degrees_anew():
    # C E G in C major, kept in A minor: degrees 2, 4, 6 an octave below A
    text = "p1 >> pluck([0, 2, 4], dur=1)"
    out = edited(text, scale="minor", root=9, keep_notes=True, old=(MAJOR, 0.0), new_steps=MINOR)
    assert out.startswith("p1 >> pluck([-5, -3, -1]")
    assert "scale=Scale.minor" in out and "root=9" in out
    call = pe.find(out, 1)
    assert fifths.midi_notes([n.degree for n in pe.parse(call).notes], MINOR, 9) == [60, 64, 67]


def test_keeping_the_notes_outside_the_scale_gives_a_degree_between():
    text = "p1 >> pluck([2], dur=1)"  # E in C major
    out = edited(text, scale="minor", root=0, keep_notes=True, old=(MAJOR, 0.0), new_steps=MINOR)
    assert out.startswith("p1 >> pluck([2.5]")


def test_flat_keys_are_written_with_flats():
    assert fifths.flats(MAJOR, 5)  # F major: Bb
    assert not fifths.flats(MAJOR, 11)  # B major: A#
    assert fifths.flats(MINOR, 2)  # D minor, as F major
    assert fifths.flats(DORIAN, 0)  # C dorian = Bb major's notes
    assert fifths.name(10) == "Bb" and fifths.name(10, MINOR) == "Bb"  # Bb major, Bb minor
    assert fifths.name(1, MINOR) == "C#"  # C# minor, as E major
    assert [c.name for c in fifths.chords(MAJOR, 5)][3] == "Bb"
    assert fifths.global_code("major", 3) == 'Scale.default = "major"\nRoot.default = "Eb"'
    assert fifths.MINOR_NAMES[fifths.ring_index(0)] == "Am"


def test_brightness_of_the_modes():
    lydian, mixo, phrygian, locrian = (
        [0, 2, 4, 6, 7, 9, 11],
        [0, 2, 4, 5, 7, 9, 10],
        [0, 1, 3, 5, 7, 8, 10],
        [0, 1, 3, 5, 6, 8, 10],
    )
    found = [fifths.brightness(s) for s in (lydian, MAJOR, mixo, DORIAN, MINOR, phrygian, locrian)]
    assert found == [1, 0, -1, -2, -3, -4, -5]
    assert fifths.brightness(PENTA, "majorPentatonic") == 0
    assert fifths.brightness([0, 2, 5, 7, 10], "egyptian") is None


def test_mood_colours_warm_with_a_major_third_cool_with_a_minor_one():
    lydian, mixo, locrian = [0, 2, 4, 6, 7, 9, 11], [0, 2, 4, 5, 7, 9, 10], [0, 1, 3, 5, 6, 8, 10]
    assert fifths.mood_colour(lydian) == fifths.WARM[1]
    assert fifths.mood_colour(mixo) == fifths.WARM[0]
    assert fifths.mood_colour(locrian) == fifths.COOL[0]
    assert fifths.mood_colour([0, 2, 5, 7, 10], "egyptian") is None  # no third
    assert fifths.mood("dorian") == "wistful, hopeful"


def test_the_ring_is_written_sharps_right_flats_left():
    names = [fifths.ring_name(p, MAJOR, 2) for p in fifths.RING]  # D major
    assert names == ["C", "G", "D", "A", "E", "B", "F#", "C#", "Ab", "Eb", "Bb", "F"]
    names = [fifths.ring_name(p, MAJOR, 4) for p in fifths.RING]  # E major: G# and D# in it
    assert names[8:10] == ["G#", "D#"]
