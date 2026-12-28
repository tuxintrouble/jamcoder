"""GUI tests, the editor: running, highlighting, completion, numbers, comments.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import tkinter as tk
from tkinter import ttk

import pytest
from gui_helpers import gutter_click, press, pump, selection, shot, tagged, type_text, until

from jamcoder import blocks
from jamcoder.app import App
from jamcoder.backends.fake import FakeBackend
from jamcoder.blocks import find_block, line_at

pytestmark = pytest.mark.gui


def test_highlighting_follows_edits(app):
    type_text(app, "d1 >> play('x-o-', dur=1)\n\np1 >> pluck([0, 2])")
    tab = app.tab
    assert tagged(tab, "player") == [("1.0", "1.2"), ("3.0", "3.2")]
    assert tagged(tab, "synth") == [("1.6", "1.10"), ("3.6", "3.11")]
    assert tagged(tab, "string") == [("1.11", "1.17")]
    tab.text.insert("1.0", "# intro\n")
    pump(app)
    assert tagged(tab, "comment") == [("1.0", "1.7")]
    assert tagged(tab, "player") == [("2.0", "2.2"), ("4.0", "4.2")]
    assert tab.document.title == "untitled 1 •"
    assert app.notebook.tab(tab, "text") == "untitled 1 •"


def test_run_block_flashes_and_error_is_marked_at_its_line(app):
    type_text(app, "a = 1\n\nx = 1\ny = (\nz = 3")
    tab = app.tab
    tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    assert tagged(tab, "flash") == [("1.0", "2.0")]
    pump(app, 0.4)
    assert tagged(tab, "flash") == [] and app.status_msg.get() == "ok"

    tab.text.mark_set("insert", "4.0")
    app.run(find_block)
    pump(app)
    assert tagged(tab, "error") == [("4.0", "4.5")]
    assert app.status_msg.get().startswith("line 4: SyntaxError")
    assert "SyntaxError" in app.logbox.get("1.0", "end")
    shot(app, "error")

    tab.text.delete("4.4", "4.5")
    tab.text.insert("4.4", "2")
    app.run(line_at)
    pump(app)
    assert tagged(tab, "error") == []


def test_error_line_follows_text_inserted_above_before_the_reply(app):
    type_text(app, "x = 1\ny = (")
    tab = app.tab
    app.run(find_block)
    tab.text.insert("1.0", "# new line above\n")
    pump(app)
    assert tagged(tab, "error") == [("3.0", "3.5")]


def test_run_at_next_bar_shows_pending_then_clears(app):
    type_text(app, "a = 1")
    app.run(find_block, quantize="bar")
    assert tagged(app.tab, "pending") == [("1.0", "2.0")]
    pump(app)
    assert tagged(app.tab, "pending") == []


def test_completion_then_template_with_tab_stops(app):
    tab = app.tab
    type_text(app, "d1 >> p")
    tab.complete(auto=True)  # what typing the "p" does
    pump(app)
    labels = [i.label for i in tab.popup.items]
    assert labels == sorted(labels) and {"pads", "play", "pluck"} <= set(labels)
    shot(app, "completion")
    press(app, *["Down"] * labels.index("play"), "Tab")
    assert tab.get_text() == "d1 >> play()" and not tab.popup.visible
    assert tab.text.index("insert") == "1.11"  # in the brackets, to go on writing

    press(app, "Tab")  # the synth's template
    assert tab.get_text() == 'd1 >> play("x-o-", dur=1/2, amp=0.8, sample=0)'
    assert selection(tab) == "x-o-"
    press(app, "Tab")
    assert selection(tab) == "1/2"
    press(app, "Return")  # done: no new line, cursor behind the last value
    assert tab.get_text().count("\n") == 0 and selection(tab) is None
    assert tab.text.index("insert") == "1.45"
    press(app, "Tab")  # nothing special left: indent
    assert tab.get_text().endswith("sample=0    )")


def test_parameter_completion_opens_by_itself_and_escape_closes_it(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2], l")
    tab.complete(auto=True)
    pump(app)
    assert [i.label for i in tab.popup.items][:2] == ["lpf", "lpr"]
    press(app, "Return")
    assert tab.get_text() == "p1 >> pluck([0, 2], lpf="
    type_text(app, "8")
    tab.complete(auto=True)  # a value: no list by itself
    assert not tab.popup.visible
    tab.complete()  # Ctrl+Space: words
    press(app, "Escape")
    assert not tab.popup.visible and tab.get_text().endswith("lpf=8")


def test_completion_waits_for_a_letter_and_a_blank_closes_it(app):
    tab = app.tab
    type_text(app, "p1 >> ")
    tab.complete(auto=True)
    assert not tab.popup.visible  # nothing typed yet
    tab.complete()  # Ctrl+Space opens it without a letter
    assert tab.popup.visible
    press(app, "Escape")
    type_text(app, "p")
    tab.complete(auto=True)
    assert tab.popup.visible  # the first letter is enough after >>
    tab.text.event_generate("<KeyPress-space>")
    pump(app)
    assert not tab.popup.visible


def test_hint_and_lint_warning_in_the_status_line(app):
    tab = app.tab
    type_text(app, 'd1 >> play("x", lpr=0)\n\np1 >> pluck([0], lpf=300)')
    tab.lint_now()
    assert tagged(tab, "warning") == [("1.16", "1.21")]
    tab.text.mark_set("insert", "3.23")
    tab._cursor_moved()
    assert app.status_msg.get().startswith("lpf: Hz · default 0 (off) · try 200–8000")
    tab.text.mark_set("insert", "1.3")
    tab._cursor_moved()
    assert app.status_msg.get() == "lpr=0 breaks the filter; use 0.1–1"
    assert app.msg_label.cget("fg") == app.theme["warn"]
    shot(app, "lint")
    tab.text.mark_set("insert", "2.0")
    tab._cursor_moved()
    assert app.status_msg.get() == ""
    app.run(find_block)  # warnings never stop a block
    app.tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    pump(app)
    assert app.status_msg.get() == "ok"


def test_command_and_snippet_palette(tmp_path):
    root = tk.Tk()
    user = tmp_path / "snippets"
    user.mkdir()
    (user / "hat.py").write_text("# hats: offbeat\nd2 >> play('${1:-}', amp=${2:0.5})\n")
    app = App(
        root,
        FakeBackend,
        autosave_dir=tmp_path / "autosave",
        snippet_dir=user,
        config_dir=tmp_path / "cfg",
    )
    try:
        pump(app)
        app.command_palette()
        pump(app)
        assert any(label.startswith("Run: Stop all") for label, _ in app.palette.shown)
        app.palette.query.set("panic")
        pump(app)
        first = app.palette.shown[0][0]  # the word first, its key in a column of its own
        assert first.startswith("Run: Panic  ") and first.split()[-1] == "Ctrl+Shift+."
        shot(app, "palette")
        app.palette.accept()
        assert app.status_msg.get() == "panic" and app.palette.window is None
        app.command_palette()  # the keyboard in the list instead of the field: still usable
        pump(app)
        app.palette.box.focus_force()
        pump(app)
        for key in "stop":
            app.palette.box.event_generate("<Key>", keysym=key)
        pump(app)
        assert app.palette.query.get() == "stop" and app.palette.shown
        app.palette.box.event_generate("<Return>")
        pump(app)
        assert app.palette.window is None

        # a snippet of one's own from the selection: a file that opens in a tab
        type_text(app, "b1 >> bass([0, 3], dur=1/2)")
        app.tab.text.tag_add("sel", "1.0", "1.end")
        tab = app.new_snippet("acid")
        pump(app, 0.2)
        assert tab.document.path == user / "acid.py" and not tab.linting
        assert tab.get_text() == "# acid:\nb1 >> bass([0, 3], dur=1/2)\n"
        tab.text.insert("2.end", "$0")
        app.save()
        app.edit_snippet()  # a built-in one is copied before it is edited
        pump(app)
        app.palette.query.set("every")
        pump(app)
        assert app.palette.shown[0][0] == "every   (built-in: edits a copy)"
        app.palette.accept()
        pump(app, 0.2)
        assert app.tab.document.path == user / "every.py" and app.tab.problems == []
        app.edit_snippet()
        assert "acid" in [label for label, _ in app.palette.shown]  # one's own: no copy
        app.palette.close()
        app.new_file()  # back to code

        app.snippet_palette()
        labels = [label for label, _ in app.palette.shown]
        assert "acid" in labels
        assert [" ".join(label.split()) for label in labels if label.startswith("hats")] == [
            "hats offbeat"
        ]
        every = next(label for label in labels if label.startswith("every"))
        hats = next(label for label in labels if label.startswith("hats"))
        assert every.index("call") == hats.index("offbeat")  # the descriptions in a column
        app.palette.query.set("hats")
        pump(app)
        # what it inserts, without its gaps' marks, below the list
        assert app.palette.code.get("1.0", "end-1c") == "d2 >> play('-', amp=0.5)"
        app.palette.accept()
        pump(app)
        assert app.tab.get_text() == "d2 >> play('-', amp=0.5)" and selection(app.tab) == "-"
    finally:
        app.close(force=True)


def test_notes_light_up_the_sounding_step(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2, 4], dur=[1, 1/2])\nd1 >> play('x-[--]o')")
    tab.lint_now()
    tab.show_notes([{"player": "p1", "n": 4}, {"player": "d1", "n": 2}, {"player": "zz", "n": 0}])
    assert tagged(tab, "note") == [
        ("1.0", "1.2"),
        ("1.16", "1.17"),  # 4 % 3 = 1: the 2
        ("1.28", "1.29"),  # 4 % 2 = 0: the 1
        ("2.0", "2.2"),
        ("2.14", "2.18"),  # [--]
    ]
    shot(app, "notes")
    tab.show_notes([{"player": "p1", "n": 5}])
    assert ("1.19", "1.20") in tagged(tab, "note") and ("1.16", "1.17") not in tagged(tab, "note")
    pump(app, 0.3)
    assert tagged(tab, "note") == []
    app._dispatch("notes", {"items": [{"player": "d1", "n": 0}], "latency": 0.05})
    assert tagged(tab, "note") == []  # the clock is ahead of the sound
    until(app, lambda: ("2.0", "2.2") in tagged(tab, "note"))
    # text moves under a lit note: it still goes out, and nobody else's does
    tab.show_notes([{"player": "p1", "n": 0}, {"player": "d1", "n": 0}])
    tab.text.insert("1.0", "# intro\n")
    tab._unlight("p1")
    assert [start.split(".")[0] for start, _end in tagged(tab, "note")] == ["3", "3"]
    tab._unlight("d1")
    assert tagged(tab, "note") == []


def test_number_stepping_updates_a_running_player(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2], lpf=2000, amp=0.5)")
    tab.text.mark_set("insert", "1.26")
    tab.step_number(1)
    pump(app, 0.2)
    assert "lpf=2100" in tab.get_text() and app.backend.values == {}  # p1 is not playing
    app.run(find_block)
    pump(app)
    press(app, "Alt-Up")  # the real key
    tab.step_number(-1, fine=True)
    until(app, lambda: app.backend.values == {("p1", "lpf"): 2190.0})
    assert "lpf=2190" in tab.get_text()
    assert app.status_msg.get() == "p1.lpf = 2190"
    tab.text.mark_set("insert", "1.16")  # the 2 in the pattern: runs the statement again
    tab.step_number(1)
    until(app, lambda: "[0, 3]" in tab.get_text() and app.status_msg.get() == "ok")


def test_inline_slider_follows_and_drives_the_number(app):
    tab = app.tab
    type_text(app, "x = 1\np1 >> pluck([0], lpf=slider(2000, 200, 8000), room=slider(0.3, 0, 1))")
    tab.lint_now()
    pump(app)
    first, second = tab.sliders
    assert first.canvas.winfo_ismapped() and second.canvas.winfo_x() > first.canvas.winfo_x()
    assert round(first.fraction, 3) == round(1800 / 7800, 3)
    shot(app, "slider")

    sent = []
    app.backend.execute = lambda code, *a, **k: sent.append(code)
    tab.text.mark_set("insert", "2.0")
    app.run(find_block)
    assert sent[0].endswith(
        f'lpf=slider(2000, 200, 8000, _id="{first.id}"), room=slider(0.3, 0, 1, _id="{second.id}"))'
    )

    second.canvas.event_generate("<ButtonPress-1>", x=6 + 0.75 * 84, y=5)
    pump(app)
    assert "room=slider(0.8, 0, 1)" in tab.get_text()  # the number follows
    assert app.backend.values == {(second.id,): 0.8}
    tab.text.insert("1.0", "# moved\n")  # ids survive edits around them
    tab.lint_now()
    assert [s.id for s in tab.sliders] == [first.id, second.id]
    tab.text.mark_set("insert", "3.30")
    tab.step_number(1)  # stepping the number moves the slider value too
    until(app, lambda: app.backend.values[(first.id,)] == 2100.0)
    tab.text.delete("3.0", "3.end")
    tab.lint_now()
    assert tab.sliders == []


def test_midi_learn_replaces_the_number(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0], lpf=2000)")
    tab.text.mark_set("insert", "1.22")
    press(app, "Control-l")
    pump(app, 0.2)  # offline the fake controller answers with knob 1
    assert tab.get_text() == "p1 >> pluck([0], lpf=jcmidi.cc(1).hz(200, 8000, default=2000))"
    assert app.status_msg.get().startswith("learned: jcmidi.cc(1).hz")
    tab.text.mark_set("insert", "1.3")
    app.midi_learn()
    assert app.status_msg.get() == "put the cursor on a number or behind a ="


def test_midi_learn_fills_a_missing_value(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0], lpf=, room=)")
    tab.text.mark_set("insert", "1.21")  # behind lpf=
    press(app, "Control-l")
    until(app, lambda: tab.get_text() == "p1 >> pluck([0], lpf=jcmidi.cc(1).hz(200, 8000), room=)")
    tab.text.mark_set("insert", "1.end - 1c")  # behind room=
    press(app, "Control-l")
    pump(app, 0.2)
    assert tab.get_text().endswith("room=jcmidi.cc(1).f(0, 1))")


def test_duplicate_block_and_load_display(app):
    tab = app.tab
    type_text(app, "a = 1\nb = 2\n\nc = 3")
    tab.text.mark_set("insert", "1.0")
    press(app, "Control-d")
    assert tab.get_text() == "a = 1\nb = 2\n\na = 1\nb = 2\n\nc = 3" and tab.cursor_line == 4
    app.root.geometry("1400x700")  # room for every meter beside the toolbar
    pump(app, 0.2)
    app._dispatch("monitor", {"cpu": 12.0, "ram": 40.0, "sc_cpu": None})
    app._dispatch("server", {"avg_cpu": 3.0, "peak_cpu": 90.0, "synths": 5})
    assert app.status_load.get() == "CPU 12%  RAM 40%  sc 3% (peak 90%) 5 synths"
    shown = [app.meters[n] for n in ("CPU", "RAM", "SC")]
    assert [m.label.cget("text") for m in shown] == ["12%", "40%", "3%"]
    colours = [m.label.cget("fg") for m in shown]
    assert colours == [app.theme["muted"], app.theme["muted"], app.theme["error"]]  # sc's peak
    shares = {"JamCoder": 3.0, "Renardo": 5.0}
    app._dispatch("monitor", {"cpu": 12.0, "ram": 40.0, "sc_cpu": None, "shares": shares})
    cpu, ram = app.meters["CPU"], app.meters["RAM"]

    def tips(meter):
        return [w.winfo_children()[0].cget("text") for w in meter.winfo_children()
                if w.winfo_class() == "Toplevel"]  # fmt: skip

    cpu.event_generate("<Enter>")
    until(app, lambda: tips(cpu))
    assert tips(cpu)[0].split("\n")[1:] == ["JamCoder 3%", "Renardo 5%", "other programs 4%"]
    cpu.event_generate("<Leave>")
    ram.event_generate("<Enter>")
    until(app, lambda: tips(ram))
    assert tips(ram) == [app.status_load.get()] and not tips(cpu)
    ram.event_generate("<Leave>")


def test_scene_snapshot_and_block_history(app, tmp_path):
    type_text(app, "d1 >> play('x-o-')")
    press(app, "Control-Return")
    pump(app)
    app.tab.text.insert("1.end", "  # busier")
    app.tab.text.delete("1.12", "1.16")
    app.tab.text.insert("1.12", "xxo-")
    press(app, "Control-Return")
    pump(app)
    app.tab.text.insert("1.12", "[--]")  # not executed: the draft
    draft = app.tab.get_text()
    press(app, "Alt-Prior")
    assert app.tab.get_text() == "d1 >> play('xxo-')  # busier"
    press(app, "Alt-Prior")
    assert app.tab.get_text() == "d1 >> play('x-o-')"
    press(app, "Alt-Prior")
    assert app.status_msg.get() == "no older version"
    press(app, "Alt-Next")
    press(app, "Alt-Next")
    assert app.tab.get_text() == draft

    press(app, "Control-Alt-s")
    assert app.status_msg.get().startswith("snapshot saved: ")
    assert len(list((tmp_path / "cfg" / "scenes").iterdir())) == 1
    app.tab.set_text("something else")
    app.scene_palette()
    pump(app)
    app.palette.entry.event_generate("<Return>")
    pump(app)
    assert len(app.tabs) == 2 and app.tab.get_text() == draft and app.tab.document.dirty

    def answer(text, typed=""):  # a button of the prompt that opens next
        def go():
            top = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel"][-1]
            widgets = [w for row in top.winfo_children() for w in row.winfo_children()]
            for entry in (w for w in widgets if isinstance(w, ttk.Entry) and typed):
                entry.delete(0, "end")
                entry.insert(0, typed)
            next(
                w for w in widgets if isinstance(w, ttk.Button) and w.cget("text") == text
            ).invoke()

        app.root.after(150, go)

    scene_dir = tmp_path / "cfg" / "scenes"
    app.scene_palette()
    pump(app)
    shot(app, "scenes", app.palette.window)
    answer("OK", "intro")
    app.palette.entry.event_generate("<F2>")
    until(app, lambda: [p.name.split(" ", 1)[1] for p in scene_dir.iterdir()] == ["intro.py"])
    until(app, lambda: app.palette.window is not None)  # the list is back
    assert app.palette.box.get(0).startswith("intro   ")
    answer("cancel")
    app.palette.entry.event_generate("<Delete>")
    until(app, lambda: app.palette.window is not None)
    assert len(list(scene_dir.iterdir())) == 1
    answer("delete")
    app.palette.entry.event_generate("<Delete>")
    until(app, lambda: app.status_msg.get().startswith("snapshot deleted: intro"))
    assert not list(scene_dir.iterdir()) and app.palette.window is None


def test_return_indents_a_block_of_several_lines(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2],")
    press(app, "Return")
    type_text(app, "dur=1)")
    press(app, "Return")
    type_text(app, "def drop():")
    press(app, "Return")
    type_text(app, "p1.stop()")
    press(app, "Return")
    assert tab.get_text().split("\n")[:5] == [
        "p1 >> pluck([0, 2],",
        "    dur=1)",
        "def drop():",
        "    p1.stop()",
        "    ",
    ]
    press(app, "BackSpace")  # one step back
    assert tab.get_text().split("\n")[4] == ""
    type_text(app, "    ")
    press(app, "Return")  # a line of blanks is emptied
    assert tab.get_text().split("\n")[4:6] == ["", ""]


def test_gutter_redraws_leave_no_bindings_behind(app):
    tab = app.tab
    type_text(app, "d1 >> play('x-o-')\n\np1 >> pluck([0, 2, 4])")
    tab.lint_now()
    pump(app)
    before = len(tab.gutter._tclCommands or [])
    for _ in range(20):
        tab._draw_gutter()
    assert len(tab.gutter._tclCommands or []) == before
    gutter_click(app, tab, "S", nth=1)  # the one binding still finds the letter
    assert list(app.player_states) == ["p1"]


def test_columns_behind_an_emoji_stay_right(app):
    """Tk counts an emoji as two in "line.col"; Python counts one."""
    type_text(app, "# 🦊🦊 fox\nd1 >> play('x-o-', amp=0.5)  # 🦊 amp=2\n")
    tab = app.tab
    tab.highlight_now()
    start, end = tagged(tab, "comment")[0]
    assert tab.text.get(start, end) == "# 🦊🦊 fox"
    tab.text.mark_set("insert", "1.end")
    assert tab._cursor() == (1, 8) and tab.word_at()[0] == "fox"
    tab.text.mark_set("insert", "2.end")
    assert tab._cursor() == (2, 38)
    tab.step_number(1)
    assert tab.get_text().splitlines()[1] == "d1 >> play('x-o-', amp=0.5)  # 🦊 amp=3"


def test_compound_changes_are_one_undo_step(app):
    tab = app.tab
    type_text(app, "d1 >> play('x', amp=0.5, pan=slider(0.5, 0, 1))\n")
    tab.highlight_now()
    tab.text.edit_separator()
    before = tab.get_text()
    tab.text.mark_set("insert", "1.23")
    tab.step_number(1)
    assert tab.get_text() != before
    tab.text.edit_undo()
    assert tab.get_text() == before  # not: the number gone, the old one not back
    slider = tab.sliders[0]
    slider.canvas.event_generate("<ButtonPress-1>", x=10, y=5)
    for value in ("0.6", "0.7", "0.8"):  # one drag
        tab.set_slider(slider, value)
    assert "slider(0.8, 0, 1)" in tab.get_text()
    tab.text.edit_undo()
    assert tab.get_text() == before
    tab.replace_block(find_block(before, 1), "d1 >> play('o')")
    assert tab.get_text() == "d1 >> play('o')\n"
    tab.text.edit_undo()
    assert tab.get_text() == before


def test_value_slider_for_parameters_only(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2], dur=1/2, amp=0.5, lpf=800)\n")
    tab.highlight_now()
    pump(app)
    before = tab.get_text()
    tab.text.mark_set("insert", "1.13")  # in the pattern: no slider
    press(app, "Control-e")
    assert tab._slider is None and app.status_msg.get().startswith("no parameter")
    tab.text.mark_set("insert", "1.24")  # dur, a note length: none either
    press(app, "Control-e")
    assert tab._slider is None

    tab.text.mark_set("insert", "1.31")  # right behind amp=0.5
    press(app, "Control-e")
    slider = tab._slider
    canvas = slider["canvas"]
    assert canvas.winfo_manager() == "place" and app.root.focus_get() is canvas
    assert int(canvas.cget("height")) > int(canvas.cget("width"))  # it stands up
    for _ in range(5):
        canvas.event_generate("<Up>")
    canvas.event_generate("<Shift-Up>")
    pump(app)
    assert "amp=0.55" in tab.get_text() or "amp=0.56" in tab.get_text()  # 1/100, then 1/1000
    shot(app, "value_slider")
    canvas.event_generate("<Escape>")  # the old value back
    pump(app)
    assert tab._slider is None and tab.get_text() == before and app.root.focus_get() is tab.text

    tab.text.mark_set("insert", "1.38")  # on the name lpf: its value
    press(app, "Control-e")
    canvas = tab._slider["canvas"]
    height = int(canvas.cget("height"))
    canvas.event_generate("<ButtonPress-1>", x=10, y=0)  # the top: lpf's highest
    canvas.event_generate("<Prior>")
    canvas.event_generate("<Down>")
    canvas.event_generate("<Return>")
    pump(app)
    lpf = tab.get_text().split("lpf=")[1].split(")")[0]
    assert lpf.isdigit() and int(lpf) < 8000  # an int stays an int
    tab.text.edit_undo()  # the whole slider move: one step
    assert tab.get_text() == before
    tab.text.mark_set("insert", "1.38")
    press(app, "Control-e")
    tab._slider["canvas"].event_generate("<ButtonPress-1>", x=10, y=height)  # the bottom
    tab.focus_set()  # a click elsewhere keeps the value
    tab.text.focus_force()
    until(app, lambda: tab._slider is None)
    assert "lpf=200)" in tab.get_text() or "lpf=0)" in tab.get_text()


def test_indent_and_unindent_lines(app):
    tab = app.tab
    type_text(app, "def drop():\nb1 >> bass([0])\np1.stop()\n\nd1.stop()")
    tab.text.tag_add("sel", "2.0", "4.0")
    press(app, "Control-i")
    assert tab.get_text() == "def drop():\n    b1 >> bass([0])\n    p1.stop()\n\nd1.stop()"
    assert tab.text.get("sel.first", "sel.last") == "    b1 >> bass([0])\n    p1.stop()"
    press(app, "Control-I")  # Ctrl+Shift+I
    assert tab.get_text().startswith("def drop():\nb1 >> bass([0])\np1.stop()")
    tab.text.tag_remove("sel", "1.0", "end")
    tab.text.mark_set("insert", "5.2")  # no selection: the cursor's line
    press(app, "Control-i")
    assert tab.get_text().endswith("\n    d1.stop()") and tab.text.index("insert") == "5.6"
    press(app, "Control-z")  # one step
    assert tab.get_text().endswith("\nd1.stop()")


def test_snippet_tab_stays_unlinted_after_a_theme_change(app):
    tab = app.new_snippet("acid")
    assert tab is not None and tab.linting is False
    app.set_theme("light")
    pump(app, 0.2)
    snippet = next(t for t in app.tabs if t.document.path == tab.document.path)
    assert snippet.linting is False and snippet.problems == []


def test_a_linter_bug_is_logged_once_and_editing_goes_on(app, monkeypatch):
    tab = app.tab

    def broken(text):
        raise RuntimeError("lint bug")

    monkeypatch.setattr(tab.language, "lint", broken)
    for text in ("d1 >> play('x')", "d1 >> play('xo')"):
        tab.set_text(text)
        tab.lint_now()
    log = app.logbox.get("1.0", "end")
    assert log.count("lint skipped after RuntimeError('lint bug')") == 1
    assert tab.problems == [] and tab.get_text() == "d1 >> play('xo')"


def test_bookmarks_follow_the_text_and_come_back_with_the_file(app, tmp_path):
    lines = [f"p{n} >> pluck([{n}])" for n in range(1, 9)]
    type_text(app, "\n".join(lines))
    tab = app.tab
    for line in (2, 6):
        tab.text.mark_set("insert", f"{line}.3")
        press(app, "Control-b")
    assert tab.bookmarks() == [2, 6] and app.status_msg.get() == "bookmark 6"
    until(
        app,
        lambda: len([i for i in tab.gutter.find_all() if tab.gutter.type(i) == "rectangle"]) == 2,
    )
    tab.text.insert("1.0", "# drums\n# bass\n")  # two lines above: the marks move along
    assert tab.bookmarks() == [4, 8]
    tab.text.insert("4.0", "\n")  # Return at the start of a bookmarked line: it goes along
    assert tab.bookmarks() == [5, 9]
    tab.text.delete("4.0", "5.0")
    assert tab.bookmarks() == [4, 8]
    tab.text.mark_set("insert", "1.0")
    press(app, "F3")
    assert tab.cursor_line == 4
    press(app, "F3")
    assert tab.cursor_line == 8
    press(app, "F3")
    assert tab.cursor_line == 4  # round again
    press(app, "Shift-F3")
    assert tab.cursor_line == 8
    tab.text.mark_set("insert", "4.0")
    press(app, "Control-b")  # off again
    assert tab.bookmarks() == [8]
    app.bookmark_palette()
    assert [label.split()[0] for label, _ in app.palette.entries] == ["8"]
    app.palette.close()
    shot(app, "bookmarks")

    app.set_theme("light")  # the window is built again, the bookmarks stay
    pump(app, 0.2)
    tab = app.tab
    assert tab.bookmarks() == [8]
    path = tmp_path / "set.py"
    assert app._write(tab, path)
    app.close_tab()
    tab = app.open_file(path)
    assert tab.bookmarks() == [8]
    app.clear_bookmarks()
    assert tab.bookmarks() == [] and app.settings["bookmarks"] == {}


def test_edit_keys_undo_redo_select_all_and_f8(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2])")
    tab.text.edit_separator()
    tab.text.insert("end", "\nd1 >> play('x')")
    pump(app)
    press(app, "Control-z")
    assert tab.get_text() == "p1 >> pluck([0, 2])"  # one step back, not two
    press(app, "Control-y")
    assert tab.get_text().endswith("d1 >> play('x')")
    press(app, "Control-z", "Control-Z")  # Ctrl+Shift+Z redoes as well
    assert tab.get_text().endswith("d1 >> play('x')")
    press(app, "Control-a")
    assert tab.text.get("sel.first", "sel.last") == tab.get_text()
    tab.text.tag_remove("sel", "1.0", "end")
    tab.text.mark_set("insert", "1.3")
    press(app, "Control-t")  # Tk's swap of two characters stays off
    assert tab.get_text().startswith("p1 >> pluck")
    app.run(blocks.find_block)
    until(app, lambda: "p1" in app.player_states)  # the IDE knows it plays
    tab.text.mark_set("insert", "1.3")
    press(app, "F10")  # stop the player of the line
    until(app, lambda: "p1" not in app.backend.players)


def test_find_and_replace(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2])\nb1 >> bass([0])\np2 >> Pluck([4], lpf=800)")
    tab.text.mark_set("insert", "1.0")
    press(app, "Control-f")
    bar = tab.find
    assert bar.shown and app.root.focus_get() is bar.entry
    bar.query.set("pluck")
    until(app, lambda: bar.count.get() == "1/2")
    assert len(tab.text.tag_ranges("found")) == 4  # both marked, any case
    assert tab.text.get("sel.first", "sel.last") == "pluck"
    bar.entry.event_generate("<Return>")
    pump(app)
    assert bar.count.get() == "2/2" and tab.text.get("sel.first", "sel.last") == "Pluck"
    bar.entry.event_generate("<Shift-Return>")
    pump(app)
    assert bar.count.get() == "1/2"
    shot(app, "find")
    bar.case.set(True)
    bar.update()
    assert bar.count.get() == "1"  # only the lower-case one
    bar.case.set(False)
    bar.entry.event_generate("<Escape>")
    pump(app)
    assert not bar.shown and tab.text.tag_ranges("found") == ()
    assert app.root.focus_get() is tab.text
    press(app, "Control-g")  # on with the last search, bar closed
    assert tab.text.get("sel.first", "sel.last").lower() == "pluck"

    press(app, "Control-r")
    assert bar.replace_entry.winfo_ismapped()
    bar.new.set("blip")
    assert bar.replace_all() == 2
    assert tab.get_text() == "p1 >> blip([0, 2])\nb1 >> bass([0])\np2 >> blip([4], lpf=800)"
    press(app, "Control-z")  # all of it, one step
    assert tab.get_text().count("luck") == 2
    tab.text.mark_set("insert", "1.0")
    bar.query.set("bass")
    pump(app)
    bar.new.set("sinepad")
    bar.replace()
    assert "b1 >> sinepad([0])" in tab.get_text() and bar.count.get() == "no match"


def test_completion_opens_while_typing(app):
    tab = app.tab
    assert tab.auto_complete == 1  # the default: at the first letter

    def typed(text):
        tab.text.insert("insert", text)
        tab.complete(auto=True)  # what each key release does
        pump(app)

    typed("x = ")
    typed("p")
    assert tab.popup.visible  # the first letter is enough
    typed("l")
    assert tab.popup.visible and any(i.label == "pluck" for i in tab.popup.items)
    shot(app, "completion_while_typing")
    chosen, items = tab.popup.selected.insert, list(tab.popup.items)
    press(app, "Return")  # Return takes the item, as Tab does
    assert not tab.popup.visible and tab.get_text() == f"x = {chosen}"
    tab.text.delete("1.0", "end")
    typed("x = pluck")  # the word is whole, a list still open: Return takes the item
    tab.popup.show("1.4", [i for i in items if i.insert == "pluck"])
    assert tab.popup.visible
    press(app, "Return")
    assert not tab.popup.visible and tab.get_text() == "x = pluck"
    assert "\n" not in tab.get_text()  # no new line with the list open
    tab.text.delete("1.0", "end")
    typed("x = pluck")
    tab.popup.hide()
    press(app, "Return")  # no list: a new line
    assert tab.get_text() == "x = pluck\n"
    typed('d1 >> play("xo')
    assert not tab.popup.visible  # inside a string: a pattern, not a name
    tab.text.delete("2.0", "end")  # that takes the line break, too
    typed("\nCl")
    assert tab.popup.visible
    press(app, "Tab")  # Tab takes the item
    assert not tab.popup.visible and tab.get_text().split("\n")[1] == "Clock"
    tab.text.delete("2.0", "end")
    app.apply_settings({"complete_after": 0})  # "off": only Ctrl+Space
    typed("\nplu")
    assert not tab.popup.visible
    press(app, "Control-space")
    assert tab.popup.visible
    press(app, "Return")  # asked for: Return takes it
    assert tab.get_text().split("\n")[1] == "pluck"


def test_notes_light_up_in_the_line_that_was_started(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2])\n\nd1 >> play('x')\n\np1 >> pluck([4, 7])")
    tab.highlight_now()
    pump(app)
    tab.text.mark_set("insert", "1.3")
    app.run(blocks.find_block)  # the first p1
    pump(app)
    tab.text.insert("1.0", "# set\n")  # an edit above: the line moves along
    tab.lint_now()  # the analysis that follows typing
    tab.show_notes([{"player": "p1", "n": 1}])
    assert [span[0] for span in tab.lit()] == [2, 2]  # its name and the step "2", in line 2
    tab.text.mark_set("insert", "6.3")
    app.run(blocks.find_block)  # now the other p1
    pump(app)
    tab.lint_now()
    tab.show_notes([{"player": "p1", "n": 0}])
    assert {span[0] for span in tab.lit()} == {6}


def test_completion_opens_from_real_key_events(app):
    """Key releases from an input method carry no character (event.char is
    empty, as in generated events): typing must still open the list."""
    tab = app.tab
    tab.text.focus_force()
    pump(app, 0.1)

    def keys(*names):
        for name in names:
            tab.text.event_generate(f"<KeyPress-{name}>")
            tab.text.event_generate(f"<KeyRelease-{name}>")
        pump(app, 0.05)

    keys("p", "1", "space", "greater", "greater", "space", "p")
    assert tab.get_text() == "p1 >> p" and tab.popup.visible  # a synth after >>
    keys("l")
    assert any(i.label == "pluck" for i in tab.popup.items)
    keys("Shift_L")  # a modifier alone changes nothing
    assert tab.popup.visible
    keys("Escape")
    assert not tab.popup.visible


def test_comment_selected_lines_and_back(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2])\nd1 >> play('x-o-')\n\nb1 >> bass([0])")
    tab.text.mark_set("insert", "1.0")
    app.run(blocks.find_block)  # p1 and d1 play
    tab.text.mark_set("insert", "4.0")
    app.run(blocks.find_block)  # and b1
    until(app, lambda: {"p1", "d1", "b1"} <= set(app.player_states))
    tab.text.tag_add("sel", "1.0", "3.0")  # the first two lines
    press(app, "Control-numbersign")  # Ctrl+# on a German keyboard
    assert tab.get_text() == "# p1 >> pluck([0, 2])\n# d1 >> play('x-o-')\n\nb1 >> bass([0])"
    until(app, lambda: "p1" not in app.backend.players and "d1" not in app.backend.players)
    assert "b1" in app.backend.players  # not selected: plays on
    press(app, "Control-slash")  # all comments: back
    assert tab.get_text().startswith("p1 >> pluck([0, 2])\nd1 >> play('x-o-')")
    press(app, "Control-z")  # one step
    assert tab.get_text().startswith("# p1")


def test_a_blank_after_the_comma_stays_when_an_item_is_taken(app):
    tab = app.tab
    tab.text.focus_force()
    tab.text.insert("1.0", "p1 >> pluck([0]")
    pump(app, 0.1)
    for key in ("comma", "space", "l"):
        tab.text.event_generate(f"<KeyPress-{key}>")
        tab.text.event_generate(f"<KeyRelease-{key}>")
        pump(app, 0.05)
    assert tab.popup.visible  # the parameters, from the first letter
    press(app, "Tab")  # take the first
    text = tab.get_text()
    assert text.startswith("p1 >> pluck([0], l") and text.endswith("=")


def test_insert_banner_above_the_line(app, monkeypatch):
    from jamcoder import banner, prompts

    tab = app.tab
    type_text(app, "p1 >> pluck([0])")
    tab.text.mark_set("insert", "1.3")
    seen = {}

    def ask(parent, theme, initial=""):
        seen["initial"] = initial
        return banner.banner("drop", "ascii")

    monkeypatch.setattr(prompts, "ask_banner", ask)
    tab.text.tag_add("sel", "1.0", "1.2")  # the selection is the suggested text
    app.insert_banner()
    lines = tab.get_text().split("\n")
    assert seen["initial"] == "p1" and len(lines) == 6
    assert all(line.startswith("#") for line in lines[:5]) and lines[5] == "p1 >> pluck([0])"
    assert tab.cursor_line == 6
    press(app, "Control-z")  # one step
    assert tab.get_text() == "p1 >> pluck([0])"


def test_banner_dialog_previews(app):
    from jamcoder import prompts

    found = {}

    def look():
        window = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
        texts = [w for w in window.winfo_children()[1].winfo_children() if isinstance(w, tk.Text)]
        found["preview"] = texts[0].get("1.0", "end")
        shot(app, "banner_dialog", window)
        window.event_generate("<Return>")

    app.root.after(400, look)
    result = prompts.ask_banner(app.root, app.theme, "Jam")
    assert "█" in found["preview"] and result.startswith("# ") and "█" in result


def test_commenting_out_can_leave_the_players_running(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2])")
    app.run(blocks.find_block)
    until(app, lambda: "p1" in app.player_states)
    dialog = app.show_settings()
    dialog.comment_stops.set(False)
    dialog.save()
    assert app.settings["comment_stops"] is False
    press(app, "Control-slash")
    assert tab.get_text().startswith("# p1")
    pump(app, 0.3)
    assert "p1" in app.backend.players  # only the text changed


def test_new_files_start_with_the_header(app):
    dialog = app.show_settings()
    dialog.header.insert("1.0", "# {title}\nClock.bpm = 120")
    dialog.save()
    tab = app.new_file()
    assert tab.get_text() == "# untitled 2\nClock.bpm = 120\n\n"
    assert tab.text.index("insert") == "4.0" and not tab.document.dirty
    press(app, "Control-z")  # the header is not undone
    assert tab.get_text().startswith("# untitled 2")


def test_settings_are_under_tools_the_engine_under_run(app):
    menubar = app.root.nametowidget(app.root.cget("menu"))
    titles = {menubar.entrycget(i, "label"): i for i in range(menubar.index("end") + 1)
              if menubar.type(i) == "cascade"}  # fmt: skip

    def labels(title):
        menu = app.root.nametowidget(menubar.entrycget(titles[title], "menu"))
        return [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)
                if menu.type(i) not in ("separator", "cascade")]  # fmt: skip

    assert labels("Tools")[-3:] == ["Settings…", "Theme…", "Projection settings…"]
    assert labels("Run")[-2:] == ["Restart engine", "Keep engine running on quit"]
    assert "Settings" not in titles and "Engine" not in titles


def test_an_empty_editor_says_how_to_go_on(app):
    hint = app.tab.hint
    until(app, hint.winfo_ismapped)
    assert "Ctrl+Enter" in hint.cget("text") and "Tutorials" in hint.cget("text")
    shot(app, "empty_editor")
    type_text(app, "d")
    until(app, lambda: not hint.winfo_ismapped())
    app.tab.text.delete("1.0", "end")
    until(app, hint.winfo_ismapped)
    app.tab.set_text("d1 >> play('x')")
    until(app, lambda: not hint.winfo_ismapped())


def test_tab_and_shift_tab_move_selected_lines(app):
    type_text(app, "a = 1\nb = 2\nc = 3")
    text = app.tab.text
    text.tag_add("sel", "1.2", "2.3")
    press(app, "Tab")
    assert app.tab.get_text() == "    a = 1\n    b = 2\nc = 3"
    assert text.tag_ranges("sel")  # still selected: again goes on
    press(app, "Shift-Tab")
    assert app.tab.get_text() == "a = 1\nb = 2\nc = 3"
    text.tag_remove("sel", "1.0", "end")
    text.mark_set("insert", "3.0")
    press(app, "Tab")  # no selection: Tab is an indent at the cursor, as before
    assert app.tab.get_text().endswith("\n    c = 3")
    press(app, "Shift-Tab")
    assert app.tab.get_text().endswith("\nc = 3")


def test_a_text_file_is_only_edited(app, tmp_path, monkeypatch):
    from jamcoder import dialogs

    type_text(app, "p1 >> pluck([0, 2])")
    tab = app.tab
    tab.highlight_now()
    tab.lint_now()
    assert tab.text.tag_ranges("synth") and tab.players and not tab.plain
    monkeypatch.setattr(dialogs, "save_file", lambda *args, **kw: str(tmp_path / "news.txt"))
    assert app.save_as()
    assert tab.plain and not tab.players
    assert not any(tab.text.tag_ranges(tag) for tag in ("synth", "number", "keyword"))
    executed = []
    monkeypatch.setattr(app.backend, "execute", lambda *a, **kw: executed.append(a))
    press(app, "Control-Return")
    pump(app, 0.1)
    assert not executed and "nothing runs" in app.status_msg.get()
    type_text(app, "\npl")
    tab.complete()  # also asked for: no list
    assert not tab.popup.visible
    monkeypatch.setattr(dialogs, "save_file", lambda *args, **kw: str(tmp_path / "code.py"))
    assert app.save_as()
    assert not tab.plain and tab.text.tag_ranges("synth")  # code again


@pytest.mark.parametrize("status", [0, 1, 2])  # chosen, cancelled, failed
def test_after_a_desktop_dialog_the_editor_has_the_keyboard_again(app, status):
    from jamcoder import dialogs

    app.tab.text.focus_force()
    pump(app)
    during = []
    app.root.after(100, lambda: during.append(str(app.root.tk.call("focus"))))
    dialogs.run(app.root, ["sh", "-c", f"sleep 0.4; exit {status}"])
    pump(app, 0.2)
    assert during and during[0] != str(app.tab.text)  # the shield had it
    assert str(app.root.tk.call("focus")) == str(app.tab.text)
    assert not app.root.tk.call("grab", "current")


def test_value_slider_in_a_parameters_list(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2], lpf=[400, 1200])\n")
    tab.highlight_now()
    pump(app)
    line = tab.get_text().split("\n")[0]
    where = line.index("1200") + 1
    x, y, *_ = tab.text.bbox(f"1.{where}")
    tab.text.event_generate("<Control-ButtonPress-1>", x=x + 2, y=y + 2)
    pump(app)
    canvas = tab._slider["canvas"]
    canvas.event_generate("<Down>")
    canvas.event_generate("<Return>")
    pump(app)
    assert "lpf=[400, 1" in tab.get_text() and "1200" not in tab.get_text()
    tab.text.mark_set("insert", f"1.{line.index('2]')}")  # the notes: none
    press(app, "Control-e")
    assert tab._slider is None


def test_a_completed_call_brings_its_brackets_with_the_cursor_inside(app):
    tab = app.tab
    type_text(app, "x = linv")
    tab.complete()
    pump(app)
    press(app, "Tab")
    assert tab.get_text() == "x = linvar()" and tab.text.index("insert") == "1.11"
    tab.text.delete("1.0", "end")
    type_text(app, "p1 >> pl([0, 2])")
    tab.text.mark_set("insert", "1.8")  # behind "pl", the bracket is there already
    tab.complete()
    pump(app)
    tab.popup.move(1)  # pluck after play
    press(app, "Tab")
    assert tab.get_text() == "p1 >> pluck([0, 2])" and tab.text.index("insert") == "1.12"


def _put(app, text, cursor):
    t = app.tab.text
    t.delete("1.0", "end")
    t.insert("1.0", text)
    t.tag_remove("sel", "1.0", "end")
    t.mark_set("insert", cursor)
    pump(app, 0.05)
    return t


def test_words_go_with_ctrl_backspace_and_home_goes_to_the_code(app):
    t = _put(app, "    d1 >> pluck", "1.15")
    press(app, "Control-BackSpace")
    assert t.get("1.0", "end-1c") == "    d1 >> "
    t = _put(app, "d1 >> pluck", "1.0")
    press(app, "Control-Delete")
    assert t.get("1.0", "end-1c") == " >> pluck"
    t = _put(app, "    d1 >> pluck()", "1.10")
    press(app, "Home")
    assert t.index("insert") == "1.4"
    press(app, "Home")
    assert t.index("insert") == "1.0"
    t.mark_set("insert", "1.10")
    press(app, "Shift-Home")
    assert selection(app.tab) == "d1 >> "


def test_brackets_and_quotes_come_in_pairs(app):
    t = _put(app, "d1 >> pluck", "1.11")
    press(app, "parenleft")
    assert t.get("1.0", "end-1c") == "d1 >> pluck()" and t.index("insert") == "1.12"
    press(app, "bracketleft", "bracketright", "parenright")  # over the ] and the )
    assert t.get("1.0", "end-1c") == "d1 >> pluck([])" and t.index("insert") == "1.15"
    t = _put(app, "x = f(", "1.6")
    press(app, "quotedbl", "BackSpace")  # the empty pair goes at once
    assert t.get("1.0", "end-1c") == "x = f("
    t = _put(app, "x = 0, 1", "1.4")
    t.tag_add("sel", "1.4", "1.8")
    press(app, "bracketleft")  # the selection goes inside
    assert t.get("1.0", "end-1c") == "x = [0, 1]" and selection(app.tab) == "0, 1"
    t = _put(app, "f()", "1.2")
    press(app, "Return")  # the ) on a line below, the cursor in between
    assert t.get("1.0", "end-1c") == "f(\n    \n)" and t.index("insert") == "2.4"
    app.apply_settings({"auto_pair": False})
    t = _put(app, "f", "1.1")
    press(app, "parenleft")
    assert t.get("1.0", "end-1c") == "f("


def test_lines_move_and_go_with_ctrl_shift(app):
    t = _put(app, "a\nb\nc\nd", "2.0")
    t.tag_add("sel", "2.0", "3.1")
    press(app, "Control-Shift-Up")
    assert t.get("1.0", "end-1c") == "b\nc\na\nd" and selection(app.tab) == "b\nc"
    press(app, "Control-Shift-Up")  # at the top: nothing
    assert t.get("1.0", "end-1c") == "b\nc\na\nd"
    press(app, "Control-Shift-Down", "Control-Shift-Down")
    assert t.get("1.0", "end-1c") == "a\nd\nb\nc"
    t.event_generate("<<Undo>>")
    pump(app)
    assert t.get("1.0", "end-1c") == "a\nb\nc\nd"  # one step a move
    t = _put(app, "a\nb\nc", "2.0")
    press(app, "Control-K")
    assert t.get("1.0", "end-1c") == "a\nc"
    t.mark_set("insert", "2.0")
    press(app, "Control-K")
    assert t.get("1.0", "end-1c") == "a"


def test_the_partner_bracket_and_the_same_names_are_marked(app):
    t = _put(app, "d1 >> pluck([0, (1, 2)])\nd1.stop()\n", "1.16")
    t.focus_force()
    press(app, "Right", "Left")  # a cursor move marks
    pump(app, 0.1)
    assert tagged(app.tab, "bracket") == [("1.16", "1.17"), ("1.21", "1.22")]
    t.mark_set("insert", "2.1")
    press(app, "Right")
    pump(app, 0.1)
    assert tagged(app.tab, "same_word") == [("1.0", "1.2"), ("2.0", "2.2")]
    shot(app, "editor_marks")


def test_undo_takes_back_a_word_and_paste_indents(app):
    t = _put(app, "", "1.0")
    t.edit_reset()
    for key in ("d", "1", "space", "greater", "greater", "space", "p", "l"):
        press(app, key)
    t.event_generate("<<Undo>>")
    pump(app)
    assert t.get("1.0", "end-1c") == "d1 >> "
    t = _put(app, "def f():\n    ", "2.4")
    app.copy("x = 1\nif x:\n    y = 2")
    t.event_generate("<<Paste>>")
    pump(app)
    assert t.get("1.0", "end-1c") == "def f():\n    x = 1\n    if x:\n        y = 2"
    t = _put(app, "a\nb", "1.1")
    press(app, "Control-D")
    assert t.get("1.0", "end-1c") == "a\na\nb" and t.index("insert") == "2.1"


def test_the_line_marks_the_longest_line_and_players_can_be_found(app):
    app.set_console_side("bottom")  # room for 80 characters in the test window
    t = _put(app, "d1 >> pluck()\n" + "#" * 80 + "x\nb1 >> bass()\n", "1.0")
    pump(app, 0.2)
    tab = app.tab
    assert tab.ruler.winfo_ismapped()
    assert tab.ruler.winfo_x() == t.bbox("2.80")[0]  # right before the 81st character
    shot(app, "editor_ruler")
    app.apply_settings({"ruler": 0})
    pump(app)
    assert not tab.ruler.winfo_ismapped()
    app.player_palette()
    pump(app)
    assert [line for _label, line in app.palette.shown] == [1, 3]
    app.palette.query.set("b1")
    pump(app)
    app.palette.accept()
    pump(app)
    assert t.index("insert") == "3.0"
    find = tab.show_find()
    find.query.set("d1")
    find.word.set(True)
    find.update()
    assert find.found == [(0, 2)]


def test_a_sideways_scroll_bar_only_while_a_line_is_too_long(app):
    tab = app.tab
    type_text(app, "d1 >> play('x-o-')")
    pump(app, 0.1)
    assert not tab.xscroll.winfo_ismapped()
    tab.text.insert("end", "  # " + "long " * 80)
    until(app, lambda: tab.xscroll.winfo_ismapped())
    shot(app, "editor_xscroll")
    tab.text.delete("1.18", "end")
    until(app, lambda: not tab.xscroll.winfo_ismapped())


def test_a_synth_of_ones_own_in_a_scd_tab(app, tmp_path, monkeypatch):
    from jamcoder import paths, prompts

    monkeypatch.setattr(paths, "synth_dir", lambda: tmp_path / "synths")
    monkeypatch.setattr(prompts, "ask_text", lambda *a, **k: "fluffy")
    tab = app.new_synth()
    assert tab.document.path == tmp_path / "synths" / "fluffy.scd"
    assert tab.language.name == "supercollider" and not tab.players
    pump(app)
    assert tab.text.tag_ranges("builtin") and tab.text.tag_ranges("synth")  # SinOsc, \fluffy
    shot(app, "synth_tab")
    app.run(find_block)  # Ctrl+Enter: the whole synth
    until(app, lambda: "fluffy" in app.backend.own_synths)
    until(app, lambda: app.status_msg.get().startswith("fluffy: loaded"))
    tab.text.insert("1.0", "x = SinOsc.ar(440 +;\n")  # the fake prints sclang's error for line 1
    tab.document.path = tmp_path / "synths" / "other.scd"
    app.run(find_block)
    until(app, lambda: app.status_msg.get().startswith("line 1:"))
    assert tab.text.tag_ranges("error")
    tab.text.delete("1.0", "2.0")
    tab.text.insert("end", "(")
    app.run(find_block)  # a bracket not closed: told before sclang sees it
    assert "never closed" in app.status_msg.get()


def test_f1_shows_help_and_no_completion_covers_it(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1)\n")
    app.tab.text.mark_set("insert", "1.9")  # in "pluck"
    press(app, "F1")
    pump(app, 0.1)
    assert app.tab.help.window is not None  # the help is there
    assert not app.tab.popup.visible  # and no list over it


def _menu_entries(menu):
    return {
        menu.entrycget(i, "label"): menu.entrycget(i, "accelerator")
        for i in range(menu.index("end") + 1)
        if menu.type(i) == "command"
    }


def test_right_click_menu_fits_the_place(app):
    type_text(app, "# notes\n\nd1 >> play('x-o-')")
    tab = app.tab
    until(app, lambda: tab.players)
    tab.text.mark_set("insert", "1.2")
    entries = _menu_entries(app.context_menu(tab))
    assert "Run block" in entries and "Mute player" not in entries
    assert "New snippet…" not in entries
    tab.text.mark_set("insert", "3.3")
    tab.text.tag_add("sel", "3.0", "3.end")
    entries = _menu_entries(app.context_menu(tab))
    assert {"Mute player", "Stop / start player", "New snippet…"} <= set(entries)
    assert entries["Mute player"] == "Ctrl+M" and entries["New snippet…"] == "Ctrl+Alt+N"


def test_ctrl_j_spreads_the_arguments_and_joins_them_again(app):
    tab = app.tab
    type_text(app, "p1 >> pluck([0, 2], dur=1/2, amp=0.8)\n\nx = 1")
    tab.text.mark_set("insert", "1.5")
    press(app, "Control-j")
    assert tab.get_text() == "p1 >> pluck(\n    [0, 2],\n    dur=1/2,\n    amp=0.8,\n)\n\nx = 1"
    tab.text.mark_set("insert", "3.2")  # anywhere in it
    press(app, "Control-j")
    assert tab.get_text() == "p1 >> pluck([0, 2], dur=1/2, amp=0.8)\n\nx = 1"
    press(app, "Control-z")  # one step
    assert tab.get_text().startswith("p1 >> pluck(\n")
    tab.text.mark_set("insert", "end")
    press(app, "Control-j")
    assert "no call here" in app.status_msg.get()


def test_the_status_row_lists_the_tabs_and_folds_both_sides(app):
    type_text(app, "b1 >> bass([0])")  # a player: the strip has its buttons
    tab, left = app.tab, app.fold_arrows["left"]
    until(app, lambda: tab._sized_strip > 0)
    pump(app, 0.2)
    edge = tab.gutter.winfo_rootx() + tab._sized_strip  # between buttons and numbers
    assert tab._sized_strip > 0 and abs(left.winfo_rootx() - edge - 2) < 3
    for _ in range(3):
        app.new_text_file()
    pump(app)
    assert app.toolbar.winfo_y() < app.notebook.winfo_rooty() - app.root.winfo_rooty()
    menu = app.tab_list()  # Ctrl+Shift+A: every open document
    assert menu.index("end") == len(app.tabs) - 1
    menu.invoke(0)
    menu.unpost()
    assert app.notebook.index("current") == 0
    app.fold_strip()  # the left arrow: the players' buttons away
    assert not app.show_player_strip.get() and app.fold_arrows["left"].cget("text") == "▸"
    app.fold_strip()
    pump(app, 0.2)
    right, dock = app.fold_arrows["right"], app.docks["right"]
    assert abs(right.winfo_rootx() - dock.winfo_rootx()) < 4  # beside the dock's handle
    app.fold_right()  # the right arrow: the console away
    pump(app)
    assert (
        right.winfo_rootx() + right.winfo_width()
        > app.split.winfo_rootx() + 0.9 * app.split.winfo_width()
    )
    assert not app.docks["right"].panes() and app.settings["right_folded"]
    app.toggle_console()  # F4: off and on, it brings the side back
    app.toggle_console()
    pump(app)
    assert not app.right_folded and app.docks["right"].panes()


def test_a_long_line_at_the_lower_edge_does_not_make_the_bar_flicker(app):
    """The bar covers the long line, so it is not needed, so it goes, so the line
    is there again: that once went on without end and the window hung."""
    tab, gone = app.tab, []
    hide = tab.xscroll.pack_forget

    def counted():
        gone.append(1)
        if len(gone) < 40:  # else a failure would hang the tests
            hide()

    tab.xscroll.pack_forget = counted
    text = tab.text
    for pad in range(0, tab.line_height, 3):  # the edge at every place within a line
        text.configure(pady=pad)
        type_text(app, "x\n" * 100)
        text.yview_moveto(0)
        pump(app)
        bottom = int(text.index(f"@0,{text.winfo_height()}").split(".")[0])
        assert not tab.xscroll.winfo_ismapped()
        gone.clear()
        text.insert(f"{bottom}.end", "y" * 400)
        pump(app, 0.1)
        assert len(gone) < 5, f"padding {pad}"
        text.delete(f"{bottom}.1", f"{bottom}.end")
        until(app, lambda: not tab.xscroll.winfo_ismapped())


def test_ctrl_h_and_ctrl_alt_keys_leave_the_text_as_it_is(app):
    """Tk lets Ctrl+Alt+A fall back to Ctrl+A, and Ctrl+H deletes in a Text."""
    type_text(app, "p1 >> pluck([0, 2])")
    text = app.tab.text
    for key in ("<Control-h>", "<Control-Alt-a>", "<Control-Alt-h>"):
        text.focus_set()
        text.mark_set("insert", "1.10")
        text.event_generate(key)
        pump(app)
        assert app.tab.get_text() == "p1 >> pluck([0, 2])", key
        assert text.tag_ranges("sel") == (), key
    assert app.sound_picker is not None  # Ctrl+Alt+H: try synths
    app.sound_picker.cancel()
    assert app.tab.find is not None and app.tab.find.replace_entry.winfo_ismapped()  # Ctrl+H


CONTROL, LOCK, SHIFT, ALT = 4, 2, 1, 8  # X's modifier bits (Alt is Mod1)


def test_with_caps_lock_ctrl_letters_do_what_they_do_without(app):
    """Caps Lock gives Tk the capital: Ctrl+K must not be Ctrl+Shift+K (delete lines)."""
    type_text(app, "p1 >> pluck([0])\nd1 >> play('x')")
    text = app.tab.text
    text.focus_set()
    text.mark_set("insert", "1.3")
    # as X sends Ctrl+K with Caps Lock: the capital, Control and Lock, no Shift
    # (event_generate("<Control-Lock-K>") would add Shift and send a "k")
    text.event_generate("<KeyPress>", keysym="K", state=CONTROL | LOCK)  # a snippet
    pump(app)
    assert app.tab.get_text() == "p1 >> pluck([0])\nd1 >> play('x')"
    assert app.palette is not None
    app.palette.close()
    calls = []
    app.restart_key = lambda: calls.append(1)
    app._bind_keys(text)  # bound again with the stand-in (as at start)
    for sequence, command in app._panel_keys():
        app.root.bind(sequence, lambda e, c=command: c() or "break")
    text.focus_set()
    pump(app)
    text.event_generate("<KeyPress>", keysym="R", state=CONTROL | LOCK)  # replace, no restart
    pump(app)
    assert not calls and app.tab.find is not None and app.tab.find.replace_entry.winfo_ismapped()


def test_ctrl_alt_letters_and_shift_pass_through_the_fields(app):
    """Ctrl+Alt+F in the find field is the circle of fifths, not find; Ctrl+Alt+A
    in a field the sequence view, not select all; Ctrl+Shift+R (with Caps Lock
    a lower-case r) is no replace there."""
    find = app.tab.show_find()
    pump(app)
    find.entry.focus_force()
    pump(app)
    find.entry.event_generate("<KeyPress>", keysym="f", state=CONTROL | ALT)
    until(app, lambda: app.fifths_window is not None)
    app.fifths_window.close()
    pump(app)
    find.entry.focus_force()
    find.query.set("pluck")
    pump(app)
    find.entry.event_generate("<KeyPress>", keysym="a", state=CONTROL | ALT)
    until(app, lambda: app._view_mode == "sequence" and app._control_view_shown())
    assert not find.entry.selection_present()
    find.entry.focus_force()
    pump(app)
    find.entry.event_generate("<KeyPress>", keysym="r", state=CONTROL | SHIFT | LOCK)
    pump(app)
    assert not find.replace_entry.winfo_ismapped()


def test_fields_have_no_emacs_keys(app):
    """Ctrl+K in the find field deletes nothing (in the editor it is a snippet)."""
    app.tab.show_find()
    pump(app)
    entry = app.tab.find.entry
    entry.focus_force()
    entry.insert(0, "pluck")
    entry.icursor(0)
    pump(app)
    for letter in "kdth":
        entry.event_generate(f"<Control-{letter}>")
    pump(app)
    assert entry.get() == "pluck"


def test_the_find_field_has_the_menu_keys(app):
    type_text(app, "d1 >> play('x')\nd2 >> play('o')\n")
    find = app.tab.show_find()
    pump(app)
    find.query.set("play")
    pump(app)
    first = find.current
    find.entry.event_generate("<Control-g>")  # find next, from the field
    pump(app)
    assert find.current != first
    find.entry.event_generate("<Control-r>")  # and replace opens
    pump(app)
    assert find.replace_entry.winfo_ismapped()
