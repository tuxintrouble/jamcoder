"""GUI tests, the panels: controller, console, browser, OSC stream, keyboard, help.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import re
import tkinter as tk
from tkinter import ttk

import pytest
from gui_helpers import gutter_click, gutter_texts, press, pump, shot, type_text, until

from jamcoder import blocks, learn, library, track_colours
from jamcoder import player_params as pp
from jamcoder import toolbar_items as tb
from jamcoder.app import FREE_LETTERS, App
from jamcoder.backends.fake import FakeBackend
from jamcoder.blocks import find_block, line_at
from jamcoder.grid_view import mix

pytestmark = pytest.mark.gui


def test_player_strip_shows_state_and_starts_stops_mutes(app):
    tab = app.tab
    type_text(app, "d1 >> play('x-o-')\n\np1 >> pluck([0, 2, 4])\n\nx = 1")
    tab.lint_now()
    pump(app)
    assert gutter_texts(tab).count("S") == 2 and gutter_texts(tab).count("○") == 2
    gutter_click(app, tab, "S", nth=1)  # not running: S runs the statement
    assert list(app.player_states) == ["p1"] and app.backend.players == {"p1": "pluck"}
    assert gutter_texts(tab).count("●") == 1 and "1" in gutter_texts(tab)  # channel 1
    gutter_click(app, tab, "M", nth=1)
    assert app.player_states["p1"]["muted"] and app.status_msg.get() == "p1 mute"
    shot(app, "players")
    gutter_click(app, tab, "S", nth=1)  # running: S stops it
    assert app.player_states == {}

    tab.text.mark_set("insert", "1.3")
    app.player_key("R")  # start at the bar is the same statement, quantized offline: now
    until(app, lambda: list(app.player_states) == ["d1"])
    app.player_key("solo")
    until(app, lambda: app.player_states["d1"]["solo"] is True)
    app.comment_line()  # Ctrl+/: comment out and stop
    pump(app, 0.2)
    assert tab.get_text().startswith("# d1 >> play") and app.player_states == {}
    tab.text.mark_set("insert", "5.0")
    app.player_key("M")
    assert app.status_msg.get() == "no player in this line"


def test_browser_samples_synths_effects_scales(tmp_path):
    from test_library import write_wav

    root = tk.Tk()
    app = App(root, FakeBackend, autosave_dir=tmp_path / "autosave", config_dir=tmp_path / "cfg")
    try:
        write_wav(tmp_path / "kick.wav")
        app.backend.samples["x"]["files"][1]["path"] = str(tmp_path / "kick.wav")
        type_text(app, 'd1 >> play("-", amp=1)')
        app.tab.text.mark_set("insert", "1.13")
        press(app, "F2")
        pump(app, 0.2)
        browser = app.browser
        assert [browser.chars.item(i, "values")[0] for i in browser.chars.get_children()] == [
            "*",
            "-",
            "o",
            "x",
            "loops/",  # the folders loop() plays from, after the characters
        ]
        # opened, the first row is chosen (its files show), the wave says what to do
        assert browser.chars.selection() == (browser.chars.get_children()[0],)
        assert "space plays" in browser.wave.itemcget(browser.wave.find_all()[0], "text")
        shot(app, "browser_open", browser.window)
        browser.sample_query.set("bass")
        pump(app)
        browser.chars.selection_set(browser.chars.get_children()[0])
        pump(app)
        browser.files.selection_set("1")
        pump(app)
        assert app.backend.previews == []  # choosing does not play: on stage it may not
        browser.files.focus_force()
        pump(app)
        browser.files.event_generate("<space>")  # Space does
        pump(app)
        assert app.backend.previews == [("sample", "x", 1)]
        assert len(browser.wave.find_all()) == 210
        assert browser.sample_info.cget("text") == 'kick1.wav   0.50 s   play("x", sample=1)'
        shot(app, "browser", browser.window)
        browser.toggle_favorite()
        pump(app)
        assert browser.files.item("1", "values")[0] == "★"
        assert app.backend.previews == [("sample", "x", 1)]  # the star does not play
        browser.insert_sample()
        assert app.tab.get_text() == 'd1 >> play("-x", amp=1, sample=1)'
        browser.sample_query.set("")
        browser.favorites_only.set(True)
        browser._show_chars()
        assert len(browser.chars.get_children()) == 1

        app.show_browser("Synths")
        browser.synths.selection_set("pads")
        pump(app)
        assert browser.synth_info.cget("text").startswith("pads: synth")
        browser.preview_synth()
        assert app.backend.previews[-1] == ("synth", "pads", {})
        app.tab.text.mark_set("insert", "1.0")
        browser.preset_name.set("loud")
        browser.save_preset()  # the play line's sound: its pattern and amp, not the sample
        saved = (tmp_path / "cfg" / "presets" / "play.json").read_text()
        assert '"_": "\\"-x\\""' in saved and '"amp": "1"' in saved and "sample" not in saved
        assert not browser.synths.exists("play")  # a sample player: not among the synths

        app.show_browser("Effects")
        browser.effects.selection_set("room")
        pump(app)
        assert "reverb size" in browser.effect_info.cget("text")
        app.tab.text.insert("end", "\n")
        app.tab.text.mark_set("insert", "end")
        browser.insert_effect()
        assert app.tab.get_text().endswith("room=0")

        app.show_browser("Scales")
        browser.scale_list.selection_set("minorPentatonic")
        pump(app)
        assert len(browser.keys.find_withtag("lit")) == 6  # 5 notes, C is drawn twice
        shot(app, "scales", browser.window)
        browser.close()
        assert not browser.open
    finally:
        app.close(force=True)


def test_f1_help_under_the_cursor(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0], lpf=300)")
    tab.text.mark_set("insert", "1.19")
    press(app, "F1")
    assert tab.help.shown.startswith("lpf: Hz · default 0 (off)") and tab.help.window is not None
    press(app, "Right")  # any key closes it
    assert tab.help.window is None
    tab.text.mark_set("insert", "1.13")
    app.show_help()
    assert app.status_msg.get() == "no help for this word"


def test_panic_button(app):
    app.panic_button.event_generate("<Button-1>")
    pump(app)
    assert app.status_msg.get() == "panic" and app.backend.panics == 1


def test_stop_and_replay_beside_panic(app):
    app.backend.execute("d1 >> play('x.o.')")
    pump(app)
    click(app.tools_row.buttons["stop"])
    pump(app)
    assert app.status_msg.get() == "stop all" and app.backend.players == {}
    click(app.tools_row.buttons["replay"])
    pump(app, 0.2)
    assert app.backend.players == {"d1": "play"} and app.status_msg.get() == "restart: d1"
    shot(app, "toolbar", app.toolbar)


def click(widget):
    """A press and release in place: a toolbar button's click (no drag)."""
    widget.event_generate("<ButtonPress-1>", x=2, y=2)
    widget.event_generate("<ButtonRelease-1>", x=2, y=2)


def test_toolbar_groups_dragged_and_chosen_on_the_row(app):
    bar = app.tools_row
    assert list(bar.buttons)[:5] == ["browser", "sounds", "inspect", "visuals", "piano"]
    assert {"run", "cue", "stop", "replay"} <= set(bar.buttons)
    menus = app._toolbar_commands()  # the tooltips: where it is in the menus
    assert menus["Browser"][4] == "Tools › Browser" and menus["Stop all"][4] == "Run › Stop all"
    click(bar.buttons["browser"])
    pump(app)
    assert app.browser is not None and app.browser.window.winfo_exists()
    # a drag: piano onto browser's left half goes before it
    target = bar.buttons["browser"]
    bar.drop(("item", "piano"), target, target.winfo_rootx() + 1)
    assert bar.groups()[0].items == ["piano", "browser", "sounds", "inspect", "visuals"]
    assert bar.groups()[1].items == ["beat", "sample", "fifths"]
    # a group dragged by its divider before the first group
    bar.drop(("group", 2), bar.dividers[0], 0)
    assert [g.name for g in bar.groups()][:3] == ["play", "find", "edit"]
    labels = [e[1] for e in bar.menu_entries("beat", 2)]
    assert labels[:3] == ["beat editor", "← move left", "move right →"]
    assert "to group" in labels and "group: edit" in labels and "add" in labels
    add = next(e for e in bar.menu_entries(None, 2) if e[1] == "add")[3]
    next(e for e in add if e[1] == "console")[2]()
    assert bar.groups()[2].items[-1] == "console" and "console" in bar.buttons
    next(e for e in bar.menu_entries(None, 0) if e[1] == "move group right →")[2]()
    assert [g.name for g in bar.groups()][:2] == ["find", "play"]
    next(e for e in bar.menu_entries() if e[1] == "new group")[2]()
    assert bar.groups()[-1].name == "group 1"
    pump(app)
    shot(app, "toolbar_groups", app.toolbar)
    bar.reset()
    assert "toolbar_groups" not in app.settings and "looper" in bar.buttons
    app.set_toolbar(False)  # View > Toolbar off: the row keeps tabs, load and panic
    assert bar.buttons == {} and app.settings["toolbar_off"] and app.panic_button.winfo_ismapped()
    assert [e[1] for e in bar.menu_entries()] == ["show toolbar"]
    bar.menu_entries()[0][2]()
    assert app.show_toolbar.get() and "browser" in bar.buttons


def test_toolbar_projection_closes_on_a_second_press_only(app):
    bar = app.tools_row
    bar.store(tb.put(bar.groups(), "projection", 0))
    pump(app)

    def press():
        click(bar.buttons["projection"])

    press()
    pump(app)
    assert app.projection is not None
    press()
    pump(app)
    assert app.projection is not None and "again (F5)" in app.status_msg.get()
    press()
    pump(app)
    assert app.projection is None


def test_hover_help_inspector_and_error_hint(app):
    type_text(app, "p1 >> pluck([0, 2, (4, 6)], dur=1/2)\n\np2 >> plukc([0])\n\nx = (1")
    tab = app.tab
    pump(app, 0.3)
    box = tab.text.bbox("1.8")
    tab.hover_now(f"@{box[0] + 2},{box[1] + 2}")
    assert tab.help.shown.startswith("pluck: synth")
    tab.text.event_generate("<Motion>", x=box[0] + 300, y=box[1] + 200)
    pump(app)
    assert tab.help.shown == ""  # gone when the mouse leaves the word

    tab.text.mark_set("insert", "1.15")
    press(app, "Alt-i")
    pump(app, 0.2)
    first, second = tab.help.shown.split("\n")
    assert first == "[0, 2, (4, 6)]   list, length 3"
    assert second.startswith("0  2  (4, 6)  0  2  (4, 6)")
    assert len(tab.help.picture.find_all()) == 16 + 5  # 16 steps, five of them chords
    shot(app, "inspector", tab.help.window)
    tab.text.mark_set("insert", "1.32")
    app.inspect()
    until(app, lambda: app.status_msg.get() == "inspect: offline: lists and numbers only")

    tab.text.mark_set("insert", "5.2")
    press(app, "Control-Return")
    pump(app, 0.2)
    assert app.status_msg.get().endswith("– a ) is missing")
    assert "hint: a ) is missing" in app.logbox.get("1.0", "end")


def test_tutorials_examples_and_cheat_sheet(app):
    assert [t.split(" · ")[0] for t, _ in learn.files("tutorials")] == [
        str(n) for n in range(1, 19)
    ]
    assert [t for t, _ in learn.files("tutorials")][:2] == ["1 · First sound", "2 · Drums"]
    assert len(learn.files("examples")) == 12
    app.lesson_palette("tutorials")
    pump(app)
    app.palette.entry.event_generate("<Return>")
    pump(app)
    assert len(app.tabs) == 2 and app.tab.get_text().startswith("# 1 · First sound")
    assert app.tab.document.path is None and not app.tab.document.dirty
    shot(app, "tutorial")
    from jamcoder.backends.supercollider.language import TEMPLATE

    # the lesson on own synths plays the synth one makes in it
    app.backend.load_synth("buzz", TEMPLATE.format(name="buzz"), lambda ok, text: None)
    for path in (learn.DIR.parent / "synth_files").glob("*.scd"):  # JamCoder's own
        app.backend.load_synth(path.stem, path.read_text(), lambda ok, text: None)
    for _, path in [*learn.files("tutorials"), *learn.files("examples")]:
        problems = app.backend.language.lint(path.read_text())
        assert problems == [], path.name
    app.open_lesson(learn.CHEATSHEET)
    assert app.tab.get_text().startswith("# Cheat sheet")


def test_the_guides_of_jamcoders_synths(app):
    for _, path in learn.files("synths"):
        code = (path.parents[2] / "synth_files" / f"{path.stem}.scd").read_text()
        app.backend.load_synth(path.stem, code, lambda ok, text: None)
        assert app.backend.language.lint(path.read_text()) == [], path.name
    pump(app)
    app.show_browser("synths")
    pump(app)
    browser = app.browser
    browser.synths.selection_set("jc_drum")
    browser.open_guide()
    assert app.tab.get_text().startswith("# jc_drum · Drums")
    tabs = len(app.tabs)
    browser.synths.selection_set("pluck")
    browser.open_guide()  # Renardo's have none
    assert len(app.tabs) == tabs


def test_log_and_status_can_be_selected_and_copied(app):
    assert "offline, no sound" in app.logbox.get("1.0", "end")  # why nothing sounds
    app.clear_log()
    app.log("first line\nsecond line")
    app.say("line 3: NameError: nope")
    pump(app)
    log = app.logbox
    log.event_generate("<Button-1>", x=5, y=5)
    pump(app)
    assert app.root.focus_get() is log
    log.tag_remove("sel", "1.0", "end")
    log.tag_add("sel", "1.0", "1.5")
    log.event_generate("<<Copy>>")
    assert app.root.clipboard_get() == "first"
    log.event_generate("<Control-a>")
    log.event_generate("<<Copy>>")
    assert "first line\nsecond line" in app.root.clipboard_get()
    log.insert("end", "typed")  # still read-only
    assert "typed" not in log.get("1.0", "end")

    status = app.msg_label
    assert status.get() == "line 3: NameError: nope" and status.cget("state") == "readonly"
    status.focus_set()
    status.selection_range(8, "end")
    status.event_generate("<<Copy>>")
    assert app.root.clipboard_get() == "NameError: nope"
    app.copy(app.status_msg.get())
    assert app.root.clipboard_get() == "line 3: NameError: nope"


def test_console_show_hide_and_auto_hide(app, tmp_path):
    until(app, lambda: app._console_shown() and app.log_frame.winfo_ismapped())
    assert app.console_side == "right"  # a first start: beside the editor
    app.set_console_side("right")
    until(app, lambda: app.log_frame.winfo_ismapped())
    assert app.console_side == "right" and app.split.panes()[-1] == str(app.docks["right"])
    assert app.log_frame.winfo_rootx() > app.notebook.winfo_rootx() + 300
    assert abs(app.log_frame.winfo_height() - app.notebook.winfo_height()) <= 2
    app.log("hello console")
    app.set_console_size(300)
    until(app, lambda: abs(app.log_frame.winfo_width() - 300) <= 2)
    shot(app, "console_right")
    app.set_console_side("bottom")  # the text moves along
    until(app, lambda: app.pane.panes()[-1] == str(app.docks["bottom"]))
    assert len(app.split.panes()) == 1
    assert "hello console" in app.logbox.get("1.0", "end")
    assert library.load_settings(tmp_path / "cfg")["console_side"] == "bottom"
    app.set_console_size(260)
    until(app, lambda: abs(app.log_frame.winfo_height() - 260) <= 2)  # the handle moved
    editor = app.notebook.winfo_height()
    app.tab.text.focus_force()
    app.tab.text.event_generate("<F4>")  # hidden for good
    until(app, lambda: not app._console_shown() and app.notebook.winfo_height() > editor + 200)
    assert library.load_settings(tmp_path / "cfg")["console"] is False
    app.toggle_console()
    until(app, lambda: app._console_shown() and abs(app.log_frame.winfo_height() - 260) <= 2)

    for auto in app.autohide.values():  # the same steps, shorter waits
        auto.dwell, auto.linger = 0.05, 0.15
    stays = 0.35  # longer than dwell plus linger and a few ticks
    app.auto_hide["bottom"].set(True)
    app._auto_hide_toggled("bottom")
    until(app, lambda: not app._console_shown())
    for edge in ("bottom", "right"):  # measuring works wherever the pointer is
        assert app._pointer(edge)[0] in (True, False)
    away = (False, False, False)
    where = {"bottom": (True, False, False), "right": away}  # it rests at the bottom edge
    app._pointer = lambda edge: where[edge]
    until(app, app._console_shown)
    until(app, lambda: abs(app.log_frame.winfo_height() - 260) <= 2)
    where["bottom"] = (False, True, False)  # over the panels: they stay
    pump(app, stays)
    assert app._console_shown()
    where["bottom"] = away  # back in the editor
    until(app, lambda: not app._console_shown())
    app.toggle_console()  # F4 still shows it for good
    until(app, app._console_shown)
    where["bottom"] = away
    pump(app, stays)
    assert app._console_shown()
    saved = library.load_settings(tmp_path / "cfg")
    assert saved["auto_hide_bottom"] is True and saved["console"] is True
    assert "auto_hide_right" not in saved  # the right edge is another switch
    app.auto_hide["bottom"].set(False)
    app._auto_hide_toggled("bottom")
    until(app, app._console_shown)
    app.set_console_side("right")  # back beside the editor, as wide as before
    until(app, lambda: app.split.panes()[-1] == str(app.docks["right"]))
    assert list(app.pane.panes()) == [str(app.split)]
    until(app, lambda: abs(app.log_frame.winfo_width() - 300) <= 2)
    # the right edge hides and shows the console alone
    app.auto_hide["right"].set(True)
    app._auto_hide_toggled("right")
    until(app, lambda: list(app.split.panes()) == [str(app.notebook)])
    where["bottom"] = (True, False, False)  # the bottom edge does not bring it
    pump(app, stays)
    assert not app._console_shown()
    where.update(bottom=away, right=(True, False, False))
    until(app, app._console_shown)
    until(app, lambda: abs(app.log_frame.winfo_width() - 300) <= 2)
    where["right"] = away
    until(app, lambda: not app._console_shown())
    app.auto_hide["right"].set(False)
    app._auto_hide_toggled("right")
    until(app, app._console_shown)
    app.toggle_console()
    until(app, lambda: list(app.split.panes()) == [str(app.notebook)])


def test_a_dialog_is_open_once_and_the_browser_fills_on_connect(app):
    first = app.show_settings()
    assert app.show_settings() is first and app.projection_settings() is app.projection_settings()
    first.close()
    pump(app)
    assert app.show_settings() is not first
    app.settings_dialog.close()
    app.projection_dialog.close()

    app.show_browser("Synths")
    pump(app)
    browser = app.browser
    known = dict(app.backend.language.synths)
    app.backend.language.synths = {}
    browser.show_synths()
    assert not browser.synths.get_children()
    app.backend.language.synths = known
    app._dispatch("synths", {"synths": [{"name": name} for name in known]})
    pump(app)
    assert browser.synths.get_children()  # as after a late connection


def test_midi_status_not_green_after_the_runtime_is_gone(app):
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    pump(app)
    state = {**app.backend.apc.snapshot(), "name": "APC mini mk2", "connected": True}
    app.post("controller", state)
    until(app, lambda: app.midi_label.cget("fg") == app.theme["fg"])
    app.post("status", {"backend": "renardo", "connected": False, "state": "lost"})
    until(app, lambda: app.midi_label.cget("fg") == app.theme["muted"])
    assert "connected" not in app.status_midi.get()


