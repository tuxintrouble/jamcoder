"""The mix saved with the set: the faders and the set's jcmix.levels line."""

import pytest
from gui_helpers import pump, until

from jamcoder import mix_line
from jamcoder.blocks import find_block
from jamcoder_agent.protocol import FADER_UNITY, fader_unit

pytestmark = pytest.mark.gui


def column(app, name):
    return next((c for c in app._mix_columns or [] if c["name"] == name), None)


def vol(app, name):
    found = column(app, name)
    return None if found is None else found["vol"]


def opened(app, path, text):
    path.write_text(text)
    tab = app.open_file(path)
    until(app, lambda: app._mix_tab is tab and vol(app, "b1") is not None)
    pump(app, 0.5)
    return tab


def test_a_moved_fader_is_saved_and_comes_back(app, tmp_path):
    path = tmp_path / "set.py"
    tab = opened(app, path, "b1 >> bass([0, 2])\n\nd1 >> play('x')\n")
    pump(app, 1.2)
    assert not tab.document.dirty  # nothing moved, nothing to save
    app.mixer_input(column(app, "b1")["strip"], "vol", fader_unit(0.5))
    app.mixer_input(column(app, "b1")["strip"], "pan", 0.25)
    app._mix_player("d1", "mute")
    until(app, lambda: tab.document.dirty, 4)
    app.save(tab)
    pump(app, 1.2)
    assert f"\n\n{mix_line.COMMENT}\njcmix" in path.read_text()
    assert path.read_text().endswith('\njcmix.levels(b1=(-6, 0.25), mute=["d1"])\n')
    assert not tab.document.dirty
    app.save(tab)
    assert path.read_text().count("jcmix.levels") == 1
    app.close_tab(tab)
    app.backend.mix_levels, app.backend.muted = {}, set()  # a fresh engine
    app.mix_lost()
    app._mix_sent = None
    tab = app.open_file(path)
    until(app, lambda: vol(app, "b1") == pytest.approx(fader_unit(0.5), abs=0.01), 4)
    until(app, lambda: app.backend.muted == {"d1"}, 4)
    pump(app, 1.2)
    assert not tab.document.dirty
    app.mixer_input(column(app, "b1")["strip"], "vol", FADER_UNITY)
    app.mixer_input(column(app, "b1")["strip"], "pan", 0.0)
    app._mix_player("d1", "mute")
    until(app, lambda: tab.document.dirty, 4)
    app.save(tab)  # all as written: no line
    assert path.read_text() == "b1 >> bass([0, 2])\n\nd1 >> play('x')\n"


def test_every_tab_has_its_mix_and_a_playing_player_is_left_alone(app, tmp_path):
    one = opened(app, tmp_path / "one.py", "b1 >> bass()\n\njcmix.levels(b1=-6)\n")
    until(app, lambda: vol(app, "b1") == pytest.approx(fader_unit(0.5), abs=0.01), 4)
    quiet = vol(app, "b1")
    two = opened(app, tmp_path / "two.py", "b1 >> bass()\n\njcmix.levels(b1=3)\n")
    loud = mix_line.parse(two.get_text()).levels["b1"][0]
    until(app, lambda: vol(app, "b1") == pytest.approx(loud), 4)
    app.notebook.select(one)
    until(app, lambda: vol(app, "b1") == pytest.approx(quiet), 4)
    one.text.mark_set("insert", "1.0")
    app.run(find_block)  # one plays b1
    until(app, lambda: "b1" in app.player_states, 4)
    app.notebook.select(two)
    pump(app, 1.5)
    assert vol(app, "b1") == pytest.approx(quiet)  # it plays on as it was
    app.save(two)
    assert "jcmix.levels(b1=3)" in two.get_text()  # and two keeps its own
    two.text.mark_set("insert", "1.0")
    app.run(find_block)
    until(app, lambda: vol(app, "b1") == pytest.approx(loud), 4)


def test_the_line_edited_moves_the_faders_taken_out_it_does_not(app, tmp_path):
    tab = opened(app, tmp_path / "set.py", "b1 >> bass()\n\njcmix.levels(b1=-6)\n")
    tab.text.delete("3.0", "3.end")
    tab.text.insert("3.0", "jcmix.levels(b1=3)")
    loud = mix_line.parse("jcmix.levels(b1=3)").levels["b1"][0]
    until(app, lambda: vol(app, "b1") == pytest.approx(loud), 4)
    tab.text.delete("3.0", "3.end")
    pump(app, 1.0)
    assert vol(app, "b1") == pytest.approx(loud)


def test_a_mute_by_hand_right_after_the_start_stays(app):
    from gui_helpers import type_text

    type_text(app, "b1 >> bass([0])")
    app.tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    app._mix_player("b1", "mute")  # before the mixer has looked
    pump(app, 1.2)
    assert app.backend.muted == {"b1"}
