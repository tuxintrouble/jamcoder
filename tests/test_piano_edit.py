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


def test_none_is_a_step_without_a_note():
    call, roll = roll_of("p1 >> pluck([None, 0, 2], dur=[2, 1, 1])")
    assert notes(roll) == [(2, 0, 1), (3, 2, 1)] and roll.length == 4
    assert pe.texts(roll)["degrees"] == "[None, 0, 2]" and pe.texts(roll)["dur"] == "[2, 1, 1]"
    _, chord = roll_of("p1 >> pluck([None, (0, 4)], dur=1)")
    assert notes(chord) == [(1, 0, 1), (1, 4, 1)]
    with pytest.raises(pe.Unsupported):
        roll_of("p1 >> pluck([(0, None)])")  # a None in a chord: not in the roll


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


def test_a_moved_and_shortened_note_writes_sus_and_a_silent_step():
    code = "p1 >> blip([0, 2], dur=1, amp=[1, 0.5], room=var([0, 1]))"
    call, roll = roll_of(code)
    first = min(roll.notes, key=lambda n: n.start)
    roll.remove(first)  # the gap before the 2 becomes a silent None
    second = roll.notes[0]
    second.length = F(1, 2)
    new = pe.write(code, call, roll)[2]
    assert new == ("p1 >> blip([None, 2], dur=1, amp=[1, 0.5], room=var([0, 1]), sus=[1, 1/2])")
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


def test_each_note_of_a_chord_its_own_length():
    code = "p1 >> keys([(-7, 2, 4), (3, 5), (2, 4), (3, 5)], dur=1, sus=[(4, 1, 1), 1, 1, 1])"
    call, roll = roll_of(code)
    assert (0, -7, 4) in notes(roll) and (0, 2, 1) in notes(roll) and roll.length == 4
    assert pe.write(code, call, roll)[2] == code  # read and written the same
    note = next(n for n in roll.notes if n.degree == 4)
    note.length = F(2)  # a second one held longer
    assert pe.texts(roll)["sus"] == "[(4, 1, 2), 1, 1, 1]"
    for n in roll.notes:
        n.length = F(1)  # all as long as their steps: no sus
    assert pe.texts(roll)["sus"] is None
    with pytest.raises(pe.Unsupported):
        roll_of("p1 >> keys([0, 2], sus=[(1, 2), 1])")  # lengths for one note


def test_times_off_the_grid_stay_where_they_are():
    code = "p1 >> pluck([0, 2, 4], dur=[25/48, 23/48, 3], sus=1/2)"  # played, no grid
    call, roll = roll_of(code)
    assert roll.grid == F(1, 4) and notes(roll)[1] == (F(25, 48), 2, F(1, 2))
    assert pe.texts(roll)["dur"] == "[25/48, 23/48, 3]"
    with pytest.raises(pe.Unsupported):
        roll_of("p1 >> pluck([0, 2], dur=[1/96, 1])")  # finer than a take keeps


def test_quantize_moves_starts_and_lengths_towards_the_grid():
    played = "p1 >> pluck([0, 2, 4], dur=[26/48, 22/48, 3], sus=[22/48, 1/2, 1], amp=[1, 0.5, 1])"
    _, roll = roll_of(played)
    assert pe.quantize(roll, F(1, 4), 0.5) == 1  # half way: 26/48 → 25/48
    assert notes(roll)[1] == (F(25, 48), 2, F(1, 2))
    assert roll.value("amp", F(25, 48)) == 0.5  # the value goes with its note
    assert pe.quantize(roll, F(1, 4), 1.0, lengths=True) == 2
    assert notes(roll) == [(0, 0, F(1, 2)), (F(1, 2), 2, F(1, 2)), (1, 4, 1)]
    assert pe.texts(roll)["dur"] == "[1/2, 1/2, 3]" and pe.texts(roll)["amp"] == "[1, 0.5, 1]"
    _, roll = roll_of("p1 >> pluck([0, 0], dur=[1/48, 2], sus=[1/48, 1])")
    pe.quantize(roll, F(1, 4))  # two of one row on one start: the longer stays
    assert notes(roll) == [(0, 0, 1)]


