"""Tools > Bounce… (bounce_window.py, app_bounce.py) with the fake backend."""

import pytest
from gui_helpers import pump, shot, type_text, until

from jamcoder.blocks import find_block

pytestmark = pytest.mark.gui

SET = "d1 >> play('x-o-')\np1 >> pluck([0, 2], dur=1/2)\np2 >> blip([0])\n\nb1 >> bass([0])"


def playing(app):
    type_text(app, SET)
    app.tab.text.mark_set("insert", "1.3")
    app.backend.execute("d1 >> play('x-o-')")
    app.backend.execute("p1 >> pluck([0, 2], dur=1/2)")  # p2 does not play
    until(app, lambda: {"d1", "p1"} <= set(app.player_states))


def test_the_block_at_the_cursor_its_players_and_the_file(app):
    playing(app)
    window = app.open_bounce()
    assert list(window.chosen) == ["d1", "p1", "p2"]  # the block's, not b1
    until(app, lambda: "not playing" in window.checks["p2"].cget("text"))
    assert window.players() == ["d1", "p1", "p2"] and window.name.get() == "d1-p1-p2"
    assert window.target.get().endswith("/loops/d1-p1-p2.wav")
    window.chosen["p1"].set(False)
    window._changed()
    until(app, lambda: window.target.get().endswith("/loops/d1-p2.wav"))
    window.name.set("groove")
    window._name_given()
    window.chosen["p1"].set(True)
    window._changed()
    until(app, lambda: window.target.get().endswith("/loops/groove.wav"))
    assert window.name.get() == "groove"  # typed: it stays
    shot(app, "bounce", window.window)
    window.close()
    assert app.bounce_window is None


def test_a_selection_bounces_only_its_lines(app):
    playing(app)
    app.tab.text.tag_add("sel", "2.0", "2.end")
    window = app.open_bounce()
    assert list(window.chosen) == ["p1"]
    window.close()


def test_the_bar_counts_in_records_and_says_how_the_file_plays(app):
    playing(app)
    window = app.open_bounce()
    until(app, lambda: window.target.get())
    window.dur.set("8")
    window._dur_given()
    app._beat_now = lambda: 0.0
    window.go()
    until(app, lambda: window.job)
    start = window.job["start"]
    app._beat_now = lambda: start - 2
    until(app, lambda: window.said.get() == "starts in 2 beats")
    assert window.go_button.instate(["disabled"]) and window.cancel_button.cget("text") == "stop"
    app._beat_now = lambda: start + 2
    until(app, lambda: window.said.get() == "recording 3/8 beats")
    assert 0.2 < window.fraction < 0.3
    shot(app, "bounce_recording", window.window)
    app.backend.bounce_beat(start + 8)
    until(app, lambda: window.state == "done")
    assert window.said.get().endswith('plays as l1 >> loop("loops/d1-p1-p2", dur=8)')
    assert window.copy_button.winfo_ismapped() or window.copy_button.winfo_manager()
    assert app.status_msg.get().startswith("bounced: ") and window.go_button.cget("text") == (
        "bounce again"
    )
    shot(app, "bounce_done", window.window)
    window._copy()
    assert app.root.clipboard_get() == 'l1 >> loop("loops/d1-p1-p2", dur=8)'
    window.close()


def test_stop_cancels_a_bounce_and_writes_nothing(app):
    playing(app)
    window = app.open_bounce()
    until(app, lambda: window.target.get())
    window.go()
    until(app, lambda: window.job)
    window.cancel()  # the button says "stop" now: the window stays
    until(app, lambda: window.said.get() == "cancelled: no file written")
    assert app.bounce_window is window and window.state == "ready"
    assert not app.backend.bounced
    window.cancel()  # now it closes
    assert app.bounce_window is None


def test_no_player_at_the_cursor(app):
    type_text(app, "Clock.bpm = 120")
    window = app.open_bounce()
    assert not window.chosen and window.go_button.instate(["disabled"])
    assert "no player here" in window.said.get()
    window.close()
    pump(app)
    assert find_block  # the block finder the window starts from


def test_save_as_takes_any_folder(app, tmp_path):
    playing(app)
    window = app.open_bounce()
    until(app, lambda: window.target.get())
    asked = []
    window.choose_file = lambda folder, name: (
        asked.append((folder, name)) or str(tmp_path / "takes" / "my take.wav")
    )
    window._save_as()
    assert asked == [("/fake/samples/loops", "d1-p1-p2.wav")]  # from where it would go
    assert window.path.get() == str(tmp_path / "takes") and window.name.get() == "my take"
    until(app, lambda: window.target.get() == f"→ {tmp_path / 'takes' / 'my take.wav'}")
    assert window.play_line() == f'l1 >> loop("{tmp_path / "takes" / "my take.wav"}", dur=8)'
    app.player_states["l1"] = {}  # l1 taken: the next one
    assert window.play_line().startswith("l2 >> loop(")
    shot(app, "bounce_save_as", window.window)
    window.choose_file = lambda folder, name: ""  # cancelled: as it was
    window._save_as()
    assert window.name.get() == "my take"
    window.close()
    assert app.settings.get("bounce_path", "loops") == "loops"  # save as… was for that one
    window = app.open_bounce()
    assert window.path.get() == "loops"  # the next one goes where it went before
    window.path.set("x")
    window.close()
    assert app.settings["bounce_path"] == "x"  # a place of the pack is kept
    app.settings["bounce_path"] = "~/Desktop"  # from before this rule
    window = app.open_bounce()
    assert window.path.get() == "loops"
    window.close()


def test_ctrl_shift_b_opens_it_in_the_editor(app):
    playing(app)
    app.tab.text.focus_force()
    pump(app)
    app.tab.text.event_generate("<KeyPress>", keysym="B", state=0x4 | 0x1)  # Ctrl+Shift+B
    until(app, lambda: app.bounce_window is not None)
    assert list(app.bounce_window.chosen) == ["d1", "p1", "p2"]
    app.bounce_window.close()


def test_a_player_that_does_not_play_is_sent_with_its_line(app):
    playing(app)
    sent = []
    real = app.backend.bounce
    app.backend.bounce = lambda action, reply=None, **how: (
        sent.append((action, how)) or real(action, reply, **how)
    )
    window = app.open_bounce()
    until(app, lambda: window.target.get())
    window.go()
    until(app, lambda: window.job)
    (how,) = [h for a, h in sent if a == "start"]
    assert how["players"] == ["d1", "p1", "p2"] and how["code"]["p2"] == "p2 >> blip([0])"
    assert how["copy"] is False  # those that play: as they sound
    window.cancel()
    until(app, lambda: window.state == "ready")
    sent.clear()
    window.copy.set(True)  # as written: every one from its line
    shot(app, "bounce_as_written", window.window)
    window.go()
    until(app, lambda: window.job)
    (how,) = [h for a, h in sent if a == "start"]
    assert how["copy"] is True
    window.cancel()
    until(app, lambda: window.state == "ready")
    window.close()
