"""GUI tests, the window: tabs, files, menus, shortcuts, settings, dialogs, themes.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import re
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import pytest
from gui_helpers import SET, press, pump, shot, tagged, type_text, until

from jamcoder import blocks, dialogs, library, session, shared, theme
from jamcoder.app import App, status_text
from jamcoder.backends.fake import FakeBackend

pytestmark = pytest.mark.gui


def test_starts_with_one_empty_tab_and_offline_status(app):
    assert len(app.tabs) == 1 and app.tab.document.title == "untitled 1"
    assert app.status_conn.get() == "offline · no sound"
    until(app, lambda: "BPM" in app.status_clock.get() and "●" in app.status_clock.get())


def test_the_status_line_shows_a_beat_when_it_is_heard(app):
    """The clock event comes `latency` ahead of the sound: played on the "1"
    the status line shows, a recording's first note is on its start."""
    import time

    clock = {"bpm": 97, "beat": 0, "bar": 41, "beats_per_bar": 4, "latency": 0.3}
    app._dispatch("clock", clock)
    shown = time.monotonic()
    assert "bar 41" not in app.status_clock.get()  # not yet: it is not heard yet
    until(app, lambda: "bar 41" in app.status_clock.get())
    assert time.monotonic() - shown >= 0.25


def test_open_save_and_tabs(app, tmp_path):
    first = app.open_file(SET)
    assert len(app.tabs) == 1  # replaced the empty start tab
    assert first.document.title == "demo_set.py" and not first.document.dirty
    assert app.open_file(SET) is first  # no second tab for the same file
    assert len(tagged(first, "player")) > 5
    shot(app, "set")

    second = app.new_file()
    type_text(app, "p1 >> pluck([0])")
    target = tmp_path / "new.py"
    assert app._write(second, target) is True
    assert target.read_text() == "p1 >> pluck([0])"
    assert second.document.title == "new.py"
    assert app.root.title() == "new.py – JamCoder"
    app.cycle_tab(1)
    assert app.tab is first
    assert app.open_file(tmp_path / "missing.py") is None
    assert app.status_msg.get().startswith("cannot open")


def test_font_size(app):
    app.set_font_size(app.font_size + 3)
    assert app.tab.text.cget("font").endswith("16")
    app.set_font_size(1000)
    assert app.font_size == 48
    tab = app.tab
    tab.text.focus_force()
    pump(app)
    for keysym in ("0", "KP_0", "KP_Insert"):  # Ctrl+0, also on the number pad
        app.set_font_size(20)
        tab.text.event_generate("<KeyPress>", keysym=keysym, state=0x4)
        pump(app)
        assert app.font_size == 13, keysym


def test_keyboard_shortcuts_reach_the_commands(app):
    type_text(app, "y = (")
    tab = app.tab
    tab.text.focus_force()
    pump(app)
    tab.text.event_generate("<Control-Return>")
    pump(app)
    assert app.status_msg.get().startswith("line 1: SyntaxError")
    assert tab.get_text() == "y = ("  # no newline inserted by the default binding
    tab.text.event_generate("<Control-period>")
    pump(app)
    assert app.status_msg.get() == "stop all"
    tab.text.event_generate("<Control-plus>")
    pump(app)
    assert app.font_size == 14
    tab.text.event_generate("<Control-n>")
    pump(app)
    assert len(app.tabs) == 2


def test_autosave_and_recovery(tmp_path):
    autosave = tmp_path / "autosave"
    root = tk.Tk()
    app = App(root, FakeBackend, autosave_dir=autosave, config_dir=tmp_path / "cfg")
    type_text(app, "unsaved idea")
    saved = app.open_file(SET)
    app._autosave()
    assert (app.instance.dir / "untitled-1.py").read_text() == "unsaved idea"
    assert app.instance.dir.parent == autosave  # this IDE's own folder
    assert [p.name for p in autosave.iterdir()] == [app.instance.dir.name]  # clean: no backup
    saved.text.insert("1.0", "# edit\n")
    pump(app)
    app._autosave()
    assert len(list(autosave.iterdir())) == 2
    assert SET.read_text().startswith("# Demo set")  # the real file is untouched

    other_root = tk.Tk()  # a second IDE meanwhile leaves the first one's backup alone
    other = App(other_root, FakeBackend, autosave_dir=autosave, config_dir=tmp_path / "cfg2")
    assert other.tab.get_text() == ""
    other.close(force=True)
    assert (app.instance.dir / "untitled-1.py").exists()

    app._closed = True  # simulate a crash: no cleanup
    app.instance._lock.close()
    app.backend.stop()
    root.destroy()

    root = tk.Tk()
    app = App(root, FakeBackend, autosave_dir=autosave, config_dir=tmp_path / "cfg")
    try:
        assert app.tab.get_text() == "unsaved idea" and app.tab.document.dirty
        tab = app.open_file(SET)
        assert "Restore autosave" in app.status_msg.get()
        app.restore_autosave()
        assert tab.get_text().startswith("# edit\n") and tab.document.dirty
    finally:
        app.close(force=True)
    assert list(autosave.iterdir()) == []  # clean exit leaves nothing behind


def test_status_text():
    assert status_text({"backend": "offline"}) == "offline · no sound"
    assert status_text({"backend": "renardo", "state": "starting"}) == "renardo: starting"
    assert status_text({"backend": "renardo", "connected": False}) == "renardo: disconnected"


def test_theme_switch_keeps_text_and_is_remembered(app, tmp_path):
    type_text(app, "d1 >> play('x-o-')\n\nb1 >> bass([0, 3])")
    app.tab.text.mark_set("insert", "3.4")
    app.run(blocks.find_block)
    pump(app)
    app.set_theme("light")
    pump(app, 0.2)
    tab = app.tab
    assert tab.get_text() == "d1 >> play('x-o-')\n\nb1 >> bass([0, 3])"
    assert tab.text.index("insert") == "3.4" and tab.document.dirty
    light = theme.load("light")  # a recipe: made, not written down
    assert tab.text.cget("bg") == light["bg"] and app.logbox.cget("bg") == light["panel"]
    assert tab.history.versions == {"b1": ["b1 >> bass([0, 3])"]}
    assert app.status_conn.get() == "offline · no sound"
    assert library.load_settings(tmp_path / "cfg") == {"theme": "light"}
    shot(app, "light")
    app.set_theme("contrast")
    pump(app, 0.2)
    shot(app, "contrast")
    press(app, "Control-Return")  # shortcuts work in the rebuilt window
    pump(app)
    assert app.backend.executed[-1] == "b1 >> bass([0, 3])"


