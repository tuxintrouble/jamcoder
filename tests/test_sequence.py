from pathlib import Path

from jamcoder import launcher, sequence
from jamcoder.backends.renardo.language import RenardoLanguage

LESSON = Path(__file__).parents[1] / "src/jamcoder/learn/tutorials/12_arranging.py"


def _plan(text: str, bar: float = 4.0) -> sequence.Plan:
    grid = launcher.grid(text, RenardoLanguage().players(text))
    rows = text.splitlines()
    lines = lambda a, b: "\n".join(rows[a - 1 : b])  # noqa: E731
    return sequence.plan(grid, lines, lambda clip, column: f"{column}'s", bar)


def test_how_long_a_run_is():
    assert sequence.run_beats('d1 >> play("x-o-")') == 2.0  # play: 1/2 by default
    assert sequence.run_beats('d1 >> play("x(xo)")') == 2.0  # x x x o
    assert sequence.run_beats('d1 >> play("-[--]", dur=1/2, pan=[-1, 0, 1])') == 3.0
    assert sequence.run_beats("p1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4)") == 8.0
    assert sequence.run_beats("p1 >> pluck(P[0, [2, 3]], dur=[1, 1/2])") == 3.0
    assert sequence.run_beats("f1 >> flute([None, 1], dur=[rest(2), 1])") == 3.0
    assert sequence.run_beats("b1 >> bass(PRand(8))") is None  # random: bars
    assert sequence.run_beats("b1 >> bass([0, 2], dur=var([1, 2]))") is None
    assert sequence.step_length('d1 >> play("x  ")\nafter(times=3)', 3, 4) == 8.0  # 4.5: bar


def test_the_lessons_chain_from_intro_to_the_end():
    plan = _plan(LESSON.read_text())
    steps = [(s.name, s.start, s.length) for s in plan.steps]
    # intro: the kick, 2 beats a run, 4 runs; verse: b1 4 beats, 4 runs; drop: d1 (8 steps
    # of 1/2) 4 beats, 8 runs; break: 8 beats, 2 runs; end: 8 beats, once, then p1 stops
    assert steps == [("intro", 0, 8), ("verse", 8, 16), ("drop", 24, 32), ("break", 56, 16),
                     ("end", 72, 8)]  # fmt: skip
    marks = [(m.beat, m.name) for m in plan.marks]
    assert marks == [(0, "intro"), (8, "verse"), (24, "drop"), (56, "break"), (72, "end"),
                     (80, "■")]  # fmt: skip
    assert plan.end == 80
    lanes = {s.column: (s.label, s.colour) for s in plan.segments if s.start == 8}
    # one block of three players: each lane shows its own line, in its own colour
    assert lanes["d1"] == ('play("x-o-", dur=1/2, sample=1)', "d1's")
    assert lanes["h1"][0].startswith('play("-[--]"') and lanes["h1"][1] == "h1's"
    assert lanes["b1"][0].startswith("bass([0, 0, 3, 4") and lanes["b1"][1] == "b1's"
    verse = {(s.column, s.label) for s in plan.segments if s.start == 8}
    assert {c for c, _ in verse} == {"d1", "h1", "b1"}  # p1 has no block there: stopped
    assert {s.column for s in plan.segments if s.start == 0} == {"d1", "p1"}


def test_a_list_is_no_target():
    text = (
        '# [scene a]\nd1 >> play("x-")\nafter(times=2, scene=["a", "b"])\n\n'
        '# [scene b]\nd1 >> play("x")\n'
    )
    plan = _plan(text)
    assert [m.name for m in plan.marks] == ["a", "? one target, not a list"]


def test_a_player_target_a_stop_and_a_block_that_plays_on():
    text = (
        "# [scene a]\n"
        'd1 >> play("x-")\n'
        "after(times=2, player=b1)\n\n"
        "h1 >> play('-')\n\n"
        "# [scene b]\n"
        "b1 >> bass([0, 3], dur=2)\n"
        "after(times=1)\n"
    )
    plan = _plan(text)
    assert [(s.name, s.length) for s in plan.steps][0] == ("a", 4)
    assert plan.steps[1].length == 4 and plan.steps[1].players == ("b1",)
    after_b1 = {s.column for s in plan.segments if s.start == 4}
    assert after_b1 == {"d1", "h1", "b1"}  # a player's block: the others play on
    assert any(m.name == "■" and m.beat == 8 for m in plan.marks)
    open_ = {s.column for s in plan.segments if s.open}
    assert open_ == {"d1", "h1"}  # b1 stopped, the rest plays on
    assert _plan('d1 >> play("x")\n').empty  # no after: nothing planned


