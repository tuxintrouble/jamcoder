import json

import pytest

from jamcoder import scenes, stage, theme
from jamcoder.library import load_settings, save_settings

CODE = """d1 >> play("x-o-")
#! private note
b1 >> bass([0, 3], dur=4)  #! do not show
text = "#! this is a string"
p1 >> pluck()"""


def test_private_lines_stay_private():
    lines = stage.public_lines(CODE, {"bass", "pluck"})
    assert [line.number for line in lines] == [1, 4, 5]
    assert lines[1].text == 'text = "#! this is a string"'
    assert [t.tag for t in lines[2].tokens] == ["player", "synth"]


def test_private_marker_inside_a_docstring_is_text():
    lines = stage.public_lines('"""\n#! still the string\n"""\n#! gone')
    assert [line.number for line in lines] == [1, 2, 3]


def test_window_follows_the_cursor():
    lines = stage.public_lines("\n".join(f"line {n}" for n in range(1, 21)))
    shown, current = stage.window(lines, 1, 5)
    assert [line.number for line in shown] == [1, 2, 3, 4, 5] and current == 0
    shown, current = stage.window(lines, 10, 5)
    assert [line.number for line in shown] == [8, 9, 10, 11, 12] and current == 2
    shown, current = stage.window(lines, 20, 5)
    assert [line.number for line in shown] == [16, 17, 18, 19, 20] and current == 4
    shown, current = stage.window(lines[:3], 2, 5)
    assert len(shown) == 3 and current == 1
    assert stage.window([], 1, 5) == ([], 0)


def test_window_cursor_on_a_private_line_marks_the_line_above():
    shown, current = stage.window(stage.public_lines(CODE), 3, 10)
    assert shown[current].number == 1


def test_visuals_rings_grow_fade_and_vanish():
    visuals = stage.Visuals()
    visuals.add([{"player": "d1", "n": 0}, {"player": "b1", "n": 4}, {"n": 1}], now=10.0)
    assert visuals.lanes == ["d1", "b1"]
    fresh = visuals.rings(10.0)
    assert [(r.x, r.colour) for r in fresh] == [(0.25, 0), (0.75, 1)]
    assert all(0.25 <= r.y <= 0.75 and r.fade == 0 for r in fresh)
    later = visuals.rings(10.3)
    assert later[0].size > fresh[0].size and abs(later[0].fade - 0.5) < 1e-6
    assert visuals.rings(10.7) == [] and not visuals.active
    assert visuals.lanes == ["d1", "b1"]  # a player keeps its lane


def test_visuals_keep_only_the_newest_notes():
    visuals = stage.Visuals(max_notes=3)
    visuals.add([{"player": "d1", "n": n} for n in range(10)], now=1.0)
    assert len(visuals.rings(1.0)) == 3


def test_builtin_themes_are_complete_and_readable():
    assert theme.names() == ["dark", "contrast", "light", "retro"]
    for name in theme.names():
        loaded = theme.load(name)
        assert set(loaded) == set(theme.DARK), name
        assert set(loaded["syntax"]) == set(theme.DARK["syntax"]), name
        assert loaded["bg"] != loaded["fg"] and len(loaded["visuals"]) >= 4


def test_user_theme_fills_gaps_and_a_broken_one_falls_back(tmp_path):
    (tmp_path / "mine.json").write_text(
        json.dumps({"bg": "#101010", "syntax": {"string": "#abcdef"}})
    )
    (tmp_path / "broken.json").write_text("{not json")
    assert theme.names(tmp_path) == ["dark", "contrast", "light", "retro", "broken", "mine"]
    mine = theme.load("mine", tmp_path)
    assert mine["bg"] == "#101010" and mine["fg"] == theme.DARK["fg"]
    assert mine["syntax"]["string"] == "#abcdef"
    assert mine["syntax"]["comment"] == theme.DARK["syntax"]["comment"]
    assert theme.load("broken", tmp_path) == theme.merged({})
    assert theme.load("no such theme", tmp_path)["bg"] == theme.DARK["bg"]