def test_settings_dialog_name_token_port_and_theme(app, tmp_path):
    dialog = app.show_settings()
    pump(app)
    assert dialog.ask_in.get() is True and dialog.port.get() == str(session.DEFAULT_PORT)
    shot(app, "settings", dialog.window)
    dialog.name.set("Seb S")
    dialog.ask_in.set(False)
    dialog.port.set("0")  # not a port: back to the default
    dialog.save()
    pump(app)
    saved = library.load_settings(tmp_path / "cfg")
    wanted = {"name": "Seb S", "session_ask": False, "session_port": session.DEFAULT_PORT}
    assert {key: saved[key] for key in wanted} == wanted and "console_side" not in saved
    assert app.user_name == "Seb S" and app.status_msg.get() == "settings saved"
    if shared.AVAILABLE:
        host = app.host_session(port=0, bind="127.0.0.1")
        assert len(host.token) == 8 and host.name == "Seb S"  # a token, always
        app.leave_session()
    dialog = app.show_settings()
    assert dialog.name.get() == "Seb S" and dialog.ask_in.get() is False
    dialog.theme_name.set("light")
    dialog.save()
    until(app, lambda: app.tab.text.cget("bg") == theme.load("light")["bg"])
    assert library.load_settings(tmp_path / "cfg")["theme"] == "light"


def test_tabs_have_a_close_button(app):
    app.new_file()
    third = app.new_file()
    until(app, lambda: len(app.tabs) == 3)
    notebook = app.notebook
    found = None  # walk along the tab row to find the x of the first tab
    for x in range(0, notebook.winfo_width(), 2):
        if "close" in str(notebook.identify(x, 12)) and notebook.index(f"@{x},12") == 0:
            found = x
            break
    assert found is not None
    shot(app, "tabs")
    notebook.event_generate("<ButtonPress-1>", x=found, y=12)
    pump(app)
    assert len(app.tabs) == 2 and app.tabs[-1] is third
    notebook.event_generate("<ButtonPress-2>", x=20, y=12)  # middle click anywhere on a tab
    pump(app)
    assert app.tabs == [third]
    app.set_theme("light")  # the button survives a rebuild
    until(
        app,
        lambda: "Tab.close" in str(app.notebook.tk.call("ttk::style", "layout", "TNotebook.Tab")),
    )


def test_desktop_dialogs_run_beside_the_window(app, tmp_path, monkeypatch):
    target = tmp_path / "set"
    assert dialogs.run(app.root, ["sh", "-c", f"sleep 0.2; echo {target}"]) == f"{target}\n"
    assert dialogs.run(app.root, ["sh", "-c", "exit 1"]) == ""  # cancelled
    assert dialogs.run(app.root, ["sh", "-c", "exit 3"]) is None  # broken: Tk takes over
    assert dialogs.run(app.root, ["/nowhere/kdialog"]) is None
    assert app.root.grab_current() is None  # input is free again

    asked = []

    def fake(parent, argv):
        asked.append(argv)
        return f"{target}\n"

    monkeypatch.setattr(dialogs, "tool", lambda: "kdialog")
    monkeypatch.setattr(dialogs, "run", fake)
    type_text(app, "p1 >> pluck()")
    assert app.save_as() and (tmp_path / "set.py").read_text().startswith("p1 >> pluck()")
    assert asked[0][1] == "--getsavefilename"
    app.open_dialog()
    assert asked[1][1] == "--getopenfilename" and asked[1][2] == f"{tmp_path}/"
    assert "--multiple" in asked[1]
    monkeypatch.setattr(dialogs, "run", lambda parent, argv: "#33FF66\n")
    assert dialogs.colour(app.root, "#000000") == "#33ff66"


def test_settings_show_the_backends_options(app, tmp_path, monkeypatch):
    from jamcoder.backends.base import Option

    options = [
        Option("executable", "Renardo path", "path", "", "empty: /usr/bin/renardo"),
        Option("arguments", "arguments", "text", "--pipe", "-m renardo --pipe for a python"),
        Option("boot", "SuperCollider", "bool", True, "boot it with Renardo"),
        Option("sample_folders", "sample folders", "folders", [], "also searched for files"),
        Option("startup", "startup code", "code", "", "runs once Renardo is ready"),
    ]
    monkeypatch.setattr(app.backend, "options", lambda: options)
    dialog = app.show_settings()
    pump(app)
    assert dialog.fields["arguments"].get() == "--pipe" and dialog.fields["boot"].get() is True
    dialog.fields["executable"].set("/opt/renardo")
    dialog.fields["boot"].set(False)
    monkeypatch.setattr(dialogs, "open_directory", lambda *args: "/home/x/loops")
    folders = dialog.fields["sample_folders"]
    folders.choose()
    folders.choose()  # the same again: once is enough
    folders.add("/home/x/gone")
    folders.add("/home/x/more")
    folders.box.selection_set(1)
    folders.remove()
    startup = dialog.fields["startup"].text
    dialog.pages.select(4)  # the engine page: a field elsewhere does not get the keys
    pump(app)
    startup.focus_force()
    pump(app)
    startup.insert("1.0", "Clock.bpm = 100")
    startup.event_generate("<Return>")  # a new line, not save
    startup.insert("end", "Scale.default = Scale.minor\n\n")
    pump(app)
    assert dialog.window.winfo_exists()
    shot(app, "settings_backend", dialog.window)
    dialog.save()
    wanted = {
        "executable": "/opt/renardo",
        "arguments": "--pipe",
        "boot": False,
        "sample_folders": ["/home/x/loops", "/home/x/more"],
        "startup": "Clock.bpm = 100\nScale.default = Scale.minor",
    }
    assert app.backend.configured == wanted
    assert library.load_settings(tmp_path / "cfg")[app.backend.name] == wanted
    assert app.show_settings().fields["executable"].get() == "/opt/renardo"


