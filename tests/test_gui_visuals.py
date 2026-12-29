"""Punchcards and spectra at the player lines of the editor."""

import struct
import wave

import pytest
from gui_helpers import pump, until

from jamcoder import learn

pytestmark = pytest.mark.gui

SET = 'd1 >> play("x-o-")\n\nb1 >> bass([0, 2], dur=1)\n\np1 >> pluck(PRand(8))\n\nlast = 1'


def show(app, place, kind="punchcard", move="line"):
    """`place` "off", "comments", "below" or "behind"."""
    app.visuals.set(place != "off")
    if place != "off":
        app.visuals_at.set(place)
    app.visuals_show.set(kind)
    app.visuals_move.set(move)
    app.visuals_changed()
    pump(app)
    return app.tab.cards


def measured(app):
    """Whose spectrum the backend was asked for."""
    return app.backend.pictures_wanted.get("spectrum")


def test_cards_show_what_was_sent(app):
    tab = app.tab
    tab.set_text(SET)
    tab.lint_now()
    assert tab.cards.pictures == []  # no comment asks for one
    before = tab.text.dlineinfo("7.0")[1]
    cards = show(app, "below")
    assert [p.name for p in cards.pictures] == ["d1", "b1", "p1"]
    assert all(p.canvas.winfo_ismapped() for p in cards.pictures)
    assert tab.text.dlineinfo("7.0")[1] > before and tab.get_text() == SET
    texts = [tab.gutter.itemcget(i, "text") for i in tab.gutter.find_all()
             if tab.gutter.type(i) == "text"]  # fmt: skip
    assert {"1", "3", "5", "7"} <= set(texts)  # every line keeps its number

    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)
    bass = cards.pictures[1]
    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 1, 48], [0, 1, 52]]}])
    assert len(bass.items) == 2 and cards.job is not None
    until(app, lambda: bass.canvas.coords(bass.head)[0] > 4.2 * bass.look[1])

    tab.text.insert("3.14", "4, ")  # edited, not run: what sounds stays
    tab.lint_now()
    pump(app)
    assert cards.pictures[1] is bass and bass.page.marks
    show(app, "off")
    assert cards.pictures == [] and tab.text.dlineinfo("7.0")[1] == before


def test_the_same_line_twice_has_two_cards(app):
    tab = app.tab
    tab.set_text('d1 >> play("x")\n\nd1 >> play("x")')
    cards = show(app, "behind")
    for _ in range(2):
        tab.lint_now()
        pump(app)
        assert len(cards.pictures) == 2
        assert all(p.canvas.winfo_ismapped() for p in cards.pictures)


def test_a_loop_shows_its_file_before_and_while_it_plays(app, tmp_path):
    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"".join(struct.pack("<h", (k % 40) * 400) for k in range(16000)))
    tab = app.tab
    tab.set_text(f'l1 >> loop("{path}", dur=4)')
    cards = show(app, "below")
    loop = cards.pictures[0]
    until(app, lambda: loop.sound is not None and loop.preview)
    assert "polygon" in [loop.canvas.type(i) for i in loop.canvas.find_all()]
    tab.show_notes([{"player": "l1", "n": 0, "beat": 8, "file": str(path),
                     "parts": [[0, 4, [0, 1]]]}])  # fmt: skip
    until(app, lambda: loop.sound is not None)
    assert not loop.preview and len(loop.items) == 1


def test_a_spectrogram_is_drawn_at_the_playhead(app):
    tab = app.tab
    tab.set_text(SET)
    cards = show(app, "below", "spectrum")
    until(app, lambda: measured(app) == {p.name for p in cards.pictures})
    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)
    tab.show_notes([{"player": "b1", "n": 0, "beat": 8, "parts": [[0, 1, 48]]}])
    bass = cards.pictures[1]
    app._dispatch("spectrum", {"spectra": {"b1": [100] + [0] * 23, "x9": [50] * 24}})
    height = bass.image.height()
    assert bass.image.transparency_get(bass.last_x, 0) is False
    low, high = (bass.image.get(bass.last_x, y) for y in (height - 1, 0))
    assert sum(low) != sum(high)  # the lowest band at the bottom
    show(app, "off")
    until(app, lambda: not measured(app))


