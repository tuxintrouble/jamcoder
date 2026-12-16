"""The arpeggio as code: the running one as a Player, a recording short."""

from jamcoder import arp_code as ac

C, E, G = 60, 64, 67


def arp(**over):
    base = {
        "pattern": "up",
        "rate": "1/16",
        "gate": 1.0,
        "swing": 0.0,
        "velocity": "played",
        "steps": [[[C], [100]], [[E], [100]], [[G], [100]]],
        "phase": 0,
    }
    base.update(over)
    return base


def test_the_running_arpeggio():
    assert ac.player_code(arp()) == ("a1 >> pluck([0, 2, 4], dur=1/4, amp=0.79, scale=Scale.major)")


def test_the_list_starts_where_the_beat_lies():
    # step 1 of the arpeggio (E) sounds on grid step 0: the list starts with it
    assert ac.player_code(arp(phase=1)).startswith("a1 >> pluck([2, 4, 0]")
    assert ac.player_code(arp(phase=-11)).startswith("a1 >> pluck([2, 4, 0]")  # -11 % 3 == 1


def test_gate_swing_and_velocities():
    code = ac.player_code(
        arp(
            gate=0.5,
            swing=0.5,
            rate="1/8",
            steps=[[[C], [127]], [[G], [64]]],
        ),
        "a2",
        "keys",
    )
    assert code == (
        "a2 >> keys([0, 4], dur=1/2, sus=1/4, delay=[0, 1/8], amp=[1, 0.5], scale=Scale.major)"
    )


def test_random_chords_and_chromatic():
    assert ac.player_code(arp(pattern="random")).startswith("a1 >> pluck(PRand([0, 2, 4])")
    chord = ac.player_code(arp(pattern="chord", steps=[[[C, E, G], [127, 127, 127]]]))
    assert chord == "a1 >> pluck((0, 2, 4), dur=1/4, scale=Scale.major)"
    sharp = ac.player_code(arp(steps=[[[61], [127]], [[C], [127]]]))
    assert sharp == "a1 >> pluck([1, 0], dur=1/4, scale=Scale.chromatic)"


def test_no_keys_no_code():
    assert ac.player_code(arp(steps=[])) == ""


def test_runs():
    assert ac.runs([1, 2, 1, 2, 1, 2, 3]) == [([1, 2], 3), ([3], 1)]
    assert ac.runs([1, 2, 3]) == [([1, 2, 3], 1)]
    assert ac.runs([5, 5, 5, 5]) == [([5], 4)]


def take(notes, bars=1, rate=0.25, swing=0.0):
    return {
        "notes": [{"beat": b, "note": n, "velocity": 127, "length": 0.125} for b, n in notes],
        "bars": bars,
        "beats_per_bar": 4.0,
        "arp": {"rate": rate, "swing": swing},
    }


def test_a_recording_short():
    first = [(i * 0.25, (C, E, G, E)[i % 4]) for i in range(8)]
    second = [(2 + i * 0.25, (E, G)[i % 2]) for i in range(8)]
    code = ac.compact_code(take(first + second))
    assert code == (
        "k1 >> pluck(P[0, 2, 4, 2].duplicate(2) | P[2, 4].duplicate(4), dur=1/4, sus=1/8,"
        " scale=Scale.major)"
    )


def test_a_recording_with_a_gap():
    code = ac.compact_code(take([(1.0, C), (1.25, C), (1.5, C), (1.75, C)], swing=0.5))
    # a rest first; with a gap the swing cannot ride on the steps
    assert code == (
        "k1 >> pluck([0], dur=P[rest(1),] | P[1/4,].duplicate(4) | P[rest(2),], sus=1/8,"
        " scale=Scale.major)"
    )
    assert "delay" not in code
    swung = ac.compact_code(take([(i * 0.25, C) for i in range(16)], swing=0.5))
    assert swung == "k1 >> pluck([0], dur=1/4, sus=1/8, delay=[0, 1/16], scale=Scale.major)"


def test_a_chord_goes_into_a_note_list_as_it_fits():
    from jamcoder.app_arp import chord_insert

    assert chord_insert("p1 >> pluck([", "(0, 2, 4)") == "(0, 2, 4)"
    assert chord_insert("p1 >> pluck([0", "(0, 2, 4)") == ", (0, 2, 4)"
    assert chord_insert("p1 >> pluck([0, ", "(0, 2, 4)") == "(0, 2, 4)"
    assert chord_insert("p1 >> pluck([0, (", "(0, 2, 4)") == "0, 2, 4"  # in an open chord
    assert chord_insert("p1 >> pluck([(0, 2), ", "4") == "4"
    assert chord_insert("p1 >> pluck([", "(0, 2, 4)", "0, 1])") == "(0, 2, 4), "
