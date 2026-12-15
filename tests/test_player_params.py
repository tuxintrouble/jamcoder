import json
from pathlib import Path

from jamcoder import player_params as pp
from jamcoder.backends.renardo.language import RenardoLanguage

INFO = json.loads(
    (Path(__file__).parent.parent / "src/jamcoder/backends/renardo/params.json").read_text()
)
BASS = [["amp", 1], ["sus", 1], ["pan", 0], ["freq", 0], ["vib", 0], ["fmod", 0], ["rate", 8],
        ["bus", 0], ["blur", 1], ["beat_dur", 1], ["atk", 0.01], ["decay", 0.01], ["rel", 0.01],
        ["peak", 1], ["level", 0.8]]  # fmt: skip


def names(params):
    return [p.name for p in params]


def test_faders_hold_the_synth_moved_up_and_knobs_the_effects():
    layout = pp.layout(BASS, ["lpf", "room"], INFO)
    assert names(layout.synth) == [
        "atk",
        "decay",
        "rel",
        "vib",
        "fmod",
        "blur",
        "rate",
        "peak",
        "level",
    ]
    assert "sus" not in names(layout.synth) and "amp" not in names(layout.synth)
    assert names(layout.effects)[:6] == ["amp", "lpf", "lpr", "hpf", "hpr", "room"]
    assert layout.effects[0].default == 1  # the synth's own volume, a knob
    assert layout.pages == 5  # amp and 33 effects in the reference, 7 a page
    synth, effects = layout.page(1)
    assert names(synth) == ["peak", "level"] and len(effects) == 7
    assert layout.page(layout.pages) == layout.page(0)  # round again


def test_a_synths_own_arguments_come_after_the_envelope():
    keys = [["amp", 1], ["sus", 1], ["vib", 0], ["fmod", 0], ["cutoff", 400.0], ["input", None]]
    layout = pp.layout(keys, [], INFO)
    assert names(layout.synth) == ["cutoff", "vib", "fmod"]  # no envelope: the next move up
    cutoff = layout.synth[0]
    assert cutoff.kind == "hz" and cutoff.default == 400.0


def test_renardo_sets_atk_and_rate_whatever_the_file_says():
    layout = pp.layout(BASS, [], INFO)
    by = {p.name: p for p in layout.synth}
    assert by["atk"].default == 0.01 and by["rate"].default == 0.0


def test_controls_turn_values_into_numbers_one_would_write():
    lpf = pp._reference("lpf", INFO, None)
    assert lpf.kind == "hz" and lpf.value(0) == 200 and lpf.value(1) == 8000
    assert abs(lpf.unit(lpf.value(0.5)) - 0.5) < 0.01  # logarithmic both ways
    crush = pp._reference("crush", INFO, None)
    assert crush.value(0.51) == round(crush.value(0.51))
    room = pp._reference("room", INFO, None)
    assert room.value(0.333) == 0.33 and room.unit(2) == 1.0
    assert pp.text(800.0) == "800" and pp.text(0.25) == "0.25"


def test_a_control_changes_the_number_or_appends_the_parameter():
    language = RenardoLanguage()
    text = "b1 >> bass([0, 2], lpf=800, room=[0, 0.5])\np1 >> pluck(\n    [0],\n)"
    call = language.player_call(text, 1)
    assert pp.edit(call, "lpf", 1200.0) == (1, 23, 26, "1200")
    assert pp.edit(call, "room", 0.4) is None  # a pattern stays as it is
    assert pp.current(call, pp._reference("room", INFO, None)) == (None, False)
    assert pp.edit(call, "hpf", 300.0) == (1, 41, 41, ", hpf=300")
    pluck = language.player_call(text, 3)
    assert pp.edit(pluck, "atk", 0.5) == (3, 8, 8, " atk=0.5,")
    assert language.player_call("x = 1", 1) is None


def test_a_value_that_is_no_number_says_what_it_is():
    assert pp.kind("linvar([200, 2000], 8)") == "linvar"
    assert pp.kind(" var([0, 0.5])") == "var"
    assert pp.kind("[0, 0.5]") == "pattern" and pp.kind("P[1, 2]") == "pattern"


