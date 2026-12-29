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


def test_first_block_wins_and_doubles_are_named():
    text = "a = 1  # [1]\n\nb = 2  # [1]\n\nc = 3  # [2]\n# [2]"
    assert launcher.slots(text)[1].first_line == 1
    assert launcher.doubled(text) == [(3, 1)]  # two marks in one block are no double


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


def test_colour_is_said_or_a_label_quoted():
    m = launcher.parse_mark
    # colour= decides: "red" is then part of the label
    assert m("# [red herring @1,5 color=lime]") == launcher.Mark(None, 1, 5, "lime", "red herring")
    assert m('# ["red" lime]') == launcher.Mark(colour="lime", label="red")  # quoted: a word
    assert m('# ["3" "@2"]') == launcher.Mark(label="3 @2")
    assert m("# [scene drop colour=sky]").colour == "sky"


def test_a_block_put_into_another_column_is_stopped_there():
    text = 'd1 >> play("x")\n\nb1 >> bass([0])\n\n# [fill @1,5]\nl3 >> loop("c")\n'
    g = launcher.grid(text, [P("d1", 1), P("b1", 3), P("l3", 6)])
    assert g.columns == ["d1", "b1", "l3"]  # l3 keeps its strip
    assert g.at(1, 5).players == ("l3",)
    assert g.players_of(1) == ("d1", "l3") and g.players_of(3) == ("l3",)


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


def test_bound_strips_and_the_rest_from_the_text():
    text = 'd1 >> play("x")\n\nb1 >> bass([0])\n\np1 >> pluck([0])\n'
    players = _players(text)
    assert launcher.grid(text, players, fixed={1: "p1"}).columns == ["p1", "d1", "b1"]
    assert launcher.grid(text, players, fixed={2: "b1"}).columns == ["d1", "b1", "p1"]


def test_a_block_with_once_now_does_not_wait_for_the_bar():
    assert launcher.at_once('s1 >> play("*")\nonce(s1, now=True)')
    assert launcher.at_once('once(s1 >> play("*"), now = True)  # [boom]')
    assert not launcher.at_once('s1 >> play("*")\nonce(s1)')
    assert not launcher.at_once('s1 >> play("*")  # once(s1, now=True)')


SCENES = """Clock.bpm = 120

# [scene intro]
k1 >> play("x...")

h1 >> play("-")

# [scene drop red]
k1 >> play("x-x-")

# [scene outro]
k1 >> play("x")
h1 >> play("--")

h1 >> play("****")
"""


def test_scene_headings_put_their_blocks_into_one_row():
    grid = launcher.grid(SCENES, _players(SCENES))
    assert grid.columns == ["k1", "h1"]  # Clock.bpm above the first heading: no pad
    at = {(c.row, c.players): c.first_line for c in grid.clips}
    assert at[(1, ("k1",))] == 3 and at[(1, ("h1",))] == 6
    assert at[(2, ("k1",))] == 8 and (2, ("h1",)) not in at  # h1 keeps playing in scene 2
    # scene 3: the k1/h1 block, and below it h1 again: the lower one wins h1's pad
    assert at[(3, ("h1",))] == 15 and (3, ("k1", "h1")) not in at
    assert grid.scene_names == {1: "intro", 2: "drop", 3: "outro"}


def test_what_an_after_starts():
    grid = launcher.grid(SCENES, _players(SCENES))
    assert launcher.follow_up(grid, "drop", None) == ("scene", 2)
    assert launcher.follow_up(grid, "DROP", None) == ("scene", 2)  # as the heading, any case
    kind, clip = launcher.follow_up(grid, None, "h1")  # the player's first block in the text
    assert kind == "clip" and clip.first_line == 6
    kind, clip = launcher.follow_up(grid, "outro", "h1")  # its block in that scene
    assert kind == "clip" and clip.first_line == 15
    assert launcher.follow_up(grid, "verse", None) == (None, "no scene verse")
    assert launcher.follow_up(grid, "drop", "h1") == (None, "no block of h1 in scene drop")
    assert launcher.follow_up(grid, None, "x9") == (None, "no block of x9")