def test_own_prompts_ask_before_closing_and_for_a_session(app, tmp_path, monkeypatch):

    def press(text):  # click a button of the prompt that is open
        def go():
            top = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel"][-1]
            buttons = [b for row in top.winfo_children() for b in row.winfo_children()]
            entries = [b for b in buttons if isinstance(b, ttk.Entry)]
            if entries and not text.startswith("cancel"):
                entries[0].insert(0, "127.0.0.1:1 abcd")
            shot(app, f"prompt_{text}", top)
            next(
                b for b in buttons if isinstance(b, ttk.Button) and b.cget("text") == text
            ).invoke()

        app.root.after(150, go)

    type_text(app, "p1 >> pluck()")
    press("cancel")
    app.close_tab()
    assert len(app.tabs) == 1 and app.tab.document.dirty  # still there
    monkeypatch.setattr(dialogs, "save_file", lambda *args, **kw: str(tmp_path / "kept.py"))
    press("save")
    app.new_file()
    app.close_tab(app.tabs[0])
    assert (tmp_path / "kept.py").read_text().startswith("p1 >> pluck()")
    type_text(app, "x")
    press("discard")
    app.close_tab()
    assert not any(tab.document.dirty for tab in app.tabs)

    joined = []
    monkeypatch.setattr(app, "join_session", lambda *args: joined.append(args))
    press("join")
    app.join_dialog()
    assert joined == [("127.0.0.1", 1, "abcd")]
    press("cancel")
    app.join_dialog()
    assert len(joined) == 1


def test_icon_and_splash_screen(app, monkeypatch):
    from jamcoder import icon, splash, theme

    monkeypatch.setattr(splash, "MIN_SECONDS", 0.6)  # the same rule, shorter
    monkeypatch.setattr(splash, "OVER_SECONDS", 0.4)

    assert [p.name for p in icon.files()][0] == "icon_256.png" and len(icon.files()) == 7
    images = icon.apply(app.root)
    assert len(images) == 7 and images[0].width() == 256
    app.root.geometry("1200x800+60+40")
    until(app, lambda: app.root.winfo_rootx() == 60)
    opening = splash.Splash(app.root, over=app.root)  # over the window from the start
    until(app, lambda: abs(opening.window.winfo_rootx() + 260 - app.root.winfo_rootx() - 600) <= 1)
    app.root.geometry("1200x800+90+10")
    assert (opening.window.winfo_width(), opening.window.winfo_height()) == (520, 250)
    assert opening.rounded is True  # the X server of the tests has the shape extension
    until(app, lambda: app.root.winfo_rootx() == 90)
    opening.centre_on(app.root)
    root, window = app.root, opening.window

    def centred():
        middle = (
            root.winfo_rootx() + root.winfo_width() // 2,
            root.winfo_rooty() + root.winfo_height() // 2,
        )
        return (
            abs(window.winfo_rootx() + 260 - middle[0]) <= 1
            and abs(window.winfo_rooty() + 125 - middle[1]) <= 1
        )

    until(app, centred)
    assert theme.load(theme.DEFAULT)["bg"] != splash.BACK  # stands out from the window
    shot(app, "splash", opening.window)
    shot(app, "splash_over_window")
    opening.close_soon()
    pump(app, splash.OVER_SECONDS - 0.2)
    assert not opening.closed
    until(app, lambda: opening.closed, max(splash.MIN_SECONDS, splash.OVER_SECONDS) + 0.5)
    opening.close()  # twice is fine


def test_help_opens_the_repository_in_the_browser(app, monkeypatch):
    import webbrowser

    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    app.open_home()
    assert opened == ["https://github.com/tuxintrouble/jamcoder"]
    assert app.status_msg.get() == opened[0]
    monkeypatch.setattr(webbrowser, "open", lambda url: False)  # no browser here
    app.open_home()
    assert app.status_msg.get() == "no browser: https://github.com/tuxintrouble/jamcoder"


def test_about_dialog_shows_author_and_licence(app):
    dialog = app.show_about()
    pump(app, 0.2)
    shown = " ".join(
        str(w.cget("text"))
        for w in dialog.window.winfo_children()
        if "text" in w.keys()  # noqa: SIM118  (a widget, not a dict)
    )
    assert "Sebastian Stetter" in shown and "GPL-3.0-or-later" in shown
    shot(app, "about", dialog.window)
    dialog.licence_button.invoke()
    until(app, lambda: "GNU GENERAL PUBLIC LICENSE" in dialog.text.get("1.0", "end"))
    shot(app, "about_licence", dialog.window)
    dialog.licence_button.invoke()
    assert dialog.text is None
    dialog.close()


def test_theme_with_bad_colours_keeps_the_text(app, tmp_path):
    themes = tmp_path / "cfg" / "themes"
    themes.mkdir(parents=True)
    (themes / "mine.json").write_text('{"fg": "white", "panel": "#fff"}')
    type_text(app, "d1 >> play('x-o-')")
    app.set_theme("mine")
    until(
        app, lambda: app.tab.get_text() == "d1 >> play('x-o-')" and app.theme["panel"] == "#ffffff"
    )
    assert "ignored: fg" in app.logbox.get("1.0", "end")
    original = type(app)._build
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise tk.TclError("boom")
        original(app)

    app._build = flaky
    app.set_theme("light")
    until(
        app, lambda: app.tab.get_text() == "d1 >> play('x-o-')" and app.theme_name.get() == "dark"
    )


def test_shortcut_with_a_result_does_not_run_tks_own_binding(app):
    type_text(app, "one\ntwo")
    old = app.tab
    old.text.mark_set("insert", "1.0")
    old.text.focus_force()
    pump(app)
    old.text.event_generate("<Control-n>")  # new tab; Tk's own meaning is "next line"
    pump(app)
    assert len(app.tabs) == 2 and old.text.index("insert") == "1.0"