def test_blend():
    assert theme.blend("#000000", "#ffffff", 0) == "#000000"
    assert theme.blend("#000000", "#ffffff", 1) == "#ffffff"
    assert theme.blend("#102030", "#304050", 0.5) == "#203040"
    assert theme.blend("#102030", "#304050", 7) == "#304050"


def test_settings_round_trip(tmp_path):
    assert load_settings(tmp_path / "cfg") == {}
    save_settings(tmp_path / "cfg", {"theme": "retro"})
    assert load_settings(tmp_path / "cfg") == {"theme": "retro"}
    (tmp_path / "cfg" / "settings.json").write_text("[1, 2]")
    assert load_settings(tmp_path / "cfg") == {}


def test_scenes_are_never_overwritten(tmp_path):
    first = scenes.save_scene(tmp_path, "my_set.py", "a", now=0)
    second = scenes.save_scene(tmp_path, "my_set.py", "b", now=0)
    third = scenes.save_scene(tmp_path, "un/titled 1", "c", now=3600)
    assert first.path != second.path and second.path.read_text() == "b"
    (tmp_path / "notes.txt").write_text("not a scene")
    found = scenes.list_scenes(tmp_path)
    assert [s.path for s in found] == [third.path, second.path, first.path]
    assert found[0].name == "un_titled 1" and found[1].name == "my_set.py"
    assert found[0].label.startswith("un_titled 1   ") and found[0].label[-12] == "-"
    assert scenes.list_scenes(tmp_path / "missing") == []


def test_a_scene_gets_a_name_and_goes(tmp_path):
    first = scenes.save_scene(tmp_path, "untitled 1", "a", now=0)
    second = scenes.save_scene(tmp_path, "untitled 1", "b", now=0)
    named = scenes.rename_scene(first, "intro / quiet")
    assert named.name == "intro _ quiet" and named.stamp == first.stamp
    assert named.path.read_text() == "a" and not first.path.exists()
    assert scenes.rename_scene(named, "  ") == named  # no name: as it was
    other = scenes.rename_scene(second, "intro _ quiet")  # the same name at the same time
    assert other.path != named.path and other.path.read_text() == "b"
    assert [s.name for s in scenes.list_scenes(tmp_path)] == ["intro _ quiet"] * 2
    scenes.delete_scene(named)
    scenes.delete_scene(named)  # gone already: fine
    assert [s.path for s in scenes.list_scenes(tmp_path)] == [other.path]


def test_block_key():
    assert scenes.block_key("d1 >> play('x')") == "d1"
    assert scenes.block_key("# drums\n\n  Clock.bpm = 120") == "Clock"
    assert scenes.block_key("[1, 2]") == "[1, 2]"
    assert scenes.block_key("# only a comment") == ""


def test_history_steps_through_executed_versions():
    history = scenes.History()
    a, b, c = "d1 >> play('x')", "d1 >> play('xo')", "d1 >> play('xo-')"
    assert history.step(a, -1) is None  # nothing executed yet
    history.add(a)
    history.add(b)
    history.add("b1 >> bass()")
    assert history.step(b, -1) == a and history.step(a, -1) is None
    assert history.step(a, 1) == b and history.step(b, 1) is None
    assert history.step(c, -1) == b  # c is an unexecuted draft
    assert history.step(b, 1) == c and history.step(a, 1) == b
    history.add(a)  # run the old one again: it is the newest now, the draft is gone
    assert history.versions["d1"] == [b, a] and history.step(a, 1) is None


def test_history_limit():
    history = scenes.History(limit=3)
    for n in range(6):
        history.add(f"d1 >> play('{n}')")
    assert history.versions["d1"] == [f"d1 >> play('{n}')" for n in (3, 4, 5)]