def test_osc_window_shows_the_stream_while_open(app):
    assert app.backend.osc_wanted is False
    type_text(app, "p1 >> pluck([0, 4])\nd1 >> play('x-o-')")
    app.run(blocks.find_block)
    app.set_osc_side("window")
    window = app.show_osc()
    assert window is not None and app.backend.osc_wanted is True
    assert app.show_osc() is window  # one window
    until(app, lambda: any("/s_new pluck" in line for line in window.lines()))
    lines = window.lines()
    assert any("/g_new" in line for line in lines) and "+0.250" in lines[0]
    assert window.count.get().isdigit()
    shot(app, "osc_window", window.window)
    window.wanted.set("play")
    window.clear()
    until(app, lambda: window.lines() and all("play" in line for line in window.lines()))
    window.paused.set(True)
    shown = window.lines()
    pump(app, 1.2)  # a beat or two of the fake clock
    assert window.lines() == shown
    window.close()
    assert app.osc_window is None and app.backend.osc_wanted is False
    assert not app.osc_on.get()  # closed by hand: off


def test_osc_stream_docks_beside_or_below_the_console(app, tmp_path):
    type_text(app, "p1 >> pluck([0, 4])")
    app.run(blocks.find_block)
    until(app, app._console_shown)
    app.set_console_side("right")
    right, bottom = app.docks["right"], app.docks["bottom"]
    app.set_osc_side("right")
    app.tab.text.focus_force()
    press(app, "Shift-F4")  # on: under the console, half the height each
    view = app.osc_dock
    until(app, lambda: view is not None and view.winfo_ismapped() and app.backend.osc_wanted)
    assert list(right.panes()) == [str(app.log_frame), str(view)]
    until(app, lambda: abs(view.winfo_height() - app.log_frame.winfo_height()) <= 12)
    assert view.winfo_rooty() > app.log_frame.winfo_rooty()
    until(app, lambda: any("/s_new pluck" in line for line in view.lines()))
    shot(app, "osc_docked_right")
    app.set_console_side("bottom")  # console below, the stream stays at the right
    until(app, lambda: list(right.panes()) == [str(app.osc_dock)])
    assert list(bottom.panes()) == [str(app.log_frame)]
    app.set_osc_side("bottom")  # both below: side by side, half the width each
    until(app, lambda: len(bottom.panes()) == 2 and app.osc_dock.winfo_ismapped())
    assert str(right) not in app.split.panes()  # nothing at the right: no dock there
    view = app.osc_dock
    until(app, lambda: abs(view.winfo_width() - app.log_frame.winfo_width()) <= 12)
    assert view.winfo_rootx() > app.log_frame.winfo_rootx() and app.backend.osc_wanted
    shot(app, "osc_docked_bottom")
    saved = library.load_settings(tmp_path / "cfg")
    assert saved["osc"] is True and saved["osc_side"] == "bottom"
    app.toggle_console()  # the stream alone takes the whole width
    until(app, lambda: list(bottom.panes()) == [str(view)])
    app.toggle_console()
    app.set_theme("contrast")  # built again, still on and in its place
    until(app, lambda: app.osc_dock is not None and app.osc_dock.winfo_ismapped())
    assert len(app.docks["bottom"].panes()) == 2 and app.backend.osc_wanted
    press(app, "Shift-F4")  # off
    until(app, lambda: app.osc_dock is None and not app.backend.osc_wanted)
    assert list(app.docks["bottom"].panes()) == [str(app.log_frame)]


def test_keyboard_window_plays_with_keys_and_shows_the_midi_keyboard(app):
    assert app.status_keys.get() == ""
    press(app, "F9")
    window = app.keyboard_window
    assert window is not None and app.show_keyboard() is window
    window.canvas.focus_force()
    pump(app, 0.1)
    window.window.event_generate("<KeyPress-a>")  # C4
    pump(app, 0.05)
    assert app.backend.keyboard["pressed"] == [60]
    for _ in range(3):  # held: the key repeat sends up and down again and again
        window.window.event_generate("<KeyRelease-a>")
        window.window.event_generate("<KeyPress-a>")
    pump(app, 0.1)
    assert app.backend.keyboard["played"] == 1 and app.backend.keyboard["pressed"] == [60]
    until(app, lambda: app.status_keys.get() == "keys: pluck")
    window.window.event_generate("<KeyPress-Right>")  # an octave up
    window.window.event_generate("<KeyPress-w>")  # C#5
    pump(app, 0.05)
    assert app.backend.keyboard["pressed"] == [60, 73]
    degrees = sorted(
        window.canvas.itemcget(i, "text") for i in window.canvas.find_withtag("degree")
    )
    assert degrees == ["0", "7.5"]  # held keys show what Renardo plays
    shot(app, "keyboard", window.window)
    window.window.event_generate("<KeyRelease-a>")
    window.window.event_generate("<KeyRelease-w>")
    until(app, lambda: app.backend.keyboard["pressed"] == [])
    until(app, lambda: not window.remote)  # the keyboard events still queued
    assert not window.canvas.find_withtag("degree")
    for _ in range(4):  # down to octave 1: the keys drawn move along
        window.window.event_generate("<KeyPress-Left>")
    pump(app, 0.05)
    assert min(window._items) == 0 and max(window._items) == 60
    window.window.event_generate("<KeyPress-a>")  # C1
    pump(app, 0.05)
    assert window.canvas.itemcget(window.canvas.find_withtag("degree:24"), "text") == "-21"
    shot(app, "keyboard_low", window.window)
    window.window.event_generate("<KeyRelease-a>")
    until(app, lambda: app.backend.keyboard["pressed"] == [])
    for _ in range(3):
        window.window.event_generate("<KeyPress-Right>")
    pump(app, 0.05)
    assert min(window._items) == 36  # back at C2 to C7
    # what the MIDI keyboard holds lights up here too
    app.post(
        "keyboard",
        {
            **app.backend.keyboard,
            "present": True,
            "pressed": [48, 52],
            "connected": True,
            "port": "Keystation 61 MK3:Keystation 61 MK3 MIDI 1",
        },
    )
    until(app, lambda: window.remote == {48, 52})
    item = window._items[48]
    assert window.canvas.itemcget(item, "fill") == app.theme["knob"]
    assert window.canvas.itemcget(window.canvas.find_withtag("degree:52"), "text") == "-5"
    assert app.status_keys.get() == "keys: pluck · Keystation 61 MK3"
    window.synth.set("blip")
    window._synth_chosen()
    assert app.backend.keyboard["synth"] == "blip"
    assert window.length.get() == "key"  # the default: as long as the key is held
    window.length.set("controls")
    window._length_chosen()
    assert app.backend.keyboard["hold"] is False
    until(app, lambda: window.length.get() == "controls")
    window.window.event_generate("<KeyPress-s>")
    pump(app, 0.05)
    window.close()  # a key still down is let go
    assert app.keyboard_window is None and app.backend.keyboard["pressed"] == []


def test_a_held_note_ends_when_ctrl_is_down_as_it_is_let_go(app):
    press(app, "F9")
    window = app.keyboard_window
    window.canvas.focus_force()
    pump(app, 0.1)
    window.window.event_generate("<KeyPress-a>")
    pump(app, 0.05)
    assert app.backend.keyboard["pressed"] == [60]
    window.window.event_generate("<KeyRelease-a>", state=0x4)  # Ctrl went down meanwhile
    until(app, lambda: app.backend.keyboard["pressed"] == [])
    window.window.event_generate("<KeyPress-a>")  # and it plays again
    pump(app, 0.05)
    assert app.backend.keyboard["pressed"] == [60]
    window.window.event_generate("<KeyRelease-a>")


def test_keyboard_events_while_the_synth_list_is_open(app):
    """The focus in the open list of a combobox (a widget Tk made itself):
    Tk's focus_get fails there with KeyError('popdown')."""
    window = app.show_keyboard()
    pump(app, 0.1)
    box = window.synth_box
    window.window.tk.call("ttk::combobox::Post", str(box))
    pump(app, 0.1)
    listbox = f"{box}.popdown.f.l"
    window.window.tk.call("focus", "-force", listbox)
    pump(app, 0.05)
    from jamcoder.widgets import focused

    assert focused(window.window) is box
    window.show_state({"pressed": [60], "synth": "saw", "hold": True})
    window.window.tk.call("ttk::combobox::Unpost", str(box))
    window.close()


def test_keyboard_counts_in_renardos_scale_until_one_is_chosen(app):
    app.backend.stop()  # its clock would say its own scale between the test's
    pump(app, 0.6)  # its last beat is through
    window = app.show_keyboard()
    assert "minor" in window.scale_box.cget("values")
    canvas = window.canvas
    minor = {"scale": "minor", "scale_steps": [0, 2, 3, 5, 7, 8, 10], "root": 2}
    app.post("clock", {"bpm": 120, "beat": 0, "bar": 1, "beats_per_bar": 4, **minor})
    until(app, lambda: window.scale_name.get() == "minor")
    assert window.root_text.get() == "D"
    white = app.theme["fg"]
    assert canvas.itemcget(window._items[65], "fill") == white  # F: in D minor
    assert canvas.itemcget(window._items[64], "fill") == white  # E: in it, too
    assert canvas.itemcget(window._items[71], "fill") != white  # B: not (Bb is)
    black = app.theme["bg"]
    assert canvas.itemcget(window._items[70], "fill") != black  # Bb: lighter
    assert canvas.itemcget(window._items[66], "fill") == black
    window._note(62, True)
    assert canvas.itemcget(canvas.find_withtag("degree:62"), "text") == "0"  # D is the root
    assert len(canvas.find_withtag("root")) == 5  # D in every octave shown
    shot(app, "keyboard_scale", window.window)
    window._note(62, False)
    window.scale_name.set("major")  # chosen here: it holds while Renardo stays
    window._scale_chosen()
    window.root_text.set("C")
    window._root_chosen()
    app.post("clock", {"bpm": 120, "beat": 1, "bar": 1, "beats_per_bar": 4, **minor})
    pump(app, 0.05)
    assert window.scale_name.get() == "major" and window.key_root == 0
    assert canvas.itemcget(window._items[71], "fill") == white  # B: in C major
    assert canvas.itemcget(window._items[70], "fill") == black
    app.backend.execute('Scale.default = Scale.minor\nRoot.default = "E"')
    assert app.backend.root == 4
    app.post("clock", {**minor, "root": 4, "bpm": 120, "beat": 2, "bar": 1, "beats_per_bar": 4})
    until(app, lambda: window.root_text.get() == "E")  # Renardo changed: it wins again
    window.close()


def test_keyboard_recording_becomes_a_player(app, monkeypatch):
    clock = [5.0]  # the fake clock's beat, moved by hand
    monkeypatch.setattr(app.backend, "beat", lambda: clock[0])
    type_text(app, "d1 >> play('x-o-')")
    window = app.show_keyboard()
    assert window.grid.get() == "off"  # as played, unless asked
    window.grid.set("1/4")  # here on sixteenths
    window.canvas.focus_force()
    pump(app, 0.1)

    def key(keysym, beat, up_beat):
        clock[0] = beat
        window.window.event_generate(f"<KeyPress-{keysym}>")
        pump(app, 0.01)
        clock[0] = up_beat
        window.window.event_generate(f"<KeyRelease-{keysym}>")
        pump(app, 0.06)  # past the key repeat's wait

    window.window.event_generate("<KeyPress-space>")  # record from beat 8 on
    pump(app, 0.05)
    assert window.rec_text.get() == "■ stop" and "count-in" in window.rec_state.get()
    key("d", 6.0, 6.5)  # in the count-in: heard, not recorded
    key("a", 8.02, 9.0)  # C4 on the one
    key("d", 9.0, 9.5)  # E4
    key("g", 10.5, 12.0)  # G4
    until(app, lambda: window.rec_state.get() == "recording · 3 notes")
    shot(app, "keyboard_recording", window.window)
    clock[0] = 12.5
    window.window.event_generate("<KeyPress-space>")  # stop
    until(app, lambda: "k1 >> pluck(" in app.tab.get_text())
    assert app.tab.get_text() == (
        "d1 >> play('x-o-')\n"
        "k1 >> pluck([0, 2, 4], dur=[1, 3/2, 3/2], sus=[1, 1/2, 3/2], amp=0.79,"
        " scale=Scale.major)"
    )  # two bars, as the last key went up after the first; velocity 100 is amp 0.79
    assert window.rec_text.get() == "● rec" and app.status_msg.get().startswith(
        "k1: 1 bar recorded"
    )
    app.run(blocks.find_block)
    until(app, lambda: "k1" in app.backend.players)


def test_the_arpeggio_goes_into_the_code(app):
    type_text(app, "d1 >> play('x-o-')")
    window = app.show_keyboard()
    window.canvas.focus_force()
    pump(app, 0.1)
    window.window.event_generate("<Alt-F9>")  # on: its row shows
    until(app, lambda: app.backend.keyboard["arp"]["on"])
    assert window.arp_row.winfo_manager() == "pack"
    window.arp_pattern.set("down")
    window._arp_changed()
    assert app.settings["arp"]["pattern"] == "down"  # kept for the next start
    for keysym in ("a", "d", "g"):
        window.window.event_generate(f"<KeyPress-{keysym}>")
        pump(app, 0.01)
    until(app, lambda: len((app._keyboard_state or {}).get("arp", {}).get("steps", [])) == 3)
    shot(app, "keyboard_arp", window.window)
    window.window.event_generate("<Alt-Shift-F9>")  # → code: a player takes over
    until(app, lambda: "a1 >> pluck(" in app.tab.get_text())
    assert "a1 >> pluck([4, 2, 0], dur=1/4, sus=1/8, amp=0.79" in app.tab.get_text()
    until(app, lambda: "a1" in app.backend.players)
    until(app, lambda: "plays the arpeggio" in app.status_msg.get())
    for keysym in ("a", "d", "g"):
        window.window.event_generate(f"<KeyRelease-{keysym}>")
    pump(app, 0.06)  # past the key repeat's wait
    window.arp_to_code.set("only insert")
    window._arp_changed()
    for keysym in ("a", "d"):
        window.window.event_generate(f"<KeyPress-{keysym}>")
        pump(app, 0.01)
    until(app, lambda: len(app._keyboard_state["arp"]["steps"]) == 2)
    app.arp_to_code()
    until(app, lambda: "a2 >> pluck(" in app.tab.get_text())
    assert "a2" not in app.backend.players  # waits for Ctrl+Enter
    window.window.event_generate("<Alt-F9>")  # off: the row goes
    until(app, lambda: not app.backend.keyboard["arp"]["on"])
    assert not window.arp_row.winfo_manager()


def test_a_riff_goes_into_the_code(app):
    window = app.show_keyboard()
    window.toggle_arp()
    assert "trance" in window.arp_pattern_box.cget("values")
    window.arp_pattern.set("tresillo")  # as long as the longest name
    window.arp_octaves.set("2")
    window.arp_to_code.set("only insert")
    window._arp_changed()
    for note in (60, 64, 67):
        window._note(note, True)
    until(app, lambda: len((app._keyboard_state or {}).get("arp", {}).get("steps", [])) == 16)
    assert window.arp_pattern.get() == "tresillo"
    shot(app, "keyboard_riff", window.window)
    app.arp_to_code()
    until(app, lambda: "a1 >> pluck(" in app.tab.get_text())
    assert "P[0, 7].arp([0, 2, 4, 0, 2, 4, 0, 2])" in app.tab.get_text()


def test_a_recorded_arpeggio_short(app):
    app.settings["arp"] = {"record": "short"}
    notes = [{"beat": i / 4, "note": (60, 64)[i % 2], "velocity": 127, "length": 0.25}
             for i in range(16)]  # fmt: skip
    app._recorded({"notes": notes, "bars": 1, "beats_per_bar": 4.0, "arp": {"rate": 0.25}})
    assert "k1 >> pluck(P[0, 2].duplicate(8), dur=1/4, scale=Scale.major)" in app.tab.get_text()


def test_the_console_says_what_it_is_and_clears(app):
    bar = app.log_frame.winfo_children()[0]
    label, clear = bar.winfo_children()
    assert label.cget("text") == "Console" and clear.cget("text") == "clear"
    app.log("hello\n")
    until(app, lambda: "hello" in app.logbox.get("1.0", "end"))
    clear.event_generate("<Button-1>")
    assert app.logbox.get("1.0", "end").strip() == ""


def test_own_samples_stand_out_in_the_browser_and_loops_go_in_as_loop(app, tmp_path):
    from test_library import write_wav

    write_wav(tmp_path / "p1-beat.wav")
    files = app.backend.samples["x"]["files"]
    files.append({"index": len(files), "name": "p1-beat.wav", "path": str(tmp_path / "p1-beat.wav"),
                  "own": True})  # fmt: skip
    app.show_browser("Samples")
    pump(app, 0.2)
    browser = app.browser
    rows = {browser.chars.item(i, "values")[0]: i for i in browser.chars.get_children()}
    assert "own" in browser.chars.item(rows["x"], "tags")
    assert "own" in browser.chars.item(rows["loops/"], "tags")
    assert "own" not in browser.chars.item(rows["o"], "tags")
    browser.sample_query.set("beat")  # found by the file's name
    pump(app)
    assert [browser.chars.item(i, "values")[0] for i in browser.chars.get_children()] == [
        "x", "loops/"
    ]  # fmt: skip
    browser.chars.selection_set(browser.chars.get_children()[0])
    pump(app)
    last = browser.files.get_children()[-1]
    assert "own" in browser.files.item(last, "tags")
    assert "own" not in browser.files.item(browser.files.get_children()[0], "tags")
    browser.files.selection_set(last)
    pump(app)
    shot(app, "browser_own", browser.window)
    browser.chars.selection_set(browser.chars.get_children()[1])
    pump(app)
    browser.files.selection_set("0")
    pump(app)
    browser.preview_sample()
    assert app.backend.previews[-1] == ("file", "")
    assert browser.sample_info.cget("text").endswith('loop("loops/beat")')
    browser.insert_sample()
    assert app.tab.get_text() == 'l1 >> loop("loops/beat", dur=4)'


def test_synths_group_by_role_and_are_found_by_what_they_are(app):
    from jamcoder.synth_check import Result

    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.get_children())
    assert browser.synths.set("acidbass", "role") == "Bass"
    assert browser.synths.set("acidbass", "load") == "●○○"  # measured: synth_info.json
    assert "like TB-303" in browser.synths.set("acidbass", "sound")
    browser.synth_group.set("role")
    browser.show_synths()
    heads = browser.synths.get_children()
    assert "§Bass" in heads and browser.synths.parent("acidbass") == "§Bass"
    assert browser.selected_synth() is not None  # a synth chosen, not a heading
    browser.queries["synth"].set("303")  # a search word
    assert browser.synths.get_children("§Bass") == ("acidbass",)
    browser.queries["synth"].set("wide")  # a preset's name: its synth, with it
    assert browser.synths.get_children("§Pad") == ("pads",)
    assert browser.selected_synth() == ("pads", None) and browser._preset_names == ["wide"]
    app._synths_checked({"mine": Result("mine", load=20.0)})  # one's own: the synth check
    assert browser._load("mine") == 20.0
    tip = browser._synth_tip("acidbass")
    assert "load: light" in tip
    assert "LFPulse" in tip and "sus=1" in tip  # how it is built, its parameters
    assert browser._preset_tip("p0").startswith("pads:wide\n")
    browser.queries["synth"].set("")
    browser.window.update()
    shot(app, "browser_synth_groups", browser.window)
    browser.synth_group.set("name")