def test_a_fixed_line_lets_the_notes_run_up_to_it(app):
    tab = app.tab
    tab.set_text(SET)
    cards = show(app, "below", move="notes")
    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)
    item = {"player": "b1", "n": 0, "beat": 16, "parts": [[0, 1, 48]]}
    app._dispatch("notes", {"items": [item], "latency": 0.25})
    bass = cards.pictures[1]
    until(app, lambda: bass.offset != 0)
    (mark,) = bass.items.values()
    line = bass.canvas.coords(bass.head)[0]
    first = bass.canvas.coords(mark[0])[0]
    assert first > line  # sent, not heard yet
    until(app, lambda: bass.canvas.coords(mark[0])[0] < line - 10)
    assert bass.canvas.coords(bass.head)[0] == line and len(bass.page.marks) == 1

    show(app, "below", "spectrum", "notes")
    bass = cards.pictures[1]
    for _ in range(3):
        app._dispatch("spectrum", {"spectra": {"b1": [80] * 24}})
        pump(app, 0.1)
    width = bass.image.width()
    new, old = (bass.canvas.coords(tag)[0] for tag in ("new", "old"))
    assert abs(new - old - width) < 1 and new <= width


VIEWS = """# [punchcard spectrum b1 16]

b1 >> bass([0, 2])  # [1 low]

b1 >> bass([4, 5])  # [2 high]

d1 >> play("x-")  # [punchcard]"""


def test_a_comment_places_one_strip_for_all_lines_of_a_player(app):
    tab = app.tab
    tab.set_text(VIEWS)
    cards = show(app, "comments")
    found = [(p.name, p.kind, p.span, p.want.at) for p in cards.pictures]
    assert found == [
        ("b1", "punchcard", 16, 1),
        ("b1", "spectrum", 16, 1),
        ("d1", "punchcard", 8, 7),
    ]
    notes, spectrum = cards.pictures[:2]
    assert spectrum.canvas.winfo_y() >= notes.canvas.winfo_y() + notes.canvas.winfo_height()
    assert tab.text.dlineinfo("2.0")[1] >= spectrum.canvas.winfo_y() + spectrum.look[0]
    assert notes.canvas.winfo_width() == 2 * cards.pictures[2].canvas.winfo_width()
    tab.set_players({"b1": {"name": "b1"}}, {})
    for line, beat in ((3, 4), (5, 5)):  # whichever line plays
        tab.note_started(line, line)
        tab.show_notes([{"player": "b1", "n": 0, "beat": beat, "parts": [[0, 1, 48]]}])
    assert len(notes.page.marks) == 2

    tab.text.insert("1.0", "\n")  # it moves with its comment, and keeps what it shows
    tab.lint_now()
    assert cards.pictures[0] is notes and notes.want.at == 2
    show(app, "below")  # besides: the players no comment names
    assert [p.name for p in cards.pictures] == ["b1", "b1", "d1"]


def test_a_punchcard_writes_the_names_where_there_is_room(app):
    tab = app.tab
    tab.set_text("# [punchcard names b1]\n# [punchcard b1]\nb1 >> bass([0, 2])")
    named, plain = show(app, "comments").pictures
    assert named.look[0] > 2 * plain.look[0]
    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)

    def names():
        items = [i for i in named.canvas.find_all() if named.canvas.type(i) == "text"]
        return [named.canvas.itemcget(i, "text") for i in items]

    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 1, 48], [0, 1, 55]]}])
    assert names() == ["C", "G"]
    tab.show_notes([{"player": "b1", "n": 1, "beat": 4.05, "parts": [[0, 1, 48]]}])
    assert names() == ["C", "G"] and len(named.items) == 3  # no room: only its bar
    tab.show_notes([{"player": "b1", "n": 2, "beat": 6, "parts": [[0, 1, 51]]}])
    assert names() == ["C", "G", "D#"]
    for item in (i for i in named.canvas.find_all() if named.canvas.type(i) == "text"):
        box = named.canvas.bbox(item)
        assert box[1] > -4 and box[3] <= named.look[0] + 2
    assert not [i for i in plain.canvas.find_all() if plain.canvas.type(i) == "text"]
    named.page.drop(12.02)  # the next round writes over it
    tab.show_notes([{"player": "b1", "n": 3, "beat": 12, "parts": [[0, 1, 48]]}])
    assert names().count("C") >= 1


