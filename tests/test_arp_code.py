"""The arpeggio as code: the running one as a Player, a recording short."""

import itertools
import json
import os
import subprocess

import pytest

from jamcoder import arp_code as ac
from jamcoder import recording
from jamcoder.backends.renardo import find_renardo
from jamcoder_agent.controllers import arpeggio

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


def test_a_fixed_velocity_is_the_players_amp():
    # the arpeggiator plays every note alike, however hard the keys were struck
    for velocities in ((127, 64, 20), (127, 127, 127)):
        steps = [[[n], [v]] for n, v in zip((C, E, G), velocities, strict=True)]
        code = ac.player_code(arp(velocity="fixed", steps=steps))
        assert code == "a1 >> pluck([0, 2, 4], dur=1/4, amp=0.79, scale=Scale.major)"


def test_random_chords_and_chromatic():
    assert ac.player_code(arp(pattern="random")).startswith("a1 >> pluck(PRand([0, 2, 4])")
    chord = ac.player_code(arp(pattern="chord", steps=[[[C, E, G], [127, 127, 127]]]))
    assert chord == "a1 >> pluck((0, 2, 4), dur=1/4, scale=Scale.major)"
    sharp = ac.player_code(arp(steps=[[[61], [127]], [[C], [127]]]))
    assert sharp == "a1 >> pluck([1, 0], dur=1/4, scale=Scale.chromatic)"


def test_no_keys_no_code():
    assert ac.player_code(arp(steps=[])) == ""


class Pat(list):
    """Renardo's Pattern as far as the code uses it (checked against the real
    one in `test_renardo_plays_the_same`)."""

    def arp(self, keys):
        chord = lambda base, k: tuple(base + n for n in k) if isinstance(k, tuple) else base + k  # noqa: E731
        return Pat(chord(base, k) for base in self for k in keys)

    def rotate(self, n):
        return Pat(self[n:] + self[:n])

    def palindrome(self, a, b):
        assert (a, b) == (1, -1)
        return Pat(self + self[-2:0:-1])


class MakePat:
    def __getitem__(self, items):
        return Pat(items if isinstance(items, tuple) else (items,))


def call(code):
    """(notes, arguments) of a generated player."""
    source = code.split(">>", 1)[1].strip()
    names = {"P": MakePat(), "pluck": lambda notes, **kw: (notes, kw)}
    names["Scale"] = type("Scale", (), {"major": "major", "chromatic": "chromatic"})
    notes, kw = eval(source, names)  # noqa: S307
    return notes if isinstance(notes, list) else [notes], kw


def cases():
    """Every pattern, with even and uneven velocities, from every step on."""
    chords = [(C,), (E, C), (G, C, E), (57, 64, 60), (61, 64, 68), (C, E, G, 71), (C, E, G, 71, 74)]
    patterns = [p for p in arpeggio.PATTERNS if p != "random"]
    for chord, pattern, octaves, even in itertools.product(
        chords, patterns, (1, 2, 3, 4), (True, False)
    ):
        keys = [(n, 100 if even else 60 + 9 * i) for i, n in enumerate(chord)]
        steps = arpeggio.sequence(keys, pattern, octaves)
        for phase in range(len(steps) if len(steps) < 40 else 3):
            yield arp(
                pattern=pattern,
                octaves=octaves,
                phase=phase,
                steps=[[list(n), list(v)] for n, v in steps],
            )


def test_the_short_form_plays_the_same_steps():
    short = 0
    for case in cases():
        code = ac.player_code(case)
        plain = ac.player_code({**case, "octaves": 1})  # never short
        assert ".arp(" not in plain
        assert len(code) <= len(plain)
        (notes, kw), (want, want_kw) = call(code), call(plain)
        assert list(notes) == list(want), code
        amps, want_amps = (k.pop("amp", 1) for k in (kw, want_kw))
        if isinstance(want_amps, list):
            assert [amps[i % len(amps)] for i in range(len(want))] == want_amps, code
        else:
            assert amps == want_amps
        assert kw == want_kw
        short += code != plain
    assert short > 500


def held(pattern, octaves, *notes, velocities=None, **over):
    keys = list(zip(notes, velocities or [127] * len(notes), strict=True))
    steps = arpeggio.sequence(keys, pattern, octaves)
    steps = [[list(n), list(v)] for n, v in steps]
    return ac.player_code(arp(pattern=pattern, octaves=octaves, steps=steps, **over))


