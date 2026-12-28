"""The circle of fifths window in the app (fifths_window.py, app_fifths.py)."""

import pytest
from gui_helpers import pump, shot, type_text

pytestmark = pytest.mark.gui


def test_the_circle_turns_and_shows_the_key(app):
    app.open_fifths()
    window = app.fifths_window
    assert window is not None
    pump(app)
    window.set_key("major", 0)
    window.turn(1)  # a fifth up: G major
    assert window.root == 7 and window.scale_name.get() == "major"
    window.to_relative()  # E minor
    assert window.root == 4 and window.scale_name.get() == "minor"
    window.to_parallel()  # E major
    assert window.root == 4 and window.scale_name.get() == "major"
    assert [b.cget("text").split("\n")[0] for b in window.chord_buttons][:2] == ["I", "ii"]
    window.root_text.set("Bb")  # the root field
    window._root_chosen()
    assert window.root == 10 and window.root_text.get() == "Bb"
    window.set_key("major", 2)  # D major for the picture
    assert window.root_text.get() == "D"
    shot(app, "fifths", window.window)
    window.set_key("major", 3)  # Eb major: written with flats
    assert window.ring.itemcget("key", "text") == "Eb major"
    shot(app, "fifths_flats", window.window)
    window.close()
    assert app.fifths_window is None


def test_applied_to_the_line_it_writes_scale_and_root(app):
    type_text(app, "p1 >> pluck([0, 2, 4], dur=1/2)")
    app.tab.text.mark_set("insert", "1.3")
    app.open_fifths()
    window = app.fifths_window
    window.target.set("line")
    window.set_key("minor", 9)
    window.apply()
    pump(app)
    assert (
        app.tab.get_text().strip() == "p1 >> pluck([0, 2, 4], dur=1/2, scale=Scale.minor, root=9)"
    )
    window.close()


def test_a_chord_goes_into_the_code(app):
    type_text(app, "p1 >> pluck([")
    app.open_fifths()
    window = app.fifths_window
    window.set_key("major", 0)
    window._chord_insert(window._chords[4])
    pump(app)
    assert app.tab.get_text().strip() == "p1 >> pluck([(4, 6, 8)"
    window.close()


def test_its_keys_leave_the_app_its_ctrl_keys(app):
    """r and p turn the circle, Ctrl+R and Ctrl+P are the app's; Ctrl+Enter applies."""
    type_text(app, "p1 >> pluck([0, 2])")
    app.tab.text.mark_set("insert", "1.3")
    app.open_fifths()
    window = app.fifths_window
    window.target.set("line")
    window.set_key("major", 0)
    pump(app)
    ring = window.ring
    ring.focus_force()
    pump(app)
    ring.event_generate("<KeyPress>", keysym="r", state=0x4)  # Ctrl+R: not relative
    pump(app)
    assert window.root == 0 and window.scale_name.get() == "major"
    ring.event_generate("<KeyPress>", keysym="R", state=0x2)  # Caps Lock: still relative
    pump(app)
    assert window.root == 9 and window.scale_name.get() == "minor"
    ring.event_generate("<KeyPress>", keysym="Return", state=0x4)  # Ctrl+Enter: apply
    pump(app)
    assert "scale=Scale.minor, root=9" in app.tab.get_text()
    window.close()
