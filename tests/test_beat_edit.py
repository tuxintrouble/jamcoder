"""The beat editor's logic: play strings as a grid and back."""

import pytest

from jamcoder import beat_edit as be


def rows(beat):
    return {t.token: "".join("x" if c else "." for c in t.cells) for t in beat.tracks}


def test_a_plain_string_is_a_track_per_character():
    beat = be.parse("x.o.x-o-")
    assert (beat.steps, beat.sub) == (8, 1)
    assert rows(beat) == {"x": "x...x...", "o": "..x...x.", "-": ".....x.x"}
    assert be.to_string(beat) == "x.o.x-o-"


def test_spaces_are_rests_and_come_back_as_dots():
    assert be.to_string(be.parse("x o ")) == "x.o."


def test_a_split_step_and_the_cells_it_needs():
    beat = be.parse("x.[oo].")
    assert (beat.steps, beat.sub) == (4, 2)
    assert rows(beat) == {"x": "x.......", "o": "....xx.."}
    assert be.to_string(beat) == "x.[oo]."
    beat = be.parse("x[---]")
    assert beat.sub == 3 and be.to_string(beat) == "x[---]"


def test_a_sample_number_is_its_own_track():
    beat = be.parse("|x2|.x.")
    assert rows(beat) == {"|x2|": "x...", "x": "..x."}
    assert be.to_string(beat) == "|x2|.x."


def test_hits_at_once_become_layers_and_layers_read_back():
    beat = be.parse("x.o.")
    beat.track("-").cells[:] = [True] * 4
    text = be.to_string(beat)
    assert text == "<x...><..o.><---->"
    assert rows(be.parse(text)) == rows(beat)


def test_layers_of_other_lengths_repeat():
    beat = be.parse("<x.><-.-.--..>")
    assert beat.steps == 8  # lcm(2, 8)
    assert rows(beat)["x"] == "x." * 4


@pytest.mark.parametrize("text", ["x(oo)", "x{o-}", "x<o.>", "[x[oo]]", "|xx|", "x]"])
def test_what_a_grid_cannot_show_is_left_alone(text):
    with pytest.raises(be.Unsupported):
        be.parse(text)


def test_resizing_repeats_or_keeps_the_hits_in_time():
    beat = be.parse("x.o.")
    longer = beat.resized(steps=8)
    assert be.to_string(longer) == "x.o.x.o."
    finer = beat.resized(sub=2)
    assert finer.sub == 2 and be.to_string(finer) == "x.o."
    coarse = be.parse("x[.o]").resized(sub=1)
    assert be.to_string(coarse) == "x."  # the off-beat cell has no place: gone


def test_a_value_per_step_for_a_parameter():
    beat = be.parse("x.o.", {"amp": [1, 0.5], "pan": -1, "rate": None, "dur": 0.5})
    assert beat.params == {"amp": [1, 0.5, 1, 0.5], "pan": [-1.0] * 4}
    assert beat.locked == {"rate"}  # code, not numbers: left alone
    assert be.param_text(beat, "amp") == "[1, 0.5, 1, 0.5]"
    assert be.param_text(beat, "pan") == "-1"  # one value for all: one number
    beat.params["amp"] = [1.0] * 4
    assert be.param_text(beat, "amp") is None  # the default
    assert beat.values("echo") == [0.0] * 4 and "echo" not in beat.params
    beat.set_value("echo", 2, 0.5)
    assert be.params_text(beat) == ["pan=-1", "echo=[0, 0, 0.5, 0]"]
    assert be.param_range("lpf") == (0.0, 1.0, 0.0)  # not suggested: 0 to 1


def test_find_and_write_back_into_the_line():
    code = "Clock.bpm = 120\n\nd1 >> play('x.o.', dur=1/2, amp=[1, 0.5], room=0.3)\n"
    call = be.find(code, 3)
    assert call.player == "d1" and call.pattern == "x.o." and call.quote == "'"
    assert be.dur_of(call) == 0.5
    beat = be.parse(call.pattern, {k: a.value for k, a in call.keywords.items()})
    beat.toggle(0, 2)  # x on where o is
    beat.toggle(1, 2)  # o off
    beat.params["amp"] = [1.0] * 4
    first, last, new = be.write(code, call, beat)
    assert (first, last) == (3, 3)
    assert new == "d1 >> play('x.x.', dur=1/2, room=0.3)"  # room: as it was
    beat.params["amp"][1] = 0.25
    assert (
        be.write(code, call, beat)[2]
        == "d1 >> play('x.x.', dur=1/2, amp=[1, 0.25, 1, 1], room=0.3)"
    )


def test_parameters_are_added_and_taken_out_together():
    code = 'd1 >> play("x.o.")'
    call = be.find(code, 1)
    beat = be.parse(call.pattern)
    beat.params["amp"] = [1, 0.5, 1, 0.5]
    beat.set_value("pan", 0, -1)
    new = be.write(code, call, beat)[2]
    assert new == 'd1 >> play("x.o.", amp=[1, 0.5, 1, 0.5], pan=[-1, 0, 0, 0])'
    call = be.find(new, 1)
    beat = be.parse(call.pattern, {k: a.value for k, a in call.keywords.items()})
    beat.params["amp"], beat.params["pan"] = [1.0] * 4, [0.0] * 4
    assert be.write(new, call, beat)[2] == 'd1 >> play("x.o.")'
    assert be.statement("d2", be.parse("x-"), dur=0.25) == 'd2 >> play("x-", dur=0.25)'


def test_only_play_with_a_plain_string_is_found():
    assert be.find("p1 >> pluck([0, 2])", 1) is None
    assert be.find('d1 >> play(f"x{n}")', 1) is None
    assert be.find("d1 >> play(P['x', 'o'])", 1) is None


def test_a_backslash_sample_is_written_escaped():
    beat = be.Beat(2)
    beat.track("\\").cells[0] = True
    assert be.literal(be.to_string(beat)) == '"\\\\."'


def test_every_drum_preset_opens_in_the_beat_editor():
    """play's presets (preset_files/play.json): their layers come round together."""
    import ast

    from jamcoder import sounds

    for name, sound in sounds.load(None)["play"].items():
        beat = be.parse(ast.literal_eval(sound[sounds.FIRST]))
        assert beat.steps <= 16, name


def test_layers_of_other_lengths_say_so():
    with pytest.raises(be.Unsupported, match="layers of 2, 15, 16 steps meet again after 240"):
        be.parse("<x  x     xx    ><    o       o  o><-->")