def test_where_a_click_goes():
    plan = _plan(LESSON.read_text())
    lines = LESSON.read_text().splitlines()
    assert [(m.name, lines[m.line - 1]) for m in plan.marks[:2]] == [
        ("intro", 'after(times=4, scene="verse")'),
        ("verse", 'after(times=4, scene="drop")'),
    ]
    intro = {s.column: lines[s.line - 1] for s in plan.segments if s.start == 0}
    assert intro["d1"] == 'after(times=4, scene="verse")'  # its block holds the after
    assert intro["p1"].startswith("p1 >> pads(")  # the pad's block itself


def test_where_the_music_is_on_the_plan():
    plan = _plan(LESSON.read_text())
    after = {"players": ["d1", "h1", "b1"], "scene": "drop", "player": None, "start": 100.0}
    assert sequence.now_at(plan, [after], 106.0) == 14.0  # 6 beats into the verse (8)
    assert sequence.now_at(plan, [after], 200.0) == 24.0  # no further than its end
    assert sequence.now_at(plan, [{**after, "scene": "x"}], 106.0) is None


def test_bar_lines():
    assert sequence.bar_lines(3, 13, 4) == [(0, 1), (4, 2), (8, 3), (12, 4)]


def test_a_click_on_the_time_starts_a_step_whole_bars_in():
    plan = _plan(LESSON.read_text())
    mark, skip = sequence.step_at(plan, 33.0, 4.0)  # bar 9: the drop (24), two bars in
    assert (mark.name, mark.node, skip) == ("drop", ("scene", 3), 8.0)
    assert sequence.step_at(plan, 55.9, 4.0)[1] == 28.0  # its last bar at most
    assert sequence.step_at(plan, 79.0, 4.0)[0].name == "end"
    text = 'd1 >> play("x")\nafter(times=1, player=p1)\n\np1 >> pads([0])\n'
    open_plan = _plan(text)
    mark, skip = sequence.step_at(open_plan, 9.0, 4.0)  # p1 plays on: no bars to skip
    assert (mark.name, skip) == ("pads([0])", 0.0)
    assert sequence.has_after(open_plan, open_plan.start)
    assert not sequence.has_after(open_plan, mark.node)  # the end: by hand again


def test_bars_make_a_step_that_many_bars_long():
    text = ('d3 >> play("-", dur=1/4)\nafter(bars=8, player=d1)\n\n'
            'd1 >> play("x")\nafter(bars=2)\n')  # fmt: skip
    plan = _plan(text)
    assert [(s.start, s.length, s.times) for s in plan.steps] == [(0, 32, 8), (32, 8, 2)]


SCENES = """Clock.bpm = 120

# [scene intro]
d1 >> play("x-o-", dur=1/2)

b1 >> bass([0, 2], dur=4)

after(times=2, scene="drop")


# [scene drop]
d1 >> play("x-o-[xx]", dur=1/2)

after(bars=8)
"""


def test_a_scenes_own_after_is_a_block_of_its_own_and_counts_the_scene():
    players = RenardoLanguage().players(SCENES)
    grid = launcher.grid(SCENES, players)
    assert grid.scene_afters == {1: (8, 8), 2: (14, 14)}
    assert all(c.first_line not in (8, 14) for c in grid.clips)  # no pad for it
    plan = _plan(SCENES)
    intro, drop = plan.steps
    assert intro.name == "intro" and intro.length == 16  # b1 is longest: 2 runs of 8 beats
    assert intro.players == ("d1", "b1") and intro.line == 8
    assert drop.length == 32 and drop.scene is None  # 8 bars, then the scene stops
    assert plan.marks[-1].name == "■"


def test_a_scenes_after_is_told_the_scenes_players():
    code = 'after(bars=16, scene="drive")  # after('
    assert launcher.with_scene_players(code, ["b1", "p1"]) == (
        'after(scene_players=["b1", "p1"], bars=16, scene="drive")  # after('
    )
