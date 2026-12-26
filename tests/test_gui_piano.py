"""The piano roll window in the app (piano_window.py, app_piano.py)."""

from fractions import Fraction as F

import pytest
from gui_helpers import pump, shot, type_text

pytestmark = pytest.mark.gui


class Click:
    state = 0  # no Shift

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
    window.drawing.set(True)  # a click on a free place sets a note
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
    window.clock = lambda: 9.5  # the beat heard: 1.5 into the 4-beat loop, whatever n says
    app._notes([{"player": "_jcroll", "synth": "pluck", "n": 7}])
    assert window.head_beat() == 9.5 and window.canvas.find_withtag("head")
    cell, x0, _, _ = window._layout
    x = window.canvas.coords(window.canvas.find_withtag("head")[0])[0]
    assert abs(x - (x0 + 1.5 / float(window.roll.grid) * cell)) < 1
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
    window.drawing.set(True)  # a click on a free place sets a note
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
    window._step_toggled()  # as the check box does: the step length is the grid's
    assert window.s_bar.winfo_manager() and window.step_length.get() == "1"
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
    window.drawing.set(True)  # a click on a free place sets a note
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
    window.drawing.set(True)  # a click on a free place sets a note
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


def test_a_held_root_and_times_off_the_grid(app):
    code = "p1 >> keys([(-7, 2, 4), (3, 5), (2, 4), (3, 5)], dur=1, sus=[(4, 1, 1), 1, 1, 1])"
    type_text(app, code)
    app.tab.text.mark_set("insert", "1.4")
    app.open_piano_roll()
    window = app.piano_window
    root = next(n for n in window.roll.notes if n.degree == -7)
    assert root.length == 4 and window.roll.length == 4
    pump(app)
    shot(app, "piano_held_root", window.window)
    assert window.roll.grid == 1
    x, y = place(window, 2, F(0))  # the E: dragged two beats long, by its end
    cell = window._layout[0]
    window._press(Click(x + cell - 5, y))
    window._motion(Click(x + 2 * cell - 5, y))
    window._release()
    window.apply()
    pump(app)
    assert "sus=[(4, 2, 1), 1, 1, 1]" in app.tab.text.get("1.0", "1.end")
    window.close()
    pump(app)
    played = "p2 >> pluck([0, 2, 4], dur=[25/48, 23/48, 3], sus=1/2)"
    app.tab.text.insert("end", "\n\n" + played)
    app.tab.text.mark_set("insert", "3.4")
    app.open_piano_roll()
    window = app.piano_window
    assert window.roll.grid == F(1, 4) and len(window.roll.notes) == 3  # a take, no grid
    pump(app)
    shot(app, "piano_off_grid", window.window)
    window.apply()
    pump(app)
    assert app.tab.text.get("3.0", "3.end") == played  # left where it was
    window.toggle_quantize()
    assert window.q_bar.winfo_manager() and window.q_grid.get() == "1/4"
    window.quantize()  # all, 100 %: onto the quarter beats
    pump(app)
    shot(app, "piano_quantize", window.window)
    assert window.info.get() == "quantize: 1 note · starts 100% to 1/4"  # the E
    window.apply()
    pump(app)
    assert app.tab.text.get("3.0", "3.end") == "p2 >> pluck([0, 2, 4], dur=[1/2, 1/2, 3], sus=1/2)"
    window.undo()  # one step back
    assert sorted(n.start for n in window.roll.notes)[1] == F(25, 48)
    window.close()


