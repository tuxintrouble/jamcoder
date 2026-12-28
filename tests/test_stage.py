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


def test_builtin_themes_are_complete_and_readable():
    assert theme.names() == ["dark", "contrast", "light"]
    for name in theme.names():
        loaded = theme.load(name)
        assert set(loaded) == set(theme.DARK), name
        assert set(loaded["syntax"]) == set(theme.DARK["syntax"]), name
        assert loaded["bg"] != loaded["fg"] and "visuals" not in loaded


def test_user_theme_fills_gaps_and_a_broken_one_falls_back(tmp_path):
    (tmp_path / "mine.json").write_text(
        json.dumps({"bg": "#101010", "syntax": {"string": "#abcdef"}})
    )
    (tmp_path / "broken.json").write_text("{not json")
    assert theme.names(tmp_path) == ["dark", "contrast", "light", "broken", "mine"]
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
    save_settings(tmp_path / "cfg", {"theme": "light"})
    assert load_settings(tmp_path / "cfg") == {"theme": "light"}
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
    assert look == stage.Look(
        "cycle", "#33ff66", 4.0, "/tmp/x.png", 55, False, False
    )  # visuals: gone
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
    assert "visuals" not in mine and mine["image"] == ""  # an old theme's visuals: ignored
    assert rejected == ["fg", "knob", "syntax.string"]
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


def test_our_paper_is_the_default_picture_on_dark_themes_only():
    first = "/a/wallpaper_pressed.jpg"
    assert stage.background_picture("", "#1e1f24", "/a") == (first, True)
    assert stage.background_picture("", "#fafafa", "/a") == ("", False)  # light theme
    assert stage.background_picture(stage.NO_IMAGE, "#000000", "/a") == ("", False)
    assert stage.background_picture("/b/me.png", "#000000", "/a") == ("/b/me.png", False)


def test_one_of_our_papers_by_name_on_any_theme():
    neon = stage.background_picture("jamcoder:neon", "#fafafa", "/a")
    assert neon == ("/a/wallpaper_neon.jpg", False)
    edge = stage.background_picture("jamcoder:edge", "#000000", "/a")
    assert edge == ("/a/wallpaper_edge.jpg", True)
    unknown = stage.background_picture("jamcoder:gone", "#000000", "/a")
    assert unknown == ("/a/wallpaper_pressed.jpg", True)


def test_the_logo_goes_into_its_corner_under_the_panels():
    Image = pytest.importorskip("PIL.Image")  # the optional "images" extra

    from jamcoder import floating

    picture = Image.new("RGB", (400, 300), (40, 40, 40))
    logo = Image.new("RGBA", (200, 100), (255, 0, 0, 255))
    red = (255, 0, 0)
    margin = round(450 * floating.LOGO_MARGIN)
    look = stage.Look(panel_opacity=100, image_dim=0)
    assert look.logo == "top right"
    out = floating.compose(picture, (800, 450), [(300, 200, 200, 100)], look, "#0000ff", "#000000",
                           logo=logo)  # fmt: skip
    assert out.getpixel((800 - margin - 2, margin + 2)) == red
    assert out.getpixel((800 - margin + 2, margin - 2)) != red
    assert out.getpixel((margin + 2, margin + 2)) != red
    assert out.getpixel((400, 250)) == (0, 0, 255)  # the panel
    for corner, (x, y) in {"top left": (margin + 2, margin + 2),
                           "bottom left": (margin + 2, 450 - margin - 2)}.items():  # fmt: skip
        look = stage.Look(logo=corner, panel_opacity=0)
        assert floating.compose(picture, (800, 450), [], look, "#000000", "#000000",
                                logo=logo).getpixel((x, y)) == red  # fmt: skip
    plain = floating.compose(picture, (800, 450), [], stage.Look(logo="none"), "#0", "#000000",
                             logo=logo)  # fmt: skip
    assert red not in {plain.getpixel((800 - margin - 2, margin + 2))}
    assert stage.look_from({"logo": "middle"}).logo == "top right"


def test_the_wallpaper_files_are_there():
    from jamcoder import icon

    for name in stage.WALLPAPERS:
        assert (icon.ASSETS / stage.wallpaper_file(name)).is_file()
    assert (icon.ASSETS / "wallpaper_logo.png").is_file()