def test_synths_effects_and_scales_have_search_favourites_and_insert(app, tmp_path):
    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.get_children() and browser.scale_list.get_children())
    every = len(browser.synths.get_children())
    browser.queries["synth"].set("pad")
    assert set(browser.synths.get_children()) >= {"pads"} and (
        len(browser.synths.get_children()) < every
    )
    browser.synths.selection_set("pads")
    browser.window.update()
    star = [w for w in browser.frames["Synths"].winfo_children()[0].winfo_children()
            if isinstance(w, ttk.Button) and w.cget("text") == "★"][0]  # fmt: skip
    star.invoke()
    assert browser.synths.set("pads", "★") == "★"
    browser.queries["synth"].set("")
    browser.only["synth"].set(True)
    browser.show_synths()
    assert browser.synths.get_children() == ("pads",)
    assert browser._preset_names == ["wide", "dark"]  # its presets, below
    assert browser.synths.set("pads", "presets") == "2"
    shot(app, "browser_synths", browser.window)

    app.show_browser("Effects")
    browser.queries["effect"].set("reverb")  # found by what it does, too
    assert "room" in browser.effects.get_children()
    browser.effects.selection_set("room")
    browser._favourite("effect", "room", browser.show_effects, browser.effects)
    browser.only["effect"].set(True)
    browser.queries["effect"].set("")
    assert browser.effects.get_children() == ("room",)
    plays = [w for w in browser.frames["Effects"].winfo_children()[0].winfo_children()
             if isinstance(w, ttk.Button) and w.cget("text") == "▶ play"]  # fmt: skip
    assert plays[0].instate(["disabled"])  # nothing to hear, but in its place

    app.show_browser("Scales")
    browser.queries["scale"].set("minorpent")
    assert browser.scale_list.get_children() == ("minorPentatonic",)
    browser.scale_list.selection_set("minorPentatonic")
    browser.insert_scale()
    assert "Scale.default = Scale.minorPentatonic" in app.tab.get_text()
    from jamcoder import library

    kept = library.Favorites(tmp_path / "cfg" / "favorites.json")
    assert kept.names("synth") == {"pads"} and kept.names("effect") == {"room"}
    browser.close()


def test_panic_keys_with_any_layout(app):
    """Shift turns the period into ':' (German) or '>' (US): both are panic."""
    text = app.tab.text
    text.focus_force()
    pump(app)
    for keysym in ("colon", "greater"):
        text.event_generate("<KeyPress>", keysym=keysym, state=0x5)  # Shift+Control
        pump(app)
    assert app.backend.panics == 2


def test_keyboard_synth_list_jumps_to_a_letter(app):
    press(app, "F9")
    window = app.keyboard_window
    window.synth_box.configure(values=["ambi", "keys", "pads", "piano", "pluck", "saw"])
    window.synth_box.focus_force()
    pump(app, 0.1)
    played = app.backend.keyboard["played"]
    window.synth_box.event_generate("<KeyPress>", keysym="p")
    pump(app, 0.05)
    assert window.synth.get() == "pads" and app.backend.keyboard["synth"] == "pads"
    assert app.backend.keyboard["played"] == played  # a letter here plays no note
    window.synth_box.event_generate("<KeyPress>", keysym="p")  # p again: the next one
    pump(app, 0.05)
    assert window.synth.get() == "piano"
    # the open list: the letter moves the highlight, Enter chooses
    app.root.tk.call("ttk::combobox::Post", window.synth_box)
    pump(app, 0.1)
    listbox = window.synth_box.tk.eval(f"ttk::combobox::PopdownWindow {window.synth_box}") + ".f.l"
    app.root.tk.call("focus", "-force", listbox)
    app.root.tk.call("event", "generate", listbox, "<KeyPress>", "-keysym", "s")
    pump(app, 0.05)
    assert app.root.tk.splitlist(app.root.tk.call(listbox, "curselection")) == (5,)
    app.root.tk.call("event", "generate", listbox, "<KeyPress>", "-keysym", "Return")
    pump(app, 0.1)
    assert window.synth.get() == "saw" and app.backend.keyboard["synth"] == "saw"


def test_right_click_on_a_sample_opens_its_folder(app, tmp_path, monkeypatch):
    from test_library import write_wav

    from jamcoder import reveal

    write_wav(tmp_path / "p1-beat.wav")
    files = app.backend.samples["x"]["files"]
    files.append({"index": len(files), "name": "p1-beat.wav", "path": str(tmp_path / "p1-beat.wav"),
                  "own": True})  # fmt: skip
    shown = []
    monkeypatch.setattr(reveal, "show", lambda path, failed=None: shown.append(path) or True)
    app.show_browser("Samples")
    pump(app, 0.2)
    browser = app.browser
    browser.sample_query.set("beat")
    pump(app)
    previews = len(app.backend.previews)
    first = browser.chars.get_children()[0]
    browser.chars.see(first)
    pump(app)
    x, y, _w, h = browser.chars.bbox(first)
    browser.chars.event_generate("<Button-3>", x=x + 5, y=y + h // 2)
    pump(app)
    browser._sample_menu.unpost()
    assert browser.selected_char() == "x"
    browser.open_sample_folder()  # the menu's entry; no file chosen: the char's first
    assert shown and shown[-1].endswith(".wav")
    browser.files.selection_set(browser.files.get_children()[-1])
    pump(app)
    browser.open_sample_folder()
    assert shown[-1] == str(tmp_path / "p1-beat.wav")
    assert len(app.backend.previews) == previews  # neither the right click nor choosing plays


def test_a_right_click_on_a_synth_opens_its_file(app, monkeypatch, tmp_path):
    from jamcoder import reveal

    scd = tmp_path / "pads.scd"
    scd.write_text("SynthDef(\\pads, {}).add;")
    app.backend.language.synth_files = {"pads": str(scd)}
    opened, shown = [], []
    monkeypatch.setattr(reveal, "open_file", lambda path, failed=None: opened.append(path) or True)
    monkeypatch.setattr(reveal, "show", lambda path, failed=None: shown.append(path) or True)
    app.show_browser("Synths")
    pump(app, 0.2)
    browser = app.browser
    row = next(r for r in browser.synths.get_children() if r == "pads")
    browser.synths.see(row)
    pump(app)
    x, y, _w, h = browser.synths.bbox(row)
    browser.synths.event_generate("<Button-3>", x=x + 5, y=y + h // 2)
    pump(app)
    browser._synth_menu.unpost()
    assert browser.selected_synth() == ("pads", None)
    assert browser._synth_menu.entrycget(0, "state") == "normal"
    browser.open_synth_file()  # in a tab of JamCoder, with SuperCollider's colours
    pump(app)
    assert app.tab.document.path == scd.resolve()
    assert app.tab.language.name == "supercollider"
    browser.open_synth_folder()
    assert opened == [] and shown == [str(scd)]
    tabs = len(app.tabs)
    browser.synths.selection_set("pluck")  # no file: nothing to open, it says so
    pump(app)
    browser.open_synth_file()
    assert len(app.tabs) == tabs


def test_a_right_click_on_an_effect_opens_its_file_and_the_definition(app, monkeypatch, tmp_path):
    from jamcoder import reveal

    scd, source = tmp_path / "MoogFF.scd", tmp_path / "effects.py"
    scd.write_text("SynthDef.new(\\MoogFF, {}).add;")
    source.write_text("fx = effect_manager.new(...)")
    name = sorted(app.backend.language.effects)[0]
    app.backend.language.effect_files = {name: str(scd)}
    app.backend.language.effects_source = str(source)
    opened = []
    monkeypatch.setattr(reveal, "open_file", lambda path, failed=None: opened.append(path) or True)
    app.show_browser("Effects")
    pump(app, 0.2)
    browser = app.browser
    browser.effects.see(name)
    pump(app)
    x, y, _w, h = browser.effects.bbox(name)
    browser.effects.event_generate("<Button-3>", x=x + 5, y=y + h // 2)
    pump(app)
    browser._effect_menu.unpost()
    assert browser._selected(browser.effects) == name
    assert [browser._effect_menu.entrycget(i, "state") for i in range(3)] == ["normal"] * 3
    browser._effect_menu.invoke(0)  # the .scd in a tab
    pump(app)
    assert app.tab.document.path == scd.resolve()
    browser._effect_menu.invoke(2)  # the Python definition: in the system's program
    assert opened == [str(source)]


def test_shift_f9_steps_through_the_live_synths_without_the_window(app):
    from jamcoder import combo_jump

    names = [s["name"] for s in app.backend.synths()]
    start = (app._keyboard_state or {}).get("synth", "")  # nothing yet: the first one
    assert app.keyboard_window is None
    press(app, "Shift-F9")
    first = app.backend.keyboard["synth"]
    assert first == combo_jump.step(names, start, 1)
    assert app.keyboard_window is None  # no window comes up
    press(app, "Shift-F9")  # again at once: on from our own pick
    assert app.backend.keyboard["synth"] == names[(names.index(first) + 1) % len(names)]
    press(app, "Control-Shift-F9")
    assert app.backend.keyboard["synth"] == first
    press(app, "F9")
    press(app, "Shift-F9")
    assert app.keyboard_window.synth.get() == app.backend.keyboard["synth"]
    before = app.backend.keyboard["synth"]
    window = app.keyboard_window.window
    window.focus_force()
    pump(app, 0.05)
    window.event_generate("<Shift-F9>")  # in the keyboard window too, without a note
    pump(app, 0.05)
    assert app.backend.keyboard["synth"] == combo_jump.step(names, before, 1)


def test_the_editors_scrollbar_does_not_bring_up_the_right_panels(app):
    pump(app, 0.1)
    scroll = app.tab.scroll
    x = scroll.winfo_rootx() + scroll.winfo_width() // 2
    y = scroll.winfo_rooty() + scroll.winfo_height() // 2
    app._mouse_events = True
    app._mouse = (x, y, scroll, False)
    assert app._pointer("right")[0] is False  # on its way to scroll
    text = app.tab.text
    app._mouse = (scroll.winfo_rootx() - 5, y, text, False)  # just left of it: the edge
    if scroll.winfo_rootx() - 5 >= app.root.winfo_rootx() + app.root.winfo_width() - 40:
        assert app._pointer("right")[0] is True


def test_the_browser_steps_through_its_pages_by_key(app):
    app.show_browser("Synths")
    pump(app)
    browser = app.browser
    shown = lambda: browser.notebook.tab(browser.notebook.select(), "text")  # noqa: E731
    assert shown() == "Synths"
    assert browser.window.bind("<Control-Tab>") and browser.window.bind("<Control-Prior>")
    browser.cycle(1)
    assert shown() == "Effects"
    browser.cycle(-1)
    browser.cycle(-1)
    browser.cycle(-1)
    assert shown() == "Scales"  # round at the ends
    browser.select(1)
    assert shown() == "Samples"
    browser.close()


def test_the_browser_stops_a_preview_and_on_closing(app):
    app.show_browser("Samples")
    pump(app)
    browser, previews = app.browser, app.backend.previews
    browser.stop_preview()
    assert previews[-1] == ("stop",)
    previews.clear()
    browser.close()
    assert previews == [("stop",)]  # nothing plays on behind a closed browser


def test_the_browser_works_from_the_keyboard(app):
    type_text(app, "d1 >> ")
    app.show_browser("Synths")
    pump(app, 0.2)
    browser = app.browser
    assert browser.window.focus_lastfor() is browser.synths  # the list has the keys
    browser.synths.focus_force()
    pump(app)
    first = browser.synths.get_children()[0]
    assert browser.synths.selection() == (first,)
    assert app.backend.previews == []
    browser.synths.event_generate("<Down>")
    pump(app)
    second = browser.synths.get_children()[1]
    assert browser.synths.selection() == (second,)
    browser.synths.event_generate("<space>")
    pump(app)
    assert app.backend.previews == [("synth", second, {})]
    browser.synths.event_generate("<Return>")
    pump(app)
    assert second in app.tab.get_text()
    browser.select(1)  # samples: Right goes from the characters to their files
    pump(app)
    assert browser.window.focus_lastfor() is browser.chars
    rows = {browser.chars.item(i, "values")[0]: i for i in browser.chars.get_children()}
    browser.chars.selection_set(rows["x"])
    browser.chars.focus_force()
    pump(app)
    browser.chars.event_generate("<Right>")
    pump(app)
    assert browser.window.focus_get() is browser.files and browser.files.selection()
    browser.close()


def test_a_click_on_midi_in_the_status_line_opens_the_settings(app):
    app.midi_label.event_generate("<Button-1>")
    pump(app)
    assert app.settings_dialog is not None
    app.settings_dialog.close()


APC_SET = """from apc_mini import ApcMini
apc = ApcMini()

Clock.bpm = 120  # [tempo blue]

d1 >> play("x-o-")

d1 >> play("x-o-[--]")  # [fill orange]

b1 >> bass([0, 2])
"""


def test_a_pad_controller_launches_scenes_and_stops_columns(app):
    tab = app.tab
    tab.text.insert("1.0", APC_SET)
    tab.lint_now()
    app._run_block(tab, blocks.Block(1, 2, "from apc_mini import ApcMini\napc = ApcMini()"))
    pump(app)
    app._launch_event({"scene": 1})  # the whole first row
    until(app, lambda: set(app.backend.players) == {"d1", "b1"})
    app._launch_event({"track": 1})  # stop d1's column
    until(app, lambda: set(app.backend.players) == {"b1"})


def test_soft_keys_solo_mute_select_and_a_free_pad_records(app):
    tab = app.tab
    tab.text.insert("1.0", APC_SET)
    tab.lint_now()
    app._run_block(tab, blocks.Block(1, 2, "from apc_mini import ApcMini\napc = ApcMini()"))
    pump(app)
    app._launch_event({"scene": 1})
    until(app, lambda: set(app.backend.players) == {"d1", "b1"})
    actions = []
    real = app._sound
    app._sound = lambda t, m, **a: (actions.append((m, a)), real(t, m, **a))
    app._launch_event({"track": 2, "action": "mute"})
    app._launch_event({"track": 1, "action": "solo"})
    assert [a["action"] for _m, a in actions] == ["mute", "solo"]
    app._launch_event({"track": 2, "action": "select"})
    assert app._pv_name == "b1"
    buttons = app.launch_buttons(tab, app._view_grid(tab))
    assert "playing" in buttons["tracks"]["1"] and "focus" in buttons["tracks"]["2"]
    assert 1 in buttons["scenes"]
    app._launch_event({"pad": [2, 3]})  # a free place, not armed: nothing
    assert app._loop_state == ""
    app._launch_event({"track": 2, "action": "arm"})  # arms column 2
    assert "armed" in app.launch_buttons(tab, app._view_grid(tab))["tracks"]["2"]
    app._launch_event({"pad": [2, 3]})  # a free place there: the looper records
    until(app, lambda: app._loop_state == "armed")
    loop = app.backend._loop
    app.backend._loop_beat(loop["start"])
    app.backend._loop_beat(loop["end"] - 4)
    until(app, lambda: "loop(" in tab.get_text())
    assert "# [@2,3]" in tab.get_text()
    until(app, lambda: app._view_grid(tab).at(2, 3) is not None)
    app.backend._loop_beat(loop["end"])
    until(app, lambda: app._loop_state == "")


def test_the_docked_keyboard_has_the_view_tabs_while_no_view_is_open(app):
    app.settings.setdefault("docked", {})["keyboard"] = True
    keyboard = app.show_keyboard()
    pump(app)
    tabs = [
        w.cget("text") for w in keyboard.view_bar.winfo_children() if w.winfo_class() == "Label"
    ]
    assert tabs[::-1] == ["mixer", "player", "controls", "launcher", "sequence"]
    next(w for w in keyboard.view_bar.winfo_children() if w.cget("text") == "mixer").event_generate(
        "<Button-1>"
    )
    pump(app)
    panes = list(app.pane.panes())
    assert app.mixer_view is not None and not keyboard.view_bar.winfo_children()
    assert panes.index(str(app._view_slot)) < panes.index(str(keyboard.window))  # above it
    app._close_mixer_view()
    until(app, lambda: keyboard.view_bar.winfo_children())


def test_a_strip_jumps_to_its_code_and_the_master_pans(app):
    tab = app.tab
    tab.set_text('d1 >> play("x-o-")\n\nb1 >> bass([0, 2])\n\nClock.bpm = 120\n')
    tab.lint_now()
    app._run_block(tab, blocks.Block(3, 3, "b1 >> bass([0, 2])"))
    app.show_control_view("mixer")
    until(app, lambda: app.mixer_view is not None and len(app.mixer_view.strips) >= 1)
    strip = next(s for s in app.mixer_view.strips if s.title.cget("text") == "b1")
    tab.text.mark_set("insert", "5.0")
    strip.jumps["code"].event_generate("<Button-1>")
    assert tab.text.index("insert") == "3.0"
    app.mixer_view.master_strip.knob.set(0.25)  # the master's balance, to the left
    until(app, lambda: app.backend.master["pan"] == -0.5)
    strip.jumps["view"].event_generate("<Button-1>")
    until(app, lambda: app.player_view is not None and app._pv_name == "b1")
    tab.text.mark_set("insert", "5.0")
    app.player_view.strip.jumps["code"].event_generate("<Button-1>")
    assert tab.text.index("insert") == "3.0"
    until(app, lambda: app.player_view.master_strip.pan == -0.5)


def test_the_keyboard_keeps_its_place(app):
    app.settings.setdefault("docked", {})["keyboard"] = True
    keyboard = app.show_keyboard()
    pump(app)
    assert keyboard.docked and str(keyboard.window) in app.pane.panes()
    keyboard.canvas.event_generate("<Escape>")
    pump(app)
    assert app.keyboard_window is None
    keyboard = app.show_keyboard()
    pump(app)
    keyboard.canvas.focus_force()
    pump(app)
    keyboard.canvas.event_generate("<KeyPress-F9>")  # F9 hides it, with its focus
    pump(app)
    assert app.keyboard_window is None and str(keyboard.window) not in app.pane.panes()
    app.toggle_keyboard()  # and shows it again
    pump(app)
    assert app.keyboard_window is not None and app.keyboard_window.docked
    app.keyboard_window.close()
    app.settings["docked"]["keyboard"] = False
    assert not app.show_keyboard().docked  # a window again


def test_the_grid_follows_the_controllers_bindings(app):
    tab = app.tab
    tab.text.insert(
        "1.0",
        'd1 >> play("x")\n\nd2 >> play("o")\n\nb1 >> bass([0])\n\ndrums = Group(d1, d2)\n',
    )
    tab.lint_now()
    app._controller_state = {"kind": "grid", "bound": {"1": "drums"}}
    grid = app._grid(tab)
    assert grid.columns == ["drums", "b1"] and grid.players_of(1) == ("d1", "d2")
    app.player_states.update({"d1": {}, "d2": {}, "b1": {}})
    stopped = []
    app.backend.player_action = lambda player, action: stopped.append((player, action))
    app.launch_track(1)  # the group's column: both stop
    assert sorted(p for p, _a in stopped) == ["d1", "d2"]


def test_running_a_block_sends_the_columns_again(app):
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._lights_sent)
    sent = []
    app.backend.launcher = (
        lambda columns, lights, device=None, members=None, buttons=None, dim=None: sent.append(
            columns
        )
    )
    pump(app, 0.3)
    assert sent == []  # the same grid: nothing new
    app._run_block(app.tab, blocks.Block(1, 1, "drums = Group(d1, d2)"))
    until(app, lambda: sent)  # a Group the agent did not have before gets its fader


def test_older_agent_code_is_said_in_the_status_line(app):
    app._dispatch("stale", {"running": "old", "files": "new"})
    assert app.status_msg.get() == "agent code changed: Run > Restart engine"


def test_a_group_column_sends_its_players_along(app):
    app.tab.text.insert(
        "1.0", 'd1 >> play("x")\n\nd2 >> play("-")\n\ndrums = Group(d1, d2)  # [strip]\n'
    )
    sent = []
    app.backend.launcher = (
        lambda columns, lights, device=None, members=None, buttons=None, dim=None: sent.append(
            (columns, members)
        )
    )
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: sent and sent[-1][0])  # once the text is read
    assert sent[-1] == (["drums"], {"drums": ["d1", "d2"]})  # its line has not run


def test_a_group_in_a_scene_starts_from_one_pad_and_shows_its_sum(app):
    app.tab.set_text("""drums = Group(d1, d2)  # [strip]

# [scene verse]

d1 >> play("x")

d2 >> play("-")
""")
    app.tab.lint_now()
    app.launch_clip(1, 1)
    until(app, lambda: {"d1", "d2"} <= set(app.player_states))
    until(app, lambda: app.launch_view()[1][0][2] == "playing")
    app.launch_clip(1, 1, other=True)  # and stops them together
    until(app, lambda: not {"d1", "d2"} & set(app.player_states))
    app.toggle_view("mixer")
    column = {"name": "drums", "strip": 1, "players": ["d1", "d2"], "vol": 0.8, "pan": 0.0}
    app.mixer_view.show([column], {})
    assert app.mixer_view.sums() == {"d1+d2"}


def test_player_view_follows_the_cursor_and_writes_into_the_line(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800, room=[0, 0.5])")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1 · bass"))
    params = [cell["param"] for cell in view.cells]
    assert params == ["lpf", "room"] + [""] * 12  # only what the code names
    assert not view.cells[2]["frame"].winfo_ismapped()  # no empty places
    assert not view.pages.left.winfo_ismapped()  # one page: no page bar
    assert view.cells[0]["value"].cget("text") == "800"
    assert view.cells[1]["value"].cget("text") == "pattern"  # a pattern is left alone

    view.cells[0]["knob"].set(1.0)  # lpf to the top
    pump(app)
    app._pv_add()  # the "+": a list with a search field
    picker = app._pv_picker
    picker.query.set("at")
    assert picker.shown()[0] == "atk"
    picker.pick()  # Enter: the first, with its default
    until(app, lambda: view.cells[7]["param"] == "atk")  # the synth row
    text = app.tab.get_text()
    assert "lpf=8000" in text and text.endswith(",\n    atk=0.01)")  # a line of its own
    shot(app, "player_view", view)
    app._pv_remove("atk")  # right click, *remove*
    until(app, lambda: view.cells[7]["param"] == "")
    assert app.tab.get_text().endswith("lpf=8000, room=[0, 0.5])")

    app.toggle_player_view()
    assert app._views_folded


