"""after(): runs, the end on a bar line, targets, and what takes it away."""

from types import SimpleNamespace

import pytest

from jamcoder_agent import arrange
from jamcoder_agent.arrange import Arranger, Block, end_beat, run_length


class Rest:
    def __init__(self, dur):
        self.dur = dur


def test_a_run_lasts_till_all_lists_come_round():
    assert run_length([3], [1, 0.5]) == 4.5  # [0, 2, 4] with dur=[1, 1/2]: 6 steps
    assert run_length([4, 1], [1]) == 4
    assert run_length([3], [1, Rest(0.5)]) == 4.5  # a rest by its length
    assert run_length([15, 3], [1, 0.5]) == 22.5  # a play string with <..*>: 15 steps
    assert run_length([3], [1], fixed=False) is None  # random or a var
    assert run_length([5000], [1]) is None  # too long: bars
    assert run_length([2], ["x"]) is None


def test_the_end_is_on_a_bar_line():
    assert end_beat(8, 4, 4.0, 4) == 24
    assert end_beat(8, 4, 4.5, 4) == 28  # 18 beats: on to the next bar line
    assert end_beat(8, 2, None, 4) == 16  # bars
    assert end_beat(8, 1, 0.25, 4) == 12  # at least to the next bar


def test_names():
    player = SimpleNamespace(id="d1")
    assert arrange.name_of(player) == "d1" and arrange.name_of("b1") == "b1"
    assert arrange.name_of(None) is None and arrange.name_of("") is None


class World:
    """A clock, the runs and the players, and what the arranger did."""

    def __init__(self, runs=None):
        self.meter = (4, 4)
        self.runs = runs or {}
        self.playing = set(self.runs)
        self.planned = []  # (beat, fn)
        self.events = []
        self.stopped = []
        self.said = []
        self.arranger = Arranger(
            lambda: self,
            lambda fn, beat: self.planned.append((beat, fn)),
            self.events.append,
            self.runs.get,
            lambda name: name in self.playing,
            self.stopped.append,
            lambda exc: pytest.fail(repr(exc)),
            log=self.said.append,
        )
        self.arranger.set_on(True)  # the arrangement plays

    def run(self, players, start, **asked):
        block = Block(list(players), [asked] if asked else [])
        self.arranger.close(block, start)

    def until(self, beat):
        for at, fn in sorted(self.planned, key=lambda p: p[0]):
            if at <= beat:
                self.planned.remove((at, fn))
                fn()

    def states(self):
        return [e["state"] for e in self.events]


def test_the_longest_player_counts_and_the_ide_hears_due_half_a_bar_before():
    world = World({"d1": 4.0, "b1": 8.0})
    world.run(["d1", "b1"], 16, times=2, scene="verse")
    (set_,) = world.events
    assert set_["state"] == "set" and set_["end"] == 32 and set_["run"] == 8.0
    assert set_["scene"] == "verse" and set_["player"] is None
    assert world.planned[0][0] == 30
    world.until(30)
    due = world.events[-1]
    assert due["state"] == "due" and due["beat"] == 32 and not world.arranger.pending


def test_a_player_alone_and_both():
    world = World({"d1": 4.0})
    world.run(["d1"], 0, times=1, player=SimpleNamespace(id="b1"))
    world.run([], 0)  # a block without players and without after: nothing
    assert world.events[-1]["player"] == "b1" and world.events[-1]["scene"] is None
    world.until(4)
    assert world.events[-1]["state"] == "due"


def test_without_a_target_the_players_stop_at_the_end():
    world = World({"d1": 4.0, "b1": 4.0})
    world.run(["d1", "b1"], 0, times=3)
    world.until(10)
    assert world.stopped == ["d1", "b1"] and world.states() == ["set", "stopped"]


def test_no_fixed_run_counts_bars():
    world = World({"d1": None})
    world.run(["d1"], 4, times=2, scene="verse")
    assert world.events[0]["run"] is None and world.events[0]["end"] == 12


