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


def test_projection_hides_private_lines_and_m_shows_the_picture_alone(app):
    type_text(
        app,
        'd1 >> play("x-o-")\n#! next: drop the bass\nb1 >> bass([0, 3])  #! secret\np1 >> pluck()',
    )
    press(app, "F5")
    pump(app, 0.2)
    projection = app.projection
    assert projection.shown_text() == ['d1 >> play("x-o-")', "p1 >> pluck()"]
    app.post("clock", {"bpm": 120, "beat": 1, "bar": 3, "beats_per_bar": 4})
    canvas = projection.canvas
    until(
        app, lambda: any("BPM" in canvas.itemcget(i, "text") for i in canvas.find_withtag("clock"))
    )
    texts = [
        canvas.itemcget(i, "text") for i in canvas.find_withtag("code") if canvas.type(i) == "text"
    ]
    assert any(t.startswith("120 BPM  bar ") for t in texts) and "play" in texts
    shot(app, "projection", projection.window)
    projection.next_mode()  # m
    pump(app, 0.1)
    assert projection.mode_name == "picture" and projection.shown_text() == []
    until(app, lambda: not [i for i in canvas.find_withtag("text")])
    projection.next_mode()
    assert projection.mode_name == "code"
    press(app, "F5")  # on stage one press does not close it
    pump(app)
    assert app.projection is projection and "again (F5)" in app.status_msg.get()
    press(app, "F5")
    pump(app)
    assert app.projection is None
    app._projection_asked = -9.0
    press(app, "F5")  # opens at once
    pump(app)
    assert app.projection is not None
    app.projection.window.event_generate("<F5>")  # in its own window as well
    app.projection.window.event_generate("<F5>")
    pump(app)
    assert app.projection is None


def test_projection_look_text_image_notes(app, tmp_path, monkeypatch):
    picture = tk.PhotoImage(master=app.root, width=320, height=180)
    picture.put("#203050", to=(0, 0, 320, 180))
    picture.write(str(tmp_path / "back.png"), format="png")
    type_text(app, "p1 >> pluck([0, 2, 4], dur=1/2)\n\nd1 >> play('x-o-')")
    app.tab.lint_now()
    app.toggle_projection()
    pump(app, 0.2)
    projection, canvas = app.projection, app.projection.canvas

    def fills(tag):
        return {canvas.itemcget(i, "fill") for i in canvas.find_withtag(tag)}

    assert len(fills("text")) > 2  # syntax colours
    dialog = app.projection_settings()
    dialog.text.set("mono")
    dialog.text_colour.set("#33ff66")
    # one run a line
    until(app, lambda: fills("text") == {"#33ff66"} and len(canvas.find_withtag("text")) == 2)
    app._save_settings()  # otherwise half a second after the last change
    assert library.load_settings(tmp_path / "cfg")["projection"]["text_colour"] == "#33ff66"

    app.post("notes", {"items": [{"player": "p1", "n": 1}, {"player": "d1", "n": 0}], "latency": 0})
    until(app, lambda: len(canvas.find_withtag("lit")) == 4)  # two player names and two steps
    assert fills("lit") == {app.theme["note"]}
    dialog.note_colour.set("#804000")
    app.post("notes", {"items": [{"player": "p1", "n": 1}], "latency": 0})
    until(app, lambda: "#804000" in fills("lit"))  # the highlight has a colour of its own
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

    dialog.notes.set(False)
    dialog.clock.set(False)
    dialog.text.set("cycle")
    dialog.cycle_seconds.set("2")
    app.post("notes", {"items": [{"player": "p1", "n": 2}], "latency": 0})
    until(app, lambda: canvas.find_withtag("lit") == ())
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
    monkeypatch.setattr(settings_dialog, "SCREEN_MARGIN", screen - 260)  # a small screen
    dialog = app.projection_settings()
    pump(app, 0.3)
    until(app, lambda: dialog.scrolls)
    assert dialog.window.winfo_height() <= 280 and dialog._scroll.winfo_ismapped()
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
            if isinstance(child, ttk.Entry) and child.winfo_ismapped():  # not a hidden row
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