def test_mixer_view_has_a_strip_per_column(app):
    type_text(app, "d1 >> play('x-o-')\nb1 >> bass([0, 2])")
    app.run(find_block)
    app.switch_control_view()  # Shift+F6 with no view: the mixer
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 2)
    assert [s["frame"].winfo_children()[0].cget("text") for s in view.strips] == ["d1", "b1"]
    assert view.strips[0]["buttons"]["S"].cget("fg") == app.theme["ok"]  # it plays

    view.strips[1]["fader"].set(0.5)
    until(app, lambda: view.columns[1]["vol"] == 0.5)
    until(app, lambda: view.strips[1]["value"].cget("text") == "0.35\n-9.0 dB")
    view._press(1, "M")
    until(app, lambda: view.strips[0]["buttons"]["M"].cget("fg") == app.theme["led_on"])
    view._press(2, "S")  # b1 stops
    until(app, lambda: view.strips[1]["buttons"]["S"].cget("fg") == app.theme["muted"])
    shot(app, "mixer_view", view)

    view.strips[0]["frame"].winfo_children()[0].event_generate("<Button-1>")
    until(app, lambda: app.player_view is not None)  # a name: that player, in its place
    assert app.mixer_view is None and app.player_view.title.cget("text").startswith("d1")
    app.show_control_view("mixer")
    assert app.mixer_view is not None and app.player_view is None
    app.toggle_player_view()  # folded to its head, and back as it was
    assert app.mixer_view is not None and app._views_folded
    app.toggle_player_view()
    assert app.mixer_view is not None and not app._views_folded
    app.fold_views(True)  # folded: a click on the lit tab opens it again
    app.mixer_view.tabs["mixer"].event_generate("<Button-1>")
    pump(app)
    assert app.mixer_view is not None and not app._views_folded
    app.mixer_view.tabs["mixer"].event_generate("<Button-1>")  # open: it stays
    pump(app)
    assert app.mixer_view is not None and not app._views_folded
    app.switch_control_view()  # Shift+F6: in the order of F6, F7, Shift+F7, F8
    assert app.player_view is not None and app.mixer_view is None
    app.switch_control_view()
    assert app.fixed_view is not None and app.player_view is None
    app.switch_control_view()
    assert app.launcher_view is not None and app.fixed_view is None
    app.switch_control_view()
    assert app.sequence_view is not None and app.launcher_view is None
    app.switch_control_view()
    assert app.mixer_view is not None and app.sequence_view is None


def test_knobs_on_a_var_follow_its_value_while_the_player_plays(app):
    type_text(app, "b1 >> bass([0, 2], lpf=linvar([200, 2000], 8), room=[0, 0.5])")
    app.run(find_block)
    app.backend.now_values.update({("b1", "lpf"): 1000.0, ("b1", "room"): 0.5})
    app.toggle_player_view()
    view = app.player_view
    lpf = view.cells[0]
    until(app, lambda: lpf["value"].cget("text") == "linvar 1000")
    assert lpf["knob"].untouched and 0.4 < lpf["knob"].value < 0.5  # 1000 Hz, log scale
    room = next(c for c in view.cells if c["name"].cget("text") == "room")
    until(app, lambda: room["value"].cget("text") == "pattern 0.5")
    lpf["knob"].set(0.1)  # locked: the var stays in the line
    pump(app)
    assert "lpf=linvar([200, 2000], 8)" in app.tab.text.get("1.0", "1.end")
    shot(app, "player_view_follow", view)


def test_a_device_in_the_instrument_role_writes_into_the_line(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800, atk=0.1)\np1 >> pluck([0])")
    app.tab.text.mark_set("insert", "1.3")
    app.tab._cursor_moved()
    until(app, lambda: app.backend.pages and app.backend.pages[-1][0] == "b1")
    values = app.backend.pages[-1][1]  # what the device must catch: lpf, the code's
    assert values["fader"][0] is None  # the volume is the mixer's: b1 has no strip yet
    assert 0.35 < values["knob"][1] < 0.4 and not any(
        values["knob"][2:]
    )  # 800 Hz (log), the rest free
    app._dispatch("instrument", {"control": "knob", "slot": 2, "value": 1.0, "device": "nano"})
    app._dispatch("instrument", {"control": "fader", "slot": 2, "value": 0.5, "device": "nano"})
    pump(app)
    assert app.tab.text.get("1.0", "1.end") == "b1 >> bass([0, 2], lpf=8000, atk=1)"

    app._dispatch("nav", {"action": "track_next", "mode": "player", "column": "", "device": "nano"})
    until(app, lambda: app.backend.pages[-1][0] == "p1")
    app._dispatch("nav", {"action": "mode", "mode": "mixer", "column": "", "device": "nano"})
    until(app, lambda: app.mixer_view is not None and app.player_view is None)
    app._dispatch("nav", {"action": "mode", "mode": "player", "column": "", "device": "nano"})
    until(app, lambda: app.player_view is not None and app.mixer_view is None)


def test_a_running_player_hears_a_device_while_its_control_still_turns(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800)")
    app.run(find_block)
    pump(app)
    heard = []
    for step in range(12):  # a knob turning: a message every 20 ms for 240 ms
        unit = 0.4 + step * 0.05
        app._dispatch("instrument", {"control": "knob", "slot": 2, "value": unit, "device": "n"})
        pump(app, 0.02)
        heard.append(app.backend.values.get(("b1", "lpf")))
    assert any(value is not None for value in heard[:8])  # not only once it stops
    pump(app, 0.15)
    written = app.tab.text.get("1.0", "1.end").split("lpf=")[1].rstrip(")")
    assert app.backend.values[("b1", "lpf")] == float(written)  # the last value at the end


def test_views_are_as_high_the_mixer_frames_the_cursors_player_pickups_light_up(app):
    type_text(app, "d1 >> play('x-o-')\nb1 >> bass([0, 2])")
    app.run(find_block)
    app.toggle_player_view()
    until(app, lambda: app.player_view.winfo_height() > 1)
    pump(app, 0.2)
    high = app.player_view.winfo_height()
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 2)
    pump(app, 0.2)
    assert abs(view.winfo_height() - high) <= 2  # switching moves nothing
    assert view.focus == "b1"  # the cursor is in b1's line
    frames = [s["frame"].cget("highlightbackground") for s in view.strips]
    assert frames == [app.theme["panel"], app.theme["fg"]]
    app.tab.text.mark_set("insert", "1.2")
    app.tab._cursor_moved()
    until(app, lambda: view.focus == "d1")

    app._dispatch("pickup", {"mode": "mixer", "control": "fader", "slot": 2, "device": "n"})
    assert view.strips[1]["fader"].canvas.cget("bg") == app.theme["flash"]
    until(app, lambda: view.strips[1]["fader"].canvas.cget("bg") == app.theme["panel"])
    shot(app, "mixer_focus", view)
    app.show_control_view("player")
    app._dispatch("pickup", {"mode": "player", "control": "knob", "slot": 2, "device": "n"})
    assert app.player_view.cells[0]["knob"].canvas.cget("bg") == app.theme["flash"]


def test_the_control_of_the_parameter_at_the_cursor_has_a_frame(app):
    line = "b1 >> bass([0, 2], amp=0.5, lpf=800, chop=4)"
    type_text(app, line)
    app.toggle_player_view()
    view = app.player_view
    tab, fg = app.tab, app.theme["fg"]

    def cursor(column):
        tab.text.mark_set("insert", f"1.{column}")
        tab._cursor_moved()
        pump(app, 0.2)

    def framed():
        return [c["param"] for c in view.cells if c["frame"].cget("highlightbackground") == fg]

    cursor(line.index("lpf") + 2)
    until(app, lambda: framed() == ["lpf"])
    shot(app, "player_focus", view)
    cursor(line.index("amp"))
    until(app, lambda: framed() == ["amp"])  # the synth's amp, a knob
    cursor(line.index("chop") + 5)  # on a later page: the view turns there
    until(app, lambda: framed() == ["chop"])
    cursor(2)
    until(app, lambda: framed() == [])


def test_learn_on_a_control_of_the_player_view_writes_the_device_control(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800)")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: any(c["param"] == "lpf" for c in view.cells))
    view.learn("lpf")  # right click, learn lpf: offline, knob 1 moves
    until(app, lambda: "lpf=jcmidi.cc(1)." in app.tab.get_text())
    assert "default=800" in app.tab.get_text()
    view.learn("room")  # not in the line yet: it goes there, then is learned
    until(app, lambda: "room=jcmidi.cc(1)." in app.tab.get_text())


def test_a_mixer_strip_waiting_for_the_bar_blinks_its_start_button(app):
    from jamcoder.mixer_panel import MixerPanel

    none = lambda *args: None  # noqa: E731
    window = tk.Toplevel(app.root)
    view = MixerPanel(window, app.theme, none, none, none, None, none)
    view.pack()
    column = {"strip": 1, "name": "d1", "players": ["d1"], "vol": 1, "pan": 0, "pending": True}
    view.show([column], {})
    pump(app)
    button = view.strips[0]["buttons"]["S"]
    seen = set()
    for _ in range(8):
        seen.add(button.cget("fg"))
        pump(app, 0.1)
    assert seen == {app.theme["ok"], app.theme["muted"]}  # on and off
    view.show([{**column, "pending": False, "playing": True}], {})
    pump(app, 0.4)
    assert button.cget("fg") == app.theme["ok"] and view._blink_job is None


def test_the_volume_fader_of_the_player_view_is_its_mixer_strip(app):
    type_text(app, "d1 >> play('x-o-')\nb1 >> bass([0, 2])")
    app.run(find_block)
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: app._pv_column("b1") is not None)
    view.strip["fader"].set(0.5)  # amplify through the mixer; the line keeps its text
    until(app, lambda: app._pv_column("b1")["vol"] == 0.5)
    assert app.tab.text.get("2.0", "2.end") == "b1 >> bass([0, 2])"
    app._dispatch("instrument", {"control": "fader", "slot": 1, "value": 0.25, "device": "n"})
    until(app, lambda: app._pv_column("b1")["vol"] == 0.25)


def test_a_muted_player_that_stopped_keeps_its_m_dimmed(app):
    type_text(app, "d1 >> play('x-o-')")
    app.run(find_block)
    app.switch_control_view()
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 1)
    view._press(1, "M")
    m = view.strips[0]["buttons"]["M"]
    until(app, lambda: m.cget("fg") == app.theme["led_on"])
    view._press(1, "S")  # it stops: still muted, dimmed
    until(app, lambda: m.cget("fg") not in (app.theme["led_on"], app.theme["muted"]))
    assert app.muted_names == {"d1"}


def test_the_mixer_shows_one_bank_turned_apart_from_the_device(app):
    app.settings["mixer_layout"] = "pages"  # a page at a time
    lines = [f"p{n} >> pluck([{n}])" for n in range(1, 21)]  # 20 players: three banks
    type_text(app, "\n".join(lines))
    app.run(find_block)
    app.switch_control_view()
    view = app.mixer_view
    until(app, lambda: view.pages.label.cget("text") == "1 / 3")
    names = lambda: [c["name"] for c in view._shown()]  # noqa: E731
    assert len(view.strips) == 8 and names()[0] == "p1"
    app._dispatch("nav", {"action": "bank", "mode": "mixer", "column": "16", "device": "nano"})
    until(app, lambda: view.shown_bank == 2 and names() == ["p17", "p18", "p19", "p20"])
    view.turn(-1)  # on screen: the device keeps its bank
    assert view.shown_bank == 1 and view.bank == 2 and view.pages.go.cget("text") == "→ 3"
    shot(app, "mixer_banks", view)
    view.go(2)
    assert view.shown_bank == 2


def test_the_launcher_view_shows_the_grid_without_a_device(app):
    type_text(app, "d1 >> play('x-o-')  # [1]\n\nb1 >> bass([0, 2])  # [2]")
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: [h.cget("text") for h in view.heads] == ["d1", "b1"])
    pad = view.pads[(1, 1)]
    pad.event_generate("<Button-1>")  # the clip starts
    until(app, lambda: "d1" in app.player_states)
    until(app, lambda: view.cells[(1, 1)][0] == "playing")
    calm = pad.cget("highlightbackground")
    view.pads[(2, 1)].event_generate("<Enter>")  # the mouse on it: a lit ring
    pump(app)
    assert view.pads[(2, 1)].cget("highlightbackground") != calm
    shot(app, "launcher_view", view)
    view.pads[(2, 1)].event_generate("<Leave>")
    assert view.pads[(2, 1)].cget("highlightbackground") == calm
    view.stops[0].event_generate("<Button-1>")  # the column's stop (at the bar)
    until(app, lambda: "d1" not in app.player_states)
    tabs = [
        w.cget("text")
        for w in view.winfo_children()[0].winfo_children()[1:]
        if isinstance(w, tk.Label) and w.cget("text") not in ("▾", "▴")
    ]
    assert sorted(tabs) == ["controls", "launcher", "mixer", "player", "sequence"]


def test_the_player_view_shows_one_page_turned_apart_from_the_device(app):
    app.settings["player_layout"] = "pages"  # a page at a time
    effects = "lpf=800, hpf=200, room=0.3, mix=0.2, echo=0.1, shape=0.2, chop=2, crush=4"
    type_text(app, f"d1 >> play('x-o-')\nb1 >> bass([0, 2], {effects})")
    app.run(find_block)
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: app._pv_column("b1") is not None and view.strip.title.cget("text") == "b1")
    bar = view.pages
    assert bar.label.cget("text") == "1 / 2" and [d.cget("text") for d in bar.dot_labels] == [
        "●",
        "○",
    ]
    assert view.strip.buttons["S"].cget("fg") == app.theme["ok"]  # it plays
    app._dispatch("nav", {"action": "mode", "mode": "player", "column": "", "device": "nano"})
    until(app, lambda: view.cells[0]["mark"].winfo_ismapped())  # a device works this page
    assert view.cells[0]["mark"].cget("text") == "K2"  # its knob 2: place 1 is the strip
    shot(app, "player_pages", view)

    view.on_page(1)  # ▶ on screen: the device keeps its page
    until(app, lambda: view.page == 1)
    assert app.backend.pages[-1][2] == 0 and [c["param"] for c in view.cells][:1] == ["crush"]
    assert not view.cells[0]["mark"].winfo_ismapped() and bar.go.cget("text") == "→ 1"
    shot(app, "player_page2", view)
    view.on_go(0)  # → 1, or a dot
    until(app, lambda: view.page == 0)

    app._dispatch("nav", {"action": "page_next", "mode": "player", "column": "", "device": "nano"})
    until(app, lambda: view.page == 1 and app.backend.pages[-1][2] == 1)  # the screen along

    from jamcoder.track_colours import PALETTE

    dots = lambda name: [d.cget("fg") for d in view.tabs[name].winfo_children()]  # noqa: E731
    assert dots("player") == [PALETTE["orange"]]  # the first device: orange
    app._dispatch("nav", {"action": "device", "mode": "mixer", "column": "", "device": "APC"})
    until(app, lambda: dots("mixer") == [PALETTE["sky"]])  # told when it connects
    app.apply_settings({"device_colours": "lime = nano"})
    until(app, lambda: dots("player") == [PALETTE["lime"]])
    until(app, lambda: view.cells[0]["mark"].cget("fg") == PALETTE["lime"])
    app._dispatch("nav", {"action": "device", "mode": "", "column": "", "device": "APC"})
    until(app, lambda: dots("mixer") == [])  # unplugged
    view.on_sort()  # the head's sort button
    assert app.status_msg.get() == "controls sorted as in code"
    view.strip.knob.set(0.25)  # pan, the mixer's
    until(app, lambda: app._pv_column("b1")["pan"] == -0.5)
    view.strip.buttons["M"].event_generate("<Button-1>")
    until(app, lambda: (app.player_states.get("b1") or {}).get("muted"))


def test_the_launcher_views_stop_all_button_stops_every_column(app):
    type_text(app, "d1 >> play('x-o-')  # [1]\n\nb1 >> bass([0, 2])  # [2]")
    app.run(find_block)
    app.tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    until(app, lambda: {"d1", "b1"} <= set(app.player_states))
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: len(view.stops) == 3)
    view.stops[-1].event_generate("<Button-1>")
    until(app, lambda: not ({"d1", "b1"} & set(app.player_states)))


def test_f6_f7_and_f8_show_mixer_player_view_and_launcher(app):
    app.tab.text.focus_force()
    pump(app)
    press(app, "F6")
    assert app.mixer_view is not None
    press(app, "F8")
    assert app.launcher_view is not None and app.mixer_view is None
    press(app, "F7")
    assert app.player_view is not None and app.launcher_view is None
    press(app, "F7")  # again: folded, its tabs stay
    assert app.player_view is not None and app._views_folded
    press(app, "F2")
    pump(app, 0.2)
    assert app.browser is not None  # the browser is on F2


