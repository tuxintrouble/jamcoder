from jamcoder import recording


def take(notes, bars=1):
    return {
        "notes": [{"beat": b, "note": n, "velocity": v, "length": 0} for b, n, v in notes],
        "bars": bars,
        "beats_per_bar": 4.0,
    }


def test_a_melody_in_c_major_becomes_degrees_and_durations():
    played = take([(0.02, 60, 127), (0.98, 62, 127), (2.1, 64, 127), (2.9, 67, 127)])
    code = recording.to_code(played, "k1", "pluck")  # on the grid: beats 0, 1, 2 and 3
    assert code == "k1 >> pluck([0, 1, 2, 4], dur=1, scale=Scale.major)"
    played = take([(0.0, 60, 127), (1.0, 62, 127), (1.75, 64, 127), (3.0, 67, 127)])
    assert recording.to_code(played).startswith("k1 >> pluck([0, 1, 2, 4], dur=[1, 3/4, 5/4, 1]")


def test_chords_rests_amp_and_chromatic():
    played = take([(1.0, 60, 64), (1.0, 64, 64), (1.0, 67, 64), (3.0, 61, 127)], bars=2)
    code = recording.to_code(played, "k2", "keys")
    assert code == (
        "k2 >> keys([None, (0, 4, 7), 1], dur=[1, 2, 5], amp=[0.5, 0.5, 1], scale=Scale.chromatic)"
    )
    assert recording.to_code(take([]), "k1", "pluck") == ""


def test_grid_and_names():
    played = take([(0.0, 72, 127), (0.36, 71, 127), (3.99, 48, 127)])
    assert recording.to_code(played, grid=0.5) == (
        "k1 >> pluck([7, 6, -7], dur=[1/2, 3, 1/2], scale=Scale.major)"
    )  # 3.99 rounds to 4, the end of the loop: it stays in as its last half beat
    assert recording.to_code(take([(0.0, 60, 127), (2.0, 60, 127)]), grid=0.25).endswith(
        "([0, 0], dur=2, scale=Scale.major)"
    )
    assert recording.number(1 / 3) == "1/3" and recording.number(2.0) == "2"
    assert recording.free_player({"k1", "k3"}) == "k2"


def test_held_lengths_become_sus_only_where_they_matter():
    def held(notes):
        return {
            "notes": [{"beat": b, "note": 60, "velocity": 127, "length": n} for b, n in notes],
            "bars": 1,
            "beats_per_bar": 4.0,
        }

    legato = held([(0, 0.95), (1, 1.0), (2, 2.1)])
    assert "sus" not in recording.to_code(legato)  # as long as the steps: Renardo's default
    staccato = held([(0, 0.2), (1, 0.2), (2, 0.25), (3, 0.3)])
    assert recording.to_code(staccato).endswith("dur=1, sus=1/4, scale=Scale.major)")
    mixed = held([(1, 3.0), (2, 0.5)])  # the first rings over the second
    assert recording.to_code(mixed) == (
        "k1 >> pluck([None, 0, 0], dur=[1, 1, 2], sus=[1, 3, 1/2], scale=Scale.major)"
    )


def test_grids_from_coarse_to_fine():
    assert list(recording.GRIDS) == ["1/1", "1/2", "1/3", "1/4", "1/8", "off"]
    played = {
        "notes": [{"beat": 0.4, "note": 60, "velocity": 127, "length": 0}],
        "bars": 1,
        "beats_per_bar": 4.0,
    }
    assert recording.to_code(played, grid=1.0).startswith("k1 >> pluck([0], dur=4")


def _durations(code: str) -> list:
    """The dur list of generated code, as exact fractions."""
    import ast
    from fractions import Fraction

    call = ast.parse(code).body[0].value.right
    dur = next(k.value for k in call.keywords if k.arg == "dur")
    items = dur.elts if isinstance(dur, ast.List) else [dur]

    def value(node):
        if isinstance(node, ast.BinOp):
            return Fraction(node.left.value, node.right.value)
        return Fraction(node.value)

    return [value(n) for n in items]


def test_off_keeps_the_timing_and_the_loop_exact():
    import random

    rng = random.Random(7)
    notes, beat = [], 0.31
    while beat < 7.6:  # two bars, played loosely, with notes ringing over others
        notes.append(
            {
                "beat": beat,
                "note": rng.choice([60, 62, 64, 65, 67]),
                "velocity": rng.randint(60, 127),
                "length": rng.uniform(0.1, 1.5),
            }
        )
        beat += rng.uniform(0.11, 0.37)
    played = {"notes": notes, "bars": 2, "beats_per_bar": 4.0}
    code = recording.to_code(played, grid=0.0)
    assert sum(_durations(code)) == 8  # exactly two bars: the loop does not drift
    assert "sus=[" in code and "amp=[" in code and "[None, " in code
    lines = code.splitlines()
    assert len(lines) > 3 and all(len(line) <= recording.LINE for line in lines)
    assert lines[0] == "k1 >> pluck(" and lines[-1] == ")"
    first = notes[0]["beat"]
    assert abs(float(_durations(code)[0]) - first) <= 1 / 96  # the rest before: to 1/48