def test_a_take_is_laid_over_the_roll_round_its_loop():
    roll = pe.Roll([pe.Note(F(0), F(0), F(1))], F(4), params={"amp": {F(0): 1.0}})
    notes = [{"beat": 0.0, "note": 60, "velocity": 127, "length": 1.0},  # on C at 0: gone
             {"beat": 1.02, "note": 64, "velocity": 64, "length": 0.5},  # E, a bit late
             {"beat": 3.5, "note": 67, "velocity": 100, "length": 2.0}]  # fmt: skip
    added = pe.merge_take(roll, notes, 4.0, [0, 2, 4, 5, 7, 9, 11])
    assert added == 2
    got = sorted((n.start, n.degree, n.length) for n in roll.notes)
    assert got == [(0, 0, 1), (F(49, 48), 2, F(1, 2)), (F(7, 2), 4, F(1, 2))]  # to the end
    assert roll.params["amp"][F(49, 48)] == 0.5
    pe.merge_take(roll, [{"beat": 2.5, "note": 72, "velocity": 1, "length": 1}], 2.0,
                  [0, 2, 4, 5, 7, 9, 11])  # fmt: skip
    assert any(n.start == F(1, 2) and n.degree == 7 for n in roll.notes)  # 4.5 round 4


def test_picked_notes_move_together_and_quantize_alone():
    a, b, c = pe.Note(F(0), F(0), F(1)), pe.Note(F(1), F(2), F(1)), pe.Note(F(2), F(4), F(1))
    roll = pe.Roll([a, b, c], F(4), params={"amp": {F(0): 0.5, F(1): 0.7, F(2): 0.9}})
    assert pe.move(roll, [a, b], F(1), lambda n: n.degree + 2)  # a beat later, two up
    assert sorted((n.start, n.degree) for n in roll.notes) == [(1, 2), (2, 4)]  # c: covered
    assert roll.params["amp"] == {F(1): 0.5, F(2): 0.7}  # values went along
    assert not pe.move(roll, [a], F(-2), lambda n: n.degree)  # before 0: nothing moves
    assert not pe.move(roll, [a], F(0), lambda n: None) and a.start == 1
    d = pe.Note(F(1, 48) + 3, F(0), F(1, 2))
    e = pe.Note(F(1, 48) + 1, F(5), F(1, 2))
    roll = pe.Roll([d, e], F(4))
    assert pe.quantize(roll, F(1, 4), only=[d]) == 1
    assert d.start == 3 and e.start == F(1, 48) + 1  # e not picked: as it was


def test_copy_paste_and_duplicate():
    a, b = pe.Note(F(1), F(0), F(1, 2)), pe.Note(F(2), F(2), F(3, 4))
    roll = pe.Roll([a, b], F(4), params={"amp": {F(1): 0.5, F(2): 0.8}})
    items = pe.clip(roll, [b, a])
    assert items == [(0, 0, F(1, 2), {"amp": 0.5}), (1, 2, F(3, 4), {"amp": 0.8})]
    new = pe.paste(roll, items, F(4))  # at the frame, beat 5
    assert [(n.start, n.degree) for n in new] == [(4, 0), (5, 2)]
    assert roll.params["amp"][F(5)] == 0.8 and len(roll.notes) == 4
    assert pe.span([a, b], F(1, 4)) == 2  # 1 to 2.75: two beats on
    assert pe.span([pe.Note(F(0), F(0), F(3, 4))], F(1, 4)) == F(3, 4)  # below a beat: grid steps
    assert pe.span([a, pe.Note(F(3), F(0), F(1, 2))], F(1, 4)) == 4  # 1 to 3.5: the next bar
    assert pe.span([a, pe.Note(F(5), F(0), F(1))], F(1, 4)) == 8  # 1 to 6: two bars
    assert pe.paste(roll, items, F(-1)) is None and len(roll.notes) == 4  # before 0: nothing
    up = pe.paste(roll, items, F(1), lambda d: d + 7)  # an octave up, over the first
    assert [(n.start, n.degree) for n in up] == [(1, 7), (2, 9)] and len(roll.notes) == 6