def test_return_in_a_question_means_the_focused_button(app):
    from jamcoder import prompts

    def answer_with_return_on(label):
        def act():
            window = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            buttons = [b for b in window.winfo_children()[-1].winfo_children()]
            button = next(b for b in buttons if b.cget("text") == label)
            button.focus_force()
            app.root.update()
            button.event_generate("<Return>")

        app.root.after(200, act)
        return prompts.choose(app.root, "Save", "Save x?", ["save", "discard", "cancel"], app.theme)

    assert answer_with_return_on("discard") == "discard"
    assert answer_with_return_on("save") == "save"


def test_save_as_asks_before_the_added_extension_overwrites(app, tmp_path, monkeypatch):
    from jamcoder import dialogs

    existing = tmp_path / "set3.py"
    existing.write_text("old")
    monkeypatch.setattr(dialogs, "tool", lambda: "zenity")
    monkeypatch.setattr(dialogs, "run", lambda parent, argv: str(tmp_path / "set3") + "\n")
    asked = []
    answers = iter([False, True])
    confirm = lambda path: (asked.append(Path(path).name), next(answers))[1]  # noqa: E731
    assert dialogs.save_file(app.root, tmp_path, "", (), ".py", confirm=confirm) == ""
    assert dialogs.save_file(app.root, tmp_path, "", (), ".py", confirm=confirm) == str(existing)
    assert asked == ["set3.py", "set3.py"]
    monkeypatch.setattr(dialogs, "run", lambda parent, argv: str(tmp_path / "new") + "\n")
    assert dialogs.save_file(app.root, tmp_path, "", (), ".py", confirm=confirm).endswith("new.py")
    assert len(asked) == 2


def test_menus_open_with_alt_and_a_letter(app):
    menubar = app.root.nametowidget(app.root.cget("menu"))
    cascades = [i for i in range(menubar.index("end") + 1) if menubar.type(i) == "cascade"]
    titles = [menubar.entrycget(i, "label") for i in cascades]
    letters = [
        menubar.entrycget(i, "label")[int(menubar.entrycget(i, "underline"))].lower()
        for i in cascades
    ]
    assert titles == [
        "File", "Edit", "Code", "Run", "View", "Tools", "Session", "Help"
    ]  # fmt: skip
    assert letters[:7] == ["f", "e", "c", "r", "v", "t", "s"] and len(set(letters)) == len(letters)
    edit = app.root.nametowidget(menubar.entrycget(cascades[1], "menu"))
    labels = [edit.entrycget(i, "label") for i in range(edit.index("end") + 1)
              if edit.type(i) != "separator"]  # fmt: skip
    assert len(labels) <= 14 and "Bookmarks" in labels  # a submenu, not five entries
    at = [i for i in range(edit.index("end") + 1) if edit.type(i) == "cascade"][-1]
    marks = app.root.nametowidget(edit.entrycget(at, "menu"))
    assert int(marks.entrycget(0, "underline")) >= 0  # letters in submenus too
    app.tab.text.focus_force()
    pump(app, 0.1)
    app.tab.text.event_generate("<Alt-f>")

    def posted():  # Tk shows a clone of the menu bar's menus
        clones = app.root.tk.eval("winfo children .").split()
        return any(
            app.root.tk.eval(f"winfo ismapped {child}") == "1"
            for clone in clones
            if clone.startswith(".#")
            for child in app.root.tk.eval(f"winfo children {clone}").split()
        )

    until(app, posted)
    app.root.tk.eval("tk::MenuUnpost {}")


def test_settings_keep_one_height_and_stay_on_the_screen(app):
    """Switching pages moves nothing: a window that grew downwards would
    leave the screen, its buttons with it."""
    dialog = app.show_settings()
    pump(app, 0.3)
    heights = set()
    for tab in dialog.pages.tabs():
        dialog.pages.select(tab)
        pump(app, 0.1)
        heights.add(dialog.window.winfo_height())
        bottom = dialog.window.winfo_rooty() + dialog.window.winfo_height()
        assert bottom <= dialog.window.winfo_screenheight()
    assert not dialog.scrolls and len(heights) == 1
    dialog.close()


def test_settings_are_no_taller_than_a_small_main_window(app):
    app.root.geometry("900x420")  # MIN_WINDOW: smaller does not shrink the form
    until(app, lambda: app.root.winfo_height() == 420)
    dialog = app.show_settings()
    pump(app, 0.3)
    until(app, lambda: dialog.scrolls)  # as tall as its tallest page: too tall here
    assert dialog.window.winfo_height() <= 420
    assert dialog._canvas.yview()[0] == 0.0  # and start at the top
    save = [b for b in dialog._bar.winfo_children() if b.cget("text") == "OK"][0]
    assert save.winfo_ismapped()  # the buttons do not scroll away
    assert save.winfo_rooty() + save.winfo_height() <= (
        dialog.window.winfo_rooty() + dialog.window.winfo_height()
    )
    shot(app, "settings_small_window", dialog.window)
    dialog.close()


def test_block_keys_the_keys_list_and_the_question_before_quitting(app):
    type_text(app, "d1 >> play('x')\n\np1 >> pluck()\np1.amp = 1\n\nprint(1)")
    text = app.tab.text
    text.mark_set("insert", "1.4")
    press(app, "Control-Down")
    assert text.index("insert") == "3.0"
    press(app, "Control-Down")
    press(app, "Control-Down")
    assert text.index("insert") == "6.0" and app.status_msg.get() == "no block further down"
    text.mark_set("insert", "4.3")
    press(app, "Control-Up")
    assert text.index("insert") == "3.0"

    app.key_palette()
    pump(app)
    rows = app.palette.box.get(0, "end")
    assert any(row.startswith("Ctrl+Enter") and "Run block" in row for row in rows)
    assert all(not row.startswith(" ") for row in rows) and any(r.startswith("F4") for r in rows)
    shot(app, "keys", app.palette.window)
    app.palette.close()

    def answer(text):
        def go():
            top = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel"][-1]
            buttons = [b for row in top.winfo_children() for b in row.winfo_children()]
            next(
                b for b in buttons if isinstance(b, ttk.Button) and b.cget("text") == text
            ).invoke()

        app.root.after(150, go)

    app.tab.document.dirty = False  # nothing to save: only the players are in the way
    text.mark_set("insert", "1.0")
    app.run(blocks.find_block)
    until(app, lambda: "d1" in app.player_states)
    answer("cancel")
    app.close()
    assert not app._closed
    app.keep_runtime.set(True)  # the sound goes on: no question
    app.close()
    assert app._closed


