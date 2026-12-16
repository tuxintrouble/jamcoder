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
