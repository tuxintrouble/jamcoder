"""The set's mix as a line (mix_line.py)."""

import pytest

from jamcoder import mix_line
from jamcoder_agent.protocol import FADER_UNITY, fader_gain, fader_unit


def test_a_mix_survives_its_line():
    levels = {"b1": (fader_unit(10 ** (-3.5 / 20)), 0.0), "d1": (1.0, -0.25), "p1": (0.0, 0.0)}
    line = mix_line.render({**levels, "x1": mix_line.AS_WRITTEN}, {"d2", "d1"})
    assert line == 'jcmix.levels(b1=-3.5, d1=(6, -0.25), p1=None, mute=["d1", "d2"])'
    found = mix_line.parse(f"Clock.bpm = 120\n\n{line}\n")
    assert (found.line, found.end_line, found.mute) == (3, 3, {"d1", "d2"})
    for name, level in levels.items():
        assert found.levels[name] == pytest.approx(level)
    assert mix_line.canonical(found) == line


def test_no_line_is_an_empty_mix_a_half_typed_one_is_left_alone():
    assert mix_line.parse("b1 >> bass()") == mix_line.Mix()
    assert mix_line.parse("# jcmix.levels(b1=-3)") == mix_line.Mix()
    for half in ("b1=", "b1=x)", "3)", "b1=())"):
        assert mix_line.parse(f"jcmix.levels({half}") is None
    assert mix_line.parse("jcmix.levels(b1=0)").levels["b1"] == (FADER_UNITY, 0.0)
    assert mix_line.render({}, set()) == ""


def test_every_place_of_the_fader_stays_where_it_was():
    for step in range(101):
        place = step / 100
        line = mix_line.render({"b1": (place, 0.0)}, set())
        back = mix_line.parse(line).levels.get("b1", mix_line.AS_WRITTEN)[0]
        assert fader_gain(back) == pytest.approx(fader_gain(place), rel=0.01, abs=0.0011)


def changed(text, new):
    edit = mix_line.change(text, mix_line.parse(text), new)
    return text if edit is None else text[: edit[0]] + edit[2] + text[edit[1] :]


def test_the_line_goes_to_the_end_is_replaced_and_taken_out():
    text = "b1 >> bass()\n"
    with_line = changed(text, "jcmix.levels(b1=-3)")
    assert with_line == f"b1 >> bass()\n\n{mix_line.COMMENT}\njcmix.levels(b1=-3)\n"
    assert changed(with_line, "jcmix.levels(b1=-6)") == with_line.replace("-3", "-6")
    assert changed(with_line, "") == text
    assert changed(text, "") == text
    middle = "jcmix.levels(\n    b1=-3,\n)\nb1 >> bass()"  # over several lines
    assert changed(middle, "jcmix.levels(b1=1)") == "jcmix.levels(b1=1)\nb1 >> bass()"
    assert changed(middle, "") == "b1 >> bass()"


def test_names_outside_the_line():
    text = "b1 >> bass()\n\njcmix.levels(b1=-3, p9=2)\n"
    names = mix_line.named(text, mix_line.parse(text))
    assert "b1" in names and "p9" not in names
    text = changed("b1 >> bass()\n", "jcmix.levels(b1=-3)")  # nor what the comment says
    assert mix_line.named(text, mix_line.parse(text)) == {"b1", "bass"}