def test_open_menus_close_when_the_program_loses_the_focus(app):
    from jamcoder import menu_guard

    menubar = app.root.nametowidget(app.root.cget("menu"))
    first = next(
        menubar.entrycget(i, "menu")
        for i in range(menubar.index("end") + 1)
        if menubar.type(i) == "cascade"
    )
    menu = app.root.nametowidget(first)
    menu.post(100, 100)  # as if opened, then the user switches to another program
    pump(app, 0.1)
    assert menu_guard.open_menus(app.root)
    assert menu_guard.close_open_menus(app.root) >= 1
    pump(app, 0.1)
    assert not menu_guard.open_menus(app.root) and not menu.winfo_ismapped()
    app.root.focus_force()  # with the focus inside, nothing is closed
    pump(app, 0.1)
    menu.post(100, 100)
    pump(app, 0.1)
    app.root.event_generate("<FocusOut>")
    pump(app, menu_guard.CHECK_MS / 1000 + 0.1)
    if menu_guard.has_focus(app.root):
        assert menu_guard.open_menus(app.root)
    menu_guard.close_open_menus(app.root)


def test_a_right_click_menu_stays_when_the_button_comes_up(app):
    """Open with the right button: its release does not close it, the next click does."""
    import tkinter as tk

    from jamcoder import menu_guard

    chosen = []
    menu = tk.Menu(app.root, tearoff=False)
    menu.add_command(label="one", command=lambda: chosen.append(1))
    menu_guard.popup(menu, 100, 100)
    pump(app, 0.1)
    menu.event_generate("<ButtonRelease-3>")  # the opening click's release
    pump(app, 0.1)
    assert menu.winfo_ismapped() and not chosen
    menu.event_generate("<ButtonPress-3>")  # another click, off the menu
    menu.event_generate("<ButtonRelease-3>")
    pump(app, 0.1)
    assert not menu.winfo_ismapped() and not chosen
    menu.destroy()


def test_an_open_combobox_list_closes_too(app):
    from jamcoder import menu_guard

    press(app, "F9")
    box = app.keyboard_window.synth_box
    app.root.tk.call("ttk::combobox::Post", box)
    pump(app, 0.1)
    assert menu_guard.open_lists(app.root) == [str(box)]
    assert menu_guard.close_open_menus(app.root) >= 1
    pump(app, 0.1)
    assert menu_guard.open_lists(app.root) == []


def test_menus_close_when_another_window_of_jamcoder_gets_the_focus(app):
    """The menubar's, a right-click menu, a list open in a window: the focus
    in their own window keeps them, in another window of JamCoder closes them."""
    from jamcoder import menu_guard

    type_text(app, "p1 >> pluck([0, 2])")
    app.open_piano_roll()
    roll = app.piano_window
    pump(app, 0.2)
    menubar = app.root.nametowidget(app.root.cget("menu"))
    cascade = next(menubar.entrycget(i, "menu") for i in range(menubar.index("end") + 1)
                   if menubar.type(i) == "cascade")  # fmt: skip
    context = app.context_menu(app.tab)  # made, not open yet
    grid_box = next(w for w in roll.window.winfo_children()[0].winfo_children()
                    if w.winfo_class() == "TCombobox")  # fmt: skip

    def focus_to(widget):
        widget.focus_force()
        pump(app, 0.05)
        widget.event_generate("<FocusOut>")
        pump(app, menu_guard.CHECK_MS / 1000 + 0.1)

    for open_it, home, away in (
        (lambda: app.root.nametowidget(cascade).post(100, 100), app.tab.text, roll.canvas),
        (lambda: menu_guard.popup(context, 100, 100), app.tab.text, roll.canvas),
        (lambda: app.root.tk.call("ttk::combobox::Post", grid_box), roll.canvas, app.tab.text),
    ):
        open_it()
        pump(app, 0.1)
        assert menu_guard.open_menus(app.root) or menu_guard.open_lists(app.root)
        focus_to(home)
        if menu_guard.has_focus(app.root):  # a headless desktop may not give it
            assert menu_guard.open_menus(app.root) or menu_guard.open_lists(app.root)
        focus_to(away)
        if menu_guard.has_focus(app.root):
            assert not menu_guard.open_menus(app.root) and not menu_guard.open_lists(app.root)
        menu_guard.close_open_menus(app.root)
        pump(app, 0.1)
    roll.close()


def test_tab_keys(app):
    first = app.tab
    second, third = app.new_file(), app.new_file()
    pump(app)

    def key(sequence):
        app.tab.text.focus_force()
        pump(app)
        app.tab.text.event_generate(sequence)
        pump(app)

    assert app.tab is third
    key("<Control-Tab>")
    assert app.tab is first  # round again
    key("<Control-Shift-Tab>")
    assert app.tab is third
    key("<Control-Key-2>")
    assert app.tab is second
    key("<Control-Key-9>")
    assert app.tab is third  # the last one
    key("<Control-Key-5>")
    assert app.tab is third  # no fifth: the last
    assert "\t" not in app.tab.text.get("1.0", "end")  # no tab typed


