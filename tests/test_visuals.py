"""The visuals' model: a page of what was really sent."""

from types import SimpleNamespace

import pytest

from jamcoder import visuals
from jamcoder.launcher import parse_mark
from jamcoder.visuals import Beats, Mark, Page, marks_of, pieces, views


def note(beat, what, length=0.5, at=0.0):
    return {"beat": beat, "parts": [[at, length, what]]}


def test_marks_come_from_the_parts_of_a_note():
    item = {"beat": 4, "parts": [[0, 0.5, 60], [0.25, 0.5, 64]]}
    assert marks_of(item) == [Mark(4, 0.5, 60), Mark(4.25, 0.5, 64)]
    assert marks_of({"beat": 4, "parts": []}) == []  # silent
    assert marks_of({"player": "d1", "n": 3}) == []  # nothing said


def test_a_mark_over_the_edge_goes_on_at_the_left():
    assert [(p.left, p.right, p.skip) for p in pieces(Mark(9, 2, 60))] == [(1, 3, 0)]
    assert [(p.left, p.right, p.skip) for p in pieces(Mark(7, 2, 60))] == [(7, 8, 0), (0, 1, 1)]
    assert [(p.left, p.right) for p in pieces(Mark(8, 12, 60))] == [(0, 8)]


def test_a_mark_stays_until_the_playhead_is_there_again():
    page = Page()
    page.add(note(1, 60))
    page.add(note(2, 62))
    assert page.drop(8.9) == []
    assert page.drop(9.0) == [Mark(1, 0.5, 60)] and len(page.marks) == 1


def test_rows():
    page = Page()
    assert page.add(note(0, "x"))[1] and page.add(note(1, "o"))[1]
    assert not page.add(note(2, "x"))[1]  # a row that is there
    assert page.row("x")[0] < page.row("o")[0]
    page = Page()
    assert page.add(note(0, 60))[1] and page.row(60)[0] == 0.5
    assert page.add(note(1, 72))[1] and not page.add(note(2, 65))[1]
    assert 0 < page.row(60)[0] < page.row(65)[0] < page.row(72)[0] < 1


def test_the_beat_heard_now_takes_the_earliest_note():
    beats = Beats()
    assert beats.now(0.0) is None
    beats.heard(10, 100.03, 120)  # 30 ms late
    beats.heard(11, 100.5, 120)
    assert beats.now(101.0) == pytest.approx(12)
    beats.heard(12, 101.02, 120)
    assert beats.now(101.0) == pytest.approx(12, abs=0.01)
    beats.heard(0, 200.0, 120)  # the clock was cleared
    assert beats.now(200.5) == pytest.approx(1)


def test_a_loops_wave_is_the_part_of_the_file_that_plays():
    class Sound(SimpleNamespace):
        def peaks(self, first, last, columns):
            return [(round(first, 3), round(last, 3))] * columns

    sound = Sound(seconds=4.0)
    assert visuals.wave(sound, 1.0, 1.0, 2.0, 2) == [(0.25, 0.5), (0.5, 0.75)]
    assert visuals.wave(sound, 2.0, -1.0, 2.0, 2) == [(0.25, 0.5), (0.0, 0.25)]
    assert visuals.wave(sound, 3.0, 1.0, 2.0, 2) == [(0.75, 1.0), (0.0, 0.25)]  # round again
    assert visuals.wave(sound, 0.0, 0.0, 2.0, 1) == [(0.0, 1.0)]  # stretched: all of it


def test_under_a_fixed_line_a_mark_goes_when_it_has_left():
    page = Page()
    page.add(note(1, 60, length=4))
    page.add(note(2, 62))
    assert page.drop(10.4, fixed=True) == []
    assert page.drop(10.6, fixed=True) == [Mark(2, 0.5, 62)]
    page.add(note(100, 60))  # the clock was set back since
    assert page.drop(11, fixed=True) == [Mark(100, 0.5, 60)]


def test_a_comment_says_whose_card_what_and_how_long():
    def one(line):
        (view,) = views(line)
        return view.players, view.kinds, view.span

    assert one("# [punchcard p1]") == (("p1",), ("punchcard",), 8)
    assert one("#[spectrum p1 16]") == (("p1",), ("spectrum",), 16)
    assert one("# [punchcard spectrum d1, b1 4]") == (("d1", "b1"), ("punchcard", "spectrum"), 4)
    assert one('d1 >> play("# x")  # [punchcard]') == ((), ("punchcard",), 8)
    assert one("# [level scope p1]") == (("p1",), ("level", "scope"), 8)
    assert one("# [spectrum p1 999]")[2] == 64
    for line in ("# punchcard p1", "# [spectrums]", 'd1 >> play("[spectrum p1]")', "# [1 x]"):
        assert views(line) == []
    assert [v.line for v in views("# [punchcard a1]\n\n# [spectrum b1]")] == [1, 3]