def test_an_after_counts_its_runs_and_blinks_its_target_in_the_last():
    after = {"players": ["k1"], "times": 4, "run": 4.0, "start": 16.0, "end": 32.0,
             "scene": "drop", "player": None}  # fmt: skip
    assert launcher.after_run(after, 16) == (1, False)
    assert launcher.after_run(after, 23) == (2, False)
    assert launcher.after_run(after, 28) == (4, True)
    assert launcher.after_run(after, 12) == (1, False)  # waiting for its start
    bars = {**after, "run": None, "times": 2, "end": 24.0}  # counted in bars
    assert launcher.after_run(bars, 21) == (2, True)
    odd = {**after, "run": 4.5}  # 18 beats, the end on the bar line at 36
    assert launcher.after_run({**odd, "end": 36.0}, 30) == (4, True)
    grid = launcher.grid(SCENES, _players(SCENES))
    lights = [[1, 1, "playing", "red", "x..."], [2, 1, "playing", "", "-"],
              [1, 2, "clip", "", "x-x-"]]  # fmt: skip
    shown = launcher.with_afters(grid, lights, [after], 20)
    assert shown[0][4] == "2/4 → drop" and shown[1][4] == "-"  # only k1's pad counts
    assert shown[2][2] == "clip" and lights[0][4] == "x..."  # not the last run; a copy
    shown = launcher.with_afters(grid, lights, [after], 29)
    assert shown[2][2] == "starting"  # the target blinks
    assert launcher.after_text([after], 20) == "k1 2/4 → drop"
    two = {**after, "players": ["d1", "d2"], "scene": "a", "player": "d1"}
    assert launcher.after_text([after, two], 29) == "k1 4/4 → drop   d1… 4/4 → a d1"
    stop = {**after, "scene": None}
    shown = launcher.with_afters(grid, lights, [stop], 29)
    assert shown[0][2:5:2] == ["stopping", "4/4 → ■"]


def test_a_heading_is_not_a_blocks_mark_and_a_fixed_place_still_counts():
    text = '# [scene a]\nk1 >> play("x")  # [fill]\n\nClock.bpm = 140  # [@2]\n'
    text = "Clock.bpm = 120  # [tempo @3]\n\n" + text
    grid = launcher.grid(text, _players(text))
    labels = {(c.row, c.label) for c in grid.clips}
    assert (1, "fill") in labels and (3, "tempo") in labels and (2, "Clock.bpm") in labels
    assert launcher.parse_mark("# [scene drop red]") == launcher.Mark(
        colour="red", label="drop", scene=True
    )


def test_a_scene_keeps_players_on_by_its_heading_or_a_keep_line():
    text = '# [scene a]\nk1 >> play("x")\n\n# [scene b keep h1 b1]\nk1 >> play("o")\n\n'
    text += '# [scene c]\n# [keep d1]\nk1 >> play("-")\n'
    assert launcher.scene_keeps(text) == {2: {"h1", "b1"}, 3: {"d1"}}
    grid = launcher.grid(text, _players(text))
    assert grid.scenes and grid.scene_names == {1: "a", 2: "b", 3: "c"}
    assert [c.row for c in grid.clips] == [1, 2, 3]  # the keep line is no block's mark
    assert not launcher.grid('k1 >> play("x")', _players('k1 >> play("x")')).scenes


def test_skipped_names_the_players_and_the_regions_an_open_one_to_the_end():
    assert launcher.skipped(SKIPPING) == ({"b1"}, [(11, 13)])
    text = "# [- d3 p9]\nd1 >> play('x')\n# [- begin]\nb1 >> bass([0])\n"
    assert launcher.skipped(text) == ({"d3", "p9"}, [(3, 5)])  # open: to the last line
    assert launcher.skipped("# [- end]\nx = 1  # [-]\n") == (set(), [])  # an end alone: none


def test_a_block_keeps_the_players_not_skipped_and_without_any_has_no_column():
    text = 'd1 >> play("x")\nb1 >> bass([0])\n\np1 >> pluck([0])\n\n# [- b1 p1]\n'
    g = launcher.grid(text, _players(text))
    assert g.columns == ["d1"]  # p1's block has no player left: no column, no clip
    assert [(c.span, c.players, c.label) for c in g.clips] == [((1,), ("d1",), 'play("x")')]


def test_clip_state_of_a_clip_with_two_players():
    clip = launcher.Clip(1, 1, (1, 2), 3, 4, "d1 b1", ("d1", "b1"))
    both = {"d1": {}, "b1": {}}
    assert launcher.clip_state(clip, both, {"d1": 3, "b1": 3}) == "playing"
    assert launcher.clip_state(clip, both, {"d1": 3, "b1": 7}) == "partly"  # b1 plays another
    stopping = {"d1": {}, "b1": {"stopping": True}}
    assert launcher.clip_state(clip, stopping, {"d1": 3, "b1": 3}) == "stopping"
    assert launcher.clip_state(clip, stopping, {"d1": 3, "b1": 7}) == "partly"  # not this clip's
    assert launcher.clip_state(clip, {}, {}, error=True) == "error"
    assert launcher.clip_state(clip, both, {"d1": 3}, pending=True, error=True) == "error"