def test_ctrl_alt_letters_beside_the_f_keys(app):
    for key, view in (("m", "mixer_view"), ("c", "fixed_view"), ("g", "launcher_view"),
                      ("p", "player_view")):  # fmt: skip
        press(app, f"Control-Alt-{key}")
        assert getattr(app, view) is not None, key
    press(app, "Control-Alt-v")  # the view shown folds, and unfolds
    assert app._views_folded
    # Caps Lock: the same (X sends the capital with Control, Mod1 and Lock)
    app.root.focus_get().event_generate("<KeyPress>", keysym="V", state=0x4 | 0x8 | 0x2)
    pump(app)
    assert not app._views_folded
    shown = app.show_console.get()
    press(app, "Control-Alt-j")
    assert app.show_console.get() != shown


def test_every_ctrl_alt_letter_a_menu_shows_is_bound(app):
    """A menu that says Ctrl+Alt+Q must have the key (Ctrl+Alt+Q, Ctrl+Alt+H were not)."""

    def items(menu):
        for item in menu:
            if item is None:
                continue
            if isinstance(item[1], list):
                yield from items(item[1])
            else:
                yield item

    letters = {key for key, _command in app._letter_keys()}
    shown = {
        found.lower()
        for _title, menu in app._commands()
        for _label, accelerator, sequences, _command in items(menu)
        for found in re.findall(r"Ctrl\+Alt\+([A-Z])\b", accelerator)
        if not any(s.lower() == f"<control-alt-{found.lower()}>" for s in sequences)
    }
    assert shown and shown - letters == set()
    assert not set(FREE_LETTERS) & letters  # a free letter is free
    type_text(app, "p1 >> pluck([0, 2])")
    app.tab.text.tag_add("sel", "1.0", "1.5")
    for key in FREE_LETTERS:  # no fall back to Ctrl+X cut, Ctrl+Z undo …
        press(app, f"Control-Alt-{key}")
    assert app.tab.get_text() == "p1 >> pluck([0, 2])"
    press(app, "Control-Alt-h")
    assert app.sound_picker is not None
    app.sound_picker.cancel()


def test_jcmix_bindings_order_the_views_and_jcpar_turns_the_player_view(app):
    type_text(app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 2])\n\np1 >> pluck([0, 4])")
    app.tab.lint_now()
    assert app._view_grid(app.tab).columns[:3] == ["d1", "b1", "p1"]
    app._dispatch("mixer", {"columns": [], "bound": {"1": "p1"}})
    assert app._view_grid(app.tab).columns[:3] == ["p1", "d1", "b1"]  # jcmix.strips(p1)
    app.tab.text.mark_set("insert", "1.0")
    app._dispatch("nav", {"action": "focus", "column": "b1", "mode": "", "device": "code"})
    view = app.player_view
    assert view is not None
    until(app, lambda: view.title.cget("text").startswith("b1 · bass"))
    app._dispatch("nav", {"action": "page_to", "column": "2", "mode": "", "device": "code"})
    assert app._pv_pages["b1"] == pp.SLOTS  # page 2: its first column


def test_the_views_can_have_a_window_of_their_own(app):
    type_text(app, "d1 >> play('x-o-')")
    app.run(find_block)
    app.settings["views_window"] = True
    app.toggle_view("mixer")
    window = app._views_win
    assert window is not None and app.mixer_view.master is window
    assert str(app.mixer_view) not in app.pane.panes()
    app.toggle_view("launcher")  # switching keeps the window
    assert app._views_win is window and app.launcher_view.master is window
    shot(app, "views_window", window)
    app.toggle_view("launcher")  # away: the window goes, its size is kept
    assert app._views_win is None and not window.winfo_exists()
    assert app.settings.get("views_geometry")
    app.toggle_view("player")
    app.apply_settings({"views_window": False})  # back under the editor at once
    assert app.player_view is not None and app.player_view.master is app._view_slot
    assert app._views_win is None


def test_tracks_have_colours_by_rule_or_free_a_marked_one_only_on_its_clip(app):
    from jamcoder.track_colours import PALETTE

    app.apply_settings({"track_colours": 'green = ["d*", "drums"]'})
    type_text(app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 2])\n\nd1 >> play('xxxx')  # [red]")
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: [h.cget("text") for h in view.heads] == ["d1", "b1"])
    assert view.heads[0].cget("fg") == PALETTE["green"]
    assert view.heads[1].cget("fg") == PALETTE["cyan"]  # free: red is a block's
    assert view.cells[(1, 1)][1] == "green" and view.cells[(1, 2)][1] == "red"  # marked: red
    assert view.cells[(2, 1)][1] == "cyan"
    shot(app, "launcher_colours", view)
    app.tab.text.mark_set("insert", "5.0")  # the red block of d1 runs
    app.run(find_block)
    until(app, lambda: "d1" in app.player_states)
    app.show_control_view("mixer")
    mixer = app.mixer_view
    app.show_mixer(
        [
            {"strip": 1, "name": "d1", "players": ["d1"], "vol": 1, "pan": 0, "playing": True},
            {"strip": 2, "name": "b1", "players": ["b1"], "vol": 1, "pan": 0},
        ]
    )
    until(app, lambda: len(mixer.strips) == 2)
    assert mixer.strips[0].title.cget("fg") == PALETTE["green"]  # its own, not the block's red
    # b1 does not play: its name is dimmed, in its colour
    assert mixer.strips[1].title.cget("fg") == mix(PALETTE["cyan"], app.theme["panel"], 0.45)
    shot(app, "mixer_colours", mixer)


def test_controls_follow_the_code_typed_parameters_go_to_its_end(app):
    app.apply_settings({"pv_order": "code", "pv_exclude": "dur, sus, amp"})
    type_text(app, "b1 >> bass([0, 2], lpf=800, rel=0.5)")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1 · bass"))
    names = lambda: [cell["name"].cget("text") for cell in view.cells]  # noqa: E731
    assert names()[:3] == ["lpf", "rel", ""] and "amp" not in names()  # mixed, as in the code
    app.tab.text.insert("end", "\nb1.room = 0.3")  # typed: to the end of the code's part
    app.tab.text.mark_set("insert", "1.3")
    app.tab._cursor_moved()
    until(app, lambda: names()[:3] == ["lpf", "rel", "room"])
    app.sort_controls()
    until(app, lambda: names()[:3] == ["lpf", "rel", "room"])


def test_blocks_have_a_line_in_their_colour_beside_the_code(app):
    from jamcoder.track_colours import PALETTE

    app.apply_settings({"track_colours": 'green = ["d*"]'})
    type_text(
        app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 2])\nb1.amp = 1\n\nd1 >> play('x')  # [pink]"
    )
    tab = app.tab
    until(app, lambda: tab.block_colours.get(3) == PALETTE["cyan"])  # the first free one
    assert tab.block_colours[1] == PALETTE["green"] and tab.block_colours[4] == PALETTE["cyan"]
    assert 2 not in tab.block_colours and tab.block_colours[6] == PALETTE["pink"]
    pump(app, 0.2)
    shot(app, "editor_block_colours")
    app.apply_settings({"block_colours": False})
    until(app, lambda: tab.block_colours == {})


def test_line_numbers_player_buttons_and_block_colours_can_go(app):
    type_text(app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 2])")
    tab = app.tab
    until(app, lambda: "S" in gutter_texts(tab) and "1" in gutter_texts(tab))
    wide = int(tab.gutter.cget("width"))
    app.show_player_strip.set(False)  # View > Player switches in the margin
    app._player_strip_toggled()
    pump(app)
    assert "S" not in gutter_texts(tab) and "1" in gutter_texts(tab)
    assert int(tab.gutter.cget("width")) < wide and app.settings["player_strip"] is False
    app.apply_settings({"line_numbers": False, "block_colours": False})
    pump(app)
    until(app, lambda: tab.block_colours == {})
    assert gutter_texts(tab) == [] and int(tab.gutter.cget("width")) == 8
    shot(app, "editor_bare")


def test_a_player_started_by_another_line_is_dimmed_there(app):
    type_text(app, "d1 >> play('x-o-')\n\nd1 >> play('xxxx')\nb1 >> bass([0])")
    tab = app.tab
    tab.text.mark_set("insert", "3.0")
    app.run(find_block)  # the second block: d1 and b1
    until(app, lambda: {"d1", "b1"} <= set(app.player_states))
    until(app, lambda: tab.elsewhere == {1})  # d1 plays what line 3 says
    pump(app, 0.2)
    shot(app, "editor_elsewhere")
    tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    until(app, lambda: tab.elsewhere == {3})
    gutter_click(app, tab, "S", nth=0)  # the buttons still work on any line
    until(app, lambda: "d1" not in app.player_states)
    until(app, lambda: tab.elsewhere == frozenset())


def test_quiet_console_narrow_margin(app):
    app.clear_log()
    pump(app)
    assert app.log_hint.winfo_ismapped()
    app.log("ide: hello")
    pump(app)
    assert not app.log_hint.winfo_ismapped()
    tab = app.tab
    type_text(app, "x = 1")
    pump(app, 0.4)
    narrow = int(tab.gutter.cget("width"))
    type_text(app, "\nd1 >> play('x')")
    until(app, lambda: int(tab.gutter.cget("width")) > narrow)  # room for the buttons
    app.clear_log()
    pump(app, 0.2)
    shot(app, "more_room")


def test_scene_headings_make_the_launchers_rows(app):
    type_text(app, 'Clock.bpm = 120\n\n# [scene intro]\nk1 >> play("x")\n\n'
              'h1 >> play("-")\n\n# [scene drop]\nk1 >> play("x-x-")')  # fmt: skip
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["k1", "h1"])
    assert view.scene_names == {1: "intro", 2: "drop"}
    app.launch_scene(1)
    until(app, lambda: {"k1", "h1"} <= set(app.player_states))
    app.launch_scene(2)
    assert app.status_msg.get() == "scene 2 drop"
    until(app, lambda: "h1" not in app.player_states)  # no block in scene 2: it stops
    assert "k1" in app.player_states
    app.tab.text.insert("8.13", " keep h1")  # # [scene drop keep h1]
    app.launch_scene(1)
    until(app, lambda: "h1" in app.player_states)
    app.launch_scene(2)
    pump(app, 0.3)
    assert "h1" in app.player_states
    shot(app, "launcher_scenes", view)


def test_an_afters_target_starts_on_its_beat_and_the_editor_stays(app):
    app.backend.hold_bar = True  # waits for the bar: the agent's exec with `at`
    type_text(app, '# [scene intro]\nk1 >> play("x")\nafter(times=4, scene="drop")\n\n'
              'h1 >> play("-")\n\n# [scene drop]\nk1 >> play("x-x-")')  # fmt: skip
    app.tab.text.mark_set("insert", "5.0")
    sent = []
    real = app.backend.execute

    def execute(code, *args, **kw):
        sent.append((code, kw.get("at"), kw.get("quantize")))
        return real(code, *args, **kw)

    app.backend.execute = execute
    after = {"id": 1, "players": ["k1"], "times": 4, "run": 4.0, "start": 0.0, "end": 16.0,
             "scene": "drop", "player": None}  # fmt: skip
    app.after_event({**after, "state": "set"})
    assert list(app.afters) == [1]
    app.after_event({**after, "state": "due", "beat": 16.0})
    assert sent == [('# [scene drop]\nk1 >> play("x-x-")', 16.0, "bar")] and not app.afters
    assert app.tab.text.index("insert") == "5.0"  # no jump while you write elsewhere
    app.after_event({**after, "id": 2, "scene": None, "player": "h1", "state": "due", "beat": 32})
    assert sent[-1] == ('h1 >> play("-")', 32, "bar")
    app.after_event({**after, "id": 3, "scene": "verse", "state": "due", "beat": 48})
    assert app.status_msg.get() == "after: no scene verse" and len(sent) == 2
    app.after_event({**after, "id": 4, "scene": None, "state": "stopped"})
    assert app.status_msg.get() == "k1: stop (after)"


def test_a_pad_of_a_block_of_several_players_plays_only_its_line(app):
    type_text(app, '# [scene a]\nk1 >> play("x")\nh1 >> play("-")')
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["k1", "h1"])
    sent = []
    real = app.backend.execute

    def execute(code, *args, **kw):
        sent.append(code)
        return real(code, *args, **kw)

    app.backend.execute = execute
    app.launch_clip(2, 1)
    assert sent == ['h1 >> play("-")']
    until(app, lambda: "h1" in app.player_states)
    _columns, lights = app.launch_view()
    assert {light[0]: light[2] for light in lights} == {1: "clip", 2: "playing"}
    app.launch_clip(2, 1, other=True)  # stop: only its own player
    assert "k1" not in app.player_states
    until(app, lambda: "h1" not in app.player_states)
    app.tab.text.mark_set("insert", "2.0")
    app.run(line_at)  # Alt+Enter on k1's line: its pad lights, as if pressed
    until(app, lambda: "k1" in app.player_states)
    _columns, lights = app.launch_view()
    assert {light[0]: light[2] for light in lights} == {1: "playing", 2: "clip"}
    app.launch_scene(1)  # the scene button: the whole block
    assert sent[-1] == '# [scene a]\nk1 >> play("x")\nh1 >> play("-")'


def test_a_player_twice_in_a_scene_the_lower_block_has_its_pad(app):
    type_text(app, '# [scene a]\nk1 >> play("x")\nh1 >> play("-")\n\nk1 >> play("x-x-")')
    app.show_control_view("launcher")
    until(app, lambda: app.launcher_view.columns == ["k1", "h1"])
    sent = []
    real = app.backend.execute

    def execute(code, *args, **kw):
        sent.append(code)
        return real(code, *args, **kw)

    app.backend.execute = execute
    app.launch_clip(2, 1)  # h1 keeps its pad in the upper block
    assert sent == ['h1 >> play("-")']
    app.launch_clip(1, 1)  # k1's pad is the lower block's
    assert sent[-1] == 'k1 >> play("x-x-")'
    sent.clear()
    app.launch_scene(1)  # both blocks, from the top: the lower k1 sounds
    assert sent == ['# [scene a]\nk1 >> play("x")\nh1 >> play("-")', 'k1 >> play("x-x-")']


def test_a_scenes_own_after_runs_with_the_scene_and_counts_its_players(app):
    type_text(app, '# [scene intro]\nk1 >> play("x")\n\nh1 >> play("-")\n\n'
              'after(bars=4, scene="drop")\n\n# [scene drop]\nk1 >> play("x-x-")')  # fmt: skip
    app.show_control_view("launcher")
    until(app, lambda: app.launcher_view.columns == ["k1", "h1"])
    assert app._view_grid(app.tab).scene_afters == {1: (6, 6)}
    sent = []
    real = app.backend.execute

    def execute(code, *args, **kw):
        sent.append(code)
        return real(code, *args, **kw)

    app.backend.execute = execute
    app.backend.arrange(True)  # the arrangement plays
    app.launch_scene(1)
    assert sent[-1] == 'after(scene_players=["k1", "h1"], bars=4, scene="drop")'
    until(app, lambda: app.afters)
    (after,) = app.afters.values()
    assert after["players"] == ["k1", "h1"] and after["scene"] == "drop"
    assert app.tab.get_text().count("scene_players") == 0  # only what runs has them
    sent.clear()
    app.launch_track(1)  # a pad's own column, not the scene: no after with it
    assert not any("after" in code for code in sent)
    app.backend.arrange(False)


def test_a_scene_of_only_its_own_after_runs_it(app):
    """A pause scene: no players, only its after; it goes on to the next one."""
    type_text(app, '# [scene intro]\nk1 >> play("x")\n\n# [scene pause]\n'
              'after(bars=2, scene="drop")\n\n# [scene drop]\nk1 >> play("x-x-")')  # fmt: skip
    app.show_control_view("launcher")
    until(app, lambda: app.launcher_view.columns == ["k1"])
    assert app._view_grid(app.tab).scene_afters == {2: (4, 5)}  # with its heading
    sent = []
    real = app.backend.execute

    def execute(code, *args, **kw):
        sent.append((code, kw.get("quantize", args[1] if len(args) > 1 else None)))
        return real(code, *args, **kw)

    app.backend.execute = execute
    app.backend.hold_bar = True  # the after waits for the bar, as the scene's blocks
    app.launch_scene(2)
    assert [q for code, q in sent if "after(" in code and 'scene="drop"' in code] == ["bar"]
    assert "empty" not in app.status_msg.get()
    app.backend.execute = real
    app.backend.hold_bar = False


def test_the_launcher_shows_an_afters_runs_and_blinks_its_target(app):
    type_text(app, '# [scene intro]\nk1 >> play("x")\nafter(times=4, scene="drop")\n\n'
              'h1 >> play("-")\n\n# [scene drop]\nk1 >> play("x-x-")')  # fmt: skip
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["k1", "h1"])
    app.launch_scene(1)
    until(app, lambda: {"k1", "h1"} <= set(app.player_states))
    app.backend.arranger.clear()  # the fake counts in real time: here the test sets the beat
    until(app, lambda: not app.afters)
    after = {"id": 7, "state": "set", "players": ["k1"], "times": 4, "run": 4.0,
             "start": 0.0, "end": 16.0, "scene": "drop", "player": None}  # fmt: skip
    app.after_event(after)
    app._beat_now = lambda: 5.0  # bar 2: the fake's own clock must not count here
    until(app, lambda: view.cells.get((1, 1), ("", "", ""))[2] == "2/4 → drop")
    assert view.cells[(1, 2)][0] == "clip"
    app._beat_now = lambda: 12.0  # the last run
    until(app, lambda: view.cells[(1, 2)][0] == "starting")
    assert view.cells[(1, 1)][2] == "4/4 → drop"
    until(app, lambda: app.status_after.get() == "k1 4/4 → drop")  # the status line too
    shot(app, "status_after", app.bar)
    shot(app, "launcher_after", view)
    app.after_event({**after, "state": "cancelled"})
    until(app, lambda: view.cells[(1, 2)][0] == "clip")
    assert app.status_after.get() == ""


def test_the_arranging_lesson_hands_its_intro_to_the_verse(app):
    path = next(p for t, p in learn.files("tutorials") if "Arranging" in t)
    app.open_lesson(path)
    app.show_control_view("launcher")
    until(app, lambda: app.launcher_view.scene_names.get(2) == "verse")
    app.launch_scene(1)  # by hand: the after is not heeded
    until(app, lambda: {"d1", "p1"} <= set(app.player_states))
    pump(app)
    assert not app.afters and not app.backend.arranger.on
    app.show_control_view("sequence")
    view = app.sequence_view
    until(app, lambda: view.play_button.cget("text") == "▶ play")
    view.play_button.event_generate("<Button-1>")  # play: from the first step, the intro
    until(app, lambda: any(a.get("scene") == "verse" for a in app.afters.values()))
    assert app.arranging and app.backend.arranger.on
    [after] = app.afters.values()
    assert after["players"] == ["d1"] and after["times"] == 4
    until(app, lambda: app.status_after.get() in ("d1 1/4 → verse", "d1 2/4 → verse"))
    until(app, lambda: view.play_button.cget("text") == "‖ pause")
    shot(app, "sequence_play", view)
    view.play_button.event_generate("<Button-1>")  # pause: all stop, the bar is kept
    until(app, lambda: not app.afters and not app.player_states)
    assert not app.arranging and not app.backend.arranger.on
    assert app.paused_at in (0.0, 4.0)  # a bar of the intro
    until(app, lambda: view.play_button.cget("text") == "▶ play")
    until(app, lambda: view._data["now"] == app.paused_at)  # the line waits there
    shot(app, "sequence_paused", view)
    asked = []
    arrange = app.backend.arrange
    app.backend.arrange = lambda on, skip=0.0: (asked.append((on, skip)), arrange(on, skip))
    app.toggle_sequence()  # Ctrl+Shift+F8: on from there, with all its clips
    assert app.arranging and app.paused_at is None
    assert len(asked) == 1 and asked[0][0] and asked[0][1] in (0.0, 4.0)
    until(app, lambda: {"d1", "p1"} <= set(app.player_states))
    app.pause_sequence()
    assert app.paused_at is not None
    app.stop_all()  # stop all forgets the bar: ▶ starts from the beginning
    assert not app.arranging and app.paused_at is None