def test_projection_panels_are_drawn_into_the_picture_or_dotted(app, tmp_path):
    import dataclasses

    from PIL import Image

    Image.new("RGB", (64, 36), "#203050").save(tmp_path / "back.png")
    type_text(app, "p1 >> pluck([0, 2])")
    app.toggle_projection()
    pump(app, 0.3)
    projection, canvas = app.projection, app.projection.canvas
    projection.set_look(dataclasses.replace(projection.look, image=str(tmp_path / "back.png")))
    until(app, lambda: canvas.find_withtag("image"))
    pump(app, 0.2)
    assert not canvas.find_withtag("panel")  # drawn into the picture
    projection.set_look(dataclasses.replace(projection.look, panel_style="dots"))
    until(app, lambda: canvas.find_withtag("panel"))  # asked for: a dot pattern
    order = canvas.find_all()

    def lowest(tag):
        return min(order.index(i) for i in canvas.find_withtag(tag))

    def highest(tag):
        return max(order.index(i) for i in canvas.find_withtag(tag))

    assert highest("image") < lowest("panel") and highest("panel") < lowest("text")
    assert canvas.itemcget(canvas.find_withtag("panel")[0], "stipple")
    shot(app, "projection_dots", projection.window)
    projection.set_look(dataclasses.replace(projection.look, image=stage.NO_IMAGE))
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
    dialog._choose_shape(stage.LAYOUT_PRESETS["six"])  # what the areas showed goes along
    pump(app)
    assert [v.get() for v in dialog._slot_vars] == [
        "code",
        "log",
        "empty",
        "empty",
        "empty",
        "empty",
    ]
    dialog.close()


class FakeFeed:
    """Stands in for camera.Feed: the tests never open a real camera."""

    made: list = []

    def __init__(self, device, view, fps=15, loop=True):
        self.device, self.view, self.fps, self.loop = device, view, fps, loop
        self.source = device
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
        projection.look, panels=("code", "camera"), camera_rotate=90, camera_tint="#ff8800",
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
    wallpaper = dataclasses.replace(look, image=stage.CAMERA)  # one place, never both
    projection.set_look(wallpaper)
    pump(app, 0.2)
    assert feed.view.size == (canvas.winfo_width(), canvas.winfo_height())
    assert canvas.find_all()[0] == canvas.find_withtag("camera_picture")[0]  # at the bottom
    assert all(canvas.itemcget(p, "stipple") for p in canvas.find_withtag("panel"))  # dotted
    shot(app, "projection_camera_wallpaper", projection.window)
    projection.set_look(dataclasses.replace(look, panels=("code",)))  # no camera area
    pump(app, 0.1)
    assert feed.stopped and not canvas.find_withtag("camera")
    projection.set_look(look)
    pump(app, 0.1)
    app.toggle_projection()  # closing lets go of the camera
    pump(app, 0.1)
    assert FakeFeed.made[-1].stopped


def test_projection_dialog_has_a_camera_page(app):
    dialog = app.projection_settings()
    pump(app, 0.1)
    assert "Camera / video" in [dialog.pages.tab(t, "text") for t in dialog.pages.tabs()]
    dialog.camera_rotate.set("270")
    dialog.camera_tint.set("#00ff00")
    dialog.camera_device.set("2: Webcam")
    look = dialog.look()
    assert (look.camera_rotate, look.camera_tint, look.camera_device) == (270, "#00ff00", 1)
    dialog.close()


def test_the_dialog_shows_only_the_fields_a_choice_uses(app):
    dialog = app.projection_settings()
    pump(app, 0.2)

    def shown(group):
        return all(w.winfo_manager() for w in dialog.groups[group])

    assert not shown("own") and not shown("slides") and not shown("camera")
    dialog.paper.set("camera / video")
    dialog._paper_chosen()
    pump(app)
    assert app.look.image == stage.CAMERA and stage.camera_place(app.look) == "wallpaper"
    assert shown("camera") and not shown("slides")
    dialog.text.set("mono")
    assert shown("mono") and not shown("cycle")
    assert not shown("video")
    dialog.camera_video.set("/x/clip.mp4")
    assert shown("video")
    dialog.panels.set("[code, camera]")  # the camera area says where the camera is
    pump(app)
    notes = [w.cget("text") for w in dialog._slots.winfo_children() if isinstance(w, ttk.Label)]
    assert "is the wallpaper now (background page)" in notes
    dialog.close()


def test_old_settings_keep_their_camera(app):
    assert stage.look_from({"camera": "wallpaper"}).image == stage.CAMERA
    off = stage.look_from({"camera": "off", "panels": ["code", "camera"]})
    assert off.panels == ("code", "empty")  # it was not shown: it stays so
    assert stage.look_from({"camera": "panel", "panels": ["code", "camera"]}).panels == (
        "code", "camera",
    )  # fmt: skip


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
    dialog.font_size.set("52")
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
    assert app.look.panels == ("code", "camera") and app.look.font_size == 52
    dialog.preset.set("talk")
    dialog.delete_preset()
    assert set(app.settings["projection_presets"]) == {"show"}
    dialog.close()
    again = app.projection_settings()  # the saved ones are there next time
    pump(app, 0.1)
    assert list(again.preset_box.cget("values")) == ["show"]
    shot(app, "projection_presets", again.window)
    again.close()