def test_octaves_are_written_as_arp():
    end = ", dur=1/4, scale=Scale.major)"
    assert held("up", 3, C, E, G) == f"a1 >> pluck(P[0, 7, 14].arp([0, 2, 4]){end}"
    assert held("down", 3, C, E, G) == f"a1 >> pluck(P[14, 7, 0].arp([4, 2, 0]){end}"
    assert held("played", 3, G, C, E) == f"a1 >> pluck(P[0, 7, 14].arp([4, 0, 2]){end}"
    assert held("chord", 3, C, E, G) == f"a1 >> pluck(P[0, 7, 14].arp([(0, 2, 4)]){end}"
    turn = "P[0, 7, 14].arp([0, 2, 4]).palindrome(1, -1)"
    assert held("up-down", 3, C, E, G) == f"a1 >> pluck({turn}{end}"
    riff = "P[0, 7].arp([0, 4, 7, 9, 11, 9, 7, 4])"
    assert held("ballad", 2, C, E, G) == f"a1 >> pluck({riff}{end}"
    assert held("up", 3, 61, 64, 68) == (
        "a1 >> pluck(P[0, 12, 24].arp([1, 4, 8]), dur=1/4, scale=Scale.chromatic)"
    )


def test_the_short_form_starts_where_the_beat_lies_and_keeps_the_velocities():
    loud = (127, 64, 100)
    code = held("up", 3, C, E, G, velocities=loud, phase=3)  # a whole octave on
    assert code.startswith("a1 >> pluck(P[7, 14, 0].arp([0, 2, 4]), dur=1/4, amp=[1, 0.5, 0.79],")
    code = held("up", 3, C, E, G, velocities=loud, phase=4)
    assert "P[0, 7, 14].arp([0, 2, 4]).rotate(4), dur=1/4, amp=[0.5, 0.79, 1]," in code
    # up-down gives its velocities no short list: the plain one stays
    assert ".arp(" not in held("up-down", 3, C, E, G, velocities=loud)


def test_a_short_list_stays_plain():
    assert "pluck([0, 2, 4, 7, 9, 11]," in held("up", 2, C, E, G)
    assert "pluck([0, 7, 14]," in held("up", 3, C)  # .arp() would be longer
    assert ".arp(" not in held("acid", 1, C, E, G)
    assert "PRand([0, 2, 4, 7, 9, 11, 14, 16, 18])" in held("random", 3, C, E, G)


REAL = """
import json, socket, sys
def blocked(*args, **kw): raise OSError("no sending in this test")
for name in ("send", "sendall", "sendto", "sendmsg", "connect", "connect_ex"):
    setattr(socket.socket, name, blocked)
from renardo_lib.Patterns import P, Pattern
for name in ("TimeVar", "Pvar", "PvarGenerator", "PlayerKey"):  # set by modules that need a clock
    if not hasattr(Pattern, name):
        setattr(Pattern, name, type(name, (), {}))
flat = lambda p: [list(x) if hasattr(x, "data") else x for x in Pattern(p)]
print(json.dumps([flat(eval(code)) for code in json.load(sys.stdin)]))
"""


@pytest.mark.renardo
def test_renardo_plays_the_same():
    """The short lists in Renardo's own Pattern class: nothing else of it
    runs, and nothing is sent."""
    found = find_renardo()
    if found is None:
        pytest.skip("renardo not installed")
    python = os.path.join(os.path.dirname(os.path.realpath(found)), "python")

    def head(code):  # the first argument: the notes
        return " ".join(code.split()).split("pluck(", 1)[1].split(", dur=", 1)[0]

    pairs = {}
    for case in cases():
        code = ac.player_code(case)
        if ".arp(" in code:
            plain = ac.player_code({**case, "octaves": 1})
            pairs[head(code)] = head(plain)
    lists = [*pairs, *pairs.values()]
    done = subprocess.run(
        [python, "-c", REAL], input=json.dumps(lists), capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    played = json.loads(done.stdout)
    assert len(pairs) > 200
    assert played[: len(pairs)] == played[len(pairs) :]


def test_long_lines_are_wrapped_as_valid_code():
    many = ", ".join(str(n) for n in range(60))
    for part in (f"[{many}]", f"PRand([{many}])", f"P[0, 7].arp([{many}]).rotate(3)"):
        code = recording.layout("a1 >> pluck", [part, "dur=1/4"])
        assert max(map(len, code.split("\n"))) <= recording.LINE
        assert "".join(code.split()) == "".join(f"a1 >> pluck({part}, dur=1/4,)".split())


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
    # a silent step first; with a gap the swing cannot ride on the steps
    assert code == (
        "k1 >> pluck(\n"
        "    P[None,] | P[0,].duplicate(4) | P[None,],\n"
        "    dur=P[1,] | P[1/4,].duplicate(4) | P[2,],\n"
        "    sus=1/8,\n"
        "    scale=Scale.major,\n"
        ")"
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