def test_look_from_settings_falls_back_on_bad_values():
    assert stage.look_from(None) == stage.Look()
    look = stage.look_from(
        {
            "text": "cycle",
            "text_colour": "#33ff66",
            "cycle_seconds": "4",
            "visuals": "mono",
            "image": "/tmp/x.png",
            "opacity": 55,
            "notes": False,
            "clock": 0,
        }
    )
    assert look == stage.Look("cycle", "#33ff66", 4.0, "mono", "/tmp/x.png", 55, False, False)
    assert stage.look_from(look.as_dict()) == look
    assert stage.look_from({"note_colour": "#804000"}).note_colour == "#804000"
    assert stage.look_from({"note_colour": "orange"}).note_colour == ""
    odd = stage.look_from(
        {"text": "rainbow", "text_colour": "red", "cycle_seconds": "x", "visuals": 3, "opacity": 5}
    )
    assert odd == stage.Look(opacity=20)
    assert stage.look_from({"opacity": 500, "cycle_seconds": 0}).opacity == 100
    assert stage.look_from({"cycle_seconds": 0}).cycle_seconds == 1


def test_text_colour_modes():
    assert stage.text_colour(stage.Look(), "#eeeeee", 3.0) is None  # syntax colours
    assert stage.text_colour(stage.Look(text="mono"), "#eeeeee", 3.0) == "#eeeeee"
    mono = stage.Look(text="mono", text_colour="#33ff66")
    assert stage.text_colour(mono, "#eeeeee", 3.0) == "#33ff66"
    cycle = stage.Look(text="cycle", cycle_seconds=12)
    first, later = (
        stage.text_colour(cycle, "#eeeeee", 0.0),
        stage.text_colour(cycle, "#eeeeee", 4.0),
    )
    assert first != later and stage.text_colour(cycle, "#eeeeee", 12.0) == first
    assert stage.cycle_colour(0, 12) == "#ff7373"  # bright, never dark


def test_image_scale_covers_the_window():
    assert stage.image_scale((1280, 720), (1280, 720)) == (1, 1)
    assert stage.image_scale((640, 360), (1280, 720)) == (2, 1)
    assert stage.image_scale((2560, 1440), (1280, 720)) == (1, 2)
    zoom, sub = stage.image_scale((1000, 1000), (1280, 720))
    assert 1.28 <= zoom / sub < 1.4  # the nearest fraction that still covers
    assert stage.image_scale((10, 10), (1920, 1080)) == (8, 1)  # as large as it gets
    assert stage.image_scale((0, 10), (100, 100)) == (1, 1)


def test_look_font_and_size():
    look = stage.look_from({"font": " Hack ", "font_size": "48"})
    assert (look.font, look.font_size) == ("Hack", 48)
    assert stage.look_from({"font_size": "big"}).font_size == 0
    assert stage.look_from({"font_size": 9999}).font_size == 400
    assert stage.look_from(look.as_dict()) == look


def test_look_image_dim():
    assert stage.Look().image_dim == 0
    assert stage.look_from({"image_dim": 60}).image_dim == 60
    assert stage.look_from({"image_dim": 500}).image_dim == 95
    assert stage.look_from({"image_dim": "x"}).image_dim == 0
    assert [stage.dim_stipple(d) for d in (0, 10, 30, 50, 90)] == [
        "",
        "gray12",
        "gray25",
        "gray50",
        "gray75",
    ]


def test_bad_theme_colours_fall_back_and_are_named(tmp_path):
    (tmp_path / "mine.json").write_text(
        '{"fg": "white", "bg": "#FFF", "knob": "#12345",'
        ' "syntax": {"string": 7, "number": "#abcdef"},'
        ' "visuals": ["red"], "image": 3}'
    )
    rejected = []
    mine = theme.load("mine", tmp_path, rejected)
    assert mine["fg"] == theme.DARK["fg"] and mine["knob"] == theme.DARK["knob"]
    assert mine["bg"] == "#ffffff"  # the short form is fine
    assert mine["syntax"]["string"] == theme.DARK["syntax"]["string"]
    assert mine["syntax"]["number"] == "#abcdef"
    assert mine["visuals"] == theme.DARK["visuals"] and mine["image"] == ""
    assert rejected == ["fg", "knob", "syntax.string", "visuals"]
    theme.blend(mine["bg"], mine["fg"], 0.5)  # what the widgets do with them
    assert theme.colour("#Abc") == "#aabbcc" and theme.colour("blue") is None


