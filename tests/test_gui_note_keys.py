"""Note completion in the editor: a keyboard beside a note list being typed."""

from fractions import Fraction as F

import pytest
from gui_helpers import press, pump, shot, type_text

pytestmark = pytest.mark.gui


def released(app, key="space"):
    """As after a key: the editor looks at the place of the cursor."""
    app.tab.text.event_generate(f"<KeyRelease-{key}>")
    pump(app)


def test_the_keyboard_opens_marks_the_notes_and_writes_one(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 4, ")
    released(app)
    keys = tab.keys_popup
    assert keys.visible and keys.selected == 4  # the last note chosen
    assert F(1, 2) in keys.rows  # the semitones too: C# is 0.5
    pump(app, 0.3)
    shot(app, "note_keys", app.root)
    shot(app, "note_keys_popup", keys.window)
    press(app, "Down")  # a semitone down: G (4) -> F# (3.5)
    assert keys.selected == F(7, 2)
    press(app, "Return")
    assert tab.get_text() == "p1 >> pluck([0, 4, 3.5"
    assert keys.visible and keys.selected == F(7, 2)  # the number typed: chosen
    type_text(app, "], dur=")
    released(app, "equal")
    assert not keys.visible  # no note expected any more


def test_a_typed_number_is_chosen_and_code_closes_it(app):
    type_text(app, "p1 >> pluck([0, 2")
    released(app, "2")
    assert app.tab.keys_popup.selected == 2
    type_text(app, ", var(")
    released(app, "parenleft")
    assert not app.tab.keys_popup.visible


def test_the_lines_scale_and_the_setting(app):
    type_text(app, "p1 >> pluck([0, ")
    app.tab.text.insert("end", "2], scale=Scale.chromatic)")
    app.tab.text.mark_set("insert", "1.16")
    released(app)
    keys = app.tab.keys_popup
    assert keys.visible and keys.steps == list(range(12))  # every semitone a whole degree
    press(app, "Escape")
    assert not keys.visible and app.tab.get_text().startswith("p1 >> pluck([0, 2]")
    app.tab.note_keys = False  # settings: note keyboard off
    released(app)
    assert not keys.visible