def test_a_keyboard_presses_the_keys_that_sound(app):
    tab = app.tab
    tab.set_text("drums = Group(b1, p1)\n# [keyboard b1]\n# [keyboard drums 4]\nb1 >> bass([0, 2])")
    cards = show(app, "comments")
    assert [(p.name, p.kind) for p in cards.pictures] == [
        ("b1", "keyboard"), ("b1", "keyboard"), ("p1", "keyboard")]  # fmt: skip
    board = cards.pictures[0]
    width = board.canvas.winfo_reqwidth()
    assert {p.canvas.winfo_reqwidth() for p in cards.pictures} == {width}
    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)

    def fill(note):
        return board.canvas.itemcget(board.keys[note], "fill")

    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 0.5, 36]]}])
    assert min(board.keys) == 36 and len(board.keys) == 25
    until(app, lambda: fill(36) == board.look[2])  # the player's colour
    until(app, lambda: fill(36) == fill(38))  # up again, as if never struck
    tab.show_notes([{"player": "b1", "n": 1, "beat": 5, "parts": [[0, 4, 73]]}])
    until(app, lambda: max(board.keys) == 84 and fill(73) == board.look[2])
    tab.set_players({}, {})
    cards.draw()
    assert fill(73) == board.plain[73] != board.look[2]  # stopped
    assert board.canvas.winfo_reqwidth() == width


def test_visuals_go_off_and_on_at_once(app):
    tab = app.tab
    tab.set_text(VIEWS)
    tab.lint_now()
    assert len(tab.cards.pictures) == 3  # on from the start
    tab.text.focus_force()
    tab.text.event_generate("<Control-Alt-u>")
    until(app, lambda: not tab.cards.pictures)
    assert app.settings["visuals"] is False and tab.get_text() == VIEWS
    app._toolbar_commands()["Visuals on / off"][3]()
    until(app, lambda: len(tab.cards.pictures) == 3)


def test_the_projection_shows_the_same_cards(app):
    tab = app.tab
    tab.set_text(VIEWS + "\n\n" + "\n".join(f"x{n} = {n}" for n in range(40)))
    cards = show(app, "comments")
    app.toggle_projection()
    projection = app.projection
    until(app, lambda: len(projection._cards) == 3)
    notes, spectrum = cards.pictures[:2]
    twin, low = notes.twins[0], spectrum.twins[0]
    until(app, lambda: twin.canvas.winfo_ismapped())
    ((_, lines, (_, tops, height, *_)),) = projection._blocks
    assert twin.look[0] > notes.look[0]  # in the size of its letters
    assert tops[0] + height <= twin.canvas.winfo_y()
    assert low.canvas.winfo_y() + low.look[0] <= tops[1]  # the next line is below both
    assert tops[-1] + height <= projection.canvas.winfo_height() and len(lines) < projection.rows

    tab.set_players({"b1": {"name": "b1"}}, {})
    tab.note_started(3, 3)
    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 1, 48]]}])
    until(app, lambda: twin.look[3])  # it plays there too
    assert len(twin.items) == len(notes.items) == 1
    until(app, lambda: twin.canvas.coords(twin.head)[0] > 4.2 * twin.look[1])
    app._dispatch("spectrum", {"spectra": {"b1": [100] * 24}})
    assert low.last_x > 0

    tab.text.see("40.0")  # scrolled on: the cards go with their lines
    until(app, lambda: not projection._cards)
    assert not notes.twins
    tab.text.see("1.0")
    until(app, lambda: len(projection._cards) == 3)
    assert len(notes.twins[0].items) == 1  # what was played is still there
    app.toggle_visuals()
    until(app, lambda: not projection._cards)
    app.toggle_visuals()
    until(app, lambda: len(projection._cards) == 3)
    projection.close()
    assert not any(picture.twins for picture in cards.pictures)


def test_back_from_the_fixed_line_the_notes_are_on_the_page(app):
    tab = app.tab
    tab.set_text(SET)
    cards = show(app, "below", move="notes")
    tab.set_players({"b1": {"name": "b1"}}, {})
    pump(app)
    item = {"player": "b1", "n": 0, "beat": 16, "parts": [[0, 1, 48]]}
    app._dispatch("notes", {"items": [item], "latency": 0.25})
    bass = cards.pictures[1]
    until(app, lambda: bass.offset < -20)
    show(app, "below", move="line")
    tab.show_notes([{"player": "b1", "n": 1, "beat": 18, "parts": [[0, 1, 50]]}])
    for (mark, (bar,)), beat in zip(bass.items.items(), (0, 2), strict=True):
        assert mark.beat % 8 == beat
        assert abs(bass.canvas.coords(bar)[0] - beat * bass.look[1] - 1) < 1


