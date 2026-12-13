"""GUI tests, the panels: controller, console, browser, OSC stream, keyboard, help.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import tkinter as tk
from tkinter import ttk

import pytest
from gui_helpers import gutter_click, gutter_texts, press, pump, shot, type_text, until

from jamcoder import blocks, learn, library
from jamcoder.app import App
from jamcoder.backends.fake import FakeBackend
from jamcoder.blocks import find_block
from jamcoder.grid_view import mix
from jamcoder.theme import blend

pytestmark = pytest.mark.gui


def test_controller_panel_opens_only_when_asked_and_is_remembered(app, tmp_path):
    # code that imports or creates a controller, a device plugged in: no panel
    apc = "from apc_mini import ApcMini; apc = ApcMini(dock=True)"
    app._run_block(app.tab, blocks.Block(1, 1, apc))
    pump(app)
    assert not app.show_controller.get() and app.controller is None
    app.toggle_controller()  # View > Pad controller
    until(app, lambda: app.controller is not None)
    assert app.settings["controller"] is True
    app._controller_event({**app.backend.apc.snapshot(), "name": "APC mini mk2"})
    pump(app)
    assert app.controller is not None  # the user's choice stays
    app.close(force=True)
    again = App(tk.Tk(), FakeBackend, autosave_dir=tmp_path / "a2", config_dir=tmp_path / "cfg")
    pump(again)
    assert again.show_controller.get() and again.controller is None  # no pad controller yet
    again._run_block(again.tab, blocks.Block(1, 1, apc))
    until(again, lambda: again.controller is not None)
    again.toggle_controller()
    pump(again)
    assert again.controller is None and again.settings["controller"] is False
    again.close(force=True)


def test_any_other_controller_shows_its_groups(app):
    from jamcoder.controller_panel import ControllerPanel

    window = tk.Toplevel(app.root)  # as a code-made controller has it: a window
    panel, sent = ControllerPanel(window, None, None, app.theme), []
    panel.pack()
    pump(app)
    panel.on_control = lambda kind, n, v: sent.append((kind, n, round(v, 2)))
    panel.on_button = lambda name, pressed: sent.append((name, pressed))

    def control(value, text="", lit=False):
        return {"label": "", "value": value, "untouched": value is None, "text": text,
                "linked": bool(text), "lit": lit}  # fmt: skip

    state = {
        "device": "MiniLab", "connected": True, "mode": "custom", "strips": [],
        "groups": [
            {"name": "knobs", "type": "knob", "controls": [control(0.5, "l1.lpf\n= 1265"),
                                                           control(None)]},
            {"name": "pads", "type": "button", "controls": [control(None, "mute d1", True)]},
        ],
    }  # fmt: skip
    panel.show(state)
    pump(app)
    assert panel.custom.winfo_ismapped()
    assert panel._widgets[("knobs", 1)]["text"].cget("text") == "l1.lpf\n= 1265"
    assert panel._lit["pads:1"] is True and panel._help("pads:1") == "mute d1"
    panel._widgets[("knobs", 2)]["control"].set(0.25)
    panel.buttons["pads:1"].event_generate("<ButtonPress-1>")
    assert sent == [("knobs", 2, 0.25), ("pads:1", True)]
    shot(app, "controller_custom")
    panel.show(state)  # the same groups: nothing is built again
    assert panel._widgets[("knobs", 1)]["text"].winfo_exists()
    panel.show({"device": "MiniLab", "groups": []})
    pump(app)
    assert panel.custom is None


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
        browser.preset_name.set("default")
        browser.save_preset()  # the play line becomes the template of play
        assert "play/default" in browser.synths.get_children()
        assert (
            (tmp_path / "cfg" / "presets" / "play" / "default.py").read_text().startswith('("-x"')
        )
        browser.synths.selection_set("play/default")
        browser.insert_synth()
        assert app.tab.get_text().endswith('\n\nd2 >> play("-x", amp=1, sample=1)')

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
    assert [t for t, _ in learn.files("tutorials")][:2] == ["1 · First sound", "2 · Drums"]
    assert len(learn.files("examples")) == 6
    app.lesson_palette("tutorials")
    pump(app)
    app.palette.entry.event_generate("<Return>")
    pump(app)
    assert len(app.tabs) == 2 and app.tab.get_text().startswith("# 1 · First sound")
    assert app.tab.document.path is None and not app.tab.document.dirty
    shot(app, "tutorial")
    for _, path in [*learn.files("tutorials"), *learn.files("examples")]:
        problems = app.backend.language.lint(path.read_text())
        assert problems == [], path.name
    app.open_lesson(learn.CHEATSHEET)
    assert app.tab.get_text().startswith("# Cheat sheet")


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


def test_console_and_controller_show_hide_and_auto_hide(app, tmp_path):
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

    apc = "from apc_mini import ApcMini; a = ApcMini(dock=True)"
    app._run_block(app.tab, blocks.Block(1, 1, apc))
    state = {**app.backend.apc.snapshot(), "name": "APC mini mk2"}
    app.post("controller", state)
    pump(app, 0.2)
    assert app.controller is None  # on screen only: it does not take the room by itself
    app.post("controller", {**state, "connected": True})
    pump(app, 0.2)
    assert app.controller is None  # nor when a device appears: F6 shows it
    app.toggle_controller()  # F6
    until(app, lambda: app.controller is not None)
    app.toggle_controller()
    until(app, lambda: app.controller is None)
    assert app._console_shown()
    app.toggle_controller()
    until(app, lambda: app.controller is not None and app.controller.winfo_ismapped())
    panes = app.pane.panes()
    assert panes.index(str(app.controller)) == 1 and panes[-1] == str(app.docks["bottom"])
    shot(app, "panels")

    for auto in app.autohide.values():  # the same steps, shorter waits
        auto.dwell, auto.linger = 0.05, 0.15
    stays = 0.35  # longer than dwell plus linger and a few ticks
    app.auto_hide["bottom"].set(True)
    app._auto_hide_toggled("bottom")
    until(app, lambda: not app._console_shown() and app.controller is None)
    for edge in ("bottom", "right"):  # measuring works wherever the pointer is
        assert app._pointer(edge)[0] in (True, False)
    away = (False, False, False)
    where = {"bottom": (True, False, False), "right": away}  # it rests at the bottom edge
    app._pointer = lambda edge: where[edge]
    until(app, lambda: app._console_shown() and app.controller is not None)
    until(app, lambda: abs(app.log_frame.winfo_height() - 260) <= 2)
    where["bottom"] = (False, True, False)  # over the panels: they stay
    pump(app, stays)
    assert app._console_shown()
    where["bottom"] = away  # back in the editor
    until(app, lambda: not app._console_shown() and app.controller is None)
    app.toggle_console()  # F4 still shows it for good
    until(app, app._console_shown)
    where["bottom"] = (True, False, False)
    until(app, lambda: app.controller is not None)
    where["bottom"] = away
    until(app, lambda: app.controller is None)
    pump(app, stays)
    assert app._console_shown()  # only the console stays
    saved = library.load_settings(tmp_path / "cfg")
    assert saved["auto_hide_bottom"] is True and saved["console"] is True
    assert "auto_hide_right" not in saved  # the right edge is another switch
    app.auto_hide["bottom"].set(False)
    app._auto_hide_toggled("bottom")
    until(app, lambda: app._console_shown() and app.controller is not None)
    app.set_console_side("right")  # back beside the editor, as wide as before
    until(app, lambda: app.split.panes()[-1] == str(app.docks["right"]))
    assert list(app.pane.panes()) == [str(app.split), str(app.controller)]
    until(app, lambda: abs(app.log_frame.winfo_width() - 300) <= 2)
    # the right edge hides and shows the console alone; the controller stays below
    app.auto_hide["right"].set(True)
    app._auto_hide_toggled("right")
    until(app, lambda: list(app.split.panes()) == [str(app.notebook)])
    assert app.controller is not None
    where["bottom"] = (True, False, False)  # the bottom edge does not bring it
    pump(app, stays)
    assert not app._console_shown()
    where.update(bottom=away, right=(True, False, False))
    until(app, app._console_shown)
    until(app, lambda: abs(app.log_frame.winfo_width() - 300) <= 2)
    where["right"] = away
    until(app, lambda: not app._console_shown())
    assert app.controller is not None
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
    app.set_theme("retro")  # built again, still on and in its place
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
    window.length.set("fixed")
    window._length_chosen()
    assert app.backend.keyboard["hold"] is False
    until(app, lambda: window.length.get() == "fixed")
    window.window.event_generate("<KeyPress-s>")
    pump(app, 0.05)
    window.close()  # a key still down is let go
    assert app.keyboard_window is None and app.backend.keyboard["pressed"] == []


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
        "k1 >> pluck([0, 2, 4], dur=[1, 3/2, 11/2], sus=[1, 1/2, 3/2], amp=0.79,"
        " scale=Scale.major)"
    )  # two bars, as the last key went up after the first; velocity 100 is amp 0.79
    assert window.rec_text.get() == "● rec" and app.status_msg.get().startswith("k1: 2 bars")
    app.run(blocks.find_block)
    until(app, lambda: "k1" in app.backend.players)


def test_the_console_says_what_it_is_and_clears(app):
    bar = app.log_frame.winfo_children()[0]
    label, clear = bar.winfo_children()
    assert label.cget("text") == "console" and clear.cget("text") == "clear"
    app.log("hello\n")
    until(app, lambda: "hello" in app.logbox.get("1.0", "end"))
    clear.invoke()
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
             if isinstance(w, ttk.Button) and w.cget("text") == "play"]  # fmt: skip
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
    browser.open_synth_file()
    browser.open_synth_folder()
    assert opened == [str(scd)] and shown == [str(scd)]
    browser.synths.selection_set("pluck")  # no file: nothing to open, it says so
    pump(app)
    browser.open_synth_file()
    assert opened == [str(scd)]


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
    browser._effect_menu.invoke(0)
    browser._effect_menu.invoke(2)
    assert opened == [str(scd), str(source)]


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


def test_a_click_on_midi_in_the_status_line_shows_the_controller(app):
    before = app.show_controller.get()
    app.midi_label.event_generate("<Button-1>")
    pump(app)
    assert app.show_controller.get() is not before
    app.midi_label.event_generate("<Button-1>")
    pump(app)
    assert app.show_controller.get() is before


APC_SET = """from apc_mini import ApcMini
apc = ApcMini()

