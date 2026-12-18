"""The heights of a note list while it is typed: a stroke at each number."""

import pytest
from gui_helpers import press, pump, shot, type_text

pytestmark = pytest.mark.gui


def released(app, key="space"):
    """As after a key: the editor looks at the place of the cursor."""
    app.tab.text.event_generate(f"<KeyRelease-{key}>")
    pump(app)


def strokes(tab):
    """{left of its canvas: [(top, colour)]}, as in the text widget."""
    out = {}
    for canvas in tab.heights.canvases:
        for item in canvas.find_all():
            _, y, *_ = canvas.coords(item)
            colour = canvas.itemcget(item, "fill")
            out.setdefault(canvas.winfo_x(), []).append((y + canvas.winfo_y(), colour))
    return dict(sorted(out.items()))


def test_each_note_stands_at_its_number_as_high_as_it_sounds(app):
    tab = app.tab
    type_text(app, "\n\n\n\np1 >> pluck([0, 4, (0, 2, 4), 7, -3")
    released(app)
    assert tab.heights.visible and tab.heights.above  # empty lines over it
    found = strokes(tab)
    x = [tab.text.bbox(f"5.{c}")[0] for c in (13, 16, 23, 30)]  # a chord: over its middle
    x.append(round((tab.text.bbox("5.33")[0] + tab.text.bbox("5.34")[0]) / 2))  # -3: between
    assert list(found) == x  # each a character wide: no stroke reads as a long note
    (one,), (four,), chord, (octave,), (low,) = found.values()
    assert [y for y, _ in sorted(chord)] == sorted({one[0], four[0], chord[1][0]})
    assert low[0] > one[0] > four[0] > octave[0]  # higher is further up
    colours = [c for strokes_ in found.values() for _, c in strokes_]
    assert colours.count(app.theme["muted"]) == 6  # quiet, as the completion's text
    assert all(y < tab.text.bbox("5.0")[1] for s in found.values() for y, _ in s)  # floating
    shot(app, "note_heights", app.root)
    type_text(app, "], dur=")
    released(app, "equal")
    assert not tab.heights.visible  # the list is done


def test_it_goes_where_less_code_is_in_the_way(app):
    type_text(app, "d1 >> play('x')\nd2 >> play('o')\nd3 >> play('-')\np1 >> pluck([0, 2")
    released(app, "2")
    assert app.tab.heights.visible and not app.tab.heights.above
    shot(app, "note_heights_under", app.root)
    top = min(c.winfo_y() for c in app.tab.heights.canvases)
    assert top >= sum(app.tab.text.bbox("4.0")[1::2])  # clear of the line itself
    type_text(app, ", var(")
    released(app, "parenleft")  # code in the list: the notes typed stay
    assert [m.semitones for m in app.tab.heights.marks] == [0, 4]


def test_the_lines_scale_escape_and_the_setting(app):
    type_text(app, "\n\n\n\np1 >> pluck([0, ")
    app.tab.text.insert("end", "2], scale=Scale.chromatic)")
    app.tab.text.mark_set("insert", "5.16")
    released(app)
    heights = app.tab.heights
    assert [m.semitones for m in heights.marks] == [0, 2]  # also the one after the cursor
    press(app, "Return")  # the keys stay the editor's own
    assert app.tab.text.index("insert").startswith("6.")
    press(app, "Escape")
    assert not heights.visible
    app.tab.note_heights = False  # settings: note heights off
    released(app)
    assert not heights.visible


def result_canvases(tab):
    """The strokes of what plays, right of the first number: [(x, [top …])]."""
    out = []
    for canvas in tab.heights.canvases:
        tops = sorted(
            canvas.coords(i)[1] for i in canvas.find_all() if canvas.type(i) == "rectangle"
        )
        out.append((canvas.winfo_x(), canvas.winfo_y(), tops))
    return sorted(out)


def test_what_a_pattern_plays_behind_the_line(app):
    tab = app.tab
    tab.note_result = "behind"
    type_text(app, "\n\n\n\np1 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2)")
    tab.text.mark_set("insert", "5.20")
    released(app)
    heights = tab.heights
    pale = [m for m in heights.marks if m.kind == "input"]
    assert [m.semitones for m in pale] == [0, 4, 7]  # the notes typed, pale
    end = tab.text.bbox("5.end")[0]
    found = result_canvases(tab)
    row = [c for c in found if c[0] > end]
    assert len(row) == 6  # 0 3 4 1 2 5: one round
    shot(app, "note_result_behind", app.root)


def test_as_long_as_the_list_the_result_stands_over_it(app):
    tab = app.tab
    type_text(app, "\n\n\n\np1 >> pluck(P[0, 2, (0, 4)] + 2)")
    app.tab.text.mark_set("insert", "5.20")
    released(app)
    kinds = sorted(m.kind for m in tab.heights.marks)
    assert kinds == ["input"] * 4 + ["result"] * 4  # each over its own element
    tops = [t for _x, _y, t in result_canvases(tab)]
    assert [len(t) for t in tops] == [2, 2, 4]  # 0 -> 2: both; (0, 4) -> (2, 6): 4 stays hidden
    assert len(tab.heights.canvases) == 3  # no row behind the line
    shot(app, "note_result_over", app.root)


def test_as_a_layer_the_result_spreads_over_the_notes_typed(app):
    tab = app.tab
    tab.note_result = "layer"
    type_text(app, "\n\n\n\np1 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2)")
    tab.text.mark_set("insert", "5.20")
    released(app)
    found = result_canvases(tab)
    ((x, y, tops),) = found  # one canvas: what plays over what was typed
    assert len(tops) == 3 + 6 - 1  # typed and one round played; the first 0 covers the 0 typed
    found = [(x, y, tops)]
    first, last = tab.text.bbox("5.13")[0], tab.text.bbox("5.20")
    line_top = tab.text.bbox("5.0")[1]
    assert all(first <= x < last[0] + last[2] and y < line_top for x, y, _ in found)  # one band
    shot(app, "note_result_layer", app.root)