def test_unreadable_theme_file_is_named(tmp_path):
    (tmp_path / "typo.json").write_text('{"fg": "#ffffff",}')
    rejected = []
    assert theme.load("typo", tmp_path, rejected) == theme.merged({})
    assert rejected == ["typo.json"]
    rejected = []
    theme.load("nothing", tmp_path, rejected)  # no such file: nothing to say
    assert rejected == []


def test_visuals_give_lanes_of_silent_players_back():
    visuals = stage.Visuals()
    visuals.add([{"player": "d1"}, {"player": "b1"}], now=0.0)
    visuals.add([{"player": "b1"}], now=20.0)
    visuals.rings(31.0)
    assert visuals.lanes == ["b1"]  # d1 was silent for 30 s
    visuals.add([{"player": "d1"}], now=32.0)
    assert visuals.lanes == ["b1", "d1"]


def test_note_band_bars_run_through_with_length_and_pitch():
    band = stage.NoteBand(seconds=4.0)
    band.add([{"player": "p1", "pitch": [60.0], "sec": 1.0}], now=0.0)
    band.add([{"player": "p1", "pitch": [72.0, 76.0], "sec": 0.4}], now=1.0)
    band.add([{"player": "d1", "sec": 0.1}, {"player": "h1"}], now=1.0)  # no pitch
    bars = band.bars(2.0, "flow left")
    first = bars[0]  # started 2 s ago, sounds 1 s: from 1/2 to 3/4 of the way
    gap = stage.BAND_GAP
    assert (first.x0, first.player) == (0.5, "p1") and first.x1 == pytest.approx(0.75 - gap)
    low = first.y0
    chord = [b for b in bars[1:3]]
    assert {b.x0 for b in chord} == {0.75} and all(b.y0 < low for b in chord)  # higher
    assert chord[0].y0 > chord[1].y0  # 76 above 72
    drums = [b for b in bars if b.player in ("d1", "h1")]
    assert all(b.y0 > 1 - stage.BAND_UNPITCHED for b in drums)  # their strip at the bottom
    assert drums[0].y0 != drums[1].y0  # each its own row
    short = stage.BAND_DEFAULT_SEC / 4  # no length given; short ones keep 40 %
    assert drums[1].x1 - drums[1].x0 == pytest.approx(max(short - gap, short * 0.4))

    up = band.bars(2.0, "flow up")[0]
    assert up.y0 == 0.5 and up.y1 == pytest.approx(0.75 - gap)
    assert up.x0 == pytest.approx(1 - low)  # low left
    down = band.bars(2.0, "flow down")[0]
    assert down.y0 == 0.5 and down.y1 == pytest.approx(0.25 + gap)
    entering = stage.NoteBand(seconds=4.0)
    entering.add([{"player": "p1", "pitch": [60], "sec": 2.0}], now=0.0)
    bar = entering.bars(1.0)[0]  # its end is still outside: the canvas cuts it
    assert bar.x0 == 0.75 and bar.x1 == pytest.approx(1.25 - gap)
    assert entering.bars(1.0, seconds=2.0)[0].x0 == 0.5  # faster: further in
    assert band.bars(7.0) == []  # all out of the picture


def test_note_band_figure_is_kept_in_the_look():
    assert stage.look_from({"figure": "flow up"}).figure == "flow up"
    assert stage.look_from({"figure": "spiral"}).figure == "spectrum"
    look = stage.look_from(
        {"band_seconds": 99, "band_colour": "#AbCdEf", "band_glow": -3, "band_opacity": 50}
    )
    assert (look.band_seconds, look.band_colour, look.band_glow, look.band_opacity) == (
        30,
        "#AbCdEf",
        0,
        50,
    )
    assert stage.look_from({"band_colour": "red"}).band_colour == ""