Clock.bpm = 120  # [tempo blue]

d1 >> play("x-o-")

d1 >> play("x-o-[--]")  # [fill orange]

b1 >> bass([0, 2])
"""


def test_apc_mini_on_screen_launches_the_grid(app):
    tab = app.tab
    tab.text.insert("1.0", APC_SET)
    app._run_block(tab, blocks.Block(1, 2, "from apc_mini import ApcMini\napc = ApcMini()"))
    app.show_controller.set(True)
    app._controller_toggled()
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    view = app.controller.apc
    until(app, lambda: view.heads[0].cget("text") == "d1")
    assert [h.cget("text") for h in view.heads[:3]] == ["d1", "b1", "code"]
    assert view.cells[(1, 2)][2] == "fill" and view.cells[(3, 1)][2] == "tempo"

    def click(widget, shift=False):
        widget.event_generate("<ButtonPress-1>", state=0x1 if shift else 0)
        widget.event_generate("<ButtonRelease-1>")
        pump(app)

    click(view.pads[(1, 2)])  # d1, the fill
    until(app, lambda: app.backend.executed[-1].startswith('d1 >> play("x-o-[--]")'))
    until(app, lambda: view.cells[(1, 2)][0] == "playing" and view.cells[(1, 1)][0] == "clip")
    click(view.pads[(1, 1)])  # the other d1: switches
    until(app, lambda: view.cells[(1, 1)][0] == "playing" and view.cells[(1, 2)][0] == "clip")
    click(view.pads[(2, 1)])
    assert set(app.backend.players) == {"d1", "b1"}
    click(view.pads[(2, 1)], shift=True)  # shift: stops b1
    until(app, lambda: "b1" not in app.backend.players)
    click(view.pads[(3, 1)])  # code without players runs too
    assert app.backend.executed[-1] == "Clock.bpm = 120  # [tempo blue]"
    app.backend.executed.clear()
    click(view.pads[(3, 2)])  # empty
    assert app.backend.executed == [] and "empty" in app.status_msg.get()
    app._launch_event({"scene": 1})  # the whole first row
    until(app, lambda: set(app.backend.players) == {"d1", "b1"})
    app._launch_event({"track": 1})  # stop d1's column
    until(app, lambda: set(app.backend.players) == {"b1"})
    view.faders[1].set(0.25)  # b1's fader
    until(app, lambda: (app._controller_state or {}).get("faders", [0, 0])[1] == 0.25)


def test_each_device_keeps_its_place(app):
    app.show_controller.set(True)
    app._controller_toggled()
    tab = app.tab
    app._run_block(tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: app.detach_controller.get())  # the APC: a window of its own
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    assert app._controller_window is not None
    assert app.controller.apc.faders[0].canvas.master is app.controller.apc  # below the pads
    app.detach_controller.set(False)  # View > Arrange > Controller in a window: off
    app._detach_toggled()
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    assert app._controller_window is None
    assert app.settings["docked"] == {"APC mini mk2": True}
    assert app.controller.apc.faders[0].canvas.master is not app.controller.apc  # at the right

    app.settings["docked"]["keyboard"] = True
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


def test_another_pad_controller_draws_its_own_layout(app):
    tab = app.tab
    app.show_controller.set(True)
    app._controller_toggled()
    code = "from launchpad_mini import LaunchpadMini; lp = LaunchpadMini()"
    app._run_block(tab, blocks.Block(1, 1, code))
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    view = app.controller.apc
    assert view.layout["scenes"] == 7 and view.layout["tracks_at"] == "top"
    assert view.faders == [] and view.shift is not None
    assert int(view.shift.grid_info()["row"]) == int(view.pads[(1, 8)].grid_info()["row"])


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


def test_a_pad_controller_shown_its_inputs_go_to_it(app):
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    assert list(app._controller_states) == ["APC mini mk2"]
    assert app._controller_name == "APC mini mk2"
    sent = []
    app.backend.controller_button = lambda *args: sent.append(args)
    app.controller.on_button("shift", True)
    assert sent == [("shift", True, "APC mini mk2")]


def test_the_devices_page_moves_a_panel_at_once(app):
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._windows)
    app.apply_settings({"docked": {"APC mini mk2": True}})  # saved on the devices page
    pump(app)
    assert app._windows == {} and app._docked_name == "APC mini mk2"
    assert app.settings["docked"] == {"APC mini mk2": True}


def test_running_a_block_sends_the_columns_again(app):
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._lights_sent)
    sent = []
    app.backend.launcher = lambda columns, lights, device=None, members=None: sent.append(columns)
    pump(app, 0.3)
    assert sent == []  # the same grid: nothing new
    app._run_block(app.tab, blocks.Block(1, 1, "drums = Group(d1, d2)"))
    until(app, lambda: sent)  # a Group the agent did not have before gets its fader


def test_the_grid_turns_its_page_on_screen_as_on_the_device(app):
    names = ["d1", "d2", "d3", "b1", "b2", "p1", "p2", "p3", "k1", "k2"]
    app.tab.text.insert("1.0", "\n\n".join(f"{n} >> pluck([0], amp=0.1)" for n in names) + "\n")
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._windows)
    view = app._windows["APC mini mk2"][1].apc
    until(app, lambda: view.heads[0].cget("text") == "d1")
    view.on_button("shift", True)
    view.on_button("track 8", True)  # ▶
    view.on_button("shift", False)
    until(app, lambda: view.heads[0].cget("text") == "k1")
    assert view.heads[1].cget("text") == "k2" and view.heads[2].cget("text") == ""
    assert "columns 9-16" in view.device.cget("text")
    assert (1, 1) in view.cells  # k1's clip, at the left on this page
    view.on_button("pad 2 1", True)  # k2's block, launched
    until(app, lambda: any("k2 >>" in code for code in app.backend.executed))


def test_older_agent_code_is_said_in_the_status_line(app):
    app._dispatch("stale", {"running": "old", "files": "new"})
    assert app.status_msg.get() == "agent code changed: Run > Restart engine"


def test_a_group_column_sends_its_players_along(app):
    app.tab.text.insert(
        "1.0", 'd1 >> play("x")\n\nd2 >> play("-")\n\ndrums = Group(d1, d2)  # [strip]\n'
    )
    sent = []
    app.backend.launcher = lambda columns, lights, device=None, members=None: sent.append(
        (columns, members)
    )
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: sent and sent[-1][0])  # once the text is read
    assert sent[-1] == (["drums"], {"drums": ["d1", "d2"]})  # its line has not run


def test_player_view_follows_the_cursor_and_writes_into_the_line(app):
    type_text(app, "b1 >> bass([0, 2], lpf=800, room=[0, 0.5])")
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: view.title.cget("text").startswith("b1 · bass"))
    names = [cell["name"].cget("text") for cell in view.cells]
    assert names[:3] == ["lpf", "room", ""] and names[7] == ""  # page 1: what the code names
    assert names[14] == "amp" and names[21] == "atk"  # behind: the rest, effects above
    assert view.cells[0]["value"].cget("text") == "800"
    assert view.cells[1]["value"].cget("text") == "pattern"  # a pattern is left alone
    faint = blend(app.theme["panel"], app.theme["gutter"], 0.35)
    assert view.groups[1]["line"].cget("bg") == faint  # not in the code: a grey line

    view.cells[0]["knob"].set(1.0)  # lpf to the top
    view.cells[21]["knob"].set(0.5)  # atk is not in the line: appended
    pump(app)
    text = app.tab.get_text()
    assert "lpf=8000" in text and text.endswith(",\n    atk=1)")  # a line of its own
    assert [c["name"].cget("text") for c in view.cells][21] == "atk"  # it stays where it was
    shot(app, "player_view", view)

    app.toggle_player_view()
    assert app.player_view is None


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
    until(app, lambda: view.strips[1]["value"].cget("text") == "0.50\n-6.0 dB")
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
    app.toggle_player_view()  # away, and back as it was
    assert app.mixer_view is None and app.player_view is None
    app.toggle_player_view()
    assert app.mixer_view is not None
    app.switch_control_view()  # Shift+F6: in the order of F6, F7, Shift+F7, F8
    assert app.player_view is not None and app.mixer_view is None
    app.switch_control_view()
    assert app.fixed_view is not None and app.player_view is None
    app.switch_control_view()
    assert app.launcher_view is not None and app.fixed_view is None
    app.switch_control_view()
    assert app.mixer_view is not None and app.launcher_view is None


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
    type_text(app, "b1 >> bass([0, 2], lpf=800)\np1 >> pluck([0])")
    app.tab.text.mark_set("insert", "1.3")
    app.tab._cursor_moved()
    until(app, lambda: app.backend.pages and app.backend.pages[-1][0] == "b1")
    values = app.backend.pages[-1][1]  # what the device must catch: lpf, the code's
    assert values["fader"] == [None]  # the volume is the mixer's: b1 has no strip yet
    assert 0.35 < values["knob"][1] < 0.4 and len(values["knob"]) == 2  # 800 Hz (log)
    app._dispatch("instrument", {"control": "knob", "slot": 2, "value": 1.0, "device": "nano"})
    pump(app)
    app._pv_page(1)  # page 2: what the code does not name, atk first
    app._dispatch("instrument", {"control": "fader", "slot": 2, "value": 0.5, "device": "nano"})
    pump(app)
    assert app.tab.text.get("1.0", "2.end") == "b1 >> bass([0, 2], lpf=8000,\n    atk=1)"
    app.settings["params_on_new_lines"] = False  # off: at the end of the line
    app._dispatch("instrument", {"control": "fader", "slot": 3, "value": 0.5, "device": "nano"})
    pump(app)
    assert app.tab.text.get("2.0", "2.end") == "    atk=1, decay=1)"  # 0 … 2

    app._dispatch(
        "nav", {"action": "track_next", "mode": "instrument", "column": "", "device": "nano"}
    )
    until(app, lambda: app.backend.pages[-1][0] == "p1")
    app._dispatch("nav", {"action": "mode", "mode": "mixer", "column": "", "device": "nano"})
    until(app, lambda: app.mixer_view is not None and app.player_view is None)
    app._dispatch("nav", {"action": "mode", "mode": "instrument", "column": "", "device": "nano"})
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
    app._dispatch("pickup", {"mode": "instrument", "control": "knob", "slot": 2, "device": "n"})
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


def test_the_mixer_shows_every_bank_and_underlines_the_devices(app):
    lines = [f"p{n} >> pluck([{n}])" for n in range(1, 21)]  # 20 players: three banks
    type_text(app, "\n".join(lines))
    app.run(find_block)
    app.switch_control_view()
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 20)
    assert len(view.groups) == 3
    lines_bg = lambda: [g["line"].cget("bg") for g in view.groups]  # noqa: E731
    fg, panel = app.theme["fg"], app.theme["panel"]
    assert lines_bg() == [fg, panel, panel]
    shot(app, "mixer_banks", view)
    app._dispatch("nav", {"action": "bank", "mode": "mixer", "column": "2", "device": "nano"})
    until(app, lambda: lines_bg() == [panel, panel, fg])
    pump(app, 0.2)
    left, right = view.canvas.xview()
    group = view.groups[2]["frame"]
    width = view.body.winfo_reqwidth()
    assert (
        left * width <= group.winfo_x()
        and group.winfo_x() + group.winfo_reqwidth() <= right * width + 1
    )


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
        if isinstance(w, tk.Label)
    ]
    assert sorted(tabs) == ["fixed", "launcher", "mixer", "player"]


def test_the_player_view_shows_every_page_and_its_strip_as_the_mixer(app):
    type_text(app, "d1 >> play('x-o-')\nb1 >> bass([0, 2], lpf=800)")
    app.run(find_block)
    app.toggle_player_view()
    view = app.player_view
    until(app, lambda: app._pv_column("b1") is not None and view.strip.title.cget("text") == "b1")
    count = len(view.groups)
    assert count >= 3 and len(view.cells) == count * 14  # every page, side by side
    fg, panel = app.theme["fg"], app.theme["panel"]
    dim, faint = blend(panel, fg, 0.2), blend(panel, app.theme["gutter"], 0.35)
    lines = lambda: [g["line"].cget("bg") for g in view.groups]  # noqa: E731
    assert view.strip_line.cget("bg") == fg and lines()[0] == fg  # page 1: one line
    assert view.gap_line.cget("bg") == fg
    assert view.strip.buttons["S"].cget("fg") == app.theme["ok"]  # it plays
    shot(app, "player_pages", view)
    assert lines()[1:] == [faint] * (count - 1)  # behind the code's page: faint grey
    app._pv_page(2)  # page 3: white, though not in the code; page 1 and the strip dimmed
    until(app, lambda: lines() == [dim, faint, fg] + [faint] * (count - 3))
    assert view.strip_line.cget("bg") == dim and view.gap_line.cget("bg") == panel
    shot(app, "player_page3", view)
    headings = [g["heading"].cget("text") for g in view.groups]
    assert headings[0] == "in code" and "more" in headings
    view.on_sort()  # the head's sort button
    assert app.status_msg.get() == "controls sorted as in the code"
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
    press(app, "F7")  # again: away
    assert not app._control_view_shown()
    press(app, "F2")
    pump(app, 0.2)
    assert app.browser is not None  # the browser is on F2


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
    assert app._pv_pages["b1"] == 1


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
    assert app.player_view is not None and app.player_view.master is app.pane
    assert app._views_win is None


def test_tracks_have_colours_by_rule_or_free_and_the_block_that_ran_last(app):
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
    assert mixer.strips[0].title.cget("fg") == PALETTE["red"]  # as the block it ran last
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
    assert view.row_labels[0].cget("text") == "knobs"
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
    until(app, lambda: tab.block_colours.get(3) == PALETTE["red"])
    assert tab.block_colours[1] == PALETTE["green"] and tab.block_colours[4] == PALETTE["red"]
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
    app.show_player_strip.set(False)  # View > Player buttons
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


def test_more_room_for_code_toolbar_in_tabs_row_quiet_console_narrow_margin(app):
    assert app.toolbar.winfo_manager() == "place"  # no row of its own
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
    assert app.backend.device_modes[-1] == "mixer"  # the device's faders: the strips
    app.levels_event({"d1": [0.9, 0.4]})
    pump(app, 0.05)
    assert view.strips[0].meter.find_withtag("level")
    shot(app, "mixer_levels", view)
    high = view.strips[0].bar._rms
    until(app, lambda: view.strips[0].bar._rms < high - 0.1)  # no new value: it falls, slowly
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
    assert "-6.0 dB" in master.value.cget("text")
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


def test_the_launcher_demo_has_five_scenes_and_its_colours(app):
    from pathlib import Path

    from jamcoder import track_colours

    app.settings["track_colours"] = track_colours.PRESETS
    demo = Path(__file__).parent.parent / "examples" / "launcher_demo.py"
    type_text(app, demo.read_text())
    app.show_control_view("launcher")
    view = app.launcher_view
    columns = ["p1", "lo", "hh", "k1", "b1", "sd", "l1", "fx"]
    until(app, lambda: view.columns == columns)
    assert list(view.scene_names.values()) == ["intro", "groove", "build", "drop", "outro"]
    colours = app.track_colours()
    assert [colours[c] for c in columns] == [
        "orange", "blue", "green", "green", "yellow", "green", "magenta", "white"
    ]  # fmt: skip
    app.launch_scene(4)  # the drop
    until(app, lambda: {"k1", "b1", "l1"} <= set(app.player_states))
    pump(app, 0.3)
    shot(app, "launcher_demo", view)


def test_the_meter_shows_its_zones_and_a_clip_lamp(app):
    app.show_control_view("mixer")
    bar = app.mixer_view.master_strip.bar
    app.levels_event({"@master": [1.0, 0.8]})  # 0 dB peak: clipping
    pump(app)
    colours = {bar.canvas.itemcget(i, "fill") for i in bar.canvas.find_withtag("level")}
    assert {app.theme["ok"], app.theme["warn"], app.theme["error"]} <= colours
    assert bar.canvas.itemcget(bar.lamp, "fill") == app.theme["error"]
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


def test_the_launcher_grows_with_its_rows(app):
    app.root.geometry("1200x900")
    type_text(app, 'k1 >> play("x")')
    app.show_control_view("launcher")
    view = app.launcher_view
    until(app, lambda: view.columns == ["k1"])
    pump(app, 0.3)
    low = view.winfo_height()
    rows = "\n\n".join(f'# [scene s{n}]\nk1 >> play("x{"-" * n}")' for n in range(1, 9))
    app.tab.text.delete("1.0", "end")
    type_text(app, rows)
    until(app, lambda: len(view.scene_names) == 8)
    until(app, lambda: view.winfo_height() > low)
    pump(app, 0.3)
    stop = view.stops[0]
    bottom = stop.winfo_rooty() + stop.winfo_height()
    assert bottom <= view.canvas.winfo_rooty() + view.canvas.winfo_height()  # the stops in view
    shot(app, "launcher_grown")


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
    names = [f"p{n}" for n in range(1, 21)]
    type_text(app, "\n\n".join(f"{name} >> pluck()" for name in names))
    app.show_control_view("mixer")
    view = app.mixer_view
    until(app, lambda: len(view.strips) == 20)
    assert len(view.groups) == 3  # banks of 8 without a word from a device
    app.device_nav({"action": "bank", "mode": "mixer", "column": "1", "width": 16})
    until(app, lambda: len(view.groups) == 2)
    assert view.bank == 1 and view.bank_label.cget("text") == "2/2"
    assert view.groups[1]["line"].cget("bg") == app.theme["fg"]  # the second bank underlined
    shot(app, "mixer_bank16", view)
    app._close_mixer_view()
    app._open_mixer_view()  # opened again: still banks of 16
    until(app, lambda: app.mixer_view is not None and len(app.mixer_view.groups) == 2)


def test_the_player_view_takes_the_page_width_of_the_device_file(app):
    from jamcoder import player_params as pp

    type_text(app, "b1 >> bass([0, 2], dur=1/2, lpf=800, room=0.3)")
    app.show_control_view("player")
    view = app.player_view
    until(app, lambda: view.cells)
    assert len(view.cells) % (2 * 7) == 0  # 7 a row and the strip: 8 columns
    try:
        app.device_nav({"action": "width", "mode": "instrument", "column": "", "width": 16})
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
    'jcfix.page(1, knobs=["b1.lpf", "p9.room"], faders=["d1.amp"])\n'
    "\n"
    "b1 >> bass([0], lpf=800)\n"
    "\n"
    'd1 >> play("x", amp=var([0.5, 1]))\n'
)


def test_fixed_controls_steer_players_wherever_the_cursor_is(app):
    tab = app.tab
    tab.text.insert("1.0", FIXED_SET)
    tab.lint_now()
    tab.text.mark_set("insert", "5.0")  # the cursor on d1
    app.toggle_view("fixed")
    pump(app)
    view = app.fixed_view
    assert view is not None and app.backend.device_modes[-1] == "fixed"
    player, param, value, movable, _kind, _colour, there = view.entries[0]
    assert (player, param.name, value, movable, there) == ("b1", "lpf", 800, True, True)
    assert view.entries[1][6] is False  # p9: no line of it
    assert view.entries[8][3] is False and view.entries[8][4] == "var"  # d1's amp is a var
    shot(app, "fixed_view")
    app._fx_move(0, 1200)  # the knob of b1's lpf
    pump(app)
    assert "lpf=1200" in tab.text.get("3.0", "3.end") and tab.cursor_line == 5
    app.device_fixed({"control": "knob", "slot": 1, "value": 0.0})  # a device's knob 1
    pump(app)
    assert "lpf=" in tab.text.get("3.0", "3.end") and "lpf=1200" not in tab.text.get("3.0", "3.end")
    assert app.backend.fixed_pages[-1]["knob"][0] == 0.0  # the devices hear where it stands now
    app._fx_remove(1)
    pump(app)
    assert tab.text.get("1.0", "1.end") == 'jcfix.page(1, knobs=["b1.lpf"], faders=["d1.amp"])'
    app._fx_turn(1)  # page 2: free
    assert app._fx_page == 1 and not any(view.entries)
    app._fx_turn(1)  # round: page 1 again
    assert app._fx_page == 0


def test_the_player_views_to_fixed_writes_the_page(app):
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
    assert tab.text.get("1.0", "1.end") == 'jcfix.page(1, knobs=["b1.lpf"], faders=["b1.atk"])'
    assert tab.text.get("2.0", "2.end").startswith("b1 >> bass")
    app.device_nav({"action": "mode", "mode": "fixed", "device": "nano"})  # a device's mode button
    pump(app)
    assert app.fixed_view is not None and app.player_view is None
    app.device_nav({"action": "page_next", "mode": "fixed", "device": "nano"})
    assert app._fx_page == 1
    app.switch_control_view()  # Shift+F6: on to the launcher
    pump(app)
    assert app.launcher_view is not None and app.backend.device_modes[-1] == "launcher"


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
    window._input_changed()
    assert app.backend.loop_in["monitor"] is True and app.settings["loop_monitor"] is True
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

    wanted = recording.loop_code("l1", "rec/take1", 8, loop["end"], 4, 120)
    assert tab.text.get("4.0", "4.end") == wanted and loop["start"] % 4 == 0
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
    wanted = recording.loop_code("l2", "rec/take2", 12, start + 12, 4, 120, steps_only=True)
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
    assert window.target.get() == "into s1" and "s1" in app.backend.players
    window.close()
    assert app.sample_window is None