def test_our_paper_with_its_logo_is_the_default_background(app):
    pytest.importorskip("PIL")
    app.set_look(stage.Look())
    app.toggle_projection()
    projection = app.projection
    pump(app, 0.4)
    assert projection._picture.endswith("wallpaper_pressed.jpg") and projection._logo is not None
    until(app, lambda: projection.canvas.find_withtag("image"))
    shot(app, "projection_default_paper", projection.window)
    projection.set_look(dataclasses.replace(projection.look, image=stage.NO_IMAGE))
    pump(app, 0.3)
    assert projection._source is None and projection._logo is None
    assert not projection.canvas.find_withtag("image")


def test_the_wallpaper_list_picks_our_papers_and_none(app):
    from jamcoder import settings_dialog

    assert settings_dialog.paper_choice("") == "default"
    assert settings_dialog.paper_choice("jamcoder:neon") == "neon"
    assert settings_dialog.paper_choice("/x/me.png") == "own picture"
    dialog = app.projection_settings()
    pump(app, 0.2)
    dialog.paper.set("wave")
    dialog._paper_chosen()
    pump(app)
    assert app.look.image == "jamcoder:wave"
    dialog.paper.set("none")
    dialog._paper_chosen()
    pump(app)
    assert app.look.image == stage.NO_IMAGE
    dialog.image.set("/x/me.png")  # typed or opened: the list follows
    assert dialog.paper.get() == "own picture"


def test_a_video_file_takes_the_cameras_place(app, tmp_path):
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 20, (64, 48))
    for i in range(20):
        writer.write(numpy.full((48, 64, 3), 10 * i, dtype=numpy.uint8))
    writer.release()
    app.set_look(stage.Look(image=stage.CAMERA, camera_video=str(path)))
    app.toggle_projection()
    projection = app.projection
    until(app, lambda: projection.canvas.find_withtag("camera_picture"), 4)
    assert projection._feed.source == str(path) and projection._feed.loop  # until the copy
    if projection._copies.program is not None:  # ffmpeg makes a light copy: then that plays
        until(app, lambda: projection._feed.source != str(path), 15)
        assert "video" in projection._feed.source
    projection.set_look(dataclasses.replace(projection.look, camera_loop=False))
    pump(app, 0.3)
    assert not projection._feed.loop  # a new feed: played once
    projection.set_look(dataclasses.replace(projection.look, image=stage.NO_IMAGE))
    pump(app, 0.3)
    assert projection._feed is None and not projection.canvas.find_withtag("camera")


def test_a_slideshow_changes_with_the_bar_and_fades(app, tmp_path, monkeypatch):
    from PIL import Image

    bar = [1]  # the fake backend's own clock would move on by itself
    monkeypatch.setattr(stage, "slide_bar", lambda clock, now: bar[0])

    Image.new("RGB", (32, 18), (255, 0, 0)).save(tmp_path / "1.png")
    Image.new("RGB", (32, 18), (0, 0, 255)).save(tmp_path / "2.png")
    app.set_look(stage.Look(image=stage.SLIDES + str(tmp_path), slide_bars=4, slide_fade=1))
    app.toggle_projection()
    projection = app.projection
    until(app, lambda: projection._picture.endswith("1.png") and projection._fitted is not None)
    bar[0] = 5
    until(app, lambda: projection._picture.endswith("2.png"))
    assert projection._fade is not None  # one beat at 120 bpm: half a second
    until(app, lambda: projection._fade is None, 2)
    assert projection._fitted.getpixel((5, 5))[2] > 200  # the blue one stands
    bar[0] = 9
    until(app, lambda: projection._picture.endswith("1.png"))  # round again
    dialog = app.projection_settings()
    pump(app, 0.2)
    assert dialog.paper.get() == "slideshow"


