from dataclasses import dataclass

import pytest

from jamcoder import launcher
from jamcoder.launcher import Slot


@dataclass
class P:
    name: str
    line: int


TEXT = """\
Clock.bpm = 120  # [9 tempo]

d1 >> play("x-o-", sample=2)  # [1]
b1 >> bass([0, 0, 3, 4])

# [3 chorus]
p1 >> pluck([0, 2, 4, 7], dur=1/2)
p2 >> pads([(0, 2, 4)], dur=4)

k1 >> keys("#[2]")
# not a mark: (x)
"""
PLAYERS = [P("d1", 3), P("b1", 4), P("p1", 7), P("p2", 8), P("k1", 10)]


def test_marks_and_blocks():
    found = launcher.slots(TEXT, PLAYERS)
    assert list(found) == [1, 3, 9]
    assert found[1] == Slot(1, 3, 4, 3, "d1 b1", ("d1", "b1"))
    assert found[3] == Slot(3, 6, 8, 6, "chorus", ("p1", "p2"))
    assert found[9].label == "tempo" and found[9].players == ()


def test_label_without_players_is_the_code():
    assert launcher.slots("Clock.bpm = 140  # [2]")[2].label == "Clock.bpm"
    assert launcher.slots("# [4]\n# only a comment")[4].label == "slot 4"


def test_hash_in_a_string_is_no_comment():
    assert launcher.comment_start('d1 >> play("x#o")') is None
    assert launcher.comment_start("s = 'a#' # [1]") == 9
    assert launcher.comment_start('s = """#"""  # x') == 13
    assert launcher.mark_in('d1 >> play("# [1]")') is None
    assert launcher.mark_in("x = 1  #[ 12  big  drop ]") == (12, "big drop")
    assert launcher.mark_in("x = 1  # [0]") is None


def test_first_block_wins_and_doubles_are_named():
    text = "a = 1  # [1]\n\nb = 2  # [1]\n\nc = 3  # [2]\n# [2]"
    assert launcher.slots(text)[1].first_line == 1
    assert launcher.doubled(text) == [(3, 1)]  # two marks in one block are no double


def test_next_free():
    assert launcher.next_free([]) == 1
    assert launcher.next_free({1: 0, 2: 0, 4: 0}) == 3


SLOT = Slot(3, 6, 8, 6, "chorus", ("p1", "p2"))


def test_action_rerun_and_toggle():
    playing = {"p1": {}, "p2": {}}
    assert launcher.action(SLOT, {}) == "run"
    assert launcher.action(SLOT, playing) == "run"
    assert launcher.action(SLOT, playing, other=True) == "stop"
    assert launcher.action(SLOT, {}, other=True) == "none"
    assert launcher.action(SLOT, {}, "toggle") == "run"
    assert launcher.action(SLOT, playing, "toggle") == "stop"
    assert launcher.action(SLOT, playing, "toggle", other=True) == "run"
    assert launcher.action(SLOT, {}, "toggle", other=True) == "run"


def test_state():
    assert launcher.state(SLOT, {}) == "off"
    assert launcher.state(SLOT, {"p1": {}}) == "partly"
    assert launcher.state(SLOT, {"p1": {}, "p2": {}}) == "playing"
    assert launcher.state(SLOT, {"p1": {}, "p2": {"stopping": True}}) == "stopping"
    assert launcher.state(SLOT, {"p1": {}}, pending=True) == "starting"
    assert launcher.state(SLOT, {"p1": {}}, pending=True, error=True) == "error"
    assert launcher.muted(SLOT, {"p1": {"muted": True}})
    assert not launcher.muted(SLOT, {"p1": {"muted": True}, "p2": {}})


def test_live_set_has_no_false_marks():
    from pathlib import Path

    path = Path(__file__).parent.parent / "examples" / "live_set3.py"
    if not path.exists():  # a set of its author's, not in every copy
        pytest.skip("no examples/live_set3.py")
    text = path.read_text()
    assert launcher.slots(text) == {}


def test_mark_parts_in_any_order():
    m = launcher.parse_mark
    assert m("x = 1  # [3 chorus red @2,1]") == launcher.Mark(3, 2, 1, "red", "chorus")
    assert m("# [@4 Blue big drop]") == launcher.Mark(None, None, 4, "blue", "big drop")
    assert m("# [intro]") == launcher.Mark(label="intro")
    assert m("# []") == launcher.Mark()
    assert m("# chorus [1]") is None  # the comment must start with the brackets
    assert m("# [chorus 2]") == launcher.Mark(label="chorus 2")  # a number after words is a word
    assert m("# [@0]") == launcher.Mark(label="@0")


SET = """\
Clock.bpm = 120  # [tempo]

d1 >> play("x-o-")

d1 >> play("x-o-[--]")  # [green]

b1 >> bass([0, 0, 3, 4], dur=1/2)

d2 >> play("--[--]-")
b1 >> bass([0, 2])

Scale.default = "minor"

p1 >> pluck([0, 2])  # [@4]
"""
SET_PLAYERS = [P("d1", 3), P("d1", 5), P("b1", 7), P("d2", 9), P("b1", 10), P("p1", 14)]


