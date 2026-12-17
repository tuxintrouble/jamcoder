"""The piano roll window in the app (piano_window.py, app_piano.py)."""

from fractions import Fraction as F

import pytest
from gui_helpers import pump, shot, type_text

pytestmark = pytest.mark.gui


class Click:
    def __init__(self, x, y):
        self.x, self.y = x, y


def place(window, degree, beat):
    """The canvas point of a degree's row at a beat (a little inside the cell)."""
    cell, x0, y0, _ = window._layout
    x = x0 + float(beat / window.roll.grid) * cell + 2
    y = y0 + window._row(degree) * 14 + 7
    return x, y


def test_the_piano_roll_edits_the_players_line(app):
    type_text(app, "Clock.bpm = 120\n\np1 >> pluck([0, 2, 4, 2], dur=1/2, oct=4)")
    app.tab.text.mark_set("insert", "3.4")
    app.open_piano_roll()
    window = app.piano_window
    assert window is not None and len(window.roll.notes) == 4
    assert window.roll.grid == F(1, 2) and window.roll.length == 2
    assert window._name(0).strip() == "0 C4"  # oct=4: the root is C4
    window.grid.set("1/4")
    window._regrid()
    pump(app)
    x, y = place(window, 7, F(3, 4))  # a new note: an octave up after the second
    window._press(Click(x, y))
    window._motion(Click(x + window._layout[0], y))  # dragged one step longer
    window._release()
    assert any(n.degree == 7 and n.length == F(1, 2) for n in window.roll.notes)
    x, y = place(window, 0, F(0))  # the first one moved up a step
    window._press(Click(x, y))
    window._motion(Click(x, y - 14))
    window._release()
    assert sorted((n.start, n.degree) for n in window.roll.notes)[0] == (0, 1)
    shot(app, "piano_roll", window.window)
    window.apply()
    pump(app)
    line = app.tab.text.get("3.0", "3.end")
    # the new note is longer than its step: sus says how long each sounds
    assert line == "p1 >> pluck([1, 2, 7, 4, 2], dur=[1/2, 1/4, 1/4, 1/2, 1/2], oct=4, sus=1/2)"
    window.close()


