"""pattern_eval: what a note pattern plays, as Renardo has it (the values
were taken from renardo_lib's Pattern, 2026-12-17)."""

from fractions import Fraction as F

from jamcoder import pattern_eval as pe


def notes(code):
    found = pe.offline(code)
    assert found is not None, code
    out = []
    for step in found.notes:
        if step is None:
            out.append(None)
        else:
            out.append(step[0] if len(step) == 1 else step)
    return out


def test_arithmetic_goes_element_by_element_until_both_come_round():
    assert notes("P[0, 2, 4] + [0, 1]") == [0, 3, 4, 1, 2, 5]
    assert notes("[0, 1] + P[0, 2, 4]") == [0, 3, 4, 1, 2, 5]
    assert notes("P[0, 2, 4] * 2") == [0, 4, 8]
    assert notes("2 + P[0, 2, 4]") == [2, 4, 6]
    assert notes("P[0, 2, 4] - 1") == [-1, 1, 3]
    assert notes("P[0, 2, 4] / 2") == [0, 1, 2]
    assert notes("P[1, 2] / 2") == [F(1, 2), 1]


def test_chords_and_lists_inside():
    assert notes("P[0, 2, 4] + (0, 4)") == [(0, 4), (2, 6), (4, 8)]
    assert notes("P[0, (2, 4)] + [0, 7]") == [0, (9, 11)]
    assert notes("P[0, [2, 3]]") == [0, 2, 0, 3]
    assert notes("P[0, [2, 3]] + 1") == [1, 3, 1, 4]
    assert notes("P[0, [2, [3, 5]]]") == [0, 2, 0, 3, 0, 2, 0, 5]
    assert notes("P[0, [2, 3]] + [0, 10, 20]") == [0, 12, 20, 2, 10, 22, 0, 13, 20, 3, 10, 23]
    assert notes("[0, 2] + [4]") == [0, 2, 4]  # plain Python lists are joined
    assert notes("[0, (2, 4)]") == [0, (2, 4)]


def test_methods_and_joining():
    assert notes("P[0, 2, 4].reverse()") == [4, 2, 0]
    assert notes("P[0, 2, 4].rotate(1)") == [2, 4, 0]
    assert notes("P[0, 2, 4].stutter(2)") == [0, 0, 2, 2, 4, 4]
    assert notes("P[0, 2, 4].palindrome()") == [0, 2, 4, 4, 2, 0]
    assert notes("P[0, [2, 3], 4].mirror()") == [4, 3, 0, 4, 2, 0]
    assert notes("P[0, 2, 4] | [7]") == [0, 2, 4, 7]
    assert notes("P[0, 2, 4] & [7, 9]") == [(0, 7), (2, 9), (4, 7), (0, 9), (2, 7), (4, 9)]
    assert len(notes("P[0, 1, 2, 3, 4] + [0, 1, 2, 3]")) == pe.MAX_NOTES  # 20, cut at 16


def test_what_is_not_worked_out_here():
    for code in ("PRand([0, 2])", "-P[0, 2]", "var([0, 2])", "P[0, 2].every(2)", "P[0, 2", "x"):
        assert pe.offline(code) is None


def test_what_the_runtime_may_evaluate_while_typing():
    for code in ("P[0, 2] + PRand([0, 2])", "PWalk(8).stutter(2)", "[0, 2]"):
        assert pe.safe(code), code
    for code in ("open('x')", "Clock.bpm", "p1.stop()", "P[0]._data", "9 ** 9 ** 9", "f(1)"):
        assert not pe.safe(code), code


def test_the_runtimes_answer():
    reply = {"values": [0, 3, 4, 1, 2, 5, 0, 3, 4, 1, 2, 5], "length": 6}
    assert pe.from_runtime(reply, "P[0, 2, 4] + [0, 1]").notes == [(n,) for n in (0, 3, 4, 1, 2, 5)]
    found = pe.from_runtime({"values": [1, [2, 4], 1, [2, 4]]}, "x")
    assert found.notes == [(1,), (2, 4)] and not found.random
    found = pe.from_runtime({"values": [3, 1, 4, 1]}, "PRand(8)")
    assert found.random and len(found.notes) == 4  # the values it played this time
    assert pe.from_runtime({"error": "NameError"}, "x") is None


def test_none_is_a_silent_step_as_in_renardo():
    """Taken from renardo_lib's Pattern, 2026-12-25: +, -, * leave None
    so, a chord too; /, //, % and ** are an error there."""
    assert notes("[None, 0, 2]") == [None, 0, 2]
    assert notes("P[0, None, 2] + 2") == [2, None, 4]
    assert notes("P[0, None, 2] - 1") == [-1, None, 1]
    assert notes("P[0, None, 2] + (0, 4)") == [(0, 4), None, (2, 6)]
    assert notes("P[0, None, 2] + [0, 1]") == [0, None, 2, 1, None, 3]
    assert notes("P[0, None, 2].mirror()") == [2, None, 0]
    assert notes("P[0, None] & [4]") == [(0, 4), 4]  # the None in the chord is silent
    for code in ("P[0, None] / 2", "P[0, None] // 2", "P[0, None] % 7", "P[0, None] ** 2"):
        assert pe.offline(code) is None, code
