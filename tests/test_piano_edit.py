"""piano_edit: a melodic line as notes, and back."""

from fractions import Fraction as F

import pytest

from jamcoder import piano_edit as pe


def roll_of(code: str, line: int = 1) -> tuple[pe.MelodyCall, pe.Roll]:
    call = pe.find(code, line)
    assert call is not None
    return call, pe.parse(call)


def notes(roll):
    return sorted((n.start, n.degree, n.length) for n in roll.notes)


def test_degrees_durations_and_chords_become_notes():
    _, roll = roll_of("p1 >> pluck([0, 2, (0, 4)], dur=[1, 1/2, 3/2])")
    assert notes(roll) == [(0, 0, 1), (1, 2, F(1, 2)), (F(3, 2), 0, F(3, 2)), (F(3, 2), 4, F(3, 2))]
    assert roll.length == 3 and roll.grid == F(1, 2)


def test_lists_of_other_lengths_unroll_till_they_meet():
    _, roll = roll_of("p1 >> pluck([0, 1, 2], dur=[1, 1/2], sus=1/4)")
    assert len(roll.notes) == 6 and roll.length == F(9, 2)
    assert {n.length for n in roll.notes} == {F(1, 4)} and roll.grid == F(1, 4)


def test_a_rest_takes_a_degree_and_makes_no_note():
    _, roll = roll_of("p1 >> pluck([5, 2], dur=[rest(2), 1])")
    assert notes(roll) == [(2, 2, 1)] and roll.length == 3


def test_what_the_roll_cannot_show():
    for code in ("p1 >> pluck(var([0, 2]))", "p1 >> pluck([0, [1, 2]])",
                 "p1 >> pluck([0], dur=PDur(3, 8))"):  # fmt: skip
        with pytest.raises(pe.Unsupported):
            roll_of(code)
    assert pe.find('d1 >> play("x.o.")', 1) is None


def test_written_back_as_the_same_code():
    code = "p1 >> pluck([0, 2, (0, 4)], dur=[1, 1/2, 3/2], oct=4)"
    call, roll = roll_of(code)
    assert pe.write(code, call, roll)[2] == code


def test_a_moved_and_shortened_note_writes_sus_and_a_rest():
    code = "p1 >> blip([0, 2], dur=1, amp=[1, 0.5], room=var([0, 1]))"
    call, roll = roll_of(code)
    first = min(roll.notes, key=lambda n: n.start)
    roll.remove(first)  # the gap before the 2 becomes a rest
    second = roll.notes[0]
    second.length = F(1, 2)
    new = pe.write(code, call, roll)[2]
    assert new == (
        "p1 >> blip([2, 2], dur=[rest(1), 1], amp=[1, 0.5], room=var([0, 1]), sus=[1, 1/2])"
    )
    assert "room" in roll.locked
    call, again = roll_of(new)
    assert notes(again) == [(1, 2, F(1, 2))]


def test_parameters_per_event_and_back_to_the_default():
    code = "p1 >> pluck([0, 2, 4, 2], dur=1/2)"
    call, roll = roll_of(code)
    roll.set_value("pan", F(1, 2), -1)
    assert pe.write(code, call, roll)[2] == "p1 >> pluck([0, 2, 4, 2], dur=1/2, pan=[0, -1, 0, 0])"
    roll.set_value("pan", F(1, 2), 0)
    assert pe.write(code, call, roll)[2] == code


def test_no_degrees_yet_and_a_new_player():
    code = "p1 >> pluck()"
    call, roll = roll_of(code)
    assert notes(roll) == [(0, 0, 1)]
    roll.grid = F(1, 2)  # read off the line: 1; a note is at least a grid step
    roll.add(F(1), 4, F(1, 2))
    roll.length = F(2)
    assert pe.write(code, call, roll)[2] == "p1 >> pluck([0, 4], sus=[1, 1/2])"
    assert pe.statement("p2", "keys", roll) == "p2 >> keys([0, 4], sus=[1, 1/2])"


def test_note_names_follow_the_scale():
    major = [0, 2, 4, 5, 7, 9, 11]
    assert pe.note_name(0, major) == "C5" and pe.note_name(2, major) == "E5"
    assert pe.note_name(7, major) == "C6" and pe.note_name(-1, major) == "B4"
    assert pe.note_name(0, major, root=2) == "D5"


MAJOR = [0, 2, 4, 5, 7, 9, 11]


def test_a_tone_between_the_scales_is_a_degree_between_as_renardo_plays_it():
    degrees = [pe.degree_text(pe.degree_at(s, MAJOR)) for s in range(-1, 13)]
    assert degrees == ["-1", "0", "0.5", "1", "1.5", "2", "3", "3.5", "4", "4.5", "5", "5.5",
                       "6", "7"]  # fmt: skip
    assert [pe.semitone(pe.degree_at(s, MAJOR), MAJOR) for s in range(-1, 13)] == list(
        range(-1, 13)
    )
    harmonic = [0, 2, 3, 5, 7, 8, 11]  # 8 to 11: a step of three
    assert pe.degree_at(9, harmonic) == F(16, 3) and pe.degree_text(F(16, 3)) == "16/3"
    assert pe.explain(F(1, 2), MAJOR, "major") == "C#5 · 0.5: between 0 (C) and 1 (D), not in major"
    assert pe.explain(F(9), MAJOR, "major") == "E6 · 9 = 2 + 7: 1 octave up"
    assert pe.explain(F(2), MAJOR, "major") == "E5 · 2: note 3 of major"


def test_degrees_between_are_read_and_written_as_decimals():
    code = "p1 >> pluck([0, 0.5, 1.5])"
    call, roll = roll_of(code)
    assert [n.degree for n in roll.notes] == [0, F(1, 2), F(3, 2)]
    assert pe.write(code, call, roll)[2] == code


def test_another_scale_keeps_the_pitches_and_is_written():
    code = "p1 >> pluck([0, 1.5, 4], dur=1)"
    call, roll = roll_of(code)
    chromatic = list(range(12))
    assert pe.rescale(roll, MAJOR, chromatic) == 0
    roll.scale = "chromatic"
    assert pe.write(code, call, roll)[2] == "p1 >> pluck([0, 3, 7], dur=1, scale=Scale.chromatic)"
    minor = [0, 2, 3, 5, 7, 8, 10]
    pe.rescale(roll, chromatic, minor)  # D# is in minor: a whole degree
    roll.scale = "minor"
    new = "p1 >> pluck([0, 2, 4], dur=1, scale=Scale.minor)"
    assert pe.write(code, call, roll)[2] == new
    call = pe.find(new, 1)
    assert pe.write(new, call, roll)[2] == new  # the scale replaced, not added twice


def test_filled_takes_the_bars_the_notes_fill():
    from fractions import Fraction as F

    roll = pe.Roll([pe.Note(F(0), 0, F(1)), pe.Note(F(5), 2, F(1))], F(16))
    assert pe.filled(roll) == 8  # two bars; the empty ones after them go
    roll.notes.append(pe.Note(F(8), 1, F(1, 2)))
    assert pe.filled(roll) == 12
    assert pe.filled(pe.Roll([], F(8))) == 4  # at least a bar
    assert pe.filled(pe.Roll([pe.Note(F(1), 0, F(1))], F(2))) == 2  # a short loop stays
    assert pe.filled(pe.Roll([pe.Note(F(2), 0, F(1))], F(2))) == 4  # until a note is past it
