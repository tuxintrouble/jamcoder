"""sounds: presets as the sound of a player line."""

import json

from jamcoder import sounds


def test_the_sound_of_a_line():
    code = "p1 >> pluck([0, 2], dur=1/2, amp=0.8, lpf=var([500, 2000]),\n    room=0.4, oct=4)"
    call = sounds.find(code, 2)
    assert sounds.of_line(code, call) == {
        "amp": "0.8",
        "lpf": "var([500, 2000])",
        "room": "0.4",
        "oct": "4",
    }
    drums = 'd1 >> play("x", sample=2, rate=2)'
    assert sounds.of_line(drums, sounds.find(drums, 1)) == {"_": '"x"', "rate": "2"}  # the pattern
    off = "p1 >> pluck([0], room=0, lpf=800, shape=[0, 0.5])"
    assert sounds.of_line(off, sounds.find(off, 1), {"room", "lpf", "shape"}) == {
        "lpf": "800",
        "shape": "[0, 0.5]",
    }  # an effect that is off is not part of the sound


def test_the_names_a_preset_sets_go():
    code = "p1 >> pluck([0, 2], amp=0.8, dur=1/2, lpf=500, room=0.4)"
    first, last, new, close = sounds.without(code, 1, {"amp", "room", "sus"})
    assert (first, last, new) == (1, 1, "p1 >> pluck([0, 2], dur=1/2, lpf=500)")
    assert close == (1, len(new) - 1)
    assert sounds.without("p1 >> pluck(amp=1)", 1, {"amp"})[2] == "p1 >> pluck()"
    assert sounds.without("x = 1", 1, {"amp"}) is None
    assert sounds.joined("pluck([0], dur=1") == ", "
    assert sounds.joined("pluck(") == ""
    assert sounds.joined("pluck([0], ") == ""
    assert sounds.snippet({"amp": "0.8", "pan": "[-1, 1]"}, 3) == "amp=${3:0.8}, pan=${4:[-1, 1]}"


def test_saved_and_loaded_over_the_built_in(tmp_path):
    assert "soft" in sounds.load(None)["pluck"]  # JamCoder brings some
    sounds.save(tmp_path, "pluck", "  soft ", {"amp": "0.2"})
    sounds.save(tmp_path, "pluck", "mine", {"room": "1"})
    found = sounds.load(tmp_path)["pluck"]
    assert found["soft"] == {"amp": "0.2"} and found["mine"] == {"room": "1"}
    assert list(json.loads((tmp_path / "pluck.json").read_text())) == ["soft", "mine"]
    (tmp_path / "bad.json").write_text("[1")
    assert "bad" not in sounds.load(tmp_path)


def test_keywords_and_a_preset_merged():
    assert sounds.keywords("lpf=800, pan=[-1, 1]") == {"lpf": "800", "pan": "[-1, 1]"}
    assert sounds.keywords("lpf=") is None and sounds.keywords("") == {}
    assert sounds.merged("chop=2, room=0.9", {"room": "0.4", "oct": "4"}, drop=("oct",)) == (
        "chop=2, room=0.4"
    )


def test_a_pattern_replaces_the_first_argument():
    code = 'd1 >> play("x-o-", amp=1, room=0.2)'
    first, last, new, close = sounds.without(code, 1, {"amp"}, '"<x x ><  o >"')
    assert new == 'd1 >> play("<x x ><  o >", room=0.2)' and close == (1, len(new) - 1)
    assert sounds.text({"_": '"x"', "amp": "1"}) == '"x", amp=1'
    assert sounds.snippet({"_": '"x"', "amp": "1"}) == "amp=${1:1}"


def test_own_presets_hide_a_built_in_one_with_null(tmp_path):
    (tmp_path / "pluck.json").write_text('{"soft": null, "mine": {"amp": "1"}}')
    found = sounds.load(tmp_path)["pluck"]
    assert "soft" not in found and "bright" in found and found["mine"] == {"amp": "1"}


def test_own_file_starts_as_a_copy_of_the_built_in_ones(tmp_path):
    path = sounds.own_file(tmp_path, "pluck")
    assert json.loads(path.read_text()) == sounds.load(None)["pluck"]
    path.write_text("{}")
    assert sounds.own_file(tmp_path, "pluck").read_text() == "{}"  # there: left as it is


def test_keywords_on_lines_of_their_own_leave_no_blank_line():
    body = "    [(-2, 0, 2)],\n    dur=4,\n    amp=[1,\n         0],\n    mix=0.4\n"
    code = f"k1 >> pluck(\n{body})\nx = 1"
    call = sounds.find(code, 1)
    assert sounds.of_line(code, call) == {"amp": "[1, 0]", "mix": "0.4"}
    first, last, new, close = sounds.without(code, 1, {"amp"})
    assert (first, last) == (1, 7)  # the lines replaced, though the new ones are fewer
    assert new == "k1 >> pluck(\n    [(-2, 0, 2)],\n    dur=4,\n    mix=0.4,\n)" and close == (5, 0)
    new = sounds.without(code, 1, {"mix", "amp"})[2]
    assert new == "k1 >> pluck(\n    [(-2, 0, 2)],\n    dur=4,\n)"
    assert sounds.own_lines("    dur=4,", {"amp": "1", "pan": "0"}) == (
        "    amp=${1:1},\n    pan=${2:0},\n"
    )


def test_the_other_editors_write_such_calls_too():
    from jamcoder import sample_edit as se

    lines = ["d1 >> play(", '    "x-o-",', "    dur=1,  # slow", ")"]
    row, start, end, new = se.last_in(lines, (4, 0), "pan=1")
    assert (row, lines[row - 1][:start] + new + lines[row - 1][end:]) == (
        3, "    dur=1, pan=1,  # slow",
    )  # fmt: skip
    assert se.last_in(["f(x=1)"], (1, 5), "y=2") == (1, 5, 5, ", y=2")
    assert se.last_in(["f()"], (1, 2), "y=2") == (1, 2, 2, "y=2")
    assert se.no_blanks(["a", "  ", ""], ["a", "  x=1,", ""]) == ["a", ""]


def test_heard_keeps_only_what_the_synth_hears():
    deaf = {"osync", "dxv"}
    unheard = lambda names: [n for n in names if n in deaf]  # noqa: E731
    assert sounds.heard("osync=1, lpf=800, dxv=32, room=0.4", unheard) == "lpf=800, room=0.4"
    assert sounds.heard("lpf=800", unheard) == "lpf=800"
    assert sounds.heard("", unheard) == ""
    assert sounds.heard("lpf=", unheard) == "lpf="  # not code: as it is
