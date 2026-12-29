"""A file's `# [setup]` block runs when it opens; long lines fold by
themselves (autofold); the editor colours what a mark's words are."""

import pytest
from gui_helpers import press, pump, shot, tagged, type_text

from jamcoder.blocks import find_block
from jamcoder.track_colours import SCREEN

pytestmark = pytest.mark.gui

SETUP = "# [setup]\nClock.bpm = 140\n\nd1 >> play('x-o-')\n"
LONG = "p1 >> pluck([0, 2, 4, 7], dur=[1, 1/2, 1/2], amp=0.8, lpf=1500, room=0.4, mix=0.3)"


def test_a_setup_block_runs_once_when_its_file_opens(app, tmp_path):
    path = tmp_path / "set.py"
    path.write_text(SETUP)
    app.open_file(path)
    pump(app)
    ran = [code for code in app.backend.executed if "Clock.bpm" in code]
    assert len(ran) == 1 and "d1" not in ran[0]  # only the setup block
    assert not any("play('x-o-')" in code for code in app.backend.executed)
    app.open_file(path)  # in front again: not once more
    pump(app)
    assert len([c for c in app.backend.executed if "Clock.bpm" in c]) == 1


def test_a_setup_block_waits_for_the_engine(app, tmp_path):
    path = tmp_path / "set.py"
    path.write_text(SETUP)
    app._conn_good = False  # as at a start, before Renardo answers
    tab = app.open_file(path)
    pump(app)
    assert tab.setup_pending and not any("Clock.bpm" in c for c in app.backend.executed)
    app._dispatch("status", {"backend": "offline", "connected": False})
    pump(app)
    assert not tab.setup_pending
    assert len([c for c in app.backend.executed if "Clock.bpm" in c]) == 1


def test_a_file_without_setup_runs_nothing(app, tmp_path):
    path = tmp_path / "plain.py"
    path.write_text("# [setup bass]\nClock.bpm = 99\n")  # setup is a label here
    app.open_file(path)
    pump(app)
    assert not any("Clock.bpm" in c for c in app.backend.executed)


def typed(app, text):
    """Typed key by key: after each key the editor hears its release."""
    for char in text:
        app.tab.text.insert("insert", char)
        app.tab._cursor_moved()  # as <KeyRelease> calls it
    pump(app)


def test_typing_key_by_key_then_a_key_or_a_click_away_folds(app):
    tab = app.tab
    tab.autofold = True
    tab.set_text("\n\nx = 1")
    tab.text.mark_set("insert", "1.0")
    tab._cursor_moved()
    typed(app, LONG)
    press(app, "Down")  # a real key
    assert tab.get_text().startswith("p1 >> pluck(\n")
    tab.set_text("\n\nx = 1")
    tab.text.mark_set("insert", "1.0")
    tab._cursor_moved()
    typed(app, LONG)
    tab.text.mark_set("insert", "3.2")  # a click elsewhere
    tab._clicked()
    pump(app)
    assert tab.get_text().startswith("p1 >> pluck(\n")
    assert tab.text.index("insert").startswith(f"{tab.get_text().count(chr(10)) + 1}.")


def test_a_line_typed_above_does_not_confuse_which_line_was_left(app):
    tab = app.tab
    tab.autofold = True
    tab.set_text(f"x = 1\n{LONG}\n\ny = 2")
    tab.text.mark_set("insert", "2.0")
    tab._cursor_moved()
    tab.text.insert("1.0", "z = 0\n")  # another's edit above: the line moves down
    typed(app, "")
    press(app, "Down")  # left without a change
    assert LONG in tab.get_text().split("\n")


def leave_line(app, line=3):
    """The cursor to another line, as a key would move it."""
    app.tab.text.mark_set("insert", f"{line}.0")
    app.tab._cursor_moved()
    pump(app)


def test_a_long_line_folds_when_the_cursor_leaves_it(app):
    tab = app.tab
    tab.autofold = True
    type_text(app, "\n\nx = 1")
    tab.text.mark_set("insert", "1.0")
    tab._cursor_moved()
    type_text(app, LONG)
    pump(app)
    assert tab.get_text().split("\n")[0] == LONG  # while typing it stays
    leave_line(app, 3)
    lines = tab.get_text().split("\n")
    assert lines[0] == "p1 >> pluck(" and lines[1] == "    [0, 2, 4, 7],"
    assert tab.text.get("insert linestart", "insert lineend") == "x = 1"  # the cursor stayed
    tab.text.edit_undo()  # one step back
    pump(app)
    assert tab.get_text().split("\n")[0] == LONG