def test_the_sequence_view_waits_while_the_text_is_typed(app):
    """Enter after Enter: the view is made anew once the text rests."""
    import time

    from jamcoder import app_launcher

    app.toggle_view("sequence")
    view = app.sequence_view
    path = next(p for t, p in learn.files("tutorials") if "Arranging" in t)
    app.open_lesson(path)
    until(app, lambda: not view._data["plan"].empty)
    plan = view._data["plan"]
    app.tab.text.mark_set("insert", "1.0")
    app.tab.text.event_generate("<Return>")
    pump(app)
    for _ in range(3):  # typing: the plan shown is the old one
        app._show_sequence_view()
        assert view._data["plan"] is plan
    time.sleep(app_launcher.SEQUENCE_SETTLE + 0.05)
    app._show_sequence_view()
    assert view._data["plan"] is not plan  # the text rests: anew, one line further down
    assert view._data["plan"].marks[0].line == plan.marks[0].line + 1


def test_the_sequence_view_shows_the_plan_of_the_afters(app):
    app.toggle_view("sequence")
    view = app.sequence_view
    assert view is not None and app._view_mode == "sequence"
    until(app, lambda: view._data.get("plan") is not None and view._data["plan"].empty)
    shot(app, "sequence_empty", view)  # an empty text: it says what shows here
    path = next(p for t, p in learn.files("tutorials") if "Arranging" in t)
    app.open_lesson(path)
    until(app, lambda: not view._data["plan"].empty)
    plan = view._data["plan"]
    assert [s.name for s in plan.steps] == ["intro", "verse", "drop", "break", "end"]
    assert view._data["columns"] == ["d1", "p1", "h1", "b1"] and view._data["now"] is None
    assert view.summary.cget("text") == "5 parts · 20 bars"
    shot(app, "sequence", view)
    view.offset = 0.0
    view._redraw()
    lane = view._data["columns"].index("p1")
    from jamcoder.sequence_panel import BAND, LANE, ZOOMS

    x = view.names_width + 2 * ZOOMS[view.zoom]  # beat 2, in the intro
    view.canvas.event_generate("<Button-1>", x=int(x), y=BAND + lane * LANE + LANE // 2)
    line = int(app.tab.text.index("insert").split(".")[0])
    assert app.tab.text.get(f"{line}.0", f"{line}.end").startswith("p1 >> pads(")
    view.canvas.event_generate("<Button-1>", x=int(x), y=2)  # the step's name: its after
    line = int(app.tab.text.index("insert").split(".")[0])
    assert app.tab.text.get(f"{line}.0", f"{line}.end") == 'after(times=4, scene="verse")'
    from jamcoder.sequence_panel import START_ZOOM

    def whole_in_sight():
        width = view.canvas.winfo_width() - view.names_width
        fits = view._total() * ZOOMS[view.zoom] <= width and view.offset == 0
        last = view.zoom == len(ZOOMS) - 1
        return fits and (last or view._total() * ZOOMS[view.zoom + 1] > width)

    assert view.fitting and whole_in_sight()  # opened: the whole arrangement
    fitted = view.zoom
    view.zoom_buttons["+"].event_generate("<Button-1>")
    assert view.zoom == fitted + 1 and not view.fitting
    view.zoom_buttons["−"].event_generate("<Button-1>")
    view.zoom_buttons["−"].event_generate("<Button-1>")
    assert view.zoom == fitted - 1
    app.toggle_view("mixer")  # away and back: the zoom changed by hand is kept
    app.toggle_view("sequence")
    view = app.sequence_view
    until(app, lambda: view._data.get("plan") is not None and view.canvas.winfo_width() > 100)
    assert view.zoom == fitted - 1 and not view.fitting
    view.zoom_buttons["fit"].event_generate("<Button-1>")
    assert view.fitting and whole_in_sight()
    shot(app, "sequence_fit", view)
    app.toggle_view("mixer")  # and fit is kept as fit
    app.toggle_view("sequence")
    view = app.sequence_view
    until(app, lambda: view._data.get("plan") is not None and view.canvas.winfo_width() > 100)
    pump(app)
    assert view.fitting and whole_in_sight()
    view.zoom_by(START_ZOOM - view.zoom)
    app.launch_scene(3)  # the drop plays
    until(app, lambda: {"d1", "b1"} <= set(app.player_states))
    app.arranging = True  # as after ▶; the fake counts nothing here, the test says the beat
    app._beat_now = lambda: 110.0
    after = {"id": 9, "state": "set", "players": ["d1", "b1"], "times": 8, "run": 4.0,
             "start": 100.0, "end": 132.0, "scene": "break", "player": None}  # fmt: skip
    app.after_event(after)
    until(app, lambda: view._data["now"] == 34.0)  # 10 beats into the drop (24)
    shot(app, "sequence_playing", view)
    app.toggle_view("mixer")  # away and back: made anew, the line still in sight
    app.toggle_view("sequence")
    view = app.sequence_view

    def line_x():
        return view.names_width + (34.0 - view.offset) * ZOOMS[view.zoom]

    until(app, lambda: view._data.get("now") == 34.0 and view.canvas.winfo_width() > 100)
    pump(app)
    assert view.names_width + 20 < line_x() < view.canvas.winfo_width() - 20
    app._after_due = lambda payload: None  # the break is not started here
    app.after_event({**after, "state": "due", "beat": 132.0})  # gone, the break not yet set
    app._beat_now = lambda: 131.0
    until(app, lambda: view._data["now"] == 55.0)  # the line goes on with the clock
    app.after_event({**after, "id": 10, "state": "set", "scene": "end", "players": ["p1"],
                     "times": 2, "run": 8.0, "start": 132.0, "end": 148.0})  # fmt: skip
    app._beat_now = lambda: 136.0
    until(app, lambda: view._data["now"] == 60.0)  # 4 beats into the break (56)
    app.after_event({**after, "id": 10, "state": "cancelled", "scene": "end"})  # by hand
    until(app, lambda: view._data["now"] is None)
    until(app, lambda: not app.arranging)  # broken off: by hand again, no after surprises
    asked = []
    app.backend.run_planned = lambda beat: None  # the fake's clock hands nothing over
    app.backend.arrange = lambda on, skip=0.0: asked.append((on, skip))
    from jamcoder.sequence_panel import ROW

    x = view.names_width + (33.0 - view.offset) * ZOOMS[view.zoom]  # bar 9, in the drop
    view.canvas.event_generate("<Button-1>", x=int(x), y=ROW + 4)  # on the bar numbers
    until(app, lambda: app.arranging)
    assert asked == [(True, 8.0)]  # the drop, two bars in
    app.after_event({**after, "state": "stopped"})  # the chain's end: by hand again
    assert not app.arranging and asked[-1] == (False, 0.0)
    app.toggle_view("sequence")  # folds it, as the others


def test_a_last_step_without_after_ends_the_arrangement(app):
    type_text(app, 'd1 >> play("x")\nafter(times=1, player=p1)\n\np1 >> pads([0])')
    app.backend.run_planned = lambda beat: None  # the test says what is due
    app.show_control_view("sequence")
    until(app, lambda: not app.sequence_plan().empty)
    app.toggle_sequence()
    assert app.arranging and app._handing_over
    after = {"id": 5, "state": "set", "players": ["d1"], "times": 1, "run": 0.5,
             "start": 0.0, "end": 4.0, "scene": None, "player": "p1"}  # fmt: skip
    app.after_event(after)
    app.after_event({**after, "state": "due", "beat": 4.0})
    until(app, lambda: "p1" in app.player_states)
    assert not app.arranging  # p1 plays on, as a loop by hand


def test_a_launch_waiting_for_the_bar_can_be_stopped_before_it(app):
    app.backend.hold_bar = True
    type_text(app, 'k1 >> play("x")\n\nh1 >> play("-")\n\nk1 >> play("x-x-")')
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["k1", "h1"])
    app._launch_event({"pad": [1, 1], "other": False})  # k1 waits for the bar
    assert app.tab.text.tag_names("1.0").count("pending")
    app.launch_track(1)  # its stop, before the bar
    pump(app)
    assert app.status_msg.get() == "k1: start cancelled" and not app._waiting
    app.backend.next_bar()
    pump(app)
    assert "k1" not in app.player_states and "pending" not in app.tab.text.tag_names("1.0")
    app._launch_event({"pad": [1, 1], "other": False})
    app._launch_event({"pad": [1, 2], "other": False})  # a newer launch replaces it
    assert len(app._waiting) == 1
    app.backend.next_bar()
    until(app, lambda: "k1" in app.player_states)
    assert app.backend.executed[-1] == 'k1 >> play("x-x-")'
    app._launch_event({"pad": [2, 1], "other": False})
    app._launch_event({"pad": [2, 1], "other": True})  # Shift on the blinking pad
    assert app.status_msg.get().endswith("start cancelled") and not app._waiting


def test_mixer_strips_show_their_players_levels(app):
    type_text(app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 2])")
    app.run(find_block)
    app.show_control_view("mixer")
    view = app.mixer_view
    app.show_mixer(
        [
            {"strip": 1, "name": "d1", "players": ["d1"], "vol": 1, "pan": 0, "playing": True},
            {"strip": 2, "name": "b1", "players": ["b1"], "vol": 1, "pan": 0},
        ]
    )
    until(app, lambda: len(view.strips) == 2)
    until(app, lambda: app.backend.levels_wanted)  # the view is there: meters on
    app.levels_event({"d1": [0.9, 0.4]})
    pump(app, 0.05)
    assert view.strips[0].meter.find_withtag("level")
    shot(app, "mixer_levels", view)
    high = view.strips[0].bar._bar
    until(app, lambda: view.strips[0].bar._bar < high - 0.1)  # no new value: it falls, slowly
    app.show_control_view("mixer")  # away
    app.toggle_view("mixer")
    until(app, lambda: not app.backend.levels_wanted)


def test_the_handles_light_up_under_the_mouse(app):
    pane = app.pane
    pump(app)
    shot(app, "sash_plain")
    pane.state(["active"])
    pump(app)
    shot(app, "sash_hover")
    assert pane.instate(["active"])


def test_the_mixer_has_a_master_at_the_right_always(app):
    type_text(app, "d1 >> play('x-o-')")
    app.run(find_block)
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 1)
    master = view.master_strip
    assert master.title.cget("text") == "master" and "1.00" in master.value.cget("text")
    master.fader.set(0.5)  # a drag: to the backend, back as its event
    until(app, lambda: app.backend.master["level"] == 0.5)
    pump(app)
    assert "-9.0 dB" in master.value.cget("text")  # the fader half way
    app.levels_event({"@master": [1.0, 0.6]})  # loud: the peak in red
    pump(app)
    assert master.bar.canvas.find_withtag("level")
    app.learn_master(True)  # offline the fake learns CC 1
    until(app, lambda: app.backend.master["source"] == "jcmidi.cc(1)")
    until(app, lambda: master.source == "jcmidi.cc(1)")
    assert app.settings["master_source"] == "jcmidi.cc(1)"
    shot(app, "mixer_master", view)
    app.learn_master(False)
    until(app, lambda: master.source == "")


def test_the_showcase_has_three_scenes_and_its_colours(app):
    from jamcoder import learn

    showcase = dict((p.stem, p) for _, p in learn.files("examples"))["showcase"]
    type_text(app, showcase.read_text())
    app.show_control_view("launcher")
    view = app.launcher_view
    columns = ["d1", "d2", "b1", "l1", "p1", "lo", "k1", "fx"]
    until(app, lambda: view.columns[: len(columns)] == columns)
    assert list(view.scene_names.values()) == ["intro", "groove", "break"]
    assert view.cells[(3, 2)][2] == "bass run"
    assert view.cells[(4, 1)][1] == view.cells[(4, 2)][1] != "pink"  # the track colour
    assert view.cells[(4, 3)][1] == "pink"  # a colour of its own: this clip only
    app.launch_scene(2)  # the groove
    until(app, lambda: {"k1", "b1", "l1"} <= set(app.player_states))
    pump(app, 0.3)
    shot(app, "showcase", view)


def test_the_meter_shows_its_zones_and_a_clip_lamp(app):
    app.show_control_view("mixer")
    bar = app.mixer_view.master_strip.bar
    app.levels_event({"@master": [1.0, 0.8]})  # 0 dB peak: clipping
    pump(app)
    colours = {bar.canvas.itemcget(i, "fill") for i in bar.canvas.find_withtag("level")}
    assert {app.theme["meter_ok"], app.theme["meter_warn"], app.theme["meter_clip"]} <= colours
    assert bar.canvas.itemcget(bar.lamp, "fill") == app.theme["meter_clip"]
    shot(app, "meter_zones", app.mixer_view)


def test_f9_works_with_the_focus_outside_the_editor(app):
    app.show_control_view("launcher")
    app.launcher_view.canvas.focus_force()  # a view has the focus, not the editor
    pump(app)
    app.launcher_view.canvas.event_generate("<F9>")
    pump(app)
    assert app.keyboard_window is not None


def test_a_one_shot_pad_fires_at_once_on_every_press_also_in_toggle_mode(app):
    app.backend.hold_bar = True  # what waits for the bar stays waiting here
    app.settings["launcher_mode"] = "toggle"
    type_text(app, 'fx >> loop("foxdot", dur=12)  # [hit @1]\nonce(fx, now=True)')
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["fx"])
    pad = view.pads[(1, 1)]
    pad.event_generate("<Button-1>")
    until(app, lambda: "fx" in app.player_states)  # at once, not at the bar
    pad.event_generate("<Button-1>")  # again while it counts as playing: fires, no stop
    pump(app, 0.2)
    assert "stop" not in app.status_msg.get() and "fx" in app.player_states
    assert not app._waiting


def test_the_views_keep_one_height_the_launcher_scrolls(app):
    app.root.geometry("1200x900")
    rows = "\n\n".join(f'# [scene s{n}]\nk1 >> play("x{"-" * n}")' for n in range(1, 15))
    type_text(app, rows)
    app.show_control_view("mixer")
    pump(app, 0.3)
    high = app.mixer_view.winfo_height()
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: len(view.scene_names) == 14)
    pump(app, 0.3)
    assert abs(view.winfo_height() - high) <= 2  # switching moves nothing
    assert view.yscroll.winfo_manager()  # more rows scroll
    stop = view.stops[0]
    assert stop.winfo_ismapped()  # the stops stay in view below the rows
    shot(app, "launcher_one_height")
    # a sash moved by hand: every view keeps that room
    index = list(app.pane.panes()).index(str(app._view_slot))
    app.pane.sashpos(index - 1, app.pane.sashpos(index - 1) - 120)
    pump(app, 0.2)
    taller = view.winfo_height()
    assert taller > high + 100
    app.show_control_view("player")
    pump(app, 0.3)
    assert abs(app.player_view.winfo_height() - taller) <= 2


def test_switching_views_never_lets_the_editor_grow_for_a_moment(app):
    """One view goes and the next is built: its room is kept meanwhile, else
    the editor grows to the window's foot and shrinks again (it jumps)."""
    app.root.geometry("1200x900")
    type_text(app, 'p1 >> pluck([0, 2])\nd1 >> play("x-")')
    app.show_control_view("mixer")
    pump(app, 0.5)
    editor = app.pane.nametowidget(app.pane.panes()[0])
    high = editor.winfo_height()
    seen = []
    editor.bind("<Configure>", lambda e: seen.append(e.height), add=True)
    box = app._master_box
    places = set()
    for name in ["player", "launcher", "controls", "mixer"]:
        app.show_control_view(name)
        pump(app, 0.3)
        # one master for all views, lent to the one shown: not drawn anew, not moved
        assert app._master_box is box and box.winfo_ismapped()
        places.add((box.winfo_rootx(), box.winfo_rooty()))
    assert set(seen) <= {high}, seen
    assert len(places) == 1, places


def test_f9_closes_the_keyboard_in_its_window_too(app):
    app.settings["docked"] = {"group:keyboard": False}
    press(app, "F9")
    window = app.keyboard_window
    assert window is not None and not window.docked
    window.canvas.focus_force()
    pump(app, 0.1)
    window.canvas.event_generate("<KeyPress-F9>")  # with its own focus
    until(app, lambda: app.keyboard_window is None)
    press(app, "F9")  # from the editor: opens, and again closes
    assert app.keyboard_window is not None
    press(app, "F9")
    until(app, lambda: app.keyboard_window is None)


def test_the_view_keys_work_with_the_keyboard_in_front(app):
    app.settings["docked"] = {"group:keyboard": False}
    press(app, "F9")
    window = app.keyboard_window
    window.canvas.focus_force()
    pump(app, 0.1)
    played = list(app.backend.keyboard["pressed"])
    window.canvas.event_generate("<KeyPress-F6>")
    until(app, lambda: app.mixer_view is not None)
    window.canvas.event_generate("<KeyPress-F8>")
    until(app, lambda: app.launcher_view is not None)
    assert app.backend.keyboard["pressed"] == played  # no note from the keys


def test_the_mixer_takes_the_bank_width_of_the_device_file(app):
    app.settings["mixer_layout"] = "pages"  # a page at a time
    names = [f"p{n}" for n in range(1, 21)]
    type_text(app, "\n\n".join(f"{name} >> pluck()" for name in names))
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: view.pages.label.cget("text") == "1 / 3")  # banks of 8 without a device
    app.device_nav({"action": "bank", "mode": "mixer", "column": "16", "width": 16})
    until(app, lambda: view.pages.label.cget("text") == "2 / 2")
    assert view.bank == 1 and len(view.strips) == 4  # p17 … p20
    shot(app, "mixer_bank16", view)
    app._close_mixer_view()
    app._open_mixer_view()  # opened again: still banks of 16
    until(app, lambda: app.mixer_view is not None and len(app.mixer_view.strips) == 4)


def test_the_player_view_takes_the_page_width_of_the_device_file(app):
    from jamcoder import player_params as pp

    type_text(app, "b1 >> bass([0, 2], dur=1/2, lpf=800, room=0.3)")
    app.show_control_view("player")
    view = app.player_view
    until(app, lambda: view.cells)
    assert len(view.cells) % (2 * 7) == 0  # 7 a row and the strip: 8 columns
    try:
        app.device_nav({"action": "width", "mode": "player", "column": "", "width": 16})
        until(app, lambda: view._slots == 15)
        assert len(view.cells) % (2 * 15) == 0
        shot(app, "player_width16")
    finally:
        pp.set_columns(pp.COLUMNS)


def test_the_master_stays_at_the_right_in_all_three_views(app):
    type_text(app, 'd1 >> play("x-o-")  # [beat]')
    places = {}
    for name in ("mixer", "player", "launcher"):
        app.show_control_view(name)
        view = getattr(app, f"{name}_view")
        shown = lambda v=view: v.master_strip is not None and v.master_strip.frame.winfo_ismapped()  # noqa: E731
        until(app, shown)
        pump(app, 0.2)
        strip = view.master_strip
        places[name] = strip.frame.winfo_rootx()
        shot(app, f"master_in_{name}")
    assert max(places.values()) - min(places.values()) <= 4, places  # it does not move
    app.launcher_view.master_strip.fader.set(0.5)
    app.launcher_view.master_strip.fader.on_change(0.5)
    until(app, lambda: app.backend.master["level"] == 0.5)