def test_settings_pages_apply_panel_places_at_once_and_restart_on_demand(app, monkeypatch):
    from jamcoder.backends.base import Option

    options = [
        Option("executable", "Renardo", "path", "", "empty: not found", at_start=True),
        Option("midi_roles", "MIDI devices", "roles", {}, "",
               ("APC mini mk2 24:0", "Keystation Mini 32 MK3 16:0"), page="devices"),
    ]  # fmt: skip
    monkeypatch.setattr(app.backend, "options", lambda: options)
    monkeypatch.setattr(app.backend, "sample_pack", lambda: "/home/x/Musik/JamCoder/samples")
    app.set_console_side("right")
    dialog = app.show_settings()
    pump(app)
    names = [dialog.pages.tab(i, "text") for i in range(dialog.pages.index("end"))]
    assert names == [
        "General",
        "Editor",
        "Colours",
        "Views",
        "Engine",
        "Samples & recording",
        "Devices",
        "Session",
    ]
    assert dialog.pages.index("current") == 4  # Renardo not found: the engine page first
    restart = dialog.groups["restart"]
    assert not any(w.winfo_ismapped() for w in restart)
    shot(app, "settings_engine", dialog.window)
    dialog.fields["executable"].set("/opt/renardo")
    pump(app)
    assert all(w.winfo_manager() == "grid" for w in restart)
    dialog.console_side.set("bottom")  # at once ...
    until(app, lambda: app.console_side == "bottom")
    dialog.cancel()  # ... and back
    until(app, lambda: app.console_side == "right")
    assert app.backend.configured.get("executable") != "/opt/renardo"  # not saved
    app.settings["loop_bars"] = 2
    dialog = app.show_settings()
    pump(app)
    dialog.pages.select(5)
    pump(app)
    shot(app, "settings_sounds", dialog.window)
    assert dialog.values()["loop_bars"] == 2  # the looper's, kept as they are
    dialog.pages.select(6)
    devices = dialog.fields["midi_roles"]
    assert list(devices.roles) == ["apc mini mk2", "keystation mini 32 mk3"]
    assert devices.get() == {}  # suggested only, nothing chosen
    note = devices.lines.grid_slaves(row=1, column=3)[0]
    assert note.cget("text") == "looks like: keyboard"
    note.event_generate("<Button-1>")  # takes the suggestion
    assert devices.get() == {"keystation mini 32 mk3": "keyboard"} and note.cget("text") == ""
    devices.lines.grid_slaves(row=0, column=3)[0].event_generate("<Button-1>")
    assert devices.get()["apc mini mk2"] == "Mixer + Launcher"  # its suggestion: modes ticked
    kind, ticks = devices.roles["keystation mini 32 mk3"]
    kind.set("not used")
    kind, ticks = devices.roles["apc mini mk2"]
    ticks["Mixer"].set(False)
    ticks["Controls"].set(True)
    pump(app)
    assert devices.lines.grid_slaves(row=0, column=2)[0].winfo_ismapped()  # the modes, shown
    assert not devices.lines.grid_slaves(row=1, column=2)  # not used: no modes
    assert app.backend.monitoring  # open: the inputs say what they send
    heard = {"port": "keystation mini 32 mk3", "name": "Keystation", "text": "note 60"}
    app.backend.post("midi_heard", heard)
    pump(app)
    assert devices.lines.grid_slaves(row=1, column=4)[0].cget("text") == "note 60"
    shot(app, "settings_devices", dialog.window)
    many = [f"Synth {n}:Synth {n} MIDI 1 {20 + n}:0" for n in range(10)]
    devices.fill({}, many)
    pump(app)
    assert devices._scroll.winfo_ismapped()  # ten lines: a list of their own
    assert devices._view.winfo_height() < devices.lines.winfo_reqheight()
    devices.fill(
        {},
        [
            "APC mini mk2:APC mini mk2 Control 20:0",
            "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 24:0",
        ],
    )
    pump(app)
    assert not devices._scroll.winfo_ismapped()
    assert dialog.values()[app.backend.name]["midi_roles"] == {
        "apc mini mk2": "Controls + Launcher"
    }
    # where panels go is on the page general, for each kind, with or without a device
    window = dialog.panel_windows["keyboard"]
    assert window.get() is True and list(dialog.panel_windows) == ["keyboard"]
    assert "docked" not in dialog.values()  # nothing moved: nothing stored
    window.set(False)
    assert dialog.values()["docked"] == {"group:keyboard": True}
    stopped = []
    monkeypatch.setattr(app.backend, "stop", lambda keep_runtime=False: stopped.append(1))
    monkeypatch.setattr(app.backend, "restart", lambda: True)
    dialog.fields["executable"].set("/opt/renardo")
    dialog.restart()
    until(app, lambda: app.status_msg.get() == "starting…")
    assert stopped and app.settings[app.backend.name]["executable"] == "/opt/renardo"


def test_launcher_keys_run_marked_blocks(app):
    tab = app.tab
    tab.text.insert(
        "1.0",
        'x = 1\n\n# [3 chorus]\nd1 >> play("x-o-")\nb1 >> bass([0, 2])\n\n'
        "Clock.bpm = 120  # [10]\n",
    )
    tab.text.mark_set("insert", "1.0")
    pump(app)

    def key(sequence):
        tab.text.focus_force()
        pump(app)
        tab.text.event_generate(sequence)
        pump(app)

    key("<Alt-Key-3>")
    assert app.backend.executed[-1] == '# [3 chorus]\nd1 >> play("x-o-")\nb1 >> bass([0, 2])'
    assert tab.text.index("insert") == "3.0"  # the editor went to the block
    assert set(app.backend.players) == {"d1", "b1"}
    key("<Alt-Key-0>")  # slot 10
    assert app.backend.executed[-1] == "Clock.bpm = 120  # [10]"
    count = len(app.backend.executed)
    key("<Alt-Key-5>")
    assert len(app.backend.executed) == count and "slot 5: empty" in app.status_msg.get()
    assert "¹" not in tab.text.get("1.0", "end")  # nothing typed

    app.launch(3, other=True)  # Shift: stops what plays
    pump(app)
    assert app.backend.players == {}

    app.settings["launcher_mode"] = "toggle"
    app.launch(3)
    pump(app)
    assert set(app.backend.players) == {"d1", "b1"}
    app.launch(3)  # pressed again: stops
    pump(app)
    assert app.backend.players == {}

    app.settings["launcher_follow"] = "stage"
    tab.text.mark_set("insert", "1.0")
    app.launch(10)
    pump(app)
    assert tab.text.index("insert") == "1.0"  # the editor stayed