def test_what_takes_it_away():
    world = World({"d1": 4.0, "b1": 4.0, "h1": 4.0})
    world.run(["d1"], 0, times=4, scene="verse")
    world.run(["d1"], 4, times=2, scene="chorus")  # the block again: the new one counts
    assert world.states() == ["set", "cancelled", "set"]
    assert list(p.scene for p in world.arranger.pending.values()) == ["chorus"]
    world.run(["d1", "h1"], 8)  # another block starts d1: its after goes
    assert world.states()[-1] == "cancelled" and not world.arranger.pending
    world.run(["b1"], 8, times=2, scene="verse")
    world.run(["b1"], 8, times=None)  # after(): only taken away
    assert world.states()[-2:] == ["set", "cancelled"] and not world.arranger.pending
    world.run(["b1"], 8, times=2, scene="verse")
    world.playing.discard("b1")  # stopped by hand meanwhile
    world.until(20)
    assert world.states()[-1] == "cancelled"
    world.run(["h1"], 8, times=2, scene="verse")
    world.arranger.clear()  # stop all, panic
    assert world.states()[-1] == "cancelled" and not world.arranger.pending
    world.until(100)  # what was planned finds nothing
    assert world.states()[-1] == "cancelled"


def test_random_or_a_var_in_the_notes_or_durations_has_no_fixed_run():
    from jamcoder_agent.runtime import _changing

    class GeneratorPattern:  # the names Renardo's classes have
        pass

    class TimeVar:
        pass

    class linvar(TimeVar):  # noqa: N801
        pass

    class Pattern:
        def __init__(self, *data):
            self.data = list(data)

    assert _changing(Pattern(0, Pattern(1, GeneratorPattern())))
    assert _changing(Pattern(linvar())) and not _changing(Pattern(0, 2, (0, 4)))
    assert not _changing(None)


def test_a_list_is_no_target_an_arrangement_plays_the_same():
    world = World({"d1": 4.0})
    world.run(["d1"], 0, times=2, scene=["verse", "fill"])
    world.run(["d1"], 0, times=2, player=["b1", "k1"])
    assert world.events == [] and world.said == ["after: one scene or player, not a list"] * 2


def test_by_hand_blocks_run_without_their_after_and_pause_cancels():
    world = World({"d1": 4.0})
    world.arranger.set_on(False)
    world.run(["d1"], 0, times=2, scene="verse")
    assert world.events == [] and world.planned == []  # by hand: not heeded
    world.arranger.set_on(True)
    world.run(["d1"], 0, times=2, scene="verse")
    world.arranger.set_on(False)  # pause: what waits goes, d1 plays on
    assert world.states() == ["set", "cancelled"] and not world.arranger.pending
    world.until(100)
    assert world.states() == ["set", "cancelled"] and world.stopped == []


def test_a_start_in_the_middle_of_a_step_counts_what_it_skipped():
    world = World({"d1": 4.0})
    world.arranger.set_on(True, skip=8.0)  # two bars in
    world.run(["d1"], 16, times=4, scene="verse")
    [planned] = [e for e in world.events if e["state"] == "set"]
    assert planned["start"] == 8.0 and planned["end"] == 24.0  # 8 beats left from 16
    world.run(["d1"], 32, times=1, scene="verse")  # only once
    assert world.events[-1]["start"] == 32.0


def test_bars_count_bars_whatever_plays():
    world = World({"d1": 0.25})  # a run of a quarter beat: times would count those
    world.run(["d1"], 0, bars=8, scene="drop")
    [planned] = world.events
    assert planned["times"] == 8 and planned["run"] is None and planned["end"] == 32.0


def test_a_scenes_own_after_counts_the_scene_and_its_blocks_leave_it_be():
    world = World({"d1": 4.0, "b1": 8.0})
    world.run([], 16, times=2, scene="verse", scene_players=["d1", "b1"])
    (set_,) = world.events
    assert set_["players"] == ["d1", "b1"] and set_["run"] == 8.0 and set_["end"] == 32
    world.run(["d1"], 16)  # a block of the scene, run on the same bar: the count goes on
    assert world.arranger.pending and world.states() == ["set"]
    world.run(["d1"], 20)  # by hand later: it ends the count, as for any after
    assert not world.arranger.pending and world.states() == ["set", "cancelled"]


def test_a_scenes_own_after_without_target_stops_the_scene():
    world = World({"d1": 4.0, "b1": 4.0})
    world.run([], 0, bars=2, scene_players=["d1", "b1"])
    world.until(8)
    assert world.stopped == ["d1", "b1"]
