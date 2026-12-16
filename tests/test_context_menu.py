"""The editor's right-click menu, without Tk."""

from jamcoder.app_commands import context_labels, find_commands

MENUS = [
    ("Run", [("Run block", "Ctrl+Enter", [], 1), ("Run line", "Alt+Enter", [], 2)]),
    ("Edit", [("Cut", "Ctrl+X", [], 3), None, ("Lines", [("Comment lines in / out", "", [], 4)])]),
]


def test_the_menu_shows_what_fits_the_place():
    plain = context_labels(player=False, selection=False, sample=False)
    assert "Mute player" not in plain and "New snippet…" not in plain
    assert "Sample editor" not in plain and "Insert snippet…" in plain
    full = context_labels(player=True, selection=True, sample=True)
    assert {"Mute player", "New snippet…", "Sample editor"} <= set(full)


def test_labels_find_their_commands_in_submenus_too():
    found = find_commands(MENUS, ["Run line", None, "Missing", None, "Comment lines in / out"])
    assert found == [MENUS[0][1][1], None, ("Comment lines in / out", "", [], 4)]


def test_no_separator_at_an_end_or_twice():
    assert find_commands(MENUS, [None, "Missing", None, "Cut", None, None]) == [MENUS[1][1][0]]
