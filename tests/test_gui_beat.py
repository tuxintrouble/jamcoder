"""GUI tests, the beat editor (Tools > Beat editor).

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import pytest
from gui_helpers import pump, shot, type_text

pytestmark = pytest.mark.gui


def test_the_beat_editor_edits_the_play_line(app):
    type_text(app, "Clock.bpm = 120\n\nd1 >> play('x.o.x-o-', amp=[1, 0.5])")
    tab = app.tab
    tab.text.mark_set("insert", "3.4")
    app.open_beat_editor()
    window = app.beat_window
    assert window is not None
    beat = window.beat
    assert [t.token for t in beat.tracks] == ["x", "o", "-"] and beat.steps == 8
    assert beat.params == {"amp": [1, 0.5] * 4}
    window.add_track("*")
    window.beat.toggle(3, 3)  # a clap on step 4
    window._changed()
    pump(app)
    shot(app, "beat_editor", window.window)
    window.apply()
    pump(app)
    line = tab.text.get("3.0", "3.end")
    assert line == "d1 >> play('x.o*x-o-', amp=[1, 0.5, 1, 0.5, 1, 0.5, 1, 0.5])"
    window.play()
    assert "_jcbeat >> play('x.o*x-o-'" in app.backend.executed[-1].replace('"', "'")
    window.apply()  # the line's player takes it, the preview stops
    assert not window.playing and "_jcbeat.stop()" in app.backend.executed[-1]
    window.play()
    window.close()
    assert app.beat_window is None
    assert "_jcbeat" not in app.backend.players  # hidden, as in Renardo
    assert "_jcbeat.stop()" in app.backend.executed[-1]


def test_off_a_play_line_it_makes_a_new_player(app):
    type_text(app, "p1 >> pluck([0, 2])")
    app.open_beat_editor()
    window = app.beat_window
    assert [t.char for t in window.beat.tracks] == ["x", "o", "-"]
    window.beat.toggle(0, 0)
    window.beat.toggle(1, 4)
    window.apply()
    pump(app)
    assert 'd1 >> play("x...o...")' in tab_text(app)
    window.close()


def test_a_string_the_grid_cannot_show_is_refused(app):
    type_text(app, "d1 >> play('x(oo)')")
    app.open_beat_editor()
    assert app.beat_window is None
    assert "no place in a grid" in app.status_msg.get()


def tab_text(app):
    return app.tab.get_text()


def test_a_tracks_character_and_number_are_typed(app):
    type_text(app, "d1 >> play('x.o.')")
    app.open_beat_editor()
    window = app.beat_window
    _, _, char, number = window._heads[1]  # the snare's fields
    char.set("o%")  # the last one typed counts
    pump(app)
    assert char.get() == "%" and window.beat.tracks[1].char == "%"
    number.set("3")
    pump(app)
    assert window.beat.tracks[1].token == "|%3|"
    assert be_string(window) == "x.|%3|."
    char.set("[")  # no sample: back
    pump(app)
    assert window.beat.tracks[1].char == "%"
    window._heads[1][2].set("x")  # the same as the kick's (number 3 is another sample)
    window._heads[1][3].set("0")
    pump(app)
    assert [t.token for t in window.beat.tracks] == ["x"] and be_string(window) == "x.x."
    window.new_track()
    pump(app)
    assert [t.char for t in window.beat.tracks] == ["x", "-"]
    window.close()


def test_cue_sends_the_preview_to_the_headphones(app):
    type_text(app, "d1 >> play('x.o.')")
    app.open_beat_editor()
    window = app.beat_window
    assert window.cue_switch is not None
    window.toggle_cue()
    assert "_jcbeat" in app.backend.cued
    app.backend.cued = set()  # a stop takes the cue away
    window.play()
    assert "_jcbeat" in app.backend.cued  # ▶ cues it again
    window.toggle_cue()
    assert "_jcbeat" not in app.backend.cued
    window.close()


def be_string(window):
    from jamcoder import beat_edit as be

    return be.to_string(window.beat)


def test_a_tracks_sample_is_picked_in_the_browser(app):
    type_text(app, "d1 >> play('x.o.')")
    app.open_beat_editor()
    window = app.beat_window
    window.pick_for(window.beat.tracks[1])  # the snare's …
    pump(app, 0.2)
    browser = app.browser
    assert browser is not None and browser.picker is not None
    x_row = next(
        i for i in browser.chars.get_children() if browser.chars.item(i, "values")[0] == "x"
    )
    browser.chars.selection_set(x_row)
    pump(app)
    browser.files.selection_set("1")
    pump(app)
    before = app.tab.get_text()
    browser.insert_sample()  # Enter: to the track, not into the code
    pump(app)
    assert app.tab.get_text() == before and browser.picker is None
    assert [t.token for t in window.beat.tracks] == ["x", "|x1|"]
    assert window._heads[1][2].get() == "x" and window._heads[1][3].get() == "1"
    window.close()


def test_the_browsers_cue_switch_cues_every_preview(app):
    app.show_browser("Samples")
    browser = app.browser
    assert browser.cue_switch is not None and not browser.cue_switch.cued
    browser._toggle_cue()
    assert "@preview" in app.backend.cued
    app.backend.post("players", {"players": [], "cued": ["@preview"]})
    pump(app, 0.2)
    assert browser.cue_switch.cued
    browser.close()
    app.backend.post("players", {"players": [], "cued": []})
    pump(app, 0.2)  # a closed browser's switch is left alone


def test_the_playhead_follows_the_notes_of_the_preview_then_of_the_player(app):
    type_text(app, "d1 >> play('x.o.')")
    app.open_beat_editor()
    window = app.beat_window
    app._notes([{"player": "d1", "synth": "play1", "n": 6}])
    assert window.step == 2  # not previewing: the edited player's notes
    window.play()
    app._notes([{"player": "d1", "synth": "play1", "n": 1}])
    assert window.step == 2  # previewing: d1 is not what is heard
    app._notes([{"player": "_jcbeat", "synth": "play1", "n": 5}])
    assert window.step == 1 and window.canvas.find_withtag("head")
    pump(app, 0.4)  # moves on between notes (dur 0.5 at 120 bpm: 0.25 s)
    assert window.step == 2
    shot(app, "beat_playhead", window.window)
    window.stop()
    assert window.step is None and not window.canvas.find_withtag("head")
    window.close()


def test_the_parameter_row_takes_any_name(app):
    type_text(app, "d1 >> play('x.o.', rate=var([1, 2]))")
    app.open_beat_editor()
    window = app.beat_window
    assert window.lanes.names == ["amp", "rate"]  # the line's rate has its row
    window.lanes.add("pan")
    pump(app)
    cell, x0, _ = window._layout
    top = dict(window.lanes.tops(window._amp_top))["pan"]
    window._amp(Click(x0 + 1.5 * cell, top))  # step 2 up: pan right
    window._amp(Click(x0 + 2.5 * cell, top + 29))  # step 3 down: left
    assert window.beat.params["pan"] == [0, 1, -0.9, 0]
    assert "pan=[0, 1, -0.9, 0]" in window.code.get()
    shot(app, "beat_pan", window.window)
    var, box, _ = window.lanes._rows[2]
    var.set("dur")  # the grid's own: back to pan
    box.event_generate("<Return>")
    assert window.lanes.names[2] == "pan"
    rate = dict(window.lanes.tops(window._amp_top))["rate"]  # a var in the line: left alone
    window._amp(Click(x0 + 1.5 * cell, rate + 1))
    assert "rate" not in window.beat.params
    window.apply()
    pump(app)
    assert app.tab.get_text() == "d1 >> play('x.o.', rate=var([1, 2]), pan=[0, 1, -0.9, 0])"
    window.close()


class Click:
    def __init__(self, x, y):
        self.x, self.y = x, y


def test_a_long_pattern_scrolls_and_the_fields_stay(app):
    type_text(app, "d1 >> play('" + "x.o-" * 16 + "')")
    app.open_beat_editor()
    window = app.beat_window
    window.sub.set("3")
    window._resize()  # 64 steps in 3: far more than the window holds
    pump(app, 0.2)
    left, right, full = window._view
    assert full > right - left and window.scrollbar.winfo_ismapped()
    first, last = window.scrollbar.get()
    assert first == 0 and last < 0.5
    window._xview("moveto", 0.5)
    assert window._offset > 0
    cell, x0, _ = window._layout
    assert window._where(left - 2, window._layout[2] + 5)[0] == ""  # the character's field
    kind, row, k = window._where(left + 2, window._layout[2] + 5)
    assert kind == "cell" and k == (left + 2 - x0) // cell  # under the scrolled grid
    window._xview("moveto", 0)
    window.play()
    window.show_step(60)  # the playhead far right: the grid follows
    assert window._offset > 0 and window.canvas.find_withtag("head")
    shot(app, "beat_scrolled", window.window)
    window.stop()
    window.steps.set("8")
    window.sub.set("1")
    window._resize()
    pump(app, 0.2)
    assert not window.scrollbar.winfo_ismapped() and window._offset == 0
    window.close()


def test_the_preview_keeps_the_lines_effects(app):
    type_text(app, "d1 >> play('x.o.', lpf=800, room=0.4)")
    app.open_beat_editor()
    window = app.beat_window
    window.play()
    pump(app)
    assert "_jcbeat >> play('x.o.', lpf=800, room=0.4)" in app.backend.executed[-1]
    window.close()


def test_one_key_opens_the_editor_the_line_needs(app):
    type_text(app, "d1 >> play('x.o.')\n\np1 >> pluck([0, 2])\n\nprint(1)")
    app.tab.text.mark_set("insert", "1.2")
    press_ctrl_alt_e(app)
    assert app.beat_window is not None and app.piano_window is None
    app.beat_window.close()
    app.tab.text.mark_set("insert", "3.2")
    press_ctrl_alt_e(app)
    assert app.piano_window is not None
    app.piano_window.close()
    app.tab.text.mark_set("insert", "5.2")
    press_ctrl_alt_e(app)
    assert app.beat_window is None and "no player line" in app.status_msg.get()


def press_ctrl_alt_e(app):
    app.tab.text.focus_force()
    app.tab.text.event_generate("<Control-Alt-e>")
    pump(app)


def test_ctrl_z_and_ctrl_y_in_the_beat_editor(app):
    type_text(app, "d1 >> play('x.o.')")
    app.open_beat_editor()
    window = app.beat_window
    pump(app)  # the window has the keys
    first = be_string(window)
    window.beat.toggle(0, 1)
    window._changed()
    window.add_track("*")
    second = be_string(window)
    window.window.event_generate("<Control-z>")
    assert [t.char for t in window.beat.tracks] == ["x", "o"]  # the track went
    window.window.event_generate("<Control-z>")
    assert be_string(window) == first
    window.window.event_generate("<Control-z>")  # nothing more: stays
    assert be_string(window) == first
    window.window.event_generate("<Control-y>")
    window.window.event_generate("<Control-Z>")
    assert be_string(window) == second and len(window._heads) == 3
    window.close()