def test_grid_columns_rows_and_code():
    g = launcher.grid(SET, SET_PLAYERS)
    assert g.columns == ["d1", "b1", "d2", "p1", launcher.CODE]
    d1a, d1b = g.column(1)
    assert (d1a.row, d1a.label, d1a.first_line) == (1, 'play("x-o-")', 3)
    assert (d1b.row, d1b.colour) == (2, "green")
    both = g.at(2, 2)  # b1 has row 1 already: the d2 + b1 block goes to row 2
    assert both is g.at(3, 2) and both.span == (2, 3) and both.label == "d2 b1"
    assert g.at(4, 4).players == ("p1",) and g.at(4, 1) is None  # a fixed row
    tempo = g.at(5, 1)
    assert tempo.label == "tempo" and tempo.players == ()
    assert g.at(5, 2) is None  # Scale.default has no mark: not in the grid
    assert g.rows == 4 and [c.label for c in g.row(1)] == [
        'play("x-o-")',
        "bass([0, 0, 3, …",
        "tempo",
    ]


def test_grid_fixed_place_and_clash():
    text = 'd1 >> play("x")  # [@2,3]\n\nd1 >> play("o")  # [@2,3]\n\nx = 1  # [@7,1]'
    g = launcher.grid(text, [P("d1", 1), P("d1", 3)])
    assert g.at(2, 3).first_line == 1
    assert g.at(1, 1).first_line == 3  # the place was taken: back to its column
    assert g.columns == ["d1", launcher.CODE] + [launcher.CODE] * 5
    assert g.at(7, 1).label == "x"


def test_clip_state_follows_the_clip_a_player_runs():
    g = launcher.grid(SET, SET_PLAYERS)
    d1a, d1b = g.column(1)
    states = {"d1": {}}
    assert launcher.clip_state(d1b, states, {"d1": 5}) == "playing"
    assert launcher.clip_state(d1a, states, {"d1": 5}) == "off"
    assert launcher.clip_state(d1a, {}, {"d1": 3}) == "off"
    assert launcher.clip_state(d1a, {"d1": {"stopping": True}}, {"d1": 3}) == "stopping"
    assert launcher.clip_state(d1a, states, {}, pending=True) == "starting"


SKIPPING = """d1 >> play("x-o-")

d2 >> play("  o ")  # [-]

d3 >> play("[--]")

b1 >> bass([0, 3])

# [- b1]

# [- begin]
p1 >> pluck([0, 2])
# [- end]

l1 >> pluck([4])
"""


def _players(text):
    from jamcoder.backends.renardo.language import RenardoLanguage

    return RenardoLanguage().players(text)


def test_what_stays_off_the_controller():
    g = launcher.grid(SKIPPING, _players(SKIPPING))
    assert g.columns == ["d1", "d3", "l1"]
    assert launcher.parse_mark("# [-]").skip
    assert launcher.parse_mark("# [- d3 p9]").skip_names == ("d3", "p9")
    assert launcher.parse_mark("# [- begin]").region == "begin"
    assert launcher.parse_mark("# [-x]").label == "-x"  # only a lone "-" counts


GROUPED = """d1 >> play("x-o-")

d2 >> play("  o ")

b1 >> bass([0, 3])

d1 >> play("xxxx")

drums = Group(d1, d2)  # [strip]
"""


def test_a_marked_group_is_one_column():
    g = launcher.grid(GROUPED, _players(GROUPED))
    assert g.columns == ["drums", "b1"]
    assert [(c.column, c.row, c.players) for c in g.column(1)] == [
        (1, 1, ("d1",)),
        (1, 2, ("d2",)),
        (1, 3, ("d1",)),
    ]
    assert g.players_of(1) == ("d1", "d2") and g.players_of(2) == ("b1",)
    unmarked = GROUPED.replace("  # [strip]", "")
    assert launcher.grid(unmarked, _players(unmarked)).columns == ["d1", "d2", "b1"]
    # bound in code, the group is a column without the mark, at its strip
    g = launcher.grid(unmarked, _players(unmarked), fixed={3: "drums"})
    assert g.columns == ["b1", launcher.GAP, "drums"]


def test_bound_strips_and_auto():
    text = 'd1 >> play("x")\n\nb1 >> bass([0])\n\np1 >> pluck([0])\n'
    players = _players(text)
    assert launcher.grid(text, players, fixed={1: "p1"}).columns == ["p1", "d1", "b1"]
    assert launcher.grid(text, players, fixed={2: "b1"}, auto=False).columns == [
        launcher.GAP,
        "b1",
    ]
    g = launcher.grid(text, players, fixed={2: "b1"}, auto=False)
    assert [c.players for c in g.clips] == [("b1",)]  # the others are off


def test_a_block_with_once_now_does_not_wait_for_the_bar():
    assert launcher.at_once('s1 >> play("*")\nonce(s1, now=True)')
    assert launcher.at_once('once(s1 >> play("*"), now = True)  # [boom]')
    assert not launcher.at_once('s1 >> play("*")\nonce(s1)')
    assert not launcher.at_once('s1 >> play("*")  # once(s1, now=True)')