def test_launcher_waits_for_the_bar_only_with_players(app, monkeypatch):
    from jamcoder.backends.base import Capabilities
    from jamcoder.launcher import Slot

    monkeypatch.setattr(
        type(app.backend), "capabilities", property(lambda s: Capabilities(quantized_execute=True))
    )
    assert app.launch_quantize(Slot(1, 1, 1, 1, "d1", ("d1",))) == "bar"
    assert app.launch_quantize(Slot(2, 3, 3, 3, "Clock.bpm", ())) == "now"
    monkeypatch.setattr(type(app.backend), "capabilities", property(lambda s: Capabilities()))
    assert app.launch_quantize(Slot(1, 1, 1, 1, "d1", ("d1",))) == "now"  # cannot wait


def test_after_a_theme_switch_the_bottom_shows_again(app):
    """The window is built anew: the console and the controls under the
    editor still come and go (they kept their old, destroyed widgets)."""
    app.toggle_player_view()
    app.set_theme("light")
    pump(app)
    assert app.player_view is not None and app.player_view.winfo_exists()  # open again
    app.toggle_player_view()
    assert app._views_folded  # folded to its head
    app.toggle_player_view()
    pump(app)
    assert app.player_view.winfo_ismapped() and not app._views_folded
    was = app._console_shown()
    app.toggle_console()
    pump(app)
    assert app._console_shown() != was
    app.toggle_console()
    pump(app)
    assert app._console_shown() == was


def test_the_projection_measures_a_line_once_and_keeps_its_fonts(app):
    from jamcoder.projection import _Font

    app.toggle_projection()
    pump(app, 0.2)
    projection = app.projection
    font = projection._font(family="Courier", size=-20)
    assert projection._font(family="Courier", size=-20) is font and isinstance(font, _Font)
    width = font.measure("d1 >> play('x-o-')")
    assert font._widths["d1 >> play('x-o-')"] == width
    app.toggle_projection()


def test_every_menu_key_is_in_the_manuals_key_table(app):
    from pathlib import Path

    manual = Path(__file__).parent.parent / "docs" / "manual.md"
    table = manual.read_text().split("## 14. Keys at a glance", 1)[1]
    missing = []

    def walk(items):
        for item in items:
            if item is None:
                continue
            if len(item) == 2:
                walk(item[1])
            elif item[1]:
                arrows = {"Down": "↓", "Up": "↑", "PgUp": "PgUp", "PgDn": "PgDn"}
                keys = []
                for part in item[1].replace(" · ", " / ").split(" / "):  # Ctrl+/ is one key
                    plus = part.strip().split("+")
                    keys.append("+".join(arrows.get(p, p) for p in plus) if plus[-1] else part)
                in_range = "`Alt+1` … `Alt+0`" in table  # the launcher slots, as a range
                keys = [k for k in keys if not (in_range and re.fullmatch(r"Alt\+[0-9]", k))]
                if not all(f"`{key}`" in table for key in keys):
                    missing.append(f"{item[1]} ({item[0]})")

    for _menu, items in app._commands():
        walk(items)
    assert missing == [], "\n".join(missing)


def test_run_all_full_screen_and_a_restart_key_that_asks(app):
    type_text(app, "d1 >> play('x')\n\nb1 >> bass([0])")
    app.tab.text.event_generate("<Control-Shift-Return>")
    until(app, lambda: {"d1", "b1"} <= set(app.player_states))
    restarted = []
    app.restart_engine = lambda: restarted.append(True)
    app.restart_key()
    assert not restarted and "again" in app.status_msg.get()
    app.restart_key()
    assert restarted == [True]
    app.toggle_fullscreen()
    assert app.fullscreen
    app.toggle_fullscreen()
    assert not app.fullscreen


def test_settings_open_with_values_edited_by_hand(app):
    app.settings.update(
        launcher_follow="nowhere", pv_order="?", launcher_mode=3, pv_fill=None, session_port="x"
    )
    dialog = app.show_settings()
    pump(app)
    assert dialog.window.winfo_exists()
    dialog.close()


def test_a_view_folds_to_its_head_and_comes_back(app):
    app.show_control_view("mixer")
    until(app, lambda: app.mixer_view is not None)
    pump(app)
    full = app.mixer_view.winfo_height()
    arrow = app.mixer_view.fold_arrow
    assert arrow.cget("text") == "▾"
    arrow.event_generate("<Button-1>")  # down to its head: title and tabs stay
    until(app, lambda: app.mixer_view.winfo_height() < full / 3)
    assert (
        app.mixer_view.fold_arrow.cget("text") == "▴"
        and app.mixer_view.tabs["player"].winfo_ismapped()
    )
    assert app.settings["views"] == {"view": "mixer", "folded": True}
    app.toggle_view("mixer")  # F6 on the folded mixer: up again
    until(app, lambda: app.mixer_view.winfo_height() >= full - 2)
    app.toggle_view("mixer")  # and folded
    until(app, lambda: app._views_folded)
    app.toggle_view("launcher")  # another view comes open
    until(app, lambda: app.launcher_view is not None and not app._views_folded)
    app._close_control_views()
    app.settings["views"] = {"view": "player", "folded": True}
    app.restore_views()  # the next start: as last time
    until(app, lambda: app.player_view is not None and app._views_folded)


def test_a_smaller_console_keeps_its_last_line_in_sight(app):
    for number in range(80):
        app.log(f"line {number}")
    pump(app)
    assert app.logbox.yview()[1] == 1.0
    app.show_control_view("launcher")  # the console gets less room
    pump(app, 0.3)
    assert app.logbox.yview()[1] == 1.0


def test_a_choice_option_is_a_list_and_is_saved(app, monkeypatch):
    from jamcoder.backends.base import Option

    choices = ("Scarlett 2i4 Pro", "Scarlett 2i4 Pro AUX2/AUX3")
    options = [Option("cue_device", "cue device", "choice", choices[0], "where cue plays",
                      choices, page="audio")]  # fmt: skip
    monkeypatch.setattr(app.backend, "options", lambda: options)
    dialog = app.show_settings()
    pump(app)
    assert dialog.fields["cue_device"].get() == choices[0]
    assert list(dialog._choice_boxes["cue_device"].cget("values")) == list(choices)
    dialog.fields["cue_device"].set(choices[1])
    dialog.save()
    pump(app)
    assert app.backend.configured["cue_device"] == choices[1]