def test_layouts_are_nested_lists():
    assert stage.parse_layout("[[code, log], osc]") == (("code", "log"), "osc")
    assert stage.parse_layout("code") == ("code",)
    assert stage.parse_layout("[code, bogus]") == ("code", "empty")
    assert stage.parse_layout("[code, ") is None
    assert stage.format_layout((("code", "log"), "osc")) == "[[code, log], osc]"
    assert stage.leaves((("code", "log"), ("osc", "image"))) == ["code", "log", "osc", "image"]
    shape = stage.LAYOUT_PRESETS["two left, one right"]
    assert stage.with_kinds(shape, ["code", "log", "osc"]) == (("code", "log"), "osc")


def test_layout_boxes_side_by_side_then_stacked():
    one = stage.layout_boxes(("code",), 1000, 600)
    gap = one[0][1][0]
    assert one == [("code", (gap, gap, 1000 - 2 * gap, 600 - 2 * gap))]
    (_, left), (_, right) = stage.layout_boxes(("code", "log"), 1000, 600)
    assert left[0] < right[0] and left[1] == right[1] and left[3] == right[3]  # side by side
    (_, top), (_, bottom) = stage.layout_boxes((("code", "log"),), 1000, 600)
    assert top[0] == bottom[0] and top[1] < bottom[1] and top[2] == bottom[2]  # stacked
    boxes = dict(stage.layout_boxes((("code", "log"), "osc"), 1000, 600))
    assert boxes["code"][0] == boxes["log"][0] < boxes["osc"][0]  # two left, one right
    assert boxes["osc"][3] > boxes["code"][3]  # the right one is full height
    assert boxes["osc"][0] + boxes["osc"][2] == 1000 - gap  # no rounding gap at the edge


def test_arrangement_leaves_empty_areas_out():
    look = stage.look_from({"panels": ["empty", "code"]})  # one panel, on the right
    areas = stage.arrangement(look, [], 1000, 600)
    assert [a.kind for a in areas] == ["code"] and areas[0].box[0] > 400
    none = stage.look_from({"panels": [["image", "osc"], "log"]})
    assert [a.kind for a in stage.arrangement(none, [], 1000, 600)][0] == "code"  # always code
    two = stage.arrangement(look, [1, 2], 1000, 600)
    assert [(a.kind, a.owner) for a in two] == [("code", 1), ("code", 2)]
    logged = stage.look_from({"panels": ["code", "log"]})
    three = stage.arrangement(logged, [1, 2, 3], 1000, 600)
    assert [(a.kind, a.owner) for a in three][-1] == ("log", None)
    assert len(stage.arrangement(logged, list(range(6)), 1000, 600)) == 4  # four at most


def test_layouts_of_earlier_versions_and_odd_settings():
    assert stage.look_from({"layout": "halves", "areas": ["log", "code"]}).panels == ("log", "code")
    quarters = stage.look_from({"layout": "quarters", "areas": ["code", "osc"]}).panels
    assert quarters == (("code", "osc"), ("empty", "empty"))
    assert stage.look_from({"log": "bottom"}).panels == ("code", "log")
    assert stage.look_from({"panels": "nonsense"}).panels == ("empty",)  # then code goes there
    assert stage.look_from({"panels": "osc"}).panels == ("osc",)
    look = stage.look_from({"panels": [["code", "log"]], "panel_opacity": 140, "panel_blur": 12})
    assert look.panels == (("code", "log"),) and look.panel_opacity == 100
    assert stage.look_from(look.as_dict()).panels == (("code", "log"),)
    assert look.panel_style == "smooth"
    assert stage.look_from({"panel_style": "dots"}).panel_style == "dots"
    assert stage.look_from({"panel_style": "holes"}).panel_style == "smooth"


def test_log_tail_keeps_the_newest_lines_cut_to_width():
    text = "one\n\ntwo\nthree is long\n"
    assert stage.log_tail(text, 2, 20) == ["two", "three is long"]
    assert stage.log_tail(text, 5, 6) == ["one", "two", "three…"]
    assert stage.log_tail(text, 0, 10) == []


