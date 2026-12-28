from jamcoder import audition


def apply(code, line, *args, **kwargs):
    first, last, new = audition.candidate(code, line, *args, **kwargs)
    lines = code.split("\n")
    lines[first - 1 : last] = new.split("\n")
    return "\n".join(lines)


def test_another_synth_keeps_notes_rhythm_and_effects():
    code = "p1 >> pluck([0, 2, 4], dur=1/2, room=0.4)"
    assert apply(code, 1, "bass") == "p1 >> bass([0, 2, 4], dur=1/2, room=0.4)"


def test_a_preset_sets_its_values_and_keeps_the_others():
    code = "p1 >> pluck([0, 2], dur=1/2, amp=0.5, room=0.4)"
    out = apply(code, 1, "bass", {"amp": "0.8", "lpf": "900"})
    assert out == "p1 >> bass([0, 2], dur=1/2, room=0.4, amp=0.8, lpf=900)"


def test_values_the_new_synth_does_not_hear_go():
    code = "p1 >> pluck([0], dur=1, cutoff=300, room=0.4)"

    def unheard(synth, names):
        return ["cutoff"] if synth == "bass" else []

    assert apply(code, 1, "bass", unheard=unheard) == "p1 >> bass([0], dur=1, room=0.4)"


def test_built_from_the_line_as_it_was():
    code = "p1 >> pluck([0], amp=0.5)"
    once = audition.candidate(code, 1, "bass", {"lpf": "900"})[2]
    again = audition.candidate(code, 1, "pads")[2]
    assert "lpf" in once and "lpf" not in again


def test_a_statement_over_several_lines():
    code = "x = 1\n\np1 >> pluck([0, 2],\n      dur=1/2)\nd1 >> play('x')"
    first, last, new = audition.candidate(code, 4, "bass")
    assert (first, last) == (3, 4)
    assert new == "p1 >> bass([0, 2],\n      dur=1/2)"


def test_no_player_no_candidate():
    assert audition.candidate("Clock.bpm = 120", 1, "bass") is None


def test_the_lines_of_one_player():
    code = "p1 >> pluck([0])\np2 >> bass([0])\n\ndef f():\n    p1 >> blip([2])\np10 >> pads()"
    assert audition.player_lines(code, "p1") == [1]  # not inside a function: left as it is


def test_synth_span():
    assert audition.synth_span("  p1 >> pluck([0])") == (8, 13)
    assert audition.synth_span("x = pluck") is None


INFOS = {"bass": {"role": "bass"}, "jbass": {"role": "bass"}, "pluck": {"role": "lead"},
         "pads": {"role": "pad"}, "blip": {"role": "lead"}}  # fmt: skip
SYNTHS = list(INFOS)


def test_the_same_role_first():
    assert audition.ordered(SYNTHS, INFOS, "pluck") == ["pluck", "blip", "bass", "jbass", "pads"]


def test_sample_players_are_not_offered():
    with_samples = [*SYNTHS, "play", "loop", "stretch"]
    assert audition.ordered(with_samples, INFOS, "pluck") == [
        "pluck",
        "blip",
        "bass",
        "jbass",
        "pads",
    ]
    assert audition.next_synth(with_samples, INFOS, "pads", 1) == "pluck"  # not "play"
    assert not audition.instrument("play") and not audition.instrument("loop")
    assert audition.instrument("pluck")


def test_next_synth_goes_round_its_role():
    assert audition.next_synth(SYNTHS, INFOS, "bass", 1) == "jbass"
    assert audition.next_synth(SYNTHS, INFOS, "jbass", 1) == "bass"
    assert audition.next_synth(SYNTHS, INFOS, "bass", -1) == "jbass"
    assert audition.next_synth(SYNTHS, INFOS, "pads", 1) == "pluck"  # alone in its role: all


def test_rows_show_presets_when_open_or_found():
    presets = {"bass": {"deep": {}, "pluck": {}}}
    shut = audition.rows(SYNTHS, INFOS, presets, "pluck")
    assert [v for _, v in shut] == [(s, None) for s in ["pluck", "blip", "bass", "jbass", "pads"]]
    assert any(label.startswith("bass ▸") for label, _ in shut)
    open_ = audition.rows(SYNTHS, INFOS, presets, "pluck", open_={"bass"})
    assert ("bass", "deep") in [v for _, v in open_]
    found = audition.rows(SYNTHS, INFOS, presets, "pluck", query="deep")
    assert [v for _, v in found] == [("bass", None), ("bass", "deep")]
    assert [v for _, v in audition.rows(SYNTHS, INFOS, presets, "pluck", "pad")] == [("pads", None)]


def test_a_search_for_the_synth_leaves_its_presets_shut():
    presets = {"bass": {"deep": {}}}
    assert [v for _, v in audition.rows(SYNTHS, INFOS, presets, "pluck", "bass")] == [
        ("bass", None),
        ("jbass", None),
    ]
    assert ("bass", "deep") in [
        v for _, v in audition.rows(SYNTHS, INFOS, presets, "pluck", "bass deep")
    ]