SCENE_OF_A_GROUP = """drums = Group(d1, d2)  # [strip]

# [scene verse]

d1 >> play("x-")

d1 >> play("x")  # [red]

d2 >> play("-")  # [hats]

b1 >> bass()

# [scene drop]

d2 >> play("--")
"""


def test_a_groups_blocks_in_a_scene_share_a_pad():
    lines = _players(SCENE_OF_A_GROUP)
    found = launcher.grid(SCENE_OF_A_GROUP, lines)
    assert found.columns == ["drums", "b1"]
    pad = found.at(1, 1)
    assert pad.blocks == ((7, 7), (9, 9)) and pad.players == ("d1", "d2")  # d1's lower one
    assert (pad.label, pad.colour) == ("hats", "red")
    assert found.at(1, 2).blocks == ((15, 15),)
    states = {"d1": {}, "d2": {}}
    assert launcher.clip_state(pad, states, {"d1": 7, "d2": 9}) == "playing"
    assert launcher.clip_state(pad, states, {"d1": 7, "d2": 15}) == "partly"
    alone = launcher.grid(SCENE_OF_A_GROUP.replace("  # [strip]", ""), lines)
    assert alone.columns == ["d1", "d2", "b1"] and alone.at(1, 1).blocks == ((7, 7),)


def test_a_groups_level_is_the_sum_if_it_was_measured():
    from jamcoder.meter_scale import level_of

    levels = {"d1": [0.5, 0.1], "d2": [0.2, 0.2]}
    assert level_of(levels, ["d1", "d2"]) == (0.5, 0.2) and level_of(levels, ["b1"]) == (0, 0)
    assert level_of({**levels, "d1+d2": [0.7, 0.3]}, ["d1", "d2"]) == (0.7, 0.3)


def test_a_pad_of_a_block_of_several_players_starts_only_its_own_lines():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = '# [scene a]\nb1 >> play("x")\nb2 >> bass([0, 2],\n    dur=1)\nafter(bars=4)\n'
    players = RenardoLanguage().players(text)
    grid = launcher.grid(text, players)
    (clip,) = grid.clips
    assert clip.span == (1, 2)
    part = launcher.pad_part(grid, clip, 2, text, players)
    assert part.players == ("b2",) and part.blocks == ((3, 4),) and part.span == (2,)
    assert part.label.startswith("bass(")
    assert launcher.pad_part(grid, clip, 1, text, players).blocks == ((2, 2),)


def test_a_mark_on_a_players_line_colours_only_its_pad():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = (
        '# [scene a]\n# [drums]\nb1 >> play("x")  # [blue]\n'
        'b2 >> bass([0])  # [bassline pink]\nh1 >> play("-")\n\nd1 >> play("o")  # [red]\n'
    )
    players = RenardoLanguage().players(text)
    grid = launcher.grid(text, players)
    block, single = grid.clips[0], grid.at(4, 1)
    assert block.label == "drums" and block.colour == ""  # the block's own mark
    assert block.lines == (("b1", "blue", ""), ("b2", "pink", "bassline"))
    pad = launcher.pad_part(grid, block, 2, text, players)
    assert (pad.colour, pad.label) == ("pink", "bassline")
    assert launcher.pad_part(grid, block, 3, text, players).colour == ""  # h1: its track's
    assert single.colour == "red"  # one player: the block's mark, as before
    placed = 'b1 >> play("x")  # [@2]\nb2 >> bass([0])'
    row = launcher.grid(placed, RenardoLanguage().players(placed))
    assert row.clips[0].row == 2  # a place is the block's, wherever it stands


def test_a_scenes_colour_is_every_pad_of_it():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = '# [scene drop red]\nb1 >> play("x")  # [blue]\n\n# [scene calm]\nb1 >> play("-")\n'
    grid = launcher.grid(text, RenardoLanguage().players(text))
    assert grid.scene_colours == {1: "red"}