def test_the_completion_writes_the_comment(app):
    tab = app.tab
    tab.set_text("\n\nb1 >> bass([0, 2])")
    tab.text.mark_set("insert", "1.0")
    tab.text.focus_force()

    def typed(keys):
        for key in keys:
            tab.text.event_generate(f"<KeyPress-{key}>")
            tab.text.event_generate(f"<KeyRelease-{key}>")
            app.root.update()

    typed(["numbersign", "space", "bracketleft"])
    assert not tab.popup.visible  # it may become a launcher mark
    typed(["p"])
    assert [i.label for i in tab.popup.items] == ["punchcard"]
    typed(["Tab", "space", "b"])
    assert [i.label for i in tab.popup.items] == ["b1"]
    typed(["Tab", "space", "1"])
    typed(["Tab"])
    assert tab._line_text().rstrip("]") == "# [punchcard b1 16"
    if not tab._line_text().endswith("]"):
        typed(["bracketright"])
    tab.lint_now()
    until(app, lambda: [(p.name, p.span) for p in tab.cards.pictures] == [("b1", 16)])


def test_the_lesson_on_visuals_shows_what_it_says(app):
    path = dict(learn.files("tutorials"))["6 · Visuals: see what plays"]
    app.open_lesson(path)
    pump(app)
    found = [(p.name, p.kind, p.span) for p in app.tab.cards.pictures]
    assert found == [
        ("p1", "punchcard", 8),
        ("d1", "punchcard", 8),
        ("c1", "punchcard", 8),
        ("c1", "keyboard", 8),
        ("b1", "punchcard", 16),
        ("k1", "spectrum", 8),
        ("k1", "punchcard", 8),
        ("b1", "spectrum", 8),
        ("k1", "spectrum", 8),
        ("b1", "scope", 8),
        ("b1", "level", 8),
    ]


def test_the_sound_comes_first(app):
    tab = app.tab
    tab.set_text(VIEWS)
    cards = show(app, "comments")
    notes, spectrum = cards.pictures[:2]
    button, marks = app.tools_row.buttons["visuals"], app.tools_row.marks
    colours = {button.itemcget(i, "fill") for i in button.find_all()}
    assert colours == {app.theme["fg"]}  # lit: they are on, a pressed switch
    assert button.cget("bg") == app.theme["select"]
    tab.set_players({"b1": {"name": "b1"}}, {})
    tab.note_started(3, 3)
    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 1, 48]]}])
    until(app, lambda: measured(app) == {"b1"})
    place = tab.text.dlineinfo("3.0")

    app._dispatch("server", {"avg_cpu": 75.0, "peak_cpu": 82.0})
    assert marks["visuals"][0] == "warn" and "SuperCollider busy" in app.status_msg.get()
    until(app, lambda: not measured(app))  # SuperCollider measures none
    assert notes.look[3] and not spectrum.look[3]  # the notes go on
    for _ in range(2):
        app._dispatch("monitor", {"cpu": 95.0, "ram": 40.0})
    assert not notes.look[3] and len(cards.pictures) == 3
    until(app, lambda: cards.job is None)  # nothing is drawn any more
    tab.show_notes([{"player": "b1", "n": 1, "beat": 5, "parts": [[0, 1, 50]]}])
    assert len(notes.page.marks) == 1 and cards.job is None
    assert tab.text.dlineinfo("3.0") == place  # no line of code moved

    app.relief = type(app.relief)()  # calm again
    app._relieve()
    assert app.status_msg.get() == "visuals back" and marks["visuals"][0] == "on"
    tab.show_notes([{"player": "b1", "n": 2, "beat": 6, "parts": [[0, 1, 52]]}])
    assert notes.look[3] and len(notes.page.marks) == 2 and cards.job is not None
    until(app, lambda: measured(app) == {"b1"})
    app.toggle_visuals()
    assert "visuals" not in marks
    button = app.tools_row.buttons["visuals"]
    assert {button.itemcget(i, "fill") for i in button.find_all()} == {app.theme["muted"]}


