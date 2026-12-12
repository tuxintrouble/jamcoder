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

pytestmark = pytest.mark.gui


def test_controller_panel_mirrors_and_sends_input(app):
    # offline there is a controller, but no device: it stays away until F6
    assert not app.show_controller.get() and app.controller is None
    app.toggle_controller()
    until(app, lambda: app.controller is not None and app.controller.winfo_ismapped())
    type_text(app, "d1 >> play('x-o-')")
    app.run(find_block)
    pump(app)
    panel = app.controller
    assert panel.strips[0]["head"].cget("text") == "Ch1 d1"
    assert panel.mode.cget("text") == "MIXER  Bk1/4"

    panel.buttons["s1"].event_generate("<ButtonPress-1>")
    panel.buttons["s1"].event_generate("<ButtonRelease-1>")
    fader = panel.strips[0]["fader"]
    fader.canvas.event_generate("<ButtonPress-1>", x=10, y=10)
    fader.canvas.event_generate("<ButtonRelease-1>", x=10, y=10)
    pump(app)
    assert panel._lit["s1"] is True and fader.value == 1.0
    assert panel.strips[0]["fader_text"].cget("text") == "vol 1.00"
    shot(app, "controller")

    panel.buttons["cycle"].event_generate("<ButtonPress-1>")
    pump(app)
    assert panel.mode.cget("text") == "PARAMETER  Pg1/4" and panel._lit["cycle"] is True
    assert panel.strips[0]["knob_text"].cget("text") == "nkp[1]\n–"


def test_controller_panel_opens_only_when_asked_and_is_remembered(app, tmp_path):
    # code that imports or creates a controller, a device plugged in: no panel
    app._controller_event({"device": "nanoKONTROL2", "connected": True, "strips": []})
    pump(app)
    assert not app.show_controller.get() and app.controller is None
    assert app.status_midi.get().startswith("midi")
    app.toggle_controller()  # F6
    until(app, lambda: app.controller is not None)
    assert app.settings["controller"] is True
    app._controller_event({"device": "nanoKONTROL2", "connected": False, "strips": []})
    pump(app)
    assert app.controller is not None  # the user's choice stays
    app.close(force=True)
    again = App(tk.Tk(), FakeBackend, autosave_dir=tmp_path / "a2", config_dir=tmp_path / "cfg")
    pump(again)
    assert again.show_controller.get() and again.controller is not None
    again.toggle_controller()
    pump(again)
    assert again.controller is None and again.settings["controller"] is False
    again.close(force=True)


def test_any_other_controller_shows_its_groups(app):
    app.toggle_controller()
    until(app, lambda: app.controller is not None and app.controller.winfo_ismapped())
    panel, sent = app.controller, []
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
    assert not panel.nano.winfo_ismapped() and panel.custom.winfo_ismapped()
    assert panel._widgets[("knobs", 1)]["text"].cget("text") == "l1.lpf\n= 1265"
    assert panel._lit["pads:1"] is True and panel._help("pads:1") == "mute d1"
    panel._widgets[("knobs", 2)]["control"].set(0.25)
    panel.buttons["pads:1"].event_generate("<ButtonPress-1>")
    assert sent == [("knobs", 2, 0.25), ("pads:1", True)]
    shot(app, "controller_custom")
    panel.show(state)  # the same groups: nothing is built again
    assert panel._widgets[("knobs", 1)]["text"].winfo_exists()
    panel.show({"device": "nanoKONTROL2", "groups": [], "strips": []})
    pump(app)
    assert panel.custom is None and panel.nano.winfo_ismapped()


