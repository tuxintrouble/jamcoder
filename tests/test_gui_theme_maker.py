"""The theme maker: a recipe, its preview, apply, save and cancel."""

import json

import pytest
from gui_helpers import pump, shot, until

from jamcoder import theme, theme_dialog
from jamcoder.theme_maker import Recipe, make

pytestmark = pytest.mark.gui


def test_the_maker_starts_from_the_theme_and_previews(app):
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    assert maker.recipe().accent == "#f0a020" and maker.name.get() == "my theme"
    maker.set_colour("accent", "#33aa66")
    maker.mode.set("light")
    maker.refresh()
    pump(app, 0.2)
    text = next(w for w in _all(maker.preview) if w.winfo_class() == "Text")
    assert text.cget("bg") == make(Recipe("#33aa66", "#1e1f24", "#5b78b8", "light")).theme["bg"]
    shot(app, "theme_maker", maker.window)
    maker.cancel()
    pump(app)
    assert app.theme_name.get() == "dark"


def test_apply_comes_back_and_cancel_takes_it_back(app, tmp_path):
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.name.set("forest")
    maker.set_colour("accent", "#7fd36a")
    maker.apply()
    pump(app, 0.3)
    assert app.theme_name.get() == "forest"
    saved = tmp_path / "cfg" / "themes" / "forest.json"
    assert json.loads(saved.read_text())["accent"] == "#7fd36a"
    again = app.theme_maker
    assert again is not maker and again.window.winfo_exists()
    assert again.name.get() == "forest"  # the same recipe in the new colours
    again.cancel()
    pump(app, 0.3)
    assert app.theme_name.get() == "dark" and not saved.exists()


def test_save_keeps_it_and_refuses_a_built_in_name(app, tmp_path):
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.name.set("light")
    maker.save()
    assert "built-in" in maker.problem.cget("text") and maker.window.winfo_exists()
    maker.name.set("rose")
    maker.set_colour("accent", "#d0407a")
    maker.save()
    pump(app, 0.3)
    assert app.theme_name.get() == "rose"
    assert (tmp_path / "cfg" / "themes" / "rose.json").exists()
    assert "rose" in theme.names(tmp_path / "cfg" / "themes")
    until(app, lambda: not app.theme_maker.window.winfo_exists())
    app.show_theme_maker()  # editing one's own recipe: its name
    pump(app, 0.2)
    assert app.theme_maker.name.get() == "rose"
    app.theme_maker.cancel()


def test_names_a_maker_refuses(tmp_path):
    (tmp_path / "hand.json").write_text('{"bg": "#000000"}')
    assert theme_dialog.refused("", tmp_path) == "a name, please"
    assert theme_dialog.refused("contrast", tmp_path) == "a built-in theme has that name"
    assert theme_dialog.refused("hand", tmp_path) == "a hand-made theme has that name"
    assert theme_dialog.refused("mine", tmp_path) == ""


def _all(widget):
    for child in widget.winfo_children():
        yield child
        yield from _all(child)


def _forest_png(path):
    import tkinter as tk

    picture = tk.PhotoImage(width=60, height=40)
    picture.put("#23462a", to=(0, 0, 60, 25))
    picture.put("#162e1c", to=(0, 25, 60, 40))
    picture.put("#e6be28", to=(5, 30, 9, 34))
    picture.put("#c83c8c", to=(40, 30, 43, 33))
    picture.write(str(path), format="png")


def test_colours_from_a_photo_try_again_keeps_a_hand_picked_one(app, tmp_path):
    photo = tmp_path / "forest.png"
    _forest_png(photo)
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.from_photo(str(photo))
    pump(app, 0.2)
    first = dict(maker.colours)
    assert maker.mode.get() == "dark" and first["ground"] in ("#23462a", "#162e1c")
    assert maker.again.instate(["!disabled"]) and "1/" in maker.again.cget("text")
    maker.set_colour("second", "#4060c0")  # by hand: it stays
    maker.try_again()
    pump(app, 0.2)
    assert maker.colours["second"] == "#4060c0" and "2/" in maker.again.cget("text")
    shot(app, "theme_maker_photo", maker.window)
    maker.cancel()


def test_fog_leaves_the_accent_to_pick(app, tmp_path):
    import tkinter as tk

    fog = tmp_path / "fog.png"
    picture = tk.PhotoImage(width=20, height=20)
    picture.put("#c8cbd0", to=(0, 0, 20, 10))
    picture.put("#b4b7bc", to=(0, 10, 20, 20))
    picture.write(str(fog), format="png")
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.from_photo(str(fog))
    pump(app, 0.3)
    assert maker.mode.get() == "light" and maker.colours["accent"] == "#f0a020"  # kept
    assert "no accent" in maker.notes.cget("text")
    maker.cancel()


def test_a_mode_chosen_by_hand_beats_the_photos(app, tmp_path):
    photo = tmp_path / "forest.png"
    _forest_png(photo)  # a dark photo
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.mode.set("light")
    maker._mode_chosen()  # as the switch does
    maker.from_photo(str(photo))
    pump(app, 0.2)
    assert maker.mode.get() == "light"
    assert "the photo is dark, the mode yours" in maker.notes.cget("text")
    maker.try_again()
    assert maker.mode.get() == "light"
    maker.cancel()


def test_start_from_a_saved_theme_and_reset(app, tmp_path):
    app.show_theme_maker()
    pump(app, 0.2)
    maker = app.theme_maker
    maker.start_from("light")
    assert maker.mode.get() == "light" and maker.name.get() == "my theme"
    maker.set_colour("accent", "#33aa66")
    maker.level.set("high")
    maker.start_from(maker.base.get())  # reset
    assert maker.colours["accent"] == "#f0a020" and maker.level.get() == "normal"
    assert maker.mode.get() == "light"
    maker.start_from("dark")
    assert maker.mode.get() == "dark"
    maker.cancel()