def test_apply_uses_the_settings_and_keeps_the_window_open(app, monkeypatch):
    from jamcoder.backends.base import Option

    choices = ("Scarlett 2i4 Pro", "Scarlett 2i4 Pro AUX2/AUX3")
    options = [Option("cue_device", "cue device", "choice", choices[0], "where cue plays",
                      choices, page="audio")]  # fmt: skip
    monkeypatch.setattr(app.backend, "options", lambda: options)
    dialog = app.show_settings()
    pump(app)
    dialog.fields["cue_device"].set(choices[1])
    apply = [b for b in dialog._bar.winfo_children() if b.cget("text") == "apply"][0]
    apply.invoke()
    pump(app)
    assert app.backend.configured["cue_device"] == choices[1]
    assert dialog.window.winfo_exists()  # to try another
    dialog.cancel()
    pump(app)
    assert app.backend.configured["cue_device"] == choices[1]  # applied stays


def test_settings_name_the_synth_folders_to_read(app, monkeypatch, tmp_path):
    from jamcoder import reveal

    own = tmp_path / "synths"
    app.backend.synth_folders = lambda: [
        ("Renardo's synths", "/r/scsynth"),
        ("your synths", str(own)),
    ]
    shown = []
    monkeypatch.setattr(reveal, "show", lambda path, failed=None: shown.append(path) or True)
    dialog = app.show_settings()
    pump(app, 0.2)
    assert dialog.folders[1] == ("your synths", str(own))
    dialog._open_folder(str(own))
    assert own.is_dir() and shown == [str(own)]  # one's own folder is made on the way
    dialog.close()


def test_a_mixer_strips_jump_signs_have_tooltips(app):
    from jamcoder import widgets

    shown = []
    label = tk.Label(app.root, text="↳")
    tip = widgets.Tooltip(label, "to its code", app.theme, ("Sans", 9))
    tip._show()
    shown.append(tip.tip is not None)
    tip.hide()
    label.destroy()
    assert shown == [True]


def test_a_hanging_desktop_dialog_is_given_up_with_escape_and_never_doubled(app):
    from jamcoder import dialogs

    nested = []

    def escape() -> None:
        nested.append(dialogs.run(app.root, ["sleep", "30"]))  # Ctrl+S again meanwhile
        shield = app.root.focus_get()
        shield.event_generate("<Escape>")

    app.root.after(300, escape)
    started = time.monotonic()
    assert dialogs.run(app.root, ["sleep", "30"]) is None  # given up: Tk's own comes
    assert time.monotonic() - started < 5
    assert nested == [""]  # the second never started
    assert not dialogs._running


def test_the_tabs_of_the_last_time_open_again(app, tmp_path):
    files = [tmp_path / f"{name}.py" for name in ("one", "two", "three")]
    for path in files:
        path.write_text(f"# {path.stem}\n")
        app.open_file(path)
    app.notebook.select(app.tabs[1])
    pump(app)
    app._remember_tabs()
    recent = list(app.settings["recent_files"])
    for tab in list(app.tabs):
        app.close_tab(tab)
    files[2].unlink()  # gone meanwhile
    app.reopen_tabs()
    assert [t.document.path.name for t in app.tabs if t.document.path] == ["one.py", "two.py"]
    assert app.tab.document.path == files[1]
    assert app.settings["recent_files"] == recent
    for tab in list(app.tabs):
        app.close_tab(tab)
    app.settings["reopen_tabs"] = False
    app.reopen_tabs()
    assert not [t for t in app.tabs if t.document.path]


def test_help_opens_the_manual_here_or_on_github(app, monkeypatch, tmp_path):
    import webbrowser

    from jamcoder import about, reveal

    files, pages = [], []
    monkeypatch.setattr(reveal, "open_file", lambda path, failed=None: files.append(path) or True)
    monkeypatch.setattr(webbrowser, "open", lambda url: pages.append(url) or True)
    pdf = tmp_path / about.MANUAL
    assert about.manual(tmp_path) is None  # only the package: no PDF beside it
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF")
    assert about.manual(tmp_path) == pdf
    monkeypatch.setattr(about, "manual", lambda: pdf)
    app.open_manual()
    assert files == [str(pdf)] and not pages
    monkeypatch.setattr(about, "manual", lambda: None)
    app.open_manual()
    assert pages == [f"{about.HOME}/blob/HEAD/docs/pdf/JamCoder-Manual.pdf"]


def test_the_status_line_says_how_long_the_piece_goes_on(app):
    from jamcoder.blocks import find_block

    until(app, lambda: app.status_piece.get() == "0 bars  0:00  Δ 0")
    type_text(app, "b1 >> bass([0])")
    app.tab.text.mark_set("insert", "1.0")
    app.run(find_block)
    until(app, lambda: "b1" in app.player_states)
    until(app, lambda: app.status_piece.get().startswith("1 bar  0:0"), 8)
    shot(app, "status_piece")
    app.backend.player_action("b1", "stop")
    until(app, lambda: app.status_piece.get() == "0 bars  0:00  Δ 0", 4)


def test_a_narrow_toolbar_leaves_out_whole_meters(app):
    app.root.geometry("1280x500")
    pump(app, 0.2)
    assert all(meter.winfo_ismapped() for meter in app.meters.values())
    app.root.geometry("800x500")
    pump(app, 0.2)
    assert not app.meters["CPU"].winfo_ismapped()
    panic = app.panic_button  # the tools are cut before stop and panic
    assert panic.winfo_ismapped() and panic.winfo_rootx() + panic.winfo_width() <= 800
    assert app.tools_row.buttons["stop"].winfo_ismapped()
    for meter in app.meters.values():
        assert not meter.winfo_ismapped() or meter.winfo_width() >= meter.winfo_reqwidth()