def test_a_note_goes_and_the_keys_set_one(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    x, y = place(window, 2, F(1))
    window._double(Click(x, y))
    assert [n.degree for n in window.roll.notes] == [0]
    window._focus = (0, F(0))
    window._move(2, 1)  # up two rows, a step on
    window._space()
    assert sorted((n.start, n.degree) for n in window.roll.notes) == [(0, 0), (1, 2)]
    window.close()


def test_the_note_at_the_frame_by_keys_length_place_and_out(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    grid = window.roll.grid
    window._focus = (0, F(0))
    window._lengthen(1)  # Shift+→: a step longer
    first = next(n for n in window.roll.notes if n.start == 0)
    assert first.length == F(1) + grid
    window._lengthen(-1)  # Shift+←: back
    assert first.length == F(1)
    window._shift(1, 0)  # Alt+↑: a row up, the frame along
    window._shift(0, 1)  # Alt+→: a step later
    assert (first.degree, first.start) == (1, grid) and window._focus == (1, grid)
    notes = lambda: sorted((n.start, n.degree) for n in window.roll.notes)  # noqa: E731
    window.undo()  # each key is one step: back before the move in time
    assert notes() == [(0, 1), (1, 2)]
    window._focus = (2, F(1))
    window._delete()  # Delete: the second note out
    assert notes() == [(0, 1)]
    window.close()


def test_a_new_player_and_the_preview(app):
    type_text(app, "Clock.bpm = 120")
    app.open_piano_roll()
    window = app.piano_window
    assert window.roll.notes == [] and "new player" in window.target.get()
    window._focus = (4, F(0))
    window._space()
    window.play()
    pump(app)
    assert "_jcroll >> pluck([4], dur=4, sus=1/4)" in app.backend.executed[-1]
    app._notes([{"player": "_jcroll", "synth": "pluck", "n": 0}])
    assert window.head_beat() is not None and window.canvas.find_withtag("head")
    window.apply()
    pump(app)
    assert "p1 >> pluck([4], dur=4, sus=1/4)" in app.tab.get_text()
    assert not window.playing and window.head_beat() is None
    window.close()


def test_the_preview_keeps_the_lines_other_values(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1/2, lpf=800)")
    app.open_piano_roll()
    window = app.piano_window
    window.play()
    pump(app)
    assert "_jcroll >> pluck([0, 2], dur=1/2, lpf=800)" in app.backend.executed[-1]
    assert window.lanes.names == ["amp", "lpf"]  # the line's lpf has its row
    window.lanes.add("pan")
    window.roll.set_value("pan", F(1, 2), 1)
    window._changed()
    assert "pan=[0, 1]" in window.code.get()
    window.stop()
    window.close()


def test_lines_it_cannot_show(app):
    type_text(app, "p1 >> pluck(var([0, 2], 4))")
    app.open_piano_roll()
    assert app.piano_window is None and "code, not numbers" in app.status_msg.get()


def test_the_keys_view_shows_every_semitone_as_renardo_writes_it(app):
    type_text(app, "p1 >> pluck([0, 2, 4], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    window.mode.set("keys")
    window._mode_changed()
    pump(app)
    rows = window._rows
    assert F(1, 2) in rows and F(2) in rows and rows.index(F(1, 2)) == rows.index(F(1)) + 1
    x, y = place(window, F(3, 2), F(1))  # D#: between 1 and 2
    window._press(Click(x, y))
    window._release()
    window._hover(Click(x, y))
    assert window.info.get() == "D#5 · 1.5: between 1 (D) and 2 (E), not in major"
    assert window.code.get().startswith("[0, (1.5, 2), 4]")
    shot(app, "piano_keys", window.window)
    window.mode.set("degrees")  # a tone between: the degrees cannot show it
    window._mode_changed()
    assert window.mode.get() == "keys" and "keys only" in window.info.get()
    window.close()


def test_another_scale_in_the_field_makes_the_degrees_whole(app):
    type_text(app, "p1 >> pluck([0, 1.5, 4], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app, 0.2)
    assert "chromatic" in window.scale_box.cget("values")
    window.scale_var.set("chromatic")
    window._rescale()
    assert window.code.get().startswith("[0, 3, 7], dur=1, scale=Scale.chromatic")
    window.mode.set("keys")
    window._mode_changed()
    pump(app)
    shot(app, "piano_chromatic", window.window)
    window.apply()
    pump(app)
    assert app.tab.get_text() == "p1 >> pluck([0, 3, 7], dur=1, scale=Scale.chromatic)"
    window.close()


def test_keys_played_light_their_rows_and_say_what_they_are(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    app.backend.keyboard_note(64, on=True)  # E: degree 2
    pump(app, 0.1)
    assert window.pressed == [2] and window.info.get() == "E5 · 2: note 3 of major"
    for note in (60, 67):
        app.backend.keyboard_note(note, on=True)
    pump(app, 0.1)
    assert window.pressed == [0, 2, 4] and window.info.get() == "C5 E5 G5 · (0, 2, 4)"
    window.mode.set("keys")
    window._mode_changed()
    pump(app)
    shot(app, "piano_pressed", window.window)
    for note in (60, 64, 67):
        app.backend.keyboard_note(note, on=False)
    pump(app, 0.1)
    assert window.pressed == []
    window.close()


def test_a_click_on_a_key_sounds_it(app, monkeypatch):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    sent = []
    monkeypatch.setattr(
        app.backend, "keyboard_note", lambda n, v=100, on=True: sent.append((n, on))
    )
    _, _, y0, _ = window._layout
    y = y0 + window._row(F(2)) * 14 + 7
    window._press(Click(10, y))
    window._release()
    assert sent == [(64, True), (64, False)]  # E5, while the mouse is down
    window.close()


def test_step_input_sets_keys_and_chords_at_the_frame(app):
    type_text(app, "p1 >> pluck([0], dur=4)")
    app.open_piano_roll()
    window = app.piano_window
    window.grid.set("1")
    window._regrid()
    window.roll.notes.clear()
    window._focus = (F(0), F(0))
    window.stepping.set(True)
    app.backend.keyboard_note(67, on=True)
    app.backend.keyboard_note(67, on=False)
    pump(app, 0.1)
    for note in (60, 64):  # a chord: both down, then up
        app.backend.keyboard_note(note, on=True)
    pump(app, 0.1)
    for note in (60, 64):
        app.backend.keyboard_note(note, on=False)
    pump(app, 0.1)
    assert sorted((n.start, n.degree) for n in window.roll.notes) == [(0, 4), (1, 0), (1, 2)]
    assert window._focus[1] == 2
    assert window.code.get().startswith("[4, (0, 2)], dur=[1, 3], sus=1")
    window.close()


def test_the_grid_runs_on_and_the_length_follows_the_notes(app):
    type_text(app, "p1 >> pluck([0, 2, 4, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    assert window.roll.length == 4 and window.length.get() == "1 bar"
    assert window._span >= 8  # a bar past the loop to grow into, to the window's end
    x, y = place(window, 4, F(5))  # a note in the second bar: it is the loop's now
    window._press(Click(x, y))
    window._release()
    assert window.roll.length == 8 and window.length.get() == "2 bars"
    shot(app, "piano_roll_grows", window.window)
    window.apply()
    pump(app)
    assert (
        app.tab.text.get("1.0", "1.end")
        == "p1 >> pluck([0, 2, 4, 2, 4], dur=[1, 1, 1, 2, 3], sus=1)"
    )
    window._double(Click(x, y))  # gone again: the empty bar goes too
    assert window.roll.length == 4 and window.length.get() == "1 bar"
    window.close()


def test_ctrl_z_and_ctrl_y_in_the_piano_roll(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    x, y = place(window, 4, F(1))
    window._press(Click(x, y))  # a new note, drawn a step longer: one step
    window._motion(Click(x + window._layout[0], y))
    window._release()
    assert any(n.degree == 4 and n.length == 2 for n in window.roll.notes)
    window.window.event_generate("<Control-z>")
    assert [n.degree for n in window.roll.notes] == [0, 2]
    window.window.event_generate("<Control-y>")
    assert any(n.degree == 4 and n.length == 2 for n in window.roll.notes)
    window.close()


def test_a_note_from_the_code_is_drawn_longer_at_its_end(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1/2)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    cell, x0, y0, _ = window._layout
    end = x0 + float(F(1, 2) / window.roll.grid) * cell
    y = y0 + window._row(0) * 14 + 7
    window._hover(Click(end - cell / 4, y))
    assert window.canvas.cget("cursor") == "sb_h_double_arrow"
    window._press(Click(end - cell / 4, y))
    window._motion(Click(end + cell / 2, y))
    window._release()
    assert window.roll.notes[0].length == 1
    window.close()


def test_several_parameter_rows_at_once(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    assert window.lanes.names == ["amp"]
    added = window.lanes.add()  # +: the next suggestion
    window.lanes.add("room")
    pump(app)
    assert window.lanes.names == ["amp", added, "room"]
    cell, x0, _, _ = window._layout
    tops = dict(window.lanes.tops(window._bar_top))
    x = x0 + float(F(1) / window.roll.grid) * cell + 2  # the second note's bar
    window._press(Click(x, tops["room"]))  # room's row, at the top: its highest
    window._release()
    window._press(Click(x0 + 2, tops["amp"] + 29))  # amp's row, near the bottom
    window._release()
    assert window.roll.value("room", F(1)) == 1 and window.roll.value("amp", F(0)) < 0.1
    shot(app, "piano_roll_rows", window.window)
    window.apply()
    pump(app)
    line = app.tab.get_text()
    assert "room=[0, 1]" in line and "amp=[0.05, 1]" in line
    window.lanes.remove(window.lanes.names.index("room"))  # ✕: out of the line
    assert window.lanes.names == ["amp", added] and "room" not in window.code.get()
    window.close()