def test_esc_cancels_learning_the_master(app):
    asked = []
    app.backend.controller_learn = lambda on_done, device=None: asked.append(on_done)
    app.learn_master(True)
    assert asked and callable(asked[0]) and app._learning == "master"
    app.tab_escape(app.tab)
    assert asked[-1] is None and app._learning is None
    assert app.status_msg.get() == "learn cancelled"


def test_a_devices_mute_on_a_group_column_mutes_its_players(app):
    tab = app.tab
    tab.text.insert(
        "1.0", 'd1 >> play("x")\n\nd2 >> play("o")\n\ndrums = Group(d1, d2)  # [strip]\n'
    )
    tab.lint_now()
    done = []
    app.backend.player_action = lambda player, action: done.append((player, action))
    app.device_nav({"action": "mute", "column": "drums"})
    pump(app)
    assert sorted(done) == [("d1", "mute"), ("d2", "mute")]


FIXED_SET = (
    'jcctl.page(1, knobs=["b1.lpf", "p9.room"], faders=["d1.amp"])\n'
    "\n"
    "b1 >> bass([0], lpf=800)\n"
    "\n"
    'd1 >> play("x", amp=var([0.5, 1]))\n'
)


def test_fixed_controls_steer_players_wherever_the_cursor_is(app):
    app.settings["controls_layout"] = "pages"  # a page at a time
    tab = app.tab
    tab.text.insert("1.0", FIXED_SET)
    tab.lint_now()
    tab.text.mark_set("insert", "5.0")  # the cursor on d1
    app.toggle_view("controls")
    pump(app)
    view = app.fixed_view
    assert view is not None
    player, param, value, movable, _kind, _colour, there = view.entries[0]
    assert (player, param.name, value, movable, there) == ("b1", "lpf", 800, True, True)
    assert view.entries[1][6] is False  # p9: no line of it
    assert [label.cget("text") for label in view.row_labels] == ["", ""]  # no names
    assert view.entries[8][3] is False and view.entries[8][4] == "var"  # d1's amp is a var
    shot(app, "fixed_view")
    app._fx_move(0, 1200)  # the knob of b1's lpf
    pump(app)
    assert "lpf=1200" in tab.text.get("3.0", "3.end") and tab.cursor_line == 5
    app._fx_swap(0, 1)  # b1.lpf and p9.room change over (dragged, or the menu)
    pump(app)
    assert tab.text.get("1.0", "1.end").startswith('jcctl.page(1, knobs=["p9.room", "b1.lpf"]')
    assert view.entries[1][0] == "b1" and view.entries[1][1].name == "lpf"
    view._grab(0, 1)  # dragged by its name onto the first place: back
    cell = view.cells[0]["name"]

    class Drop:
        x_root, y_root = cell.winfo_rootx() + 2, cell.winfo_rooty() + 2

    view._drop(Drop)
    pump(app)
    assert tab.text.get("1.0", "1.end").startswith('jcctl.page(1, knobs=["b1.lpf", "p9.room"]')
    app.device_fixed({"control": "knob", "slot": 1, "value": 0.0})  # a device's knob 1
    pump(app)
    assert "lpf=" in tab.text.get("3.0", "3.end") and "lpf=1200" not in tab.text.get("3.0", "3.end")
    assert app.backend.fixed_pages[-1]["knob"][0] == 0.0  # the devices hear where it stands now
    app._fx_remove(1)
    pump(app)
    assert tab.text.get("1.0", "1.end") == 'jcctl.page(1, knobs=["b1.lpf"], faders=["d1.amp"])'
    assert not view.pages.left.winfo_ismapped()  # one page: only the "+"
    view.pages.add.event_generate("<Button-1>")  # a new page, on screen
    pump(app)
    assert view.page == 1 and not any(view.entries) and app._fx_page == 0
    assert view.pages.go.cget("text") == "" or not view.pages.go.winfo_ismapped()
    app._fx_turn(1)  # the last already: stays
    assert view.page == 1
    app._fx_turn(-1)
    assert view.page == 0


def test_the_player_views_to_fixed_writes_the_page(app):
    from jamcoder import fixed

    app.settings["controls_layout"] = "pages"  # a page at a time
    tab = app.tab
    tab.text.insert("1.0", "b1 >> bass([0], lpf=800)\n")
    tab.lint_now()
    tab.text.mark_set("insert", "1.0")
    app.toggle_view("player")
    pump(app)
    app._pv_to_fixed("lpf", "knobs")
    app._pv_to_fixed("atk", "faders")
    app._pv_to_fixed("lpf", "faders")  # already there: stays where it is
    pump(app)
    assert tab.get_text().rstrip("\n").split("\n") == [  # at the end, under its comment
        "b1 >> bass([0], lpf=800)", "", fixed.COMMENT,
        'jcctl.page(1, knobs=["b1.lpf"], faders=["b1.atk"])',
    ]  # fmt: skip
    app.device_nav(
        {"action": "mode", "mode": "controls", "device": "nano"}
    )  # a device's mode button
    pump(app)
    assert app.fixed_view is not None and app.player_view is None
    app.device_nav({"action": "page_next", "mode": "controls", "device": "nano"})
    assert app._fx_page == 0  # one page: nowhere to go
    app._fx_new()  # the page bar's "+": page 2 on screen, the device stays
    assert app.fixed_view.page == 1 and app._fx_page == 0
    app.device_nav({"action": "page_next", "mode": "controls", "device": "nano"})
    assert app._fx_page == 1 and app.fixed_view.page == 1
    app.switch_control_view()  # Shift+F6: on to the launcher
    pump(app)
    assert app.launcher_view is not None


def test_the_looper_window_shows_the_input_and_plays_a_take_from_its_end(app):
    tab = app.tab
    tab.text.insert("1.0", "d1 >> play('x-o-')\nd2 >> play('  * ')\n\nb1 >> bass([0])\n")
    tab.lint_now()
    tab.text.mark_set("insert", "1.3")  # in the first block
    app.settings.update(loop_bars=2, loop_gain=6.0)
    app.root.focus_force()  # not the editor: the window's keys
    pump(app)
    app.root.event_generate("<Shift-F11>")  # the window, nothing recorded yet
    window = app.looper_window
    assert window is not None and app._loop_state == "" and not getattr(app, "fullscreen", False)
    assert app.backend.loop_in["gain"] == pytest.approx(10 ** (6 / 20))  # the input is on
    until(app, lambda: window.meter.find_all() and app._levels.get("@input"))
    window.monitor.set(True)
    window.fx.set("lpf=800 room")  # not code: not sent, the window says why
    window._input_changed()
    assert app.backend.loop_in["monitor"] is True and app.settings["loop_monitor"] is True
    assert app.backend.loop_in["fx"] == "" and "not code" in window.fx_note.cget("text")
    window.fx.set("lpf=800, room=0.4")
    window.fx_entry.focus_force()
    pump(app)
    window.fx_entry.event_generate("<Return>")
    assert app.backend.loop_in["fx"] == "lpf=800, room=0.4" == app.settings["loop_fx"]
    shot(app, "looper", window.window)
    app.toggle_loop_record()  # Shift+F11 again: a take of 2 bars
    until(app, lambda: app._loop_state == "armed")
    assert "disabled" in window.rec_button.state()  # one take at a time
    loop = app.backend._loop
    app.backend._loop_beat(loop["start"])
    until(app, lambda: app._loop_state == "recording")
    app.backend._loop_beat(loop["end"] - 4)  # the last bar: the code runs
    until(app, lambda: "loop(" in tab.get_text())
    from jamcoder import recording

    wanted = recording.loop_code("l1", "rec/take1", 8, loop["end"], 4, 120, fx="lpf=800, room=0.4")
    assert tab.text.get("4.0", "4.end") == wanted and loop["start"] % 4 == 0
    assert wanted.endswith("tempo=120, lpf=800, room=0.4)")  # the effects heard, in its code
    until(app, lambda: "l1" in app.backend.players)  # run, as Ctrl+Enter
    app.backend._loop_beat(loop["end"])
    until(app, lambda: app._loop_state == "" and "saved" in window.state_text.get())
    # free: from the next bar until stopped; it plays from the bar it ends on
    window.length.set("free")
    app.loop_rec()
    until(app, lambda: app._loop_state == "armed")
    loop = app.backend._loop
    start = loop["start"]
    app.backend._loop_beat(start)
    until(app, lambda: app._loop_state == "recording")
    app.backend.beat = lambda: start + 12.6  # just past its third bar: it ends there
    app.toggle_loop_record()  # Shift+F11: stop
    until(app, lambda: "rec/take2" in tab.get_text())
    line = next(t for t in tab.get_text().split("\n") if "rec/take2" in t)
    # its end has passed: a bar at a time, so it joins at the next bar
    wanted = recording.loop_code(
        "l2", "rec/take2", 12, start + 12, 4, 120, steps_only=True, fx="lpf=800, room=0.4"
    )
    assert line == wanted and "dur=4" in line
    app.backend._loop_beat(start + 12)
    until(app, lambda: app._loop_state == "")
    import math

    from jamcoder.audio_file import Sound, outline

    hits = [math.sin(i / 2) * math.exp(-(i % 500) / 80) for i in range(6000)]
    lows, highs = outline(hits, 2000)
    window.show_take({**app._loop_take, "beats": 12.0}, Sound("x", 6.0, 1000, 1, lows, highs))
    pump(app, 0.1)
    shot(app, "looper_take", window.window)
    app.loop_rec()  # and away with one
    until(app, lambda: app._loop_state == "armed")
    app.toggle_loop_record()
    until(app, lambda: "cancelled" in window.state_text.get())
    window.close()
    assert app.looper_window is None and app.backend.loop_in is None


def test_the_sample_editor_cuts_a_loop_in_its_line(app, tmp_path):
    import math
    import struct
    import wave

    folder = tmp_path / "samples"
    (folder / "rec").mkdir(parents=True)
    with wave.open(str(folder / "rec" / "take1.wav"), "wb") as out:  # 4 s: 8 beats at 120
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(2000)
        hits = (int(12000 * math.sin(i / 3) * math.exp(-(i % 1000) / 150)) for i in range(8000))
        out.writeframes(b"".join(struct.pack("<h", v) for v in hits))
    app.backend.sample_folders = [str(folder)]
    tab = app.tab
    app.say("")
    tab.text.insert("1.0", 'd1 >> play("x")\n\nl1 >> loop("rec/take1", dur=8)\n')
    tab.lint_now()
    app.backend.execute('l1 >> loop("rec/take1", dur=8)')  # it plays
    tab.text.mark_set("insert", "3.4")
    app.open_sample_editor()
    until(app, lambda: app.sample_window is not None)
    window = app.sample_window
    pump(app, 0.2)
    assert window.cut.beats == 8.0 and window.cut.tempo == 120.0
    window.slices.set("4")
    window._slices_chosen()
    assert tab.text.get("3.0", "3.end") == 'l1 >> loop("rec/take1", dur=8)'  # not yet
    assert window.dirty and "●" in window.apply_button.cget("text")
    window.apply()  # Ctrl+Enter
    assert not window.dirty and tab.text.get("3.0", "3.end") == (
        'l1 >> loop("rec/take1", [0, 2, 4, 6], dur=2, tempo=120)'
    )
    window.set_step(window._step_at(window._x(2.5)), 2)  # step 2: slice 3 (the menu)
    window._step_click(window._x(6.5), right=True)  # step 4: left out
    window.apply()
    assert tab.text.get("3.0", "3.end") == (
        'l1 >> loop("rec/take1", [0, 4, 4, 0], dur=[2, 2, 2, rest(2)], tempo=120)'
    )
    assert app.backend.previews[-1] == ("file", str(folder / "rec" / "take1.wav"), 4.0, 2.0, 120.0)
    assert window.order.get() == "1 3 3 -"
    until(app, lambda: window._head is not None or window._head_next is not None)
    window.head_at()
    parts, beat_seconds, t0 = window._head or window._head_next  # where step 2 plays
    assert parts == [(2.0, 2.0)] and beat_seconds == 0.5
    assert window.head_at(t0 + 0.5) == 3.0 and window.head_at(t0 - 0.1) is None
    window.order.set("1 2 x")  # typed wrong: as it was
    window._order_typed()
    assert window.order.get() == "1 3 3 -"
    window.order.set("1 3 3 -")
    x_end = window._x(8.0) - 1  # the end marker, dragged to beat 6 on the grid
    window._press(type("E", (), {"x": x_end, "y": 20})())
    window._motion(type("E", (), {"x": window._x(6.1), "y": 20, "state": 0})())
    window._release(None)
    assert window.cut.length == 6.0
    window.apply()
    assert tab.text.get("3.0", "3.end") == (  # the same order, slices of the new length
        'l1 >> loop("rec/take1", [0, 3, 3, 0], dur=[1.5, 1.5, 1.5, rest(1.5)], tempo=120)'
    )
    count = len(app.backend.previews)
    window.play_cut()  # ▶: the steps in their order, round and round
    played = lambda: [p for p in app.backend.previews[count:] if p[0] == "file"]  # noqa: E731
    until(app, lambda: len(played()) >= 2)
    assert [p[2:4] for p in played()[:2]] == [(0.0, 1.5), (3.0, 1.5)]
    assert app._sample_job is not None
    until(app, lambda: window._head is not None)  # a round's playhead sweeps the cut
    assert window._head[0] == [(0.0, 6.0)]
    window.stop()
    assert app._sample_job is None and window._head is None
    # the next round, planned as the last one ends, shows once it is heard
    window.show_playhead([(0.0, 4.0)], 0.5)
    start = window._head[2]
    window.show_playhead([(0.0, 4.0)], 0.5, delay=2.0)
    assert window.head_at(start + 1.9) == pytest.approx(3.8)  # the last round runs to its end
    assert window.head_at(start + 2.5) == pytest.approx(1.0, abs=0.01)
    window.stop()
    shot(app, "sample_editor", window.window)
    # a file opened from disk: apply makes a new player of it
    app.backend.sample_pack = lambda: str(folder)
    # save…: the cut as it plays (3 s: 4 slices of 1.5 beats), then into l1 with apply
    trimmed = window.cut.trimmed()  # save trimmed…: only the ends
    assert trimmed.slices == 1 and trimmed.length == 6.0
    app.save_sample_cut(window.cut, str(folder / "rec" / "take1_cut.wav"))
    until(app, lambda: "take1_cut" in window.title.get())
    assert window.cut.beats == 6.0 and window.dirty
    with wave.open(str(folder / "rec" / "take1_cut.wav")) as saved:
        assert saved.getnframes() == 6000
    window.apply()
    assert tab.text.get("3.0", "3.end") == 'l1 >> loop("rec/take1_cut", 0, dur=6, tempo=120)'
    window.stretch.set(True)  # the whole file: stretch can play it, its pitch kept
    window._stretch_chosen()
    window.apply()
    assert tab.text.get("3.0", "3.end") == 'l1 >> stretch("rec/take1_cut", 0, dur=6, tempo=120)'
    window.play_cut()
    until(app, lambda: app.backend.previews[-1][0] == "stretch")
    assert app.backend.previews[-1][2] == 6.0
    window.stop()
    window.cut = window.cut.moved(start=1.0)  # a part: loop again
    window._changed()
    assert not window.stretch.get()
    tab.text.mark_set("insert", "1.3")
    app.open_sample_path(str(folder / "rec" / "take1.wav"))
    until(app, lambda: "new player" in window.target.get())
    window.cut = window.cut.moved(start=2.0, end=6.0)
    window.apply()
    assert tab.text.get("3.0", "3.end") == 's1 >> loop("rec/take1", 2, dur=4, tempo=120)'
    assert window.target.get() == "→ s1" and "s1" in app.backend.players
    window._turn()  # reverse: the whole cut backwards
    window.apply()
    assert tab.text.get("3.0", "3.end") == ('s1 >> loop("rec/take1", 2, dur=4, tempo=120, rate=-1)')
    window.slices.set("2")  # sliced it sounds the same: the last slice first, each backwards
    window._slices_chosen()
    assert window.order.get() == "2r 1r"
    window.flip_step(1)  # one step forwards again, heard at once
    file = str(folder / "rec" / "take1.wav")
    assert app.backend.previews[-1] == ("file", file, 2.0, 2.0, 120.0)
    window.order.set("1r 2")  # typed
    window._order_typed()
    window._play_step(0)
    assert app.backend.previews[-1] == ("file", file, 2.0, 2.0, 120.0, "back")
    window.apply()
    assert tab.text.get("3.0", "3.end") == (
        's1 >> loop("rec/take1", [2, 4], dur=2, tempo=120, rate=[-1, 1])'
    )
    window.tempo.set("100")  # Ctrl+Z takes it back, the field with it
    window._tempo_given()
    assert window.cut.tempo == 100.0
    window.order_entry.focus_force()
    pump(app)
    window.order_entry.event_generate("<Control-z>")  # in a field: the field's
    pump(app)
    assert window.cut.tempo == 100.0
    window.canvas.focus_force()
    pump(app)
    window.window.event_generate("<Control-z>")
    pump(app)
    assert window.cut.tempo == 120.0 and window.tempo.get() == "120"
    window._tempo_given()  # leaving the field gives what it shows: no change
    assert window.cut.tempo == 120.0
    window.redo()
    assert window.tempo.get() == "100"
    window.close()
    assert app.sample_window is None


def test_rec_on_a_device_records_the_keyboard_and_the_looper(app, monkeypatch):
    done = []
    monkeypatch.setattr(app, "toggle_recording", lambda: done.append("keyboard"))
    monkeypatch.setattr(app, "toggle_loop_record", lambda: done.append("looper"))
    for action in ("record", "loop"):
        app._dispatch("nav", {"action": action, "mode": "mixer", "column": "", "device": "nano"})
    assert done == ["keyboard", "looper"]


def test_a_controls_page_has_a_parameter_once(app):
    tab = app.tab
    tab.text.insert("1.0", FIXED_SET)
    tab.lint_now()
    app.toggle_view("controls")
    pump(app)
    app._fx_fill(2)  # a free knob: what the page has already is not offered
    assert "b1.lpf" not in app._fx_picker.items and "d1.amp" not in app._fx_picker.items
    app._fx_picker.on_pick("d1.amp")  # still picked (typed in the code): it moves here
    pump(app)
    assert tab.text.get("1.0", "1.end") == ('jcctl.page(1, knobs=["b1.lpf", "p9.room", "d1.amp"])')


def test_the_launcher_frames_what_a_pad_device_shows(app):
    app.tab.text.insert("1.0", "\n".join(f"p{i} >> pluck([{i}])" for i in range(1, 11)) + "\n")
    app.tab.lint_now()
    app.toggle_view("launcher")
    pump(app)
    state = {"name": "APC mini mk2", "kind": "grid", "connected": True, "offset": [8, 0],
             "layout": {"columns": 8, "rows": 8}}  # fmt: skip
    app._controller_event(state)  # its second page of columns
    pump(app)
    view = app.launcher_view
    assert view.areas == [(9, 1, 8, 8, app.device_colour("APC mini mk2"))]
    assert len(view._area_lines) == 4 and view._area_lines[0].winfo_ismapped()
    app._controller_event({**state, "connected": False})  # gone: no frame
    pump(app)
    assert view.areas == [] and not view._area_lines


