"""GUI tests, the projection window and its settings.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import dataclasses
import os
import tkinter as tk
from tkinter import ttk

import pytest
from gui_helpers import press, pump, shot, type_text, until

from jamcoder import blocks, library, stage

pytestmark = pytest.mark.gui


def test_projection_hides_private_lines_and_shows_visuals(app):
    type_text(
        app,
        'd1 >> play("x-o-")\n#! next: drop the bass\nb1 >> bass([0, 3])  #! secret\np1 >> pluck()',
    )
    press(app, "F5")
    pump(app, 0.2)
    projection = app.projection
    projection.set_look(dataclasses.replace(projection.look, figure="rings"))
    assert projection.shown_text() == ['d1 >> play("x-o-")', "p1 >> pluck()"]
    app.post("clock", {"bpm": 120, "beat": 1, "bar": 3, "beats_per_bar": 4})
    app.post("notes", {"items": [{"player": "d1", "n": 0}, {"player": "p1", "n": 1}], "latency": 0})
    until(app, lambda: len(projection.canvas.find_withtag("fx")) == 2)
    canvas = projection.canvas
    texts = [
        canvas.itemcget(i, "text") for i in canvas.find_withtag("code") if canvas.type(i) == "text"
    ]
    assert any(t.startswith("120 BPM  bar ") for t in texts) and "play" in texts
    shot(app, "projection", projection.window)
    projection.next_mode()
    projection.next_mode()
    pump(app, 0.1)
    assert projection.mode_name == "visuals" and projection.shown_text() == []
    until(app, lambda: projection.canvas.find_withtag("fx") == ())  # rings fade away
    press(app, "F5")
    pump(app)
    assert app.projection is None


def test_projection_look_text_visuals_image_notes(app, tmp_path, monkeypatch):
    picture = tk.PhotoImage(master=app.root, width=320, height=180)
    picture.put("#203050", to=(0, 0, 320, 180))
    picture.write(str(tmp_path / "back.png"), format="png")
    type_text(app, "p1 >> pluck([0, 2, 4], dur=1/2)\n\nd1 >> play('x-o-')")
    app.tab.lint_now()
    app.toggle_projection()
    pump(app, 0.2)
    projection, canvas = app.projection, app.projection.canvas
    projection.set_look(dataclasses.replace(projection.look, figure="rings"))

    def fills(tag):
        return {canvas.itemcget(i, "fill") for i in canvas.find_withtag(tag)}

    assert len(fills("text")) > 2  # syntax colours
    dialog = app.projection_settings()
    dialog.figure.set("rings")  # the dialog's look counts from here on
    dialog.text.set("mono")
    dialog.text_colour.set("#33ff66")
    # one run a line
    until(app, lambda: fills("text") == {"#33ff66"} and len(canvas.find_withtag("text")) == 2)
    app._save_settings()  # otherwise half a second after the last change
    assert library.load_settings(tmp_path / "cfg")["projection"]["text_colour"] == "#33ff66"

    app.post("notes", {"items": [{"player": "p1", "n": 1}, {"player": "d1", "n": 0}], "latency": 0})
    until(app, lambda: len(canvas.find_withtag("lit")) == 4)  # two player names and two steps
    assert fills("lit") == {app.theme["note"]}
    assert len(canvas.find_withtag("fx")) == 2
    dialog.note_colour.set("#804000")
    app.post("notes", {"items": [{"player": "p1", "n": 1}], "latency": 0})
    until(app, lambda: "#804000" in fills("lit"))  # the highlight has a colour of its own
    dialog.visuals.set("mono")
    pump(app, 0.1)
    for item in canvas.find_withtag("fx"):  # rings in the colour of the text, fading
        assert canvas.itemcget(item, "outline") != ""
    dialog.image.set(str(tmp_path / "back.png"))
    dialog.opacity.set(80)
    until(app, lambda: projection._image is not None and canvas.find_withtag("image"))
    assert projection._image.width() == canvas.winfo_width() > 320  # fits exactly (Pillow)
    assert projection._image.height() == canvas.winfo_height()

    def pixel():
        return projection._fitted.getpixel((5, 5))

    assert pixel() == (0x20, 0x30, 0x50)
    dialog.image_dim.set(50)  # half picture, half background colour
    pump(app, 0.2)
    bg = app.root.winfo_rgb(app.theme["bg"])
    for got, picture_part, back in zip(pixel(), (0x20, 0x30, 0x50), bg, strict=True):
        assert abs(got - (picture_part + back // 256) / 2) <= 2
    assert app.look.image_dim == 50
    shot(app, "projection_dialog", dialog.window)
    dialog.window.withdraw()  # it would cover the picture
    monkeypatch.setattr("jamcoder.editor_live.NOTE_MS", 3000)  # still lit in the screenshot
    app.post("notes", {"items": [{"player": "p1", "n": 3}, {"player": "d1", "n": 1}], "latency": 0})
    pump(app, 0.06)
    shot(app, "projection_look", projection.window)

    dialog.visuals.set("off")
    dialog.notes.set(False)
    dialog.clock.set(False)
    dialog.text.set("cycle")
    dialog.cycle_seconds.set("2")
    app.post("notes", {"items": [{"player": "p1", "n": 2}], "latency": 0})
    until(app, lambda: canvas.find_withtag("fx") == () and canvas.find_withtag("lit") == ())
    assert canvas.find_withtag("clock") == ()
    first = fills("text")
    until(app, lambda: len(first) == 1 and fills("text") != first)  # the colour moves on

    def pictures():  # the background picture (the panels carry the tag too)
        return [i for i in canvas.find_withtag("image") if canvas.type(i) == "image"]

    dialog.image.set("/nowhere/missing.png")  # a broken picture is just no picture
    until(app, lambda: pictures() == [])
    from PIL import Image

    Image.new("RGB", (900, 700), "#402010").save(tmp_path / "back.jpg")
    dialog.image.set(str(tmp_path / "back.jpg"))  # a JPEG of another shape
    until(app, lambda: projection._image.width() == canvas.winfo_width())
    monkeypatch.setattr("jamcoder.projection.pillow", lambda: None)  # without Pillow
    dialog.image.set(str(tmp_path / "back.png"))
    # whole steps, still covers
    until(app, lambda: projection._image.width() >= canvas.winfo_width())
    dialog.image.set(str(tmp_path / "back.jpg"))
    until(app, lambda: pictures() == [])  # Tk alone cannot read a JPEG
    dialog.close()

    app.toggle_projection()
    app.toggle_projection()  # the settings are remembered
    assert app.projection.look.text == "cycle" and app.look == stage.look_from(app.look.as_dict())


def test_projection_keeps_line_spacing_when_a_long_line_shrinks_the_text(app):
    from tkinter import font as tkfont

    lines = [
        "p1 >> pluck([0, 2, 4], dur=1/2, amp=0.8, oct=5, sus=2, pan=[-1, 1]).every(8, 'stutter')"
    ]
    type_text(app, "\n".join(lines + ["d1 >> play('x-o-')", "b1 >> bass([0, 3])"]))
    app.toggle_projection()
    pump(app, 0.3)
    canvas = app.projection.canvas
    tops = sorted({canvas.coords(item)[1] for item in canvas.find_withtag("text")})
    font = tkfont.Font(font=canvas.itemcget(canvas.find_withtag("text")[0], "font"))
    letters = font.metrics("linespace")
    gaps = [later - earlier for earlier, later in zip(tops, tops[1:], strict=False)]
    assert len(tops) == 3 and font.measure("0" * len(lines[0])) <= canvas.winfo_width()
    # the long line made the letters small; the lines stay together all the same
    assert all(letters <= gap <= 1.5 * letters for gap in gaps)
    assert gaps[0] < canvas.winfo_height() / app.projection.rows * 0.8
    shot(app, "projection_long_line", app.projection.window)


def test_projection_fullscreen_on_and_off(app):
    app.projection_fullscreen()  # opens it as well
    pump(app, 0.3)
    projection = app.projection
    assert projection is not None and projection.fullscreen
    assert projection.canvas.cget("cursor") == "none"
    projection.leave()  # Esc leaves fullscreen first
    pump(app, 0.3)
    assert app.projection is projection and not projection.fullscreen
    app.projection_fullscreen()
    until(app, lambda: projection.fullscreen)
    projection.set_fullscreen(False)
    projection.leave()  # Esc in the window closes it
    assert app.projection is None


def test_projection_font_and_fixed_size(app):
    app.tab.set_text("\n".join(f"p{i} >> pluck([{i}])" for i in range(1, 30)))
    app.toggle_projection()
    projection = app.projection
    projection.window.geometry("1000x600")
    pump(app, 0.3)

    app.set_look(stage.look_from({"font": "DejaVu Serif", "font_size": 20}))
    pump(app, 0.2)
    small = len(projection.lines)
    assert projection.pixels == 20
    shot(app, "projection_font", projection.window)
    app.set_look(stage.look_from({"font": "no such font", "font_size": 60}))
    until(app, lambda: projection.pixels == 60 and len(projection.lines) < small)
    projection.set_rows(projection.rows - 2)  # the + key
    until(app, lambda: projection.pixels == 62)
    dialog = app.projection_settings()
    shot(app, "projection_dialog", dialog.window)
    style = tk.ttk.Style(app.root)
    assert style.lookup("TSpinbox", "fieldbackground") == style.lookup("TEntry", "fieldbackground")
    dialog.font_size.set("30")
    dialog.font.set("DejaVu Sans")
    until(app, lambda: (app.look.font, app.look.font_size) == ("DejaVu Sans", 30))
    dialog.close()
    projection.close()


def test_settings_from_the_projection_dialog_are_saved_once(app, tmp_path, monkeypatch):
    writes = []
    real = library.save_settings
    monkeypatch.setattr(library, "save_settings", lambda d, s: (writes.append(1), real(d, s))[1])
    for opacity in range(10, 60, 10):  # as a slider does it
        app.set_look(stage.Look(opacity=opacity))
    assert writes == []
    until(app, lambda: writes == [1])
    assert library.load_settings(tmp_path / "cfg")["projection"]["opacity"] == 50
    app.set_look(stage.Look(opacity=70))
    app.close(force=True)  # quitting does not wait for the delay
    assert library.load_settings(tmp_path / "cfg")["projection"]["opacity"] == 70


def test_projection_redraws_only_the_layer_that_changed(app):
    type_text(app, "d1 >> play('x-o-')\nd2 >> play('--')\n")
    app.tab.highlight_now()
    app.toggle_projection()
    pump(app, 0.3)
    projection = app.projection
    canvas = projection.canvas
    texts = canvas.find_withtag("text")
    drawn = []
    real = projection._draw_code
    projection._draw_code = lambda *args, **kw: drawn.append(1) or real(*args, **kw)
    app.tab.show_notes([{"player": "d1", "n": 1}])
    pump(app, 0.15)
    boxes = canvas.find_withtag("lit")
    assert boxes and not drawn and canvas.find_withtag("text") == texts  # the letters stayed
    # the box is under the letters and over the bar of the cursor's line
    order = list(canvas.find_all())
    assert max(order.index(box) for box in boxes) < min(order.index(item) for item in texts)
    app.status_clock.set("bar 9")
    pump(app, 0.15)
    shown = canvas.itemcget("clock", "text")  # the fake clock runs on meanwhile
    assert not drawn and shown == projection._seen_clock != ""
    type_text(app, "x")
    until(app, lambda: drawn)


def test_projection_note_band_runs_through_the_picture(app, tmp_path):
    import dataclasses

    from PIL import Image

    wallpaper = tmp_path / "wall.png"
    picture = Image.new("RGB", (64, 36))
    picture.putdata([(x * 4, 40, 255 - y * 6) for y in range(36) for x in range(64)])
    picture.save(wallpaper)
    type_text(app, "p1 >> pluck([0, 4, 7], dur=1/2)\nd1 >> play('x-o-')")
    press(app, "F5")
    pump(app, 0.2)
    projection = app.projection
    look = dataclasses.replace(
        projection.look, figure="flow left", band_glow=60, band_opacity=70, image=str(wallpaper)
    )
    projection.set_look(look)  # code + visuals: the band runs between picture and code
    canvas = projection.canvas
    for beat, pitch in enumerate((60, 64, 67, 72)):
        items = [
            {"player": "p1", "n": beat, "pitch": [pitch], "sec": 0.6},
            {"player": "d1", "n": beat, "sec": 0.1},
        ]
        app.post("notes", {"items": items, "latency": 0})
        pump(app, 0.25)
    until(app, lambda: len(canvas.find_withtag("fx")) == 8)
    fx = canvas.find_withtag("fx")
    assert all(canvas.type(i) == "image" for i in fx)  # soft, see-through bars
    before = {i: canvas.bbox(i) for i in fx}
    pump(app, 0.15)
    assert set(canvas.find_withtag("fx")) == set(fx)  # the same items, only moved
    assert all(canvas.bbox(i)[0] < before[i][0] for i in fx)  # leftwards
    fx = canvas.find_withtag("fx")
    order = canvas.find_all()
    assert max(order.index(i) for i in canvas.find_withtag("image")) < order.index(fx[0])
    assert order.index(fx[-1]) < min(order.index(i) for i in canvas.find_withtag("text"))
    height = canvas.winfo_height()
    boxes = [canvas.bbox(i) for i in fx]
    tones = [b for b in boxes if (b[1] + b[3]) / 2 < height * (1 - stage.BAND_UNPITCHED)]
    assert len(tones) == 4 and tones[0][0] < tones[-1][0]  # the oldest has come furthest
    assert tones[-1][1] < tones[0][1]  # 72 above 60
    shot(app, "note_band", projection.window)

    projection.set_look(dataclasses.replace(look, figure="flow up", band_colour="#33ff66"))
    until(app, lambda: canvas.bbox(canvas.find_withtag("fx")[0]) not in boxes)
    box = canvas.bbox(canvas.find_withtag("fx")[0])
    assert box[3] - box[1] > box[2] - box[0]  # upright now
    shot(app, "note_band_up", projection.window)
    projection.set_look(dataclasses.replace(look, figure="rings"))
    app.post("notes", {"items": [{"player": "p1", "n": 9, "pitch": [60]}], "latency": 0})
    until(app, lambda: canvas.find_withtag("fx") == canvas.find_withtag("ring") != ())
    assert projection._band_items == {}  # the bars went with the switch


def test_projection_shows_the_log_in_its_part(app):
    import dataclasses

    type_text(app, 'd1 >> play("x-o-")\np1 >> pluck([0, 2, 4], dur=1/2)')
    press(app, "F5")
    pump(app, 0.2)
    projection = app.projection
    canvas = projection.canvas
    for n in range(12):
        app.log(f"renardo: line {n}")
    look = dataclasses.replace(projection.look, panels=("code", "log"))
    projection.set_look(look)

    def shown():
        return [canvas.itemcget(i, "text") for i in canvas.find_withtag("log")]

    until(app, lambda: shown() and shown()[-1] == "renardo: line 11")
    width = canvas.winfo_width()
    assert all(canvas.bbox(i)[0] > width / 2 for i in canvas.find_withtag("log"))  # right half
    code = [canvas.bbox(i) for i in canvas.find_withtag("text")]
    assert code and all(box[2] < width / 2 for box in code)  # the code in the left one
    app.log("ide: a new line")
    until(app, lambda: shown()[-1] == "ide: a new line")
    shot(app, "projection_log", projection.window)
    projection.set_look(dataclasses.replace(look, panels=("log", "code")))
    until(
        app,
        lambda: (
            canvas.find_withtag("log") and canvas.bbox(canvas.find_withtag("log")[0])[0] < width / 2
        ),
    )
    projection.set_look(dataclasses.replace(look, panels=("code",)))
    until(app, lambda: canvas.find_withtag("log") == ())


def test_projection_settings_fit_on_the_screen_and_scroll(app, monkeypatch):
    from jamcoder import settings_dialog

    screen = app.root.winfo_screenheight()
    monkeypatch.setattr(settings_dialog, "SCREEN_MARGIN", screen - 500)  # a small screen
    dialog = app.projection_settings()
    pump(app, 0.3)
    until(app, lambda: dialog.scrolls)
    assert dialog.window.winfo_height() <= 520 and dialog._scroll.winfo_ismapped()
    canvas = dialog._canvas
    assert canvas.yview()[0] == 0.0
    dialog.window.event_generate("<Button-5>")  # the wheel, down
    pump(app, 0.1)
    assert canvas.yview()[0] > 0.0
    shot(app, "projection_settings_scrolled", dialog.window)
    canvas.yview_moveto(0)
    pump(app, 0.1)
    page = dialog.pages.nametowidget(dialog.pages.select())

    def entries(widget):
        for child in widget.winfo_children():
            yield from entries(child)
            if isinstance(child, ttk.Entry):
                yield child

    field = list(entries(page))[-1]  # the lowest field of the first page
    field.focus_force()  # as if reached with Tab: it comes into view
    until(app, lambda: canvas.yview()[0] > 0.0)

    def bottom(widget):
        return widget.winfo_rooty() + widget.winfo_height()

    assert field.winfo_rooty() >= canvas.winfo_rooty() and bottom(field) <= bottom(canvas)
    dialog.close()
    monkeypatch.setattr(settings_dialog, "SCREEN_MARGIN", 120)
    roomy = app.show_settings()
    pump(app, 0.3)
    assert not roomy.scrolls and not roomy._scroll.winfo_ismapped()  # it fits: no bar
    roomy.close()


def test_projection_in_four_areas_with_markdown_the_log_and_osc(app, tmp_path):
    import dataclasses

    from PIL import Image

    Image.new("RGB", (200, 80), "#c04080").save(tmp_path / "logo.png")
    notes = tmp_path / "notes.md"
    notes.write_text(
        "# Tonight\nLive code with **Renardo**\n\n- drums\n- bass\n\n![logo](logo.png)"
    )
    long_line = "p1 >> pluck([0, 2, 4, 7, 9, 11, 12, 14], dur=[1/2, 1/4, 1/4], lpf=2000, room=0.4)"
    type_text(app, long_line + "\nd1 >> play('x-o-')")
    app.run(blocks.find_block)
    app.log("renardo: ready")
    app.toggle_projection()
    pump(app, 0.3)
    projection = app.projection
    canvas = projection.canvas
    look = dataclasses.replace(
        projection.look,
        panels=(("markdown", "code"), ("log", "osc")),
        area_markdown=str(notes),
        visuals="off",
    )
    projection.set_look(look)
    until(app, lambda: app.backend.osc_wanted)  # an area shows the stream: it is sent

    def texts(tag):
        return [canvas.itemcget(i, "text") for i in canvas.find_withtag(tag)]

    until(app, lambda: "Tonight" in "".join(texts("text")))
    assert "Renardo" in "".join(texts("text")) and texts("log")[-1] == "renardo: ready"
    assert [i for i in canvas.find_withtag("code") if canvas.type(i) == "image"]  # the logo
    until(app, lambda: any("/s_new" in t for t in texts("osc")))
    width, height = canvas.winfo_width(), canvas.winfo_height()
    code = [i for i in canvas.find_withtag("text") if "pluck" in canvas.itemcget(i, "text")]
    assert code and all(canvas.bbox(i)[2] <= width - 1 for i in code)  # stays in its panel
    # left column: markdown above code; right column: log above osc
    assert all(canvas.bbox(i)[2] < width / 2 + 5 and canvas.bbox(i)[1] > height / 2 for i in code)
    shot(app, "projection_quarters", projection.window)
    notes.write_text("# Changed")
    os.utime(notes, (1, 2_000_000_000))
    until(app, lambda: "Changed" in "".join(texts("text")))  # saved: drawn anew
    projection.set_look(dataclasses.replace(look, panels=(("markdown", "code"),)))
    until(app, lambda: not app.backend.osc_wanted)
    projection.set_look(dataclasses.replace(look, panels=("empty", "code")))  # one, on the right
    pump(app, 0.2)
    shown = [i for i in canvas.find_withtag("text")]
    assert shown and all(canvas.bbox(i)[0] > width / 2 - 20 for i in shown)
    app.toggle_projection()  # closed: nothing shows the stream any more
    until(app, lambda: not app.backend.osc_wanted)


def test_projection_visuals_run_behind_the_panels(app, tmp_path):
    import dataclasses

    from PIL import Image

    Image.new("RGB", (64, 36), "#203050").save(tmp_path / "back.png")
    type_text(app, "p1 >> pluck([0, 2])")
    app.toggle_projection()
    pump(app, 0.3)
    projection, canvas = app.projection, app.projection.canvas
    projection.set_look(
        dataclasses.replace(projection.look, image=str(tmp_path / "back.png"), figure="rings")
    )
    app.post("notes", {"items": [{"player": "p1", "n": 0}], "latency": 0})
    until(app, lambda: canvas.find_withtag("fx") and canvas.find_withtag("panel"))
    order = canvas.find_all()

    def lowest(tag):
        return min(order.index(i) for i in canvas.find_withtag(tag))

    def highest(tag):
        return max(order.index(i) for i in canvas.find_withtag(tag))

    assert highest("image") < lowest("fx") and highest("fx") < lowest("panel")
    assert highest("panel") < lowest("text")  # picture, visuals, panels, code
    assert canvas.itemcget(canvas.find_withtag("panel")[0], "stipple")  # a dot pattern
    shot(app, "projection_visuals_behind", projection.window)
    projection.set_look(dataclasses.replace(projection.look, visuals="off"))
    until(app, lambda: not canvas.find_withtag("panel"))  # no visuals: drawn into the picture
    projection.set_look(dataclasses.replace(projection.look, panel_style="dots"))
    until(app, lambda: canvas.find_withtag("panel"))  # asked for: the dots without visuals
    assert canvas.itemcget(canvas.find_withtag("panel")[0], "stipple")
    assert not canvas.find_withtag("fx")
    shot(app, "projection_dots_without_visuals", projection.window)
    projection.set_look(dataclasses.replace(projection.look, image=""))
    until(app, lambda: canvas.find_withtag("panel") and not canvas.find_withtag("image"))
    assert canvas.itemcget(canvas.find_withtag("panel")[0], "stipple")  # without a picture too


def test_projection_layout_page_gallery_areas_and_list(app):
    dialog = app.projection_settings()
    pump(app, 0.2)
    assert dialog.panels.get() == "[code]"
    shape = stage.LAYOUT_PRESETS["two left, one right"]
    dialog._choose_shape(shape)  # a click in the gallery
    pump(app)
    assert dialog.panels.get() == "[[code, empty], empty]" and len(dialog._slot_vars) == 3
    dialog._slot_vars[2].set("log")  # the right one shows the console
    pump(app)
    assert dialog.panels.get() == "[[code, empty], log]"
    assert app.look.panels == (("code", "empty"), "log")  # saved and shown at once
    dialog.panels.set("[code, [markdown, osc]]")  # typed as a list
    pump(app)
    assert [v.get() for v in dialog._slot_vars] == ["code", "markdown", "osc"]
    dialog.panels.set("[code, [")  # half typed: marked, the layout stays
    pump(app)
    assert dialog.panels_entry.cget("highlightbackground") == app.theme["error"]
    assert app.look.panels == ("code", ("markdown", "osc"))
    dialog.close()


def test_projection_draws_what_is_heard(app):
    import dataclasses

    type_text(app, "p1 >> pluck([0, 2])\nd1 >> play('x-o-')")
    app.run(blocks.find_block)
    app.toggle_projection()
    pump(app, 0.3)
    projection, canvas = app.projection, app.projection.canvas
    assert projection.look.figure == "spectrum"  # the default now
    until(app, lambda: app.backend.audio_wanted)  # analysed while it is drawn
    until(app, lambda: len(canvas.find_withtag("sound")) == 16)
    tops = lambda: [canvas.coords(i)[1] for i in canvas.find_withtag("sound")]  # noqa: E731
    first = tops()
    until(app, lambda: tops() != first)  # it moves with the sound
    shot(app, "projection_spectrum", projection.window)
    projection.set_look(dataclasses.replace(projection.look, figure="scope"))
    until(app, lambda: [canvas.type(i) for i in canvas.find_withtag("sound")] == ["line"])
    assert len(canvas.coords(canvas.find_withtag("sound")[0])) == 128  # 64 points
    shot(app, "projection_scope", projection.window)
    projection.set_look(dataclasses.replace(projection.look, figure="meter"))
    until(app, lambda: len(canvas.find_withtag("sound")) == 2)
    projection.set_look(dataclasses.replace(projection.look, figure="rings"))
    until(app, lambda: not canvas.find_withtag("sound") and not app.backend.audio_wanted)
    projection.set_look(dataclasses.replace(projection.look, figure="spectrum"))
    until(app, lambda: app.backend.audio_wanted)
    app.toggle_projection()  # closed: the analysis stops
    until(app, lambda: not app.backend.audio_wanted)


def test_projection_figures_come_back_however_they_are_switched(app):
    """From rings or the band to what is heard and back, in every order and
    fast: each time the new figure shows and the old one is gone."""
    import dataclasses
    import itertools

    type_text(app, "p1 >> pluck([0, 2])\nd1 >> play('x-o-')")
    app.run(blocks.find_block)
    app.toggle_projection()
    pump(app, 0.3)
    projection, canvas = app.projection, app.projection.canvas

    def shows(figure):
        sound = canvas.find_withtag("sound")
        rings = canvas.find_withtag("ring")
        band = [i for i in canvas.find_withtag("fx") if i not in sound and i not in rings]
        if figure in stage.AUDIO_FIGURES:
            return bool(sound) and not rings and not band and app.backend.audio_wanted
        mine, other = (rings, band) if figure == "rings" else (band, rings)
        return bool(mine) and not other and not sound and not app.backend.audio_wanted

    for a, b in itertools.permutations(stage.FIGURES, 2):
        for figure in (a, b):
            projection.set_look(dataclasses.replace(projection.look, figure=figure))
            until(app, lambda figure=figure: shows(figure), timeout=4.0)
    for figure in stage.FIGURES * 3:  # and without waiting in between
        projection.set_look(dataclasses.replace(projection.look, figure=figure))
        app.root.update()
    last = stage.FIGURES[-1]
    until(app, lambda: shows(last), timeout=4.0)
    projection.set_look(dataclasses.replace(projection.look, figure="spectrum"))
    until(app, lambda: shows("spectrum"), timeout=4.0)


class FakeFeed:
    """Stands in for camera.Feed: the tests never open a real camera."""

    made: list = []

    def __init__(self, device, view, fps=15):
        self.device, self.view, self.fps = device, view, fps
        self.error, self.stopped, self.serial = "", False, 0
        FakeFeed.made.append(self)

    def start(self):
        pass

    def stop(self):
        self.stopped = True

    def set_view(self, view, fps=15):
        self.view, self.fps = view, fps

    def latest(self):
        self.serial += 1  # a new picture every time it is asked
        width, height = self.view.size
        return self.serial, (width, height), bytes([200, 40, 40]) * (width * height)


def test_camera_in_a_panel_or_as_the_wallpaper(app, monkeypatch):
    from jamcoder import camera

    FakeFeed.made = []
    monkeypatch.setattr(camera, "Feed", FakeFeed)
    type_text(app, "p1 >> pluck([0, 2])")
    app.toggle_projection()
    pump(app, 0.2)
    projection, canvas = app.projection, app.projection.canvas
    assert FakeFeed.made == [] and not canvas.find_withtag("camera")  # off: no camera opened
    look = dataclasses.replace(
        projection.look, panels=("code", "camera"), camera="panel", camera_rotate=90,
        camera_tint="#ff8800",
    )  # fmt: skip
    projection.set_look(look)
    until(app, lambda: canvas.find_withtag("camera_picture"))
    feed = FakeFeed.made[-1]
    assert feed.view.rotate == 90 and feed.view.tint == "#ff8800"
    x, y = canvas.coords("camera_picture")
    width = canvas.winfo_width()
    assert x > width / 2  # in the right-hand area
    assert "camera" in canvas.gettags(canvas.find_withtag("camera_picture")[0])
    shot(app, "projection_camera_panel", projection.window)
    projection.set_look(dataclasses.replace(look, camera="wallpaper"))  # one place, never both
    pump(app, 0.2)
    assert feed.view.size == (canvas.winfo_width(), canvas.winfo_height())
    assert canvas.find_all()[0] == canvas.find_withtag("camera_picture")[0]  # at the bottom
    assert all(canvas.itemcget(p, "stipple") for p in canvas.find_withtag("panel"))  # dotted
    shot(app, "projection_camera_wallpaper", projection.window)
    projection.set_look(dataclasses.replace(look, camera="off"))
    pump(app, 0.1)
    assert feed.stopped and not canvas.find_withtag("camera")
    projection.set_look(dataclasses.replace(look, camera="panel"))
    pump(app, 0.1)
    app.toggle_projection()  # closing lets go of the camera
    pump(app, 0.1)
    assert FakeFeed.made[-1].stopped


def test_projection_dialog_has_a_camera_page(app):
    dialog = app.projection_settings()
    pump(app, 0.1)
    assert "camera" in [dialog.pages.tab(t, "text") for t in dialog.pages.tabs()]
    dialog.camera.set("wallpaper")
    dialog.camera_rotate.set("270")
    dialog.camera_tint.set("#00ff00")
    dialog.camera_device.set("2: Webcam")
    look = dialog.look()
    assert (look.camera, look.camera_rotate, look.camera_tint, look.camera_device) == (
        "wallpaper", 270, "#00ff00", 1,
    )  # fmt: skip
    dialog.close()


def test_code_areas_show_chosen_tabs_and_follow_the_editor_scroll(app):
    code = app.tab
    type_text(app, "\n".join(f"p{i} >> pluck({i})" for i in range(1, 61)))
    news = app.new_file()
    type_text(app, "# hello audience\n# next: drums")
    app.notebook.select(app.tabs.index(code))
    pump(app, 0.1)
    app.toggle_projection()
    pump(app, 0.2)
    projection = app.projection
    look = dataclasses.replace(
        projection.look,
        panels=("code", "code"),
        code_tabs=(code.document.name, news.document.name),
    )
    app.set_look(look)
    code.text.mark_set("insert", "1.0")
    code.text.see("1.0")
    pump(app, 0.2)

    def texts():
        canvas = projection.canvas
        return {canvas.itemcget(i, "text") for i in canvas.find_withtag("text")}

    assert "hello audience" in " ".join(texts())  # the second area: the other tab
    assert projection.shown_text()[0] == "p1 >> pluck(1)"
    code.text.yview_moveto(0.5)  # scrolled with the wheel, the cursor stays on top
    pump(app, 0.2)
    top = code.view_lines()[0]
    assert top > 20 and projection.shown_text()[0] == f"p{top} >> pluck({top})"
    shot(app, "projection_two_tabs", projection.window)
    app.notebook.select(app.tabs.index(news))  # writing to the audience: the code stays
    pump(app, 0.2)
    assert projection.shown_text()[0] == f"p{top} >> pluck({top})"
    dialog = app.projection_settings()
    pump(app, 0.1)
    assert len(dialog.code_tab_vars) == 2
    dialog.code_tab_vars[1].set("current tab")
    pump(app, 0.1)
    assert app.look.code_tabs == (code.document.name,)
    dialog.close()


def test_looks_are_saved_under_a_name_and_loaded_again(app):
    dialog = app.projection_settings()
    pump(app, 0.1)
    dialog.panels.set("[code, log]")
    dialog.font_size.set("40")
    dialog.save_preset("talk")
    dialog.panels.set("[code, camera]")
    dialog.band_seconds.set("9")
    dialog.save_preset("show")
    assert set(app.settings["projection_presets"]) == {"talk", "show"}
    changes = []
    real = dialog.on_change
    dialog.on_change = lambda look: changes.append(look) or real(look)
    dialog.load_preset("talk")
    pump(app, 0.1)
    assert len(changes) == 1  # one change, not one per field
    assert app.look.panels == ("code", "log") and app.look.font_size == 40
    assert dialog.panels.get() == stage.format_layout(("code", "log"))
    dialog.load_preset("show")
    assert app.look.panels == ("code", "camera") and app.look.band_seconds == 9
    dialog.preset.set("talk")
    dialog.delete_preset()
    assert set(app.settings["projection_presets"]) == {"show"}
    dialog.close()
    again = app.projection_settings()  # the saved ones are there next time
    pump(app, 0.1)
    assert list(again.preset_box.cget("values")) == ["show"]
    shot(app, "projection_presets", again.window)
    again.close()