def test_a_punchcard_with_the_names_of_its_notes():
    (view,) = views("# [punchcard names p1 16]")
    assert view.names and view.players == ("p1",) and view.span == 16
    assert not views("# [punchcard p1]")[0].names
    assert [visuals.label(what) for what in (60.0, 61, 70.6, "x", (0, 1))] == [
        "C", "C#", "B", "x", ""]  # fmt: skip


def test_a_keyboard_has_the_octaves_heard_and_the_keys_that_sound():
    page = Page(8)
    assert page.octaves() == (60, 2)
    page.add(note(0, 52, 1.0))
    assert page.octaves() == (48, 2)
    page.add(note(1, 85, 0.01))
    assert page.octaves() == (48, 4)
    page.add({"beat": 1, "parts": [[0, 1, "x"]]})  # a drum has no key
    assert page.keys(0.5) == {52}
    assert page.keys(1.1) == {85}  # a short one can be seen
    assert page.keys(3) == set()


def test_a_key_struck_again_goes_up_for_a_moment():
    def down(beat):
        return page.keys(beat, 0.12)

    page = Page(8)
    page.add(note(0, 60, 1.0))
    page.add(note(0, 60, 1.0))  # pan=(-1, 1): one stroke
    assert down(0.01) == {60}  # the first stroke: at once
    page.add(note(1, 60, 1.0))
    page.add(note(1, 64, 1.0))
    assert down(1.05) == {64} and down(1.13) == {60, 64}
    page.add(note(1.5, 60, 2.0))  # the last one still sounds
    assert down(1.55) == {64} and down(1.65) == {60, 64}
    page.add(note(1.6, 60, 1.0))  # faster than that: down most of the time
    assert down(1.63) == {64} and down(1.65) == {60, 64}
    page.add(note(6, 60, 1.0))  # long up already
    assert down(6.01) == {60}


def test_the_launcher_takes_no_visual_for_a_clip():
    assert parse_mark("# [punchcard p1]") is None and parse_mark("# [spectrum p1 16]") is None
    assert parse_mark("# [1 spectrum]").label == "spectrum"


def test_visuals_pause_while_the_sound_is_at_its_limit():
    from jamcoder.monitor import Relief
    from jamcoder.visuals import KINDS

    relief = Relief()
    relief.server({"avg_cpu": 60, "peak_cpu": 75}, 0)
    assert not relief.paused and relief.reason == ""
    relief.server({"avg_cpu": 60, "peak_cpu": 85}, 1)
    assert relief.paused == {"spectrum", "level", "scope"} and "SuperCollider" in relief.reason
    relief.system({"cpu": 90.0}, 1)  # one reading is no limit yet
    assert relief.paused == {"spectrum", "level", "scope"}
    relief.system({"cpu": 90.0}, 2)
    assert relief.paused == set(KINDS) and "computer" in relief.reason
    relief.system({"cpu": 50.0}, 3)
    relief.system({"cpu": None}, 4)
    relief.system({"cpu": 80.0}, 8)  # not calm: counts anew
    relief.system({"cpu": 50.0}, 9)
    relief.system({"cpu": 50.0}, 18)
    assert relief.paused == set(KINDS)
    relief.system({"cpu": 50.0}, 19)
    assert relief.paused == {"spectrum", "level", "scope"}


def test_a_pause_that_ended_too_early_lasts_longer_the_next_time():
    from jamcoder.monitor import Relief

    relief, now, pauses = Relief(), 0, []
    for _ in range(3):  # back with the spectra, the load is up again at once
        relief.server({"avg_cpu": 80, "peak_cpu": 85}, now)
        began = now
        while relief.paused:
            now += 1
            relief.server({"avg_cpu": 50, "peak_cpu": 60}, now)
        pauses.append(now - began)
    assert pauses == [11, 21, 41]
    now += 100  # held for a while: short again
    relief.server({"avg_cpu": 80, "peak_cpu": 85}, now)
    for second in range(1, 12):
        relief.server({"avg_cpu": 50, "peak_cpu": 60}, now + second)
    assert not relief.paused


def test_a_group_has_the_players_of_its_line():
    from jamcoder.visuals import members

    text = "drums = Group(d1, d2)\nall = Group(drums, b1, d1)\na = Group(b)\nb = Group(a)"
    found = members(text)
    assert found["drums"] == ("d1", "d2") and found["all"] == ("d1", "d2", "b1")
    assert found["a"] == ()  # a circle


def test_nested_groups_do_not_multiply():
    from jamcoder.visuals import members

    lines = [f"g{n} = Group(g{n + 1}, g{n + 1})" for n in range(60)]
    assert members("\n".join([*lines, "g60 = Group(d1)"]))["g0"] == ("d1",)


def test_a_number_that_is_none():
    assert views("# [punchcard p1 ²]")[0].span == visuals.SPAN


def test_a_strip_without_a_player_is_silent():
    from jamcoder.meter_scale import level_of

    assert level_of({"d1": [0.5, 0.2]}, [None]) == (0.0, 0.0)