def test_a_lower_block_takes_only_the_pads_of_its_own_players():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = '# [scene a]\nb1 >> play("x")\np1 >> play("o")\n\nb1 >> play("x-")\n'
    players = RenardoLanguage().players(text)
    grid = launcher.grid(text, players)
    lower, upper = grid.at(1, 1), grid.at(2, 1)
    assert lower.first_line == 5 and lower.players == ("b1",)
    assert upper.first_line == 1 and upper.players == ("p1",) and upper.split
    assert launcher.pad_part(grid, upper, 2, text, players).blocks == ((3, 3),)
    # the scene button: both blocks, from the top (b1 sounds as the lower one)
    assert grid.scene_blocks == {1: ((1, 3, ("b1", "p1")), (5, 5, ("b1",)))}


def test_a_player_twice_in_a_block_its_pad_starts_the_lower_line():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = '# [scene a]\nb1 >> play("x")\np1 >> play("o")\nb1 >> play("x-")\n'
    players = RenardoLanguage().players(text)
    grid = launcher.grid(text, players)
    (clip,) = grid.clips
    assert launcher.pad_part(grid, clip, 1, text, players).blocks == ((4, 4),)


SETUP = """\
# [setup]
Clock.bpm = 140
Scale.default = "minor"

d1 >> play("x-o-")  # [setup bass]

# [autofold]
# [scene setup red]
b1 >> bass([0])

# [autofold off]
"""


def test_setup_and_autofold_are_words_of_the_file_not_pads():
    m = launcher.parse_mark
    assert m("# [setup]") == launcher.Mark(setup=True)
    assert m("# [autofold]").autofold == "on" and m("# [autofold on]").autofold == "on"
    assert m("# [autofold off]").autofold == "off"
    # only alone: elsewhere the word is a label, quoted always
    assert m("# [setup bass]") == launcher.Mark(label="setup bass")
    assert m('# ["setup"]') == launcher.Mark(label="setup")
    assert m("# [autofold maybe]") == launcher.Mark(label="autofold maybe")
    scene = m("# [scene setup red]")
    assert scene.scene and scene.label == "setup" and scene.colour == "red"
    grid = launcher.grid(SETUP, [P("d1", 5), P("b1", 9)])
    assert [c.players for c in grid.clips] == [("b1",)]  # setup: no pad; d1 is above the scenes
    assert grid.scene_names == {1: "setup"}
    assert [(b.first_line, b.last_line) for b in launcher.setup_blocks(SETUP)] == [(1, 3)]
    assert launcher.setup_blocks("# [setup bass]\nd1 >> play('x')") == []
    plain = "# [setup]\nClock.bpm = 140\n\nd1 >> play('x')"  # no scenes: still no pad
    assert [c.players for c in launcher.grid(plain, [P("d1", 4)]).clips] == [("d1",)]


def test_an_autofold_line_holds_down_to_the_next():
    text = (
        "x = 1\n# [autofold]\np1 >> pluck()\n# [autofold off]\nd1 >> play('x')\n# [autofold on]\nb1"
    )
    assert launcher.autofold(text, 1) is None  # above the first: the settings
    assert launcher.autofold(text, 2) is True and launcher.autofold(text, 3) is True
    assert launcher.autofold(text, 4) is False and launcher.autofold(text, 5) is False
    assert launcher.autofold(text, 7) is True
    assert launcher.autofold(SETUP) is False  # no line: the last in the file
    assert launcher.autofold("# [autofold]\nx = 1") is True
    assert launcher.autofold("x = 1  # [autofold] in a string? no: a mark") is True
    assert launcher.autofold("s = '# [autofold]'") is None  # in a string
    assert launcher.autofold("x = 1") is None


def test_mark_parts_name_what_the_words_are():
    def parts(line):
        return [(line[a:b], kind) for a, b, kind in launcher.mark_parts(line)]

    assert parts("# [setup]") == [("setup", "key")]
    assert parts("# [setup bass]") == []  # a label
    assert parts("# [autofold off]") == [("autofold", "key"), ("off", "key")]
    assert parts("# [scene drop red keep h1]") == [
        ("scene", "key"),
        ("red", "red"),
        ("keep", "key"),
    ]
    assert parts("b1 >> bass([0])  # [bass run pink]") == [("pink", "pink")]
    assert parts('# ["red" lime]') == [("lime", "lime")]  # the quoted red is label
    assert parts("# [red herring colour=lime]") == [("colour=lime", "lime")]
    assert parts("# [red blue]") == [("red", "red")]  # the first colour word only
    assert parts("# [- begin]") == [("-", "key"), ("begin", "key")]
    assert parts("# [punchcard p1]") == [] and parts("# plain comment [x]") == []
    assert parts("x = '# [setup]'") == []