def test_views_one_pane_while_everyone_fits_else_one_each():
    lines = stage.public_lines("\n".join(f"p{n} >> pluck([{n}])" for n in range(1, 101)))
    shown, current, panes = stage.views(lines, [("me", 10), ("ada", 15)], 14)
    assert len(panes) == 1 and len(shown) == 14 and shown[current].number == 10
    assert set(panes[0].owners) == {"me", "ada"}
    shown, current, panes = stage.views(lines, [("me", 10), ("ada", 80), ("bo", 82)], 14)
    assert [p.owners for p in panes] == [("me",), ("ada", "bo")]  # Ada and Bo are close
    assert [p.count for p in panes] == [7, 7] and len(shown) == 14
    first, second = shown[: panes[0].count], shown[panes[1].first :]
    assert any(line.number == 10 for line in first) and shown[current].number == 10
    assert {80, 82} <= {line.number for line in second}
    numbers = [line.number for line in shown]
    assert len(numbers) == len(set(numbers))  # every line once
    many = [(f"u{n}", n * 20) for n in range(6)]  # six people far apart: four panes at most
    assert len(stage.views(lines, many, 16)[2]) == stage.MAX_PANES
    short = lines[:8]  # the whole file fits: one pane, however far apart
    assert len(stage.views(short, [("me", 1), ("ada", 8)], 14)[2]) == 1
    assert stage.views(lines, [], 5)[0][0].number == 1


def test_sound_jumps_up_sinks_slowly_and_goes():
    assert stage.loudness(1.0) == 1.0 and stage.loudness(0.0) == 0.0
    assert abs(stage.loudness(0.001) - 0.0) < 1e-9 and 0.4 < stage.loudness(0.03) < 0.6
    sound = stage.Sound()
    assert not sound.step(0.0)  # nothing heard yet
    frame = {"level": [0.5, 0.1], "bands": [0.1] * 16, "wave": [0.01 * i for i in range(64)]}
    sound.add(frame, 0.0)
    assert sound.step(0.0)
    full = sound.bands[0]
    assert full > 0.6 and len(sound.bands) == 16 and sound.level[0] > sound.level[1]
    assert max(sound.wave) == 1.0  # the waveform fills the height
    sound.add({**frame, "bands": [0.0] * 16}, 0.1)  # quiet now: it sinks, not drops
    sound.step(0.1)
    assert 0 < sound.bands[0] < full
    sound.add({"level": [0, 0], "bands": [0] * 16, "wave": [0.001] * 64}, 0.2)
    sound.step(0.2)
    assert max(sound.wave) < 0.05  # noise stays small
    assert not sound.step(3.0)  # no frames for a while: gone
    sound.add({"bands": "nonsense"}, 3.0)  # a broken frame changes nothing


def test_a_code_area_follows_the_editor_scroll():
    lines = stage.public_lines("\n".join(f"x{i}" for i in range(1, 41)))
    shown, row = stage.scrolled(lines, 11, 30, None, 5)  # no cursor: from the top line
    assert [line.number for line in shown] == [11, 12, 13, 14, 15] and row == -1
    shown, row = stage.scrolled(lines, 11, 30, 13, 5)
    assert shown[0].number == 11 and row == 2
    shown, row = stage.scrolled(lines, 11, 30, 25, 5)  # the cursor stays in view
    assert [line.number for line in shown] == [21, 22, 23, 24, 25] and row == 4
    shown, row = stage.scrolled(lines, 11, 30, 3, 5)  # cursor scrolled away
    assert shown[0].number == 11 and row == -1
    shown, row = stage.scrolled(lines, 38, 40, None, 5)  # near the end: still full
    assert [line.number for line in shown] == [36, 37, 38, 39, 40]
    private = stage.public_lines("a\n#! secret\nb\nc")
    shown, row = stage.scrolled(private, 2, 4, 2, 5)  # a hidden line on top
    assert [line.number for line in shown] == [1, 3, 4] and row == 0


def test_tab_names_per_code_area_are_kept():
    look = stage.look_from({"code_tabs": ["", "news.md", 3, ""]})
    assert look.code_tabs == ("", "news.md")
    assert stage.look_from({"code_tabs": "x"}).code_tabs == ()
    assert stage.look_from(look.as_dict()).code_tabs == ("", "news.md")