def test_a_third_grid_stays_exact():
    played = {
        "notes": [
            {"beat": b, "note": 60, "velocity": 127, "length": 0} for b in (0, 0.34, 0.66, 1)
        ],
        "bars": 1,
        "beats_per_bar": 4.0,
    }
    code = recording.to_code(played, grid=1 / 3)
    assert "dur=[1/3, 1/3, 1/3, 3]" in code and sum(_durations(code)) == 4


def test_effects_of_the_looper_are_checked_and_go_into_the_loop():
    from jamcoder.looper_window import fx_problem

    assert fx_problem("") == fx_problem("lpf=800, room=0.4, echo=[0, 0.5]") == ""
    assert "not code" in fx_problem("lpf=800 room")
    assert "name=value" in fx_problem("800") and "name=value" in fx_problem("**x")
    code = recording.loop_code("l1", "rec/take1", 4, 8, 4, fx=" hpf=200 ")
    assert code == 'l1 >> loop("rec/take1", dur=4, hpf=200)'


def test_a_two_letter_synth_is_written_so_renardo_finds_it():
    assert recording.synth_code("fm") == 'SynthDefs["fm"]'
    assert recording.synth_code("pluck") == "pluck"
    assert recording.synth_code("b1") == 'SynthDefs["b1"]' and not recording.is_player_name("B1")


def test_live_effects_go_into_the_call():
    from jamcoder.recording import with_fx

    assert with_fx("k1 >> pluck([0, 2], dur=1)", "lpf=800, room=0.4") == (
        "k1 >> pluck([0, 2], dur=1, lpf=800, room=0.4)"
    )
    assert with_fx("k1 >> pluck(\n    [0, 2],\n    dur=1,\n)", "lpf=800") == (
        "k1 >> pluck(\n    [0, 2],\n    dur=1,\n    lpf=800,\n)"
    )
    assert with_fx("k1 >> pluck([0])", "") == "k1 >> pluck([0])"
    # what the code sets itself is not set twice (a repeated keyword is a SyntaxError)
    assert with_fx("a1 >> pluck([0], dur=1/4, sus=1/7, amp=0.7)", "amp=0.8, sus=2, lpf=900") == (
        "a1 >> pluck([0], dur=1/4, sus=1/7, amp=0.7, lpf=900)"
    )
    assert with_fx("a1 >> pluck([0], amp=0.7)", "amp=0.8") == "a1 >> pluck([0], amp=0.7)"


def test_empty_bars_at_the_start_and_the_end_go():
    from jamcoder.recording import trim

    late = {"bars": 3, "beats_per_bar": 4.0, "notes": [
        {"beat": 3.9, "note": 60, "velocity": 100, "length": 1},  # eager: bar 2
        {"beat": 6.0, "note": 62, "velocity": 100, "length": 1},
    ]}  # fmt: skip
    out = trim(late)
    assert out["bars"] == 1
    assert [round(n["beat"], 2) for n in out["notes"]] == [0.0, 2.0]
    held = {"bars": 2, "beats_per_bar": 4.0,
            "notes": [{"beat": 2.0, "note": 60, "velocity": 100, "length": 5}]}  # fmt: skip
    assert trim(held)["bars"] == 2  # the held note sounds in bar 2
    first = {"bars": 2, "beats_per_bar": 4.0,
             "notes": [{"beat": 1.0, "note": 60, "velocity": 100, "length": 1}]}  # fmt: skip
    assert trim(first)["notes"][0]["beat"] == 1.0 and trim(first)["bars"] == 1


def test_a_root_held_under_changing_chords_keeps_its_length():
    def note(beat, key, held):
        return {"beat": beat, "note": key, "velocity": 127, "length": held}

    played = {
        "notes": [note(0.0, 48, 3.9), note(0.0, 64, 0.95), note(0.0, 67, 0.95),
                  note(1.0, 65, 0.95), note(1.0, 69, 0.95), note(2.0, 64, 0.95),
                  note(2.0, 67, 0.95), note(3.0, 65, 0.95), note(3.0, 69, 0.95)],
        "bars": 1, "beats_per_bar": 4.0,
    }  # fmt: skip
    code = recording.to_code(played, grid=0.25)
    assert "[(-7, 2, 4), (3, 5), (2, 4), (3, 5)]" in code and "dur=1" in code
    assert "sus=[(4, 1, 1), 1, 1, 1]" in code  # the C below holds the bar, as played