def test_a_level_and_a_wave_are_drawn(app):
    tab = app.tab
    tab.set_text("# [level scope b1 4]\nb1 >> bass()")
    cards = show(app, "comments")
    tab.set_players({"b1": {"name": "b1"}}, {})
    level, scope = cards.pictures
    until(app, lambda: app.backend.pictures_wanted.get("scope") == {"b1"})
    assert app.backend.levels_wanted and not measured(app)
    tab.show_notes([{"player": "b1", "n": 0, "beat": 4, "parts": [[0, 1, 48]]}])
    app._dispatch("levels", {"levels": {"b1": [1.0, 0.1], "@master": [0.5, 0.2, -0.5]}})
    x, height = level.last_x, level.image.height()
    column = [level.image.get(x, y) for y in range(height)]
    assert len(set(column)) == 2 and column[0] != column[-1]  # clipped above the average
    app._dispatch("scope", {"waves": {"b1": [0, 100, 0, -100]}})
    (wave,) = scope.canvas.find_withtag("wave")
    points = scope.canvas.coords(wave)
    assert len(points) == 8 and points[3] < points[1] < points[7]
    width = scope.canvas.winfo_reqwidth()
    assert points[0] == 0 and abs(points[6] - width) <= 2
    app.toggle_visuals()
    until(app, lambda: not app.backend.levels_wanted)


def test_a_group_is_measured_as_one(app):
    tab = app.tab
    tab.set_text("""drums = Group(d1, d2)  # [level]
d1 >> play("x")
d2 >> play("-")
# [spectrum scope punchcard drums]""")
    cards = show(app, "comments")
    tab.set_players({"d2": {"name": "d2"}}, {})  # one of them is enough
    found = [(p.name, p.kind, p.want.sound) for p in cards.pictures]
    assert found == [
        ("drums", "level", "d1+d2"),
        ("drums", "spectrum", "d1+d2"),
        ("drums", "scope", "d1+d2"),
        ("d1", "punchcard", "d1"),
        ("d2", "punchcard", "d2"),
    ]
    wanted = app.backend.pictures_wanted
    until(app, lambda: all(wanted.get(k) == {"d1+d2"} for k in ("level", "spectrum", "scope")))
    tab.show_notes([{"player": "d2", "n": 0, "beat": 4, "parts": [[0, 1, "-"]]}])
    level, spectrum, scope = cards.pictures[:3]
    app._dispatch("levels", {"levels": {"d2": [0.1, 0.1]}})
    assert level.last_x < 0  # a player of it is not the group
    app._dispatch("levels", {"levels": {"d1+d2": [0.5, 0.2]}})
    app._dispatch("spectrum", {"spectra": {"d1+d2": [50] * 24}})
    app._dispatch("scope", {"waves": {"d1+d2": [0, 100, 0]}})
    assert level.last_x >= 0 and spectrum.last_x >= 0 and scope.wave == [0, 100, 0]
    colours = [cards._colour(p) for p in cards.pictures]
    assert colours[0] == colours[3] != app.theme["muted"]  # its first player's


def test_equal_marks_leave_nothing_behind(app):
    tab = app.tab
    tab.set_text("p1 >> pluck([0], pan=(-1, 1))  # [punchcard]")
    cards = show(app, "comments")
    tab.set_players({"p1": {"name": "p1"}}, {})
    tab.show_notes([{"player": "p1", "n": 0, "beat": 0, "parts": [[0, 1, 60]]}])
    picture = cards.pictures[0]
    until(app, lambda: picture.look is not None)
    picture.page.marks.clear()
    picture.repaint()
    before = len(picture.canvas.find_all())
    for beat in range(0, 80, 8):
        picture.note({"beat": beat, "parts": [[0, 1, 60], [0, 1, 60]]})
    assert len(picture.canvas.find_all()) == before + 20
    picture.run(200.0, False)
    assert len(picture.canvas.find_all()) == before


def test_the_player_view_without_a_player_stops_no_picture(app):
    app.tab.set_text("p1 >> pluck([0])  # [spectrum]")
    app.toggle_view("player")
    show(app, "comments")
    app.player_view.show_strip(None, None)
    app.player_view.show_levels({"p1": [0.5, 0.2]})
    until(app, lambda: app.backend.pictures_wanted.get("spectrum") == {"p1"})


def test_a_closed_picture_is_freed_at_once(app):
    app.tab.set_text("p1 >> pluck([0])  # [spectrum]")
    picture = show(app, "comments").pictures[0]
    until(app, lambda: picture.image is not None)
    app.tab.cards.close()
    assert picture.image is None and app.tab.cards.pictures == []