def test_slides_change_every_few_bars_and_start_again(tmp_path):
    for name in ("b.jpg", "a.png", "notes.txt"):
        (tmp_path / name).write_text("")
    assert [p.rsplit("/", 1)[1] for p in stage.slide_files(str(tmp_path))] == ["a.png", "b.jpg"]
    assert stage.slide_files(str(tmp_path / "gone")) == []
    assert [stage.slide_index(bar, 3, 4) for bar in (1, 4, 5, 9, 13)] == [0, 0, 1, 2, 0]
    assert stage.slide_bar({"bar": 7}, 100.0) == 7
    assert stage.slide_bar({}, 5.0) == 3  # no clock: a bar every 2 s
    assert stage.fade_seconds(1, 120) == 0.5 and stage.fade_seconds(2, None) == 1.0
    look = stage.look_from({"slide_bars": 0, "slide_fade": 99})
    assert look.slide_bars == 1 and look.slide_fade == 16
    assert stage.background_picture("slides:/x", "#000000", "/a") == ("", False)


def test_the_first_column_and_row_take_their_share():
    even = dict(stage.layout_boxes(("code", "log"), 1000, 600))
    third = dict(stage.layout_boxes(("code", "log"), 1000, 600, across=33))
    assert abs(even["code"][2] - even["log"][2]) <= 1  # 50:50 as before
    inner = 1000 - 3 * 18  # margins and the gap (3 % of 600)
    assert abs(third["code"][2] - inner * 0.33) <= 1 and abs(third["log"][2] - inner * 0.67) <= 1
    assert third["log"][0] + third["log"][2] == even["log"][0] + even["log"][2]  # same right edge
    rows = stage.layout_boxes(("code", ("log", "osc")), 1000, 600, across=60, down=25)
    log, osc = rows[1][1], rows[2][1]
    assert log[3] < osc[3] / 2 and log[0] == osc[0]  # stacked one level down: the rows
    three = [b[2] for _, b in stage.layout_boxes(("a", "b", "c"), 1000, 600, across=50)]
    assert abs(three[0] - 2 * three[1]) <= 2 and abs(three[1] - three[2]) <= 1  # the rest even
    assert stage.shares(3, 0) == [1 / 3] * 3


def test_split_shares_are_kept_within_bounds():
    assert stage.look_from({"split_across": 33, "split_down": "70"}).split_down == 70
    assert stage.look_from({"split_across": 5}).split_across == 10
    assert stage.look_from({"split_across": 99}).split_across == 90
    assert stage.look_from({"split_across": "x"}).split_across == 0
    look = stage.look_from({"split_across": 33})
    assert stage.look_from(look.as_dict()) == look


def test_the_projection_follows_a_launch_or_a_control_until_the_editor_moves():
    from jamcoder.stage import Focus, Look, focus_line

    tab, other, editor = object(), object(), (1, 12, (1, 30))
    look = Look()  # launches yes, controls no
    launched = Focus(tab, 40, "launch", editor)
    assert focus_line(look, launched, tab, editor) == 40
    assert focus_line(look, launched, tab, (1, 13, (1, 30))) is None  # the cursor moved
    assert focus_line(look, launched, tab, (1, 12, (5, 34))) is None  # scrolled
    assert focus_line(look, launched, other, editor) is None  # another tab's code
    moved = Focus(tab, 7, "controls", editor)
    assert focus_line(look, moved, tab, editor) is None
    assert focus_line(Look(follow_controls=True), moved, tab, editor) == 7
    assert focus_line(Look(follow_launch=False), launched, tab, editor) is None
    assert focus_line(look, None, tab, editor) is None


def test_cued_lines_are_the_cued_players_lines():
    from jamcoder.language import PlayerLine

    players = [PlayerLine("d1", 1, 2, 0, 2), PlayerLine("p1", 4, 4, 0, 2)]
    assert stage.cued_lines(players, {"d1"}) == {1, 2}
    assert stage.cued_lines(players, set()) == frozenset()


def test_look_theme_is_a_name_or_the_editors():
    assert stage.look_from({}).theme == ""
    assert stage.look_from({"theme": " light "}).theme == "light"
    assert stage.look_from({"theme": None}).theme == ""


def test_a_long_line_folds_after_a_blank_or_comma():
    def measure(text):
        return len(text) * 10

    line = "p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, room=0.5)"
    pieces = stage.fold(line, measure, 200, 20)
    assert "".join(line[a:b] for a, b in pieces) == line  # nothing lost
    assert all(measure(line[a:b].rstrip()) <= 200 - (20 if i else 0)
               for i, (a, b) in enumerate(pieces))  # fmt: skip
    assert line[pieces[0][0] : pieces[0][1]] == "p1 >> pluck([0, 2, "
    assert stage.fold("short", measure, 200, 20) == [(0, 5)]
    assert stage.fold("x" * 45, measure, 200, 20) == [(0, 20), (20, 38), (38, 45)]
    assert stage.look_from({"long_lines": "fold"}).long_lines == "fold"
