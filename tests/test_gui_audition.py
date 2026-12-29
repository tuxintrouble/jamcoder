"""Trying other synths on a player line (sound_picker.py, app_audition.py)."""

import pytest
from gui_helpers import pump, shot, type_text, until

from jamcoder.blocks import find_block

pytestmark = pytest.mark.gui

LINE = "p1 >> pluck([0, 2, 4], dur=1/2)"


def running(app, code):
    type_text(app, code)
    app.tab.text.mark_set("insert", "1.3")
    app.run(find_block)
    until(app, lambda: "p1" in app.player_states)


def test_the_picker_plays_each_sound_and_esc_brings_the_old_one_back(app):
    running(app, LINE)
    app.try_synths()
    picker = app.sound_picker
    assert picker is not None
    picker.query.set("bass")
    pump(app)
    picker.move(0)
    pump(app, 0.3)  # the sound plays when the list rests
    synth = picker.value()[0]
    assert "bass" in synth
    assert app.backend.executed[-1] == f"p1 >> {synth}([0, 2, 4], dur=1/2)"
    assert app.tab.get_text() == LINE  # the text stays as it was
    shot(app, "sound_picker", picker.window)
    picker.cancel()
    pump(app)
    assert app.backend.executed[-1] == LINE
    assert app.sound_picker is None


def test_enter_keeps_the_sound_in_all_lines_of_the_player(app):
    running(app, f"{LINE}\n\np1 >> pluck([7], dur=2)\np2 >> blip([0])")
    app.tab.text.mark_set("insert", "1.3")
    app.try_synths()
    picker = app.sound_picker
    picker.query.set("bass")
    pump(app)
    picker.all_lines.set(True)
    synth = picker.value()[0]
    picker.keep()
    pump(app)
    lines = app.tab.get_text().split("\n")
    assert lines[0] == f"p1 >> {synth}([0, 2, 4], dur=1/2)"
    assert lines[2] == f"p1 >> {synth}([7], dur=2)"
    assert lines[3] == "p2 >> blip([0])"


def test_alt_up_on_the_synth_name_steps_through_synths(app):
    running(app, LINE)
    app.tab.text.mark_set("insert", "1.8")  # on "pluck"
    app.tab.step_number(1)
    pump(app)
    changed = app.tab.get_text()
    assert not changed.startswith("p1 >> pluck(") and changed.endswith("([0, 2, 4], dur=1/2)")
    assert app.backend.executed[-1] == changed
    app.tab._escape()
    pump(app)
    assert app.tab.get_text() == LINE
    app.tab.step_number(1)
    pump(app)
    app.tab._return()
    pump(app)
    assert app.tab.get_text() == changed  # Enter keeps it, no new line


def test_sample_lines_have_no_other_sounds_to_try(app):
    drums = "d1 >> play('x-o-')"
    type_text(app, drums)
    app.tab.text.mark_set("insert", "1.3")
    app.try_synths()
    assert app.sound_picker is None
    assert "d1 plays samples (play)" in app.status_msg.get()
    app.tab.text.mark_set("insert", "1.8")  # on "play"
    app.tab.step_number(1)
    pump(app)
    assert app.tab.get_text() == drums


def test_alt_up_on_a_number_still_steps_the_number(app):
    type_text(app, LINE)
    app.tab.text.mark_set("insert", "1.14")  # on the 0
    app.tab.step_number(1)
    pump(app)
    assert app.tab.get_text().startswith("p1 >> pluck([1, 2, 4]")


def test_typing_into_the_line_ends_the_synth_trial(app):
    """Alt+Down tries a synth; typed into the line since, Esc and Enter are the
    editor's again: nothing typed goes."""
    running(app, LINE)
    tab = app.tab
    tab.text.mark_set("insert", "1.8")
    tab.step_number(1)
    pump(app)
    tab.text.insert("1.end - 1c", ", amp=1")
    edited = tab.get_text()
    tab._escape()
    pump(app)
    assert tab.get_text() == edited  # not the old line over what was typed
    tab.text.mark_set("insert", "1.end")
    tab._return()
    pump(app)
    assert tab.get_text().count("\n") == 1  # Enter makes its line


def test_closing_the_tab_ends_the_picker_with_the_sound_as_before(app):
    app.new_file()
    running(app, LINE)
    app.try_synths()
    picker = app.sound_picker
    picker.query.set("bass")
    pump(app)
    picker.move(0)
    pump(app, 0.3)
    assert app.backend.executed[-1] != LINE
    app._forget(app.tab)
    pump(app)
    assert app.sound_picker is None and app.backend.executed[-1] == LINE


def test_the_picker_keeps_nothing_when_a_line_came_above(app):
    running(app, LINE)
    app.try_synths()
    picker = app.sound_picker
    picker.query.set("bass")
    pump(app)
    app.tab.text.insert("1.0", "p2 >> blip([0])\n")
    picker.keep()
    pump(app)
    assert app.tab.get_text() == "p2 >> blip([0])\n" + LINE
    assert "nothing kept" in app.status_msg.get()


class Key:
    """An arrow key's event as the picker's bindings see it."""

    def __init__(self, widget):
        self.widget = widget


def test_right_opens_the_presets_each_is_heard_and_enter_keeps_one(app):
    running(app, LINE)
    app.try_synths()
    picker = app.sound_picker
    assert picker.value() == ("pluck", None)  # the line's own synth first
    soft = app.backend.language.presets["pluck"]["soft"]
    assert "pluck ▸" in picker.box.get(0)
    picker._right(Key(picker.box))
    pump(app)
    labels = list(picker.box.get(0, "end"))
    assert "pluck ▸" not in labels[0]
    assert any(label.strip() == "pluck:soft" for label in labels)
    assert picker.value() == ("pluck", None)  # opening plays nothing new
    while picker.value() != ("pluck", "soft"):
        picker.move(1)
    pump(app, 0.3)  # heard where the list rests
    heard = app.backend.executed[-1]
    assert heard.startswith("p1 >> pluck([0, 2, 4], dur=1/2")
    assert all(f"{key}=" in heard for key in soft)  # the preset's values
    assert app.tab.get_text() == LINE  # the text stays until Enter
    assert all(f"{key}=" in picker.code.get("1.0", "end") for key in soft)
    shot(app, "sound_picker_presets", picker.window)
    picker._left(Key(picker.box))  # ← closes them, back on their synth
    pump(app)
    assert picker.value() == ("pluck", None)
    assert not any(label.strip() == "pluck:soft" for label in picker.box.get(0, "end"))
    picker._right(Key(picker.box))
    pump(app)
    while picker.value() != ("pluck", "soft"):
        picker.move(1)
    picker.keep()
    assert app.status_msg.get() == "p1: pluck:soft (this line)"  # before the run's "ok"
    pump(app)
    kept = app.tab.get_text()
    assert kept.startswith("p1 >> pluck([0, 2, 4], dur=1/2")
    assert all(f"{key}=" in kept for key in soft)
    assert app.sound_picker is None
    assert app.backend.executed[-1] == kept  # the player plays what the text says


def test_a_search_for_a_presets_name_finds_it_with_its_synth(app):
    running(app, LINE)
    app.try_synths()
    picker = app.sound_picker
    picker.query.set("soft")
    pump(app)
    values = [value for _, value in picker.shown]
    assert ("pluck", "soft") in values
    assert values[values.index(("pluck", "soft")) - 1] == ("pluck", None)  # under its synth
    picker.cancel()
    pump(app)
    assert app.backend.executed[-1] == LINE