def test_a_folder_in_an_image_area_is_a_slideshow(app, tmp_path, monkeypatch):
    from PIL import Image

    Image.new("RGB", (40, 20), (255, 0, 0)).save(tmp_path / "1.png")
    Image.new("RGB", (20, 40), (0, 0, 255)).save(tmp_path / "2.png")  # another shape
    bar = [1]
    monkeypatch.setattr(stage, "slide_bar", lambda clock, now: bar[0])
    app.set_look(stage.Look(panels=("code", "image"), area_image=str(tmp_path), slide_bars=2))
    app.toggle_projection()
    projection = app.projection
    until(app, lambda: projection._area_path.endswith("1.png") and projection._area_frame)
    pump(app, 0.5)  # the window at its size: a fade needs two pictures of one size
    bar[0] = 3
    until(app, lambda: projection._area_path.endswith("2.png"))
    assert projection._area_fade is not None
    until(app, lambda: projection._area_fade is None, 2)
    dialog = app.projection_settings()
    pump(app, 0.2)
    assert all(w.winfo_manager() for w in dialog.groups["timing"])  # its timing is shown
    assert not any(w.winfo_manager() for w in dialog.groups["slides"])  # not the wallpaper's


def test_pictures_and_the_camera_fill_their_panel_to_its_round_corners(app, tmp_path, monkeypatch):
    from PIL import Image

    from jamcoder import camera

    Image.new("RGB", (40, 20), (255, 0, 0)).save(tmp_path / "wide.png")
    FakeFeed.made = []
    monkeypatch.setattr(camera, "Feed", FakeFeed)
    look = stage.Look(panels=("code", ("image", "camera")), area_image=str(tmp_path / "wide.png"),
                      panel_radius=20)  # fmt: skip
    app.set_look(look)
    app.toggle_projection()
    projection = app.projection
    pump(app, 0.5)
    until(app, lambda: projection._area_frame is not None)
    pump(app, 0.4)
    frame = projection._area_frame
    assert frame.mode == "RGBA"
    assert frame.getpixel((0, 0))[3] == 0  # the corner is cut round
    assert frame.getpixel((frame.width // 2, frame.height // 2)) == (255, 0, 0, 255)
    assert frame.getpixel((frame.width // 2, 1))[3] == 255  # to the edge: it fills
    until(app, lambda: FakeFeed.made and projection._camera_round)
    camera_box = FakeFeed.made[-1].view.size
    projection.set_look(
        dataclasses.replace(projection.look, area_fit="contain", camera_fit="contain")
    )
    until(app, lambda: projection._area_frame.getpixel((frame.width // 2, 1))[3] == 0)
    until(app, lambda: not projection._camera_round)
    assert FakeFeed.made[-1].view.size[0] < camera_box[0]  # with a margin now


def test_the_logo_in_front_on_any_background_and_its_size(app):
    pytest.importorskip("PIL")
    app.set_look(stage.Look(image=stage.NO_IMAGE, logo_front=True, logo_size=20))
    app.toggle_projection()
    projection = app.projection
    until(app, lambda: projection.canvas.find_withtag("logo"))
    pump(app, 0.3)
    canvas = projection.canvas
    assert canvas.find_all()[-1] in canvas.find_withtag("logo")  # over everything
    big = projection._front_logo[1].height()
    assert abs(big - projection._size[1] * 0.2) <= 2
    shot(app, "projection_logo_front", projection.window)
    projection.set_look(dataclasses.replace(projection.look, logo_size=8, logo="bottom left"))
    until(app, lambda: projection._front_logo and projection._front_logo[1].height() < big)
    x, y = canvas.coords(canvas.find_withtag("logo")[0])
    assert x < projection._size[0] / 2 and y > projection._size[1] / 2
    projection.set_look(dataclasses.replace(projection.look, logo_front=False))
    until(app, lambda: not canvas.find_withtag("logo"))
    assert projection._logo is None  # behind: only on our papers


def test_the_cursors_line_and_caret_show_over_our_paper(app):
    pytest.importorskip("PIL")
    type_text(app, "p1 >> pluck([0, 2])\nd1 >> play('x-o-')\n")
    app.tab.text.mark_set("insert", "2.5")
    app.set_look(stage.Look())  # our paper behind: the line shows all the same
    app.toggle_projection()
    projection = app.projection
    canvas = projection.canvas
    until(app, lambda: canvas.find_withtag("caret"))
    first = canvas.coords(canvas.find_withtag("caret")[0])
    bands = [i for i in canvas.find_withtag("code") if canvas.type(i) == "rectangle"]
    assert bands  # the cursor's line
    shot(app, "projection_cursor", projection.window)
    app.tab.text.mark_set("insert", "1.12")
    until(app, lambda: canvas.find_withtag("caret") and
          canvas.coords(canvas.find_withtag("caret")[0]) != first)  # fmt: skip
    moved = canvas.coords(canvas.find_withtag("caret")[0])
    assert moved[1] < first[1] and moved[0] > first[0]  # a line up, further right
    projection.set_look(dataclasses.replace(projection.look, cursor=False))
    until(app, lambda: not canvas.find_withtag("caret"))
    assert not [i for i in canvas.find_withtag("code") if canvas.type(i) == "rectangle"]


def test_the_first_column_and_row_take_the_share_set_in_the_dialog(app):
    app.set_look(stage.Look(panels=("code", ("log", "osc")), image=stage.NO_IMAGE))
    app.toggle_projection()
    projection = app.projection
    pump(app, 0.3)
    dialog = app.projection_settings()
    pump(app)

    def shown(group):
        return all(w.winfo_manager() == "grid" for w in dialog.groups[group])

    assert shown("split_across") and shown("split_down")
    dialog.split_across.set("33")
    dialog.split_down.set("75 %")
    until(app, lambda: projection.look.split_across == 33 and projection.look.split_down == 75)
    width = projection._size[0]
    areas = stage.arrangement(projection.look, [], *projection._size)
    code, log, osc = (a.box for a in areas)
    assert code[2] < width * 0.36 and log[3] > 2 * osc[3]
    shot(app, "projection_split", dialog.window)
    dialog.split_across.set("even")
    until(app, lambda: projection.look.split_across == 0)
    dialog.panels.set(stage.format_layout(("code",)))
    pump(app)
    assert not shown("split_across")  # one area: nothing to share


def test_what_is_selected_shows_as_in_the_editor(app):
    type_text(app, "p1 >> pluck([0, 2])\nd1 >> play('x-o-')\n")
    app.set_look(stage.Look(image=stage.NO_IMAGE))
    app.toggle_projection()
    projection = app.projection
    canvas = projection.canvas
    pump(app, 0.3)
    assert not canvas.find_withtag("selection")
    app.tab.text.tag_add("sel", "1.6", "2.2")  # over two lines
    until(app, lambda: len(canvas.find_withtag("selection")) == 2)
    first, second = (canvas.coords(i) for i in canvas.find_withtag("selection"))
    assert first[0] > second[0] and first[1] < second[1]  # from pluck on, then the line start
    assert canvas.itemcget(canvas.find_withtag("selection")[0], "fill") == app.theme["select"]
    shot(app, "projection_selection", projection.window)
    app.tab.text.tag_remove("sel", "1.0", "end")
    until(app, lambda: not canvas.find_withtag("selection"))


def test_the_projection_shows_a_launched_block_until_the_editor_moves(app):
    filler = "\n".join(f"# line {n}" for n in range(60))
    app.tab.set_text(
        f'd1 >> play("x-")  # [kick]\n\n{filler}\n\nd1 >> play("x-o-")  # [far away]\n'
    )
    app.tab.lint_now()
    app.settings["launcher_follow"] = "stage"  # the editor stays at the top
    app.tab.text.mark_set("insert", "1.0")
    app.tab.text.see("1.0")
    press(app, "F5")
    pump(app, 0.3)
    projection = app.projection
    assert "# [far away]" not in " ".join(projection.shown_text())
    app.launch_clip(1, 2)  # the pad of the far block
    until(app, lambda: any("far away" in t for t in projection.shown_text()))
    assert app.tab.cursor_line == 1  # the editor did not move
    app.tab.text.mark_set("insert", "3.0")  # the cursor moves: the projection goes back
    until(app, lambda: not any("far away" in t for t in projection.shown_text()))
    look = dataclasses.replace(projection.look, follow_launch=False)
    projection.set_look(look)
    app.launch_clip(1, 2)
    pump(app, 0.4)
    assert not any("far away" in t for t in projection.shown_text())  # switched off
    press(app, "F5")
    press(app, "F5")


def test_the_projection_dims_what_only_the_headphones_hear(app):
    from jamcoder.theme import blend

    type_text(app, 'd1 >> play("x-o-")\n\np1 >> pluck([0, 2])')
    app.tab.lint_now()
    app.tab.text.mark_set("insert", "1.3")
    app.run_cue()
    until(app, lambda: app.cued_names == {"d1"})
    press(app, "F5")
    canvas = app.projection.canvas

    def colours(word):
        return {
            canvas.itemcget(i, "fill")
            for i in canvas.find_withtag("text")
            if canvas.itemcget(i, "text") == word
        }

    syntax = app.projection.theme["syntax"]["player"]
    until(app, lambda: colours("p1") == {syntax})
    assert colours("d1") == {blend(syntax, app.projection.theme["bg"], stage.CUE_DIM)}
    shot(app, "projection_cue", app.projection.window)


def test_the_projection_can_take_a_theme_of_its_own(app):
    from jamcoder import theme as themes

    app.toggle_projection()
    pump(app, 0.3)
    dark_bg = app.theme["bg"]
    assert app.projection.canvas.cget("bg") == dark_bg
    dialog = app.projection_settings()
    assert "light" in dialog.theme_names
    dialog.look_theme.set("light")
    pump(app, 0.5)
    assert app.settings["projection"]["theme"] == "light"
    assert app.projection.canvas.cget("bg") == themes.load("light")["bg"]
    assert app.theme["bg"] == dark_bg  # the editor keeps its own
    dialog.look_theme.set("")
    pump(app, 0.5)
    assert app.projection.canvas.cget("bg") == dark_bg
    dialog.close()
    app.toggle_projection()


def test_long_lines_cut_keep_the_size_and_the_log_follows_it(app):
    import dataclasses

    long = "p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, room=0.5, mix=0.3, echo=0.25, lpf=900)"
    app.tab.set_text(f"d1 >> play('x-o-')\n{long}")
    app.toggle_projection()
    projection = app.projection
    projection.window.geometry("1000x600")
    canvas = projection.canvas
    for n in range(5):
        app.log(f"renardo: line {n}")
    look = dataclasses.replace(projection.look, panels=("code", "log"), font_size=40)
    projection.set_look(look)
    until(app, lambda: canvas.find_withtag("log"))
    pump(app, 0.3)
    assert projection.pixels < 40  # shrink: the long line fits its half
    projection.set_look(dataclasses.replace(look, long_lines="cut"))
    until(app, lambda: projection.pixels == 40)
    texts = [canvas.itemcget(i, "text") for i in canvas.find_withtag("text")]
    assert any(t.endswith("…") for t in texts)  # cut at the panel's edge
    width = canvas.winfo_width()
    assert all(canvas.bbox(i)[2] <= width / 2 + 2 for i in canvas.find_withtag("text"))
    app.tab.text.tag_add("sel", "2.0", "2.end")  # a selection stops at the edge too
    until(app, lambda: canvas.find_withtag("selection"))
    assert all(canvas.bbox(i)[2] <= width / 2 + 2 for i in canvas.find_withtag("selection"))
    app.tab.text.tag_remove("sel", "1.0", "end")
    assert projection._line_fonts["log"].cget("size") == -40  # the fixed size, in pixels
    shot(app, "projection_long_lines_cut", projection.window)
    projection.close()


def test_long_lines_in_a_saved_look():
    assert stage.look_from({"long_lines": "cut"}).long_lines == "cut"
    assert stage.look_from({"long_lines": "wrap?"}).long_lines == "shrink"


def test_long_lines_fold_on_in_the_next_row(app):
    import dataclasses

    long = "p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, room=0.5, mix=0.3, echo=0.25, lpf=900)"
    app.tab.set_text(f"d1 >> play('x-o-')\n{long}\nb1 >> bass([0])")
    app.toggle_projection()
    projection = app.projection
    projection.window.geometry("1000x600")
    canvas = projection.canvas
    look = dataclasses.replace(
        projection.look, panels=("code", "log"), font_size=36, long_lines="fold"
    )
    projection.set_look(look)
    until(app, lambda: projection.pixels == 36 and projection._layout[5])
    folds = projection._layout[5]
    assert list(folds) == [2] and len(folds[2]) >= 3  # only the long line, in rows
    texts = [canvas.itemcget(i, "text") for i in canvas.find_withtag("text")]
    assert not any(t.endswith("…") for t in texts)  # nothing cut
    assert "".join(t.replace(" ", "") for t in texts).count("lpf=900") == 1  # all of it
    width = canvas.winfo_width()
    assert all(canvas.bbox(i)[2] <= width / 2 + 2 for i in canvas.find_withtag("text"))
    tops = projection._layout[1]
    assert tops[2] - tops[1] == pytest.approx(len(folds[2]) * projection._layout[2])
    app.tab.text.tag_add("sel", "2.0", "2.end")
    until(app, lambda: len(canvas.find_withtag("selection")) == len(folds[2]))  # a box per row
    app.tab.text.tag_remove("sel", "1.0", "end")
    shot(app, "projection_long_lines_fold", projection.window)
    projection.close()