def test_step_input_with_lengths_rests_ties_and_back(app):
    type_text(app, "p1 >> pluck([0], dur=4)")
    app.open_piano_roll()
    window = app.piano_window
    window.roll.notes.clear()
    window._focus = (F(0), F(0))
    window.stepping.set(True)
    window._step_toggled()
    window._step_pick("1/2")  # the key 4: an eighth note
    window.step_degrees([F(0), F(2), F(4)])  # a chord
    window._move(0, 1)  # →: a rest of 1/2
    window._step_pick("1")  # the key 3: a quarter
    window.step_degrees([F(4)])
    window._step_tie()  # -: held a beat more
    assert sorted((n.start, n.degree, n.length) for n in window.roll.notes) == [
        (0, 0, F(1, 2)),
        (0, 2, F(1, 2)),
        (0, 4, F(1, 2)),
        (1, 4, F(2)),
    ]
    assert window._focus[1] == 3
    window.step_degrees([F(1)])
    window._step_back()  # ⌫: out again, the frame back
    assert window._focus[1] == 3 and len(window.roll.notes) == 4
    _, x0, y0, _ = window._layout
    window._press(Click(x0 - 10, y0 + window._row(5) * 14 + 7))  # a click on a key
    window._release()  # it sounds on the live keyboard, and step input hears it
    pump(app, 0.2)
    assert [(n.start, n.degree) for n in window.roll.notes if n.start >= 3] == [(3, 5)]
    shot(app, "piano_step", window.window)
    # the rest: the chord's step a beat long, sounding half of it
    assert window.code.get() == "[(0, 2, 4), 4, 5], dur=[1, 2, 1], sus=[1/2, 2, 1]"
    window.stepping.set(False)
    window._step_toggled()
    assert not window.s_bar.winfo_manager()
    window.close()


def test_rec_in_the_roll_plays_the_keyboard_into_it(app, monkeypatch):
    clock = [5.0]
    monkeypatch.setattr(app.backend, "beat", lambda: clock[0])
    type_text(app, "p1 >> pluck([0, 2], dur=2)")
    app.open_piano_roll()
    window = app.piano_window
    assert window.rec_text.get() == "● rec"
    window._record()  # from beat 8 on, the roll playing
    pump(app, 0.05)
    assert window.playing and window.rec_text.get().startswith("■")
    for note, beat, up in ((64, 9.0, 10.0), (67, 11.5, 12.0)):  # E on 1, G on 3.5 of 4
        clock[0] = beat
        app.backend.keyboard_note(note, 100, True)
        clock[0] = up
        app.backend.keyboard_note(note, 100, False)
    clock[0] = 13.0
    window._record()
    pump(app, 0.1)
    assert window.rec_text.get() == "● rec" and "2 notes recorded" in app.status_msg.get()
    got = sorted((n.start, n.degree, n.length) for n in window.roll.notes)
    assert got == [(0, 0, 2), (1, 2, 1), (2, 2, 2), (F(7, 2), 4, F(1, 2))]
    assert "p1 >> pluck([0, 2], dur=2)" in app.tab.get_text()  # the code: on apply
    shot(app, "piano_rec", window.window)
    window.undo()
    assert len(window.roll.notes) == 2


def test_after_a_take_it_loops_and_opens_in_the_roll(app):
    window = app.show_keyboard()
    pump(app)
    for name in ("loop", "roll"):
        window.then[name].set(True)
        window._then_toggled(name)
    assert app.settings["keyboard_then_loop"] and app.settings["keyboard_then_roll"]
    ran = []
    app.backend.execute = lambda code, *a, **k: ran.append(code)
    notes = [{"beat": 0.0, "note": 60, "velocity": 100, "length": 1.0},
             {"beat": 4.0, "note": 62, "velocity": 100, "length": 1.0}]  # fmt: skip
    app._recorded({"notes": notes, "bars": 2, "beats_per_bar": 4.0, "start": 12.0})
    assert ran and ran[-1].startswith("k1 >> pluck([0, 1], dur=4")  # as played
    assert app.backend.phases["k1"] == 12.0  # counted from the take's first bar
    assert "k1" in app.backend.joined  # at once, in step: no bar of silence
    assert "loop" in app.status_msg.get() or "piano roll" in app.status_msg.get()
    assert app.piano_window is not None and app._piano_target[1] == "k1"
    assert app._piano_origin() == 12.0
    assert abs(app.piano_window.clock() - (app._beat_now() - 12.0)) < 0.5
    app.player_states = {"k1": {"name": "k1"}}  # k1 plays on
    app.piano_window.play()
    assert app.backend.phases["_jcroll"] == 12.0  # the preview in step with k1