def test_the_cursor_in_a_keyword_argument_names_its_parameter():
    language = RenardoLanguage()
    line = "b1 >> bass([0, 2], lpf = 800, room=[0, 0.5])"
    call = language.player_call(line, 1)
    at = [pp.at_cursor(call, 1, column, line) for column in range(len(line) + 1)]
    lpf, room = line.index("lpf"), line.index("room")
    assert at[lpf] == at[lpf + 8] == "lpf" and at[lpf - 1] is None  # name to value's end
    assert at[room] == at[room + 13] == "room" and at[0] is None
    layout = pp.layout(BASS, ["lpf", "room", "crush"], INFO)
    assert layout.page_of("lpf") == 0 and layout.page_of("nope") is None


def test_a_new_parameter_can_go_on_a_line_of_its_own():
    language = RenardoLanguage()
    call = language.player_call("b1 >> bass([0, 2], lpf=800)", 1)
    assert pp.edit(call, "atk", 1.0, "    ") == (1, 26, 26, ",\n    atk=1")
    text = "b1 >> bass(\n    [0, 2],\n)"
    call = language.player_call(text, 1)
    assert pp.edit(call, "atk", 1.0, "    ") == (2, 11, 11, "\n    atk=1,")
    call = language.player_call("b1 >> bass()", 1)
    assert pp.edit(call, "atk", 1.0, "    ") == (1, 11, 11, "atk=1")  # the first: in place


def test_only_what_the_code_names_gets_a_control_the_rest_is_offered():
    catalogue = pp.layout(BASS, ["lpf", "room", "crush"], INFO)
    done = pp.arrange(catalogue, ["room", "dur", "rel", "lpf", "vib", "nothing"])
    faders, knobs = done.page(0)
    assert names(faders) == ["rel", "vib"] and names(knobs) == ["room", "lpf"]  # dur: excluded
    assert done.pages == 1 and done.page_of("room") == 0 and done.page_of("atk") is None
    offered = names(done.rest)
    assert "atk" in offered and "crush" in offered and "room" not in offered
    assert "dur" not in offered  # excluded: not offered either


def test_without_code_there_is_one_empty_page():
    catalogue = pp.layout(BASS, ["lpf"], INFO)
    done = pp.arrange(catalogue, [])
    assert done.pages == 1 and done.page(0) == ((), ())


def test_mixed_in_code_order_by_rows_or_by_columns():
    catalogue = pp.layout(BASS, ["lpf", "room"], INFO)
    code = ["room", "rel", "lpf", "vib"]
    rows = pp.arrange(catalogue, code, pp.Options(order="code"))
    assert names(rows.page(0)[1]) == ["room", "rel", "lpf", "vib"] and rows.page(0)[0] == ()
    columns = pp.arrange(catalogue, code, pp.Options(order="code", fill="columns"))
    assert names(columns.page(0)[1]) == ["room", "lpf"]  # knobs: 1st and 3rd
    assert names(columns.page(0)[0]) == ["rel", "vib"]  # faders below them


def test_a_placed_control_keeps_its_place_and_new_code_goes_to_the_end():
    catalogue = pp.layout(BASS, ["lpf", "room"], INFO)
    first = pp.arrange(catalogue, ["lpf", "rel"])
    later = pp.arrange(catalogue, ["room", "lpf", "rel"], kept=first.kept)
    assert names(later.page(0)[1]) == ["lpf", "room"]  # room came later: behind lpf
    gone = pp.arrange(catalogue, ["room"], kept=later.kept)  # lpf left the code
    assert names(gone.page(0)[1]) == ["room"]
    again = pp.arrange(catalogue, ["room", "lpf"], kept=pp.Kept())  # sorted anew
    assert names(again.page(0)[1]) == ["room", "lpf"]
    assert pp.exclude_names("dur, sus amp") == {"dur", "sus", "amp"}


def test_remove_takes_a_parameter_with_one_of_its_commas():
    def removed(line: str, name: str) -> str:
        language = RenardoLanguage()
        call = language.player_call(line, 1)
        _l, start, end = call.values[name][1]
        first, last = pp.span_of(line, start, end)
        return line[:first] + line[last:]

    assert removed("b1 >> bass([0], lpf=800, room=0.5)", "lpf") == "b1 >> bass([0], room=0.5)"
    assert removed("b1 >> bass([0], lpf=800, room=0.5)", "room") == "b1 >> bass([0], lpf=800)"
    assert removed("b1 >> bass(lpf=800)", "lpf") == "b1 >> bass()"
    line = "    room=0.5,"  # a line of its own: what is left is blank
    first, last = pp.span_of(line, 9, 12)
    assert line[:first] + line[last:] == "    "