def test_controls_side_by_side_a_device_moves_a_column(app):
    tab = app.tab
    tab.text.insert("1.0", 'jcctl.page(2, knobs=["b1.lpf"])\n\nb1 >> bass([0], lpf=800)\n')
    tab.lint_now()
    app.settings.update(controls_layout="grow", controls_step="column")
    app._device_modes, app._device_order = {"nano": "controls"}, ["nano"]
    app.toggle_view("controls")
    pump(app)
    view = app.fixed_view
    assert [b["number"] for b in view.blocks] == [0, 1]  # both pages, side by side
    assert [label.cget("text") for label in view.row_labels] == ["", ""]  # no names
    for _ in range(3):
        app._fx_device_turn(1)  # a column each
    pump(app)
    assert app._fx_first == 3 and view.window[:2] == (3, 8) and len(view._lines) == 4
    app.device_fixed({"control": "knob", "slot": 6, "value": 0.0})  # column 9: page 2's first
    pump(app)
    assert "lpf=800" not in tab.text.get("3.0", "3.end")
    assert view.blocks[1]["cells"][0]["mark"].cget("text") == "K6"
    app._fx_device_turn(20)  # no further than the last page's start
    assert app._fx_first == 8


def test_the_player_view_side_by_side_a_device_moves_a_column(app):
    values = ", ".join(f"{n}=0.{i + 1}" for i, n in enumerate(
        ("lpf", "room", "hpf", "mix", "echo", "shape", "chop", "crush", "dist")))  # fmt: skip
    app.tab.text.insert("1.0", f"b1 >> pluck([0], {values})\n")
    app.tab.lint_now()
    app.tab.text.mark_set("insert", "1.0")
    app.settings.update(player_layout="grow", player_step="column")
    app._device_modes, app._device_order = {"nano": "player"}, ["nano"]
    app.toggle_view("player")
    pump(app)
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1"))
    assert view.width == 2 * pp.SLOTS  # both pages, side by side
    for _ in range(3):
        app._pv_device_page(1)
    pump(app)
    assert app._pv_pages["b1"] == 3 and view.window[:2] == (3, pp.SLOTS)
    assert len(view._lines) == 4
    marked = [c["param"] for c in view.cells if c["mark"].winfo_ismapped()]
    assert marked[0] == "mix" and "lpf" not in marked
    app._pv_device_move({"control": "knob", "slot": 2, "value": 1.0})  # the window's first: mix
    pump(app)
    assert "mix=0.4" not in app.tab.get_text()


def test_the_mixer_side_by_side_frames_what_a_device_reaches(app):
    type_text(app, "\n\n".join(f"p{n} >> pluck()" for n in range(1, 11)))
    app.settings.update(mixer_layout="grow")
    app._device_modes, app._device_order = {"nano": "mixer"}, ["nano"]
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 10)  # every strip, no banks
    app.device_nav({"action": "bank", "mode": "mixer", "column": "2", "width": 8})
    until(app, lambda: len(view._lines) == 4)
    assert view.first == 2 and view.pages.label.cget("text") in ("", "1 / 1")
    # the devices hear what their buttons move
    assert app.backend.steps == {"launcher": "column", "mixer": "page"}


def test_the_keyboards_live_effects_are_heard_and_recorded(app):
    window = app.show_keyboard()
    pump(app)
    window.fx.set("lpf=800, room=0.4")
    window._fx_changed()
    assert app.backend.keyboard_effects == "lpf=800, room=0.4"
    assert app.settings["keyboard_fx"] == "lpf=800, room=0.4"
    window.fx.set("lpf=")  # no code: not sent, the label says so
    window._fx_changed()
    assert app.backend.keyboard_effects == "lpf=800, room=0.4"
    assert window.fx_label.cget("fg") == app.theme["error"]
    window.fx.set("room=0.4")
    window._fx_changed()
    notes = [{"beat": i, "note": 60, "velocity": 100, "length": 1} for i in range(4)]
    app._recorded({"notes": notes, "bars": 1, "beats_per_bar": 4.0})
    assert "room=0.4)" in app.tab.get_text()


def test_another_grid_writes_the_last_take_anew(app):
    window = app.show_keyboard()
    window.grid.set("1/4")
    pump(app)
    app.tab.text.insert("end", "\n# after\n")
    app.tab.text.mark_set("insert", "1.0")
    notes = [{"beat": 4.0, "note": 60, "velocity": 100, "length": 0.4},  # a bar late
             {"beat": 4.6, "note": 62, "velocity": 100, "length": 0.4}]  # fmt: skip
    app._recorded({"notes": notes, "bars": 2, "beats_per_bar": 4.0})
    text = app.tab.get_text()
    assert "rest(" not in text and "dur=[1/2, 7/2]" in text  # 4.6 on 1/4: 4.5
    window.grid.set("1/1")
    window._grid_chosen()
    text = app.tab.get_text()
    assert "k1 >> pluck([0, 1], dur=[1, 3]" in text and "dur=[1/2" not in text
    assert text.count("k1 >>") == 1 and "# after" in text
    app.tab.text.insert(f"{app.tab.text.search('k1', '1.0')} lineend", " # mine")
    window.grid.set("1/4")
    window._grid_chosen()  # changed by hand: left alone
    assert "dur=[1, 3]" in app.tab.get_text()


def test_trim_off_keeps_the_empty_bars_and_writes_the_take_anew(app):
    window = app.show_keyboard()
    pump(app)
    assert window.trim.get() is True  # on by default
    notes = [{"beat": 6.0, "note": 60, "velocity": 100, "length": 1},  # after a bar and a half
             {"beat": 7.0, "note": 62, "velocity": 100, "length": 1}]  # fmt: skip
    app._recorded({"notes": notes, "bars": 3, "beats_per_bar": 4.0})
    # the empty first and last bar out: the second, from its half
    assert "k1 >> pluck([None, 0, 1], dur=[2, 1, 1]" in app.tab.get_text()
    assert app.status_msg.get().startswith("k1: 1 bar recorded")
    window.trim.set(False)
    window._trim_toggled()  # off: all three bars
    assert "k1 >> pluck([None, 0, 1], dur=[6, 1, 5]" in app.tab.get_text()
    assert app.settings["keyboard_trim"] is False and "empty bars kept" in app.status_msg.get()
    window.trim.set(True)
    window._trim_toggled()
    assert "dur=[2, 1, 1]" in app.tab.get_text() and app.tab.get_text().count("k1 >>") == 1


def test_typing_in_fx_plays_no_notes(app):
    press(app, "F9")
    window = app.keyboard_window
    window.fx_entry.focus_force()
    pump(app, 0.1)
    for key in ("<KeyPress-a>", "<KeyPress-space>", "<KeyRelease-a>"):
        window.fx_entry.event_generate(key)
    pump(app, 0.05)
    assert app.backend.keyboard["played"] == 0 and app.keyboard_window is window
    window.fx_entry.event_generate("<Escape>")  # back to the piano, not closed
    pump(app, 0.05)
    assert app.keyboard_window is window and window.window.focus_get() is window.canvas


def test_the_synth_browser_shows_instruments_only(app):
    press(app, "F2")
    pump(app, 0.2)
    browser = app.browser
    browser.show_synths()
    rows = browser.synths.get_children()
    assert "pads" in rows
    assert not {"MidiOut", "play", "audioin", "loop"} & set(rows)  # no sound to look for


def test_player_and_controls_say_which_device_works_them(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800)")
    app.device_mode_heard({"device": "nanoKONTROL2", "mode": "controls"})
    app.toggle_view("player")
    pump(app)
    texts = lambda view: [b.cget("text") for b in view.devices.winfo_children()]  # noqa: E731
    assert texts(app.player_view) == ["nanoKONTROL2 → controls"]  # it is elsewhere
    shot(app, "player_device_elsewhere", app.player_view)
    app.toggle_view("controls")
    pump(app)
    badge = app.fixed_view.devices.winfo_children()[0]
    assert badge.cget("text") == "● nanoKONTROL2"  # it works this view
    assert badge.cget("bg") == app.device_colour("nanoKONTROL2")
    shot(app, "controls_device_here", app.fixed_view)
    app.device_mode_heard({"device": "nanoKONTROL2", "mode": "player"})  # CYCLE on the device
    pump(app)
    assert texts(app.fixed_view) == ["nanoKONTROL2 → player"]
    app.device_mode_heard({"device": "nanoKONTROL2", "mode": ""})  # unplugged
    pump(app)
    assert texts(app.fixed_view) == []


def test_cue_runs_a_block_into_the_headphones_and_back(app):
    tab = app.tab
    type_text(app, "d1 >> play('x-o-')\n\np1 >> pluck([0, 2, 4])")
    tab.lint_now()
    tab.text.mark_set("insert", "1.3")
    app.run_cue()
    assert app.status_msg.get() == "cue: d1"
    until(app, lambda: app.player_states.get("d1", {}).get("cued"))
    assert app.cued_names == {"d1"}
    assert "◉" in gutter_texts(tab)
    tab.text.mark_set("insert", "3.3")
    app.run(find_block)
    until(app, lambda: "p1" in app.player_states)
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: view is not None and len(view.strips) >= 2)
    shot(app, "cue")
    number = next(c["strip"] for c in view.columns if c["name"] == "p1")
    view._press(number, "cue")
    until(app, lambda: app.player_states["p1"]["cued"])
    app.cue_source("@keyboard")
    until(app, lambda: "@keyboard" in app.cued_names)
    tab.text.mark_set("insert", "1.3")
    app.cue_key()  # d1 back to the hall
    until(app, lambda: not app.player_states["d1"]["cued"])
    app.stop_cued()  # p1 stops; the keyboard stays cued
    until(app, lambda: set(app.player_states) == {"d1"})
    assert app.cued_names == {"@keyboard"}


def test_keyboard_and_looper_have_a_cue_switch(app):
    keys = app.show_keyboard()
    looper = app.show_looper()
    pump(app, 0.2)
    assert keys.cue_switch is not None and looper.cue_switch is not None
    assert not keys.cue_switch.cued
    keys.cue_switch.canvas.event_generate("<Button-1>")
    until(app, lambda: keys.cue_switch.cued)
    assert "@keyboard" in app.cued_names and not looper.cue_switch.cued
    looper.cue_switch.canvas.event_generate("<Button-1>")
    until(app, lambda: looper.cue_switch.cued)
    shot(app, "keyboard_cue_switch", keys.window)
    shot(app, "looper_cue_switch", looper.window)
    keys.cue_switch.canvas.event_generate("<Button-1>")  # back to the hall
    until(app, lambda: not keys.cue_switch.cued)
    keys.close()
    looper.close()


def test_windows_stay_on_top_as_the_settings_say(app, monkeypatch):
    """What a window asks the window manager (a headless one may not answer)."""
    asked = []
    original = tk.Wm.wm_attributes

    def spy(window, *args):
        if args and args[0] == "-topmost":
            asked.append((window, *args))
        return original(window, *args)

    monkeypatch.setattr(tk.Wm, "attributes", spy)
    app.settings["on_top"] = ["looper"]
    looper = app.show_looper().window
    app.show_browser()
    browser = app.browser.window
    assert asked == [(looper, "-topmost", True), (browser, "-topmost", False)]
    asked.clear()
    dialog = app.show_settings()
    dialog.on_top["looper"].set(False)
    dialog.on_top["browser"].set(True)
    dialog.apply()
    assert app.settings["on_top"] == ["browser"]
    assert (looper, "-topmost", False) in asked and (browser, "-topmost", True) in asked
    shot(app, "settings_on_top", dialog.window)
    dialog.cancel()


def test_the_player_views_pages_side_by_side_are_reached_by_the_page_bar(app):
    app.root.geometry("1200x800")
    names = [
        "lpf",
        "hpf",
        "room",
        "mix",
        "echo",
        "chop",
        "shape",
        "crush",
        "bits",
        "coarse",
        "dist",
        "formant",
        "slide",
    ]
    many = ", ".join(f"{p}=0.2" for p in names)
    type_text(app, f"b1 >> bass([0], {many})")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1"))
    pump(app, 0.3)
    assert view.pages.left.winfo_ismapped()  # more than one page: the bar is there
    view._turn(1)  # ▶: the view scrolls to page 2, the code stays
    pump(app, 0.2)
    assert view.pages.shown == 1 and view.canvas.xview()[0] > 0
    view._go(0)  # its dot
    pump(app, 0.2)
    assert view.canvas.xview()[0] == 0


def test_all_shows_the_synths_other_parameters_and_moving_one_writes_it(app):
    type_text(app, "b1 >> bass([0, 2], rel=0.5)")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1 · bass"))
    names = lambda: [c["name"].cget("text") for c in view.cells if c["frame"].winfo_ismapped()]  # noqa: E731
    until(app, lambda: "rel" in names())
    assert "peak" not in names()
    view.on_all()
    until(app, lambda: {"rel", "atk", "peak"} <= set(names()))
    assert view.all_button.cget("bg") == app.theme["fg"] and app.settings["pv_all"]
    atk = next(c for c in view.cells if c["param"] == "atk")
    rel = next(c for c in view.cells if c["param"] == "rel")
    assert atk["knob"].untouched and not rel["knob"].untouched  # not in the line: dimmed
    shot(app, "player_all", view)
    atk["knob"].set(0.5)
    until(app, lambda: "atk=" in app.tab.get_text())
    until(app, lambda: not next(c for c in view.cells if c["param"] == "atk")["knob"].untouched)
    view.on_all()
    until(app, lambda: "peak" not in names() and "atk" in names())


def test_unused_parameters_leave_the_line_in_one_step(app):
    text = "k1 >> bass(\n    [0, 2],\n    fcut=1.4,\n    rel=0.5, osync=1,\n    omix=2,\n)"
    type_text(app, text)
    app.tab.text.mark_set("insert", "3.5")
    app.remove_unheard()
    assert app.tab.get_text() == "k1 >> bass(\n    [0, 2],\n    rel=0.5, \n)"
    assert app.status_msg.get() == "k1: 3 unused removed"
    app.tab.text.edit_undo()
    assert app.tab.get_text() == text
    app.tab.text.mark_set("insert", "1.0")
    app.tab.set_text("k1 >> bass([0], rel=1)")
    app.remove_unheard()
    assert app.status_msg.get() == "k1: nothing unused"


def test_the_line_goes_with_the_sound_between_the_clock_events(app):
    import time

    app._clock_state = {"bar": 2, "beat": 0, "beats_per_bar": 4, "bpm": 120, "latency": 0.25}
    app._clock_at = time.monotonic() - 0.5  # one beat at 120 since the event at beat 4
    assert abs(app._clock_beat(heard=False) - 5.0) < 0.05
    assert abs(app._beat_now() - 4.5) < 0.05  # heard: half a beat (0.25 s) later
    app._clock_at = time.monotonic() - 10  # no event for long (stopped): not on and on
    assert abs(app._clock_beat(heard=False) - 5.5) < 0.05


def test_a_take_with_a_length_stops_by_itself_and_stays_whole(app, monkeypatch):
    window = app.show_keyboard()
    pump(app)
    assert window.bars.get() == "free"
    window.bars.set("2")
    window._bars_chosen()
    assert app.settings["keyboard_bars"] == "2" and app.record_bars() == 2
    monkeypatch.setattr(app.backend, "beat", lambda: 1.0)
    app.toggle_recording()  # from beat 4, two bars
    assert app.backend._rec["bars"] == 2
    app.backend.keyboard_note(60, 100, True)  # at beat 1: the count-in, not recorded
    monkeypatch.setattr(app.backend, "beat", lambda: 9.0)  # a note in the second bar only
    app.backend.keyboard_note(64, 100, True)
    app.backend.keyboard_note(64, 100, False)
    app.backend.record_due(12.0)
    pump(app, 0.1)
    text = app.tab.get_text()
    assert "k1 >> pluck([None, 2], dur=[5, 3]" in text  # the empty first bar kept: 2 bars
    window.bars.set("free")
    window._bars_chosen()


def test_keyboard_keys_count_by_where_they_lie(app):
    window = app.show_keyboard()
    window.canvas.focus_force()
    pump(app, 0.1)
    if not window.positional:
        pytest.skip("not X11")
    played = []
    window.play = lambda note, velocity, on: played.append((note, on))
    window.window.event_generate("<KeyPress>", keycode=47, keysym="semicolon")  # right of L
    pump(app, 0.05)
    window.window.event_generate("<KeyRelease>", keycode=47, keysym="semicolon")
    pump(app, 0.2)
    assert played[0] == (12 * (window.octave + 1) + 16, True) and played[-1][1] is False
    window.window.event_generate("<KeyPress-a>")  # A by its keycode (38) too
    pump(app, 0.05)
    assert played[-1] == (12 * (window.octave + 1), True)
    window.window.event_generate("<KeyRelease-a>")
    pump(app, 0.2)
    assert window.letters[0] == "A"


def test_f12_switches_the_metronome(app):
    assert any(key == "<F12>" for key, _ in app._panel_keys())
    app.toggle_metronome()
    assert app.backend.metronome_on and "metronome" in app.tools_row.marks
    assert "metronome on" in app.status_msg.get()
    app.toggle_metronome()
    assert not app.backend.metronome_on and "metronome" not in app.tools_row.marks


def test_without_a_player_the_views_show_a_hint_not_an_empty_strip(app):
    app.toggle_view("mixer")
    pump(app, 0.3)
    assert app.mixer_view.empty.winfo_ismapped()  # no players in the text yet
    app.toggle_view("player")
    pump(app, 0.3)
    panel = app.player_view
    assert not panel.strip_holder.winfo_ismapped()
    assert "player's line" in panel.empty.cget("text")
    tab = app.tab
    tab.set_text("p1 >> pluck([0, 2], dur=1)\n")
    tab.lint_now()
    app._run_block(tab, blocks.Block(1, 1, "p1 >> pluck([0, 2], dur=1)"))
    tab.text.mark_set("insert", "1.0")
    until(app, lambda: panel.strip_holder.winfo_ismapped())  # the cursor on its line


def test_keys_that_work_everywhere_work_in_every_window(app):
    """Ctrl+. stops from a tool window; Ctrl+P and Ctrl+S from console and
    keyboard; with Ctrl held the keyboard plays no note."""
    stops, saves, palettes = [], [], []
    app.stop_all = lambda: stops.append(1)
    app.save = lambda tab=None: saves.append(1) or True
    app.command_palette = lambda: palettes.append(1)
    app.open_beat_editor()
    pump(app)
    window = app.beat_window.window
    window.focus_force()
    pump(app)
    window.event_generate("<Control-period>")
    pump(app)
    assert stops  # the beat editor's Ctrl+.
    app.beat_window.close()
    app.toggle_keyboard()
    pump(app)
    keyboard = app.keyboard_window
    keyboard.canvas.focus_force()
    pump(app)
    keyboard.canvas.event_generate("<KeyPress>", keysym="s", state=0x4)  # Ctrl+S
    pump(app)
    assert saves and not keyboard._keys_down  # saved, no note
    keyboard.canvas.event_generate("<KeyPress>", keysym="p", state=0x4)  # Ctrl+P
    pump(app)
    assert palettes


def test_the_launcher_names_its_scenes_in_their_colour(app):
    """On stage one must see which row is the drop: its name at the ▶, in the
    heading's colour; a row with nothing to launch has no ▶."""
    type_text(
        app, '# [scene intro]\nk1 >> play("x")\n\n# [scene the drop orange]\nk1 >> play("x-x-")'
    )
    app.show_control_view("launcher")
    until(app, lambda: app.launcher_view.columns == ["k1"])
    view = app.launcher_view
    assert view.scene_names == {1: "intro", 2: "the drop"}
    texts = [b.cget("text") for b in view.scenes]
    assert texts[:2] == ["▶ intro", "▶ the drop"] and texts[2] == ""
    assert view.scenes[1].cget("fg") == track_colours.hex_of("orange")
    shot(app, "launcher_scene_names", view)