class ShiftClick(Click):
    state = 0x0001


def test_select_notes_move_them_together_quantize_and_delete(app):
    type_text(app, "p1 >> pluck([0, 2, 4, 5], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    window._press(ShiftClick(*place(window, 0, F(0))))  # Shift+click: one note
    window._release()
    assert len(window.selected) == 1 and window.selected[0].degree == 0
    x, y = place(window, -1, F(1) - F(1, 8))  # Shift+drag from a free place
    window._press(ShiftClick(x, y))
    x2, y2 = place(window, 4, F(2) + F(1, 2))
    window._motion(ShiftClick(x2, y2))
    assert window.canvas.find_withtag("rubber")
    window._release()
    assert sorted(n.degree for n in window.selected) == [0, 2, 4]  # 5 not touched
    assert window.q_what.get() == "quantize 3 selected"
    shot(app, "piano_select", window.window)
    cell = window._layout[0]
    x, y = place(window, 2, F(1))  # a selected one dragged: all three, a beat later, a row up
    window._press(Click(x, y))
    window._motion(Click(x + cell / float(window.roll.grid), y - 14))  # a beat
    window._release()
    got = sorted((n.start, n.degree) for n in window.roll.notes)
    assert got == [(1, 1), (2, 3), (3, 5)]  # the 5 at beat 3 was covered: gone
    window.undo()
    assert sorted((n.start, n.degree) for n in window.roll.notes) == [
        (0, 0),
        (1, 2),
        (2, 4),
        (3, 5),
    ]
    window.select_all()
    window._shift(0, 1)  # Alt+→: all a step later
    assert min(n.start for n in window.roll.notes) == window.roll.grid
    assert window._unselect() == "break" and not window.selected
    window._press(ShiftClick(*place(window, 5, window.roll.notes[-1].start)))
    window._release()
    window._delete()
    assert len(window.roll.notes) == 3 and not window.selected


def test_stop_all_stops_the_rolls_play_too(app):
    type_text(app, "p1 >> pluck([0, 2], dur=2)")
    app.open_piano_roll()
    window = app.piano_window
    window.play()
    pump(app)
    assert window.playing
    app.stop_all()
    assert not window.playing and window.head_beat() is None
    ran = len(app.backend.executed)
    window._focus = (F(4), F(0))
    window._space()  # an edit: does not start it again
    pump(app)
    assert not any("_jcroll >>" in code for code in app.backend.executed[ran:])


def test_from_the_roll_ctrl_period_and_stop_stop_the_lines_player(app, monkeypatch):
    type_text(app, "p1 >> pluck([0, 2], dur=2)")
    app.open_piano_roll()
    window = app.piano_window
    window.canvas.focus_force()
    pump(app, 0.05)
    assert window.canvas.bind("<Control-period>") and window.window.bind("<Control-period>")
    window._head = (0.0, 0.0, 1.0)  # following the line's player, not playing itself
    window.canvas.event_generate("<Control-period>")  # stop all, from the roll
    pump(app, 0.05)
    assert window.head_beat() is None and "stop all" in app.status_msg.get()
    actions = []
    monkeypatch.setattr(app, "_sound", lambda tab, method, **args: actions.append(args))
    app.player_states = {"p1": {"name": "p1", "synth": "pluck"}}  # p1 plays (a take, say)
    window._head = (0.0, 0.0, 1.0)  # its playhead runs
    window.stop()
    assert {"player": "p1", "action": "stop"} in actions and window.head_beat() is None


def test_stop_then_play_in_the_roll_after_a_looped_take(app):
    """■ stops the take and its playhead (notes still under way do not start
    it again); ▶ then plays the roll from its beginning at the next bar."""
    app.settings["keyboard_then_loop"] = app.settings["keyboard_then_roll"] = True
    notes = [{"beat": 0.0, "note": 60, "velocity": 100, "length": 1.0},
             {"beat": 4.0, "note": 62, "velocity": 100, "length": 1.0}]  # fmt: skip
    app._recorded({"notes": notes, "bars": 2, "beats_per_bar": 4.0, "start": 12.0})
    pump(app, 0.2)
    window = app.piano_window
    app.player_states = {"k1": {"name": "k1"}}
    app._notes([{"player": "k1", "synth": "pluck", "n": 0}])
    assert window.head_beat() is not None  # following k1
    window.stop()
    app.player_states = {}
    app._notes([{"player": "k1", "synth": "pluck", "n": 1}])  # under way at the stop
    assert window.head_beat() is None
    app.backend.beat = lambda: 21.0
    window.play()
    pump(app, 0.1)
    assert app.backend.phases["_jcroll"] == 24.0  # the next bar: from its beginning
    assert app._piano_head() == 24.0
    window._space()  # an edit while it plays: its count stays
    pump(app, 0.1)
    assert app.backend.phases["_jcroll"] == 24.0


class Mod(Click):
    def __init__(self, x, y, state=0):
        super().__init__(x, y)
        self.state = state


def test_daw_mouse_clipboard_and_zoom(app):
    type_text(app, "p1 >> pluck([0, 2, 4, 5], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    notes = lambda: sorted((n.start, n.degree) for n in window.roll.notes)  # noqa: E731
    cell = window._layout[0]
    beat = cell / float(window.roll.grid)  # pixels a beat
    window._press(Click(*place(window, 2, F(1))))  # a click on a note: it alone
    window._release()
    assert [n.degree for n in window.selected] == [2] and len(notes()) == 4
    x, y = place(window, -1, F(9, 8))  # a plain drag from a free place: a rectangle
    window._press(Click(x, y))
    x2, y2 = place(window, 4, F(2) + F(1, 2))
    window._motion(Click(x2, y2))
    window._release()
    assert sorted(n.degree for n in window.selected) == [2, 4] and len(notes()) == 4
    window._press(Mod(*place(window, 0, F(0)), state=0x4))  # Ctrl+click: added
    window._release()
    assert len(window.selected) == 3
    x, y = place(window, 0, F(0))  # Ctrl+drag: a copy two beats later
    window._press(Mod(x, y, 0x4))
    window._motion(Mod(x + 2 * beat, y, 0x4))
    window._release()
    assert notes() == [(0, 0), (1, 2), (2, 0), (2, 4), (3, 2), (3, 5), (4, 4)]
    assert sorted((n.start, n.degree) for n in window.selected) == [(2, 0), (3, 2), (4, 4)]
    window.undo()
    window.select_all()
    window._move(0, 1)  # → with a selection: all a grid step later
    assert min(n.start for n in window.roll.notes) == window.roll.grid
    window._octave(1)  # Shift+↑: an octave up
    assert min(n.degree for n in window.roll.notes) == 7
    window.undo()
    window.undo()
    window._unselect()
    window._press(Click(*place(window, 5, F(3))))
    window._release()
    window.copy_notes()
    window._focus = (F(5), F(4))
    window.paste_notes()  # at the frame, beat 5
    assert (4, 5) in notes() and [(n.start, n.degree) for n in window.selected] == [(4, 5)]
    window.duplicate_notes()  # right after it
    assert (5, 5) in notes()
    window._double(Click(*place(window, 7, F(0))))  # a double click on a free place: a note
    assert (0, 7) in notes()
    window._double(Click(*place(window, 7, F(0))))  # on it: out
    assert (0, 7) not in notes()
    _, x0, y0, _ = window._layout
    window._press(Click(x0 - 10, y0 + window._row(5) * 14 + 7))  # a key: its row's notes
    window._release()
    assert {n.degree for n in window.selected} == {5} and len(window.selected) == 3
    window.toggle_draw()
    assert window.drawing.get() and "draw" in window.info.get()
    window.toggle_draw()
    before = window._layout[0]
    window.zoom_by(2.0)
    assert window._layout[0] >= before * 1.9 and "zoom 200" in window.info.get()
    window.zoom_fit()
    assert window._layout[0] == before
    window.zoom_by(2.0)
    window._zoom_wheel(Mod(10, 10, 0x4))  # the wheel brings the keys here
    pump(app, 0.1)
    assert window.window.focus_get() is window.canvas
    window.window.event_generate("<KeyPress>", keysym="0", state=0x4)  # Ctrl+0
    pump(app, 0.1)
    assert window.zoom == 1.0 and window._layout[0] == before


def test_the_roll_opens_again_after_a_theme_change(app):
    """A theme builds the window anew: the roll (playing) closes with it,
    its preview stops, and it opens again."""
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    app.open_beat_editor()
    pump(app)
    app.piano_window.play()
    app.backend.executed.clear()
    app.set_theme("light")
    pump(app)
    assert app.piano_window is None and app.beat_window is None
    assert any("_jcroll.stop()" in code for code in app.backend.executed)
    app.open_piano_roll()
    pump(app)
    assert app.piano_window.window.winfo_exists()


def test_the_rows_scroll_with_the_wheel_and_reach_far(app):
    """Four octaves up and down; the roll opens on its notes, the wheel
    scrolls, the frame and moved notes bring their row into sight."""
    type_text(app, "p1 >> pluck([14, 16], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    assert window._rows[0] >= 28 and window._rows[-1] <= -28  # four octaves of major
    assert window._in_sight(window._row(14)) and window._in_sight(window._row(16))
    top = window._top
    window._row_wheel(Click(10, 10))  # Button-4 is up; a Click has num 1: down
    assert window._top == top + 2
    window._row_wheel(type("E", (), {"num": 4, "x": 10, "y": 10})())
    assert window._top == top
    window._focus = (F(14), F(0))
    for _ in range(20):
        window._move(1, 0)  # ↑ up and up: the rows follow the frame
    assert window._focus[0] == 28 and window._in_sight(window._row(28))  # the top row
    window._unselect()
    window._press(Click(*place(window, 28, F(0))))  # nothing there: a rectangle
    window._release()
    window.select_all()
    window._octave(1)  # Shift+↑: in sight with them
    assert window._in_sight(window._row(23))
    window.scroll_rows(3)  # the top rows out of sight
    assert window._top == 3 and window._in_sight(window._row(23))
    x, y = place(window, 23, F(0))
    window._press(Click(x, y))  # a drag past the top scrolls
    top = window._top
    window._motion(Click(x, 2))
    window._release()
    assert window._top < top


def test_the_rows_scrollbar(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)")
    app.open_piano_roll()
    window = app.piano_window
    pump(app)
    first, last = window.row_bar.get()
    assert 0 < first < last < 1 and window.row_bar.winfo_ismapped()
    window._yview("moveto", "0")
    assert window._top == 0 and window.row_bar.get()[0] == 0
    window._yview("scroll", "1", "pages")
    assert window._top == window._rows_in_sight() - 1
    window._yview("moveto", "1")  # to the bottom: the lowest row in sight
    assert window._in_sight(len(window._rows) - 1)


def test_a_new_player_from_the_roll_plays_the_live_keyboards_synth(app):
    """Its keys sounded in the live keyboard's synth: the line too."""
    app.backend.keyboard_synth("keys")
    pump(app, 0.1)
    app.open_piano_roll()  # on an empty line: a new player
    window = app.piano_window
    pump(app)
    window._space()  # a note at the frame
    window.play()
    assert "_jcroll >> keys(" in app.backend.executed[-1]
    window.stop()
    app._piano_apply(window.roll)
    assert " >> keys(" in app.tab.get_text()
