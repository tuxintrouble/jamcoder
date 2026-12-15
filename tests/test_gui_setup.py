"""GUI tests, Help > Check setup (setup_window.py).

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import tkinter as tk

import pytest
from gui_helpers import pump, shot, until

from jamcoder.setup_check import Check
from jamcoder.setup_window import SetupDialog

pytestmark = pytest.mark.gui


def test_check_setup_shows_what_is_missing_and_puts_it_right(app):
    state = {"samples": False}

    def checks():
        return [
            Check("sclang", "SuperCollider", True, "/usr/bin/sclang"),
            Check("renardo", "Renardo", True, "/home/x/.local/bin/renardo"),
            Check("classes", "Renardo's SuperCollider classes", True, "Renardo.sc"),
            Check(
                "samples", "samples", state["samples"],
                "/home/x/.config/renardo/samples" if state["samples"] else "not downloaded",
                fix="download", hint="about 60 MB from collections.renardo.org",
            ),
            Check("mido", "MIDI in Renardo", True, "mido and rtmidi", optional=True),
            Check(
                "sc3_plugins", "sc3-plugins", False, "not found", fix="install",
                hint="crush, bits, radio need them", optional=True,
            ),
        ]  # fmt: skip

    def fix(key, say):
        say("Downloading Default Sample Pack")
        say("1084 files")
        state[key] = True
        return True

    restarted = []
    at_start = tk.BooleanVar(value=True)
    dialog = SetupDialog(
        app.root, app.theme, lambda: restarted.append(1), at_start, "", checks, fix
    )
    until(app, lambda: dialog.found and not dialog.busy)
    assert "missing: samples" in dialog.log_text()
    buttons = [w for w in dialog.rows.winfo_children() if w.winfo_class() == "TButton"]
    assert [b.cget("text") for b in buttons] == ["download", "install"]
    shot(app, "setup_check", dialog.window)
    buttons[0].invoke()
    until(app, lambda: dialog.fixed and not dialog.busy and all(c.ok for c in dialog.found[:4]))
    pump(app, 0.2)
    log = dialog.log_text()
    assert "1084 files" in log and "samples: done" in log and log.rstrip().endswith("all there")
    assert dialog.restart_button.winfo_ismapped()
    dialog.restart_button.invoke()
    assert restarted == [1]
    dialog.close()


def test_help_menu_opens_check_setup_once(app, monkeypatch):
    monkeypatch.setattr("jamcoder.setup_check.checks", lambda **kw: [])
    first = app.show_setup()
    assert app.show_setup() is first
    until(app, lambda: not first.busy)
    assert "all there" in first.log_text()
    first.close()