def test_autofold_off_holds_only_down_to_the_next_autofold(app):
    tab = app.tab
    tab.autofold = False
    tab.set_text("# [autofold]\n\n\n# [autofold off]\n\n\n# [autofold]\n\n\nx = 1")
    for line in (8, 5, 2):  # from the bottom: the lines above stay where they are
        tab.text.mark_set("insert", f"{line}.0")
        tab._cursor_moved()
        typed(app, LONG)
        leave_line(app, line + 1)
    lines = tab.get_text().split("\n")
    assert lines[1] == "p1 >> pluck("  # under # [autofold]
    off = lines.index("# [autofold off]")
    assert lines[off + 1] == LONG  # under # [autofold off]
    again = lines.index("# [autofold]", off)
    assert lines[again + 1] == "p1 >> pluck("  # on again below


def test_a_line_not_changed_or_short_does_not_fold(app):
    tab = app.tab
    tab.autofold = True
    tab.set_text(f"{LONG}\n\nx = 1")  # as a file opens
    tab.text.mark_set("insert", "1.5")
    tab._cursor_moved()
    leave_line(app, 3)  # only passed through
    assert tab.get_text().split("\n")[0] == LONG
    tab.text.mark_set("insert", "3.end")
    tab._cursor_moved()
    type_text(app, "2")  # short
    leave_line(app, 1)
    assert tab.get_text().split("\n")[2] == "x = 12"


def test_the_files_word_wins_over_the_settings(app):
    tab = app.tab
    tab.autofold = False
    type_text(app, "# [autofold]\n\n\n\nx = 1")
    tab.text.mark_set("insert", "3.0")
    tab._cursor_moved()
    type_text(app, LONG)
    leave_line(app, 5)
    assert tab.get_text().split("\n")[2] == "p1 >> pluck("  # on by the file
    tab.text.delete("1.0", "end")
    tab.autofold = True
    type_text(app, "# [autofold off]\n\n\n\nx = 1")
    tab.text.mark_set("insert", "3.0")
    tab._cursor_moved()
    type_text(app, LONG)
    leave_line(app, 5)
    assert tab.get_text().split("\n")[2] == LONG  # off by the file


def test_ctrl_j_joins_and_autofold_leaves_it_joined(app):
    tab = app.tab
    tab.autofold = True
    type_text(app, "\n\nx = 1")
    tab.text.mark_set("insert", "1.0")
    tab._cursor_moved()
    type_text(app, LONG)
    leave_line(app, 3)
    tab.text.mark_set("insert", "2.0")
    tab._cursor_moved()
    assert tab.arguments_lines()  # joined on purpose
    pump(app)
    assert tab.get_text().split("\n")[0] == LONG
    leave_line(app, 3)
    assert tab.get_text().split("\n")[0] == LONG  # stays joined


def test_running_a_long_line_just_typed_folds_it_first(app):
    tab = app.tab
    tab.autofold = True
    tab._cursor_moved()
    type_text(app, LONG)
    app.run(find_block)
    pump(app)
    assert tab.get_text().startswith("p1 >> pluck(\n")
    assert app.backend.executed[-1].startswith("p1 >> pluck(\n")


def test_autofold_is_saved_in_the_settings(app):
    dialog = app.show_settings()
    dialog.autofold.set(True)
    dialog.pages.select(
        next(p for p in dialog.pages.tabs() if dialog.pages.tab(p, "text") == "Editor")
    )
    shot(app, "settings_editor", dialog.window)
    dialog.apply()
    pump(app)
    assert app.settings["autofold"] is True
    assert all(tab.autofold for tab in app.tabs)
    dialog.close()


def test_a_marks_words_are_coloured_by_what_they_are(app):
    tab = app.tab
    type_text(
        app,
        "# [setup]\nClock.bpm = 120\n\n# [scene drop red keep h1]\n"
        "d1 >> play('x')  # [kick lime]\n\n# [scene setup]\n# [\"red\" pink]\n",
    )
    tab.highlight_now()
    pump(app)
    assert tagged(tab, "mark_key") == [
        ("1.3", "1.8"),
        ("4.3", "4.8"),
        ("4.18", "4.22"),
        ("7.3", "7.8"),
    ]
    assert tagged(tab, "mark_red") == [("4.14", "4.17")]  # the quoted "red" in line 8 is a label
    assert tagged(tab, "mark_lime") == [("5.25", "5.29")]
    assert tagged(tab, "mark_pink") == [("8.9", "8.13")]
    assert tab.text.tag_cget("mark_red", "foreground") == SCREEN["red"]
    shot(app, "mark_colours")