def test_controller_panel_detach_and_hide(app):
    app.toggle_controller()
    until(app, lambda: app.controller is not None)
    docked = app.controller
    app.detach_controller.set(True)  # View > Arrange > Controller in a window
    app._detach_toggled()
    pump(app)
    assert app.controller is not docked and app._controller_window is not None
    assert app.controller.mode.cget("text") == "MIXER  Bk1/4"  # state survives the move
    app._controller_closed()  # window closed by the user
    pump(app)
    assert app.controller is None and not app.show_controller.get()
    app.backend.controller_button("cycle")
    pump(app)
    assert app.controller is None  # stays hidden once the user decided
    app.show_controller.set(True)
    app._controller_toggled()
    app.detach_controller.set(False)
    app._detach_toggled()
    pump(app)
    assert app.controller.mode.cget("text") == "PARAMETER  Pg1/4"
    assert app.controller is docked  # built once, only taken out while hidden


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
    assert app.console_side == "bottom"  # a first start: below the editor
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

    app.post("controller", app.backend.controller.snapshot([]))
    pump(app, 0.2)
    assert app.controller is None  # on screen only: it does not take the room by itself
    app.post("controller", {**app.backend.controller.snapshot([]), "connected": True})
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
    state = dict(app.backend.controller.snapshot([]), connected=True)
    app.post("controller", state)
    until(app, lambda: app.midi_label.cget("fg") == app.theme["ok"])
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
    until(app, lambda: app.controller is not None)
    assert not app.detach_controller.get()  # the nanoKONTROL2: docked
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
    app._controller_state = {"kind": "grid", "bound": {"1": "drums"}, "auto": True}
    grid = app._grid(tab)
    assert grid.columns == ["drums", "b1"] and grid.players_of(1) == ("d1", "d2")
    app._controller_state = {"kind": "grid", "bound": {"2": "b1"}, "auto": False}
    assert app._grid(tab).columns == ["-", "b1"]
    app._controller_state = {"kind": "grid", "bound": {"1": "drums"}, "auto": True}
    app.player_states.update({"d1": {}, "d2": {}, "b1": {}})
    stopped = []
    app.backend.player_action = lambda player, action: stopped.append((player, action))
    app.launch_track(1)  # the group's column: both stop
    assert sorted(p for p, _a in stopped) == ["d1", "d2"]


def test_two_devices_one_shown_inputs_go_to_it(app):
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: app.controller is not None and app.controller.apc is not None)
    assert list(app._controller_states) == ["nanoKONTROL2", "APC mini mk2"]
    assert app._controller_name == "APC mini mk2"  # the new one is shown
    app.backend.controller_control("fader", 1, 0.2, "nanoKONTROL2")  # the other one moves
    pump(app)
    assert app._controller_name == "APC mini mk2" and app.controller.apc is not None
    app.select_controller("nanoKONTROL2")
    until(app, lambda: app.controller.apc is None)
    sent = []
    app.backend.controller_button = lambda *args: sent.append(args)
    app.controller.on_button("s1", True)
    assert sent == [("s1", True, "nanoKONTROL2")]


def test_each_device_its_panel_docked_ones_share_with_tabs(app):
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._windows)
    window, apc_panel = app._windows["APC mini mk2"]
    assert app._dock_up and app._docked_name == "nanoKONTROL2"  # both at once
    assert app._docked.apc is None and apc_panel.apc is not None
    assert not app._docked.tabs.winfo_ismapped()  # one docked device: no tabs
    sent = []
    app.backend.controller_button = lambda *args: sent.append(args)
    apc_panel.on_button("shift", True)
    app._docked.on_button("s1", True)
    assert sent == [("shift", True, "APC mini mk2"), ("s1", True, "nanoKONTROL2")]

    app.settings["docked"] = {"APC mini mk2": True}  # now both docked
    app._place_controller()
    pump(app)
    assert app._windows == {} and app._docked_name == "APC mini mk2"
    assert app._docked.tabs.winfo_ismapped() and app._docked.apc is not None
    app.select_controller("nanoKONTROL2")  # its tab
    pump(app)
    assert app._docked_name == "nanoKONTROL2" and app._docked.apc is None
    shot(app, "two_devices")


def test_the_devices_lesson_brings_two_devices_with_tabs(app):
    from jamcoder import learn

    path = next(p for _, p in learn.files("tutorials") if p.name == "11_devices.py")
    text = path.read_text()
    app.show_controller.set(True)
    app._controller_toggled()
    cards = text.split("\n\n")
    upto = next(i for i, card in enumerate(cards) if "ApcMini(dock=True)" in card)
    for card in cards[1 : upto + 1]:
        code = "\n".join(line for line in card.splitlines() if not line.startswith("#"))
        if code.strip():
            app._run_block(app.tab, blocks.Block(1, 1, code))
            pump(app)
    until(app, lambda: {"nanoKONTROL2", "APC mini mk2"} <= set(app._controller_states))
    until(app, lambda: app._docked.tabs.winfo_ismapped())
    assert app._windows == {}  # both docked: a tab each
    shot(app, "lesson_devices")


def test_the_devices_page_moves_a_panel_at_once(app):
    app.show_controller.set(True)
    app._controller_toggled()
    app._run_block(app.tab, blocks.Block(1, 1, "from apc_mini import ApcMini; apc = ApcMini()"))
    until(app, lambda: "APC mini mk2" in app._windows)
    app.apply_settings({"docked": {"APC mini mk2": True}})  # saved on the devices page
    pump(app)
    assert app._windows == {} and app._docked.tabs.winfo_ismapped()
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
    assert app.status_msg.get() == "agent code changed: Engine > Restart"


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
