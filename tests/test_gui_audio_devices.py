"""GUI tests, the audio device list in the settings (page engine).

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import pytest
from gui_helpers import pump, shot, until

from jamcoder.backends.base import Option

pytestmark = pytest.mark.gui


def test_the_device_list_is_asked_for_when_the_window_opens_and_filled_in(app):
    found = {"outputs": ()}
    asked = []

    def options():
        return [
            Option("audio_device", "audio device", "pick", "", "empty: the system's",
                   found["outputs"], at_start=True),
        ]  # fmt: skip

    def look():
        asked.append(1)
        found["outputs"] = ("ASIO : Card", "MME : Speakers")  # SuperCollider answered

    app.backend.options = options
    app.backend.look_for_choices = look
    dialog = app.show_settings()
    pump(app)
    box = dialog._pick_boxes["audio_device"]
    until(app, lambda: tuple(box.cget("values")) == ("ASIO : Card", "MME : Speakers"))
    assert asked == [1]  # once on its own, as the list was empty
    box.set("MME : Speakers")
    assert dialog.values()[app.backend.name]["audio_device"] == "MME : Speakers"
    box.set("a name typed in")  # not only one of the list
    assert dialog.values()[app.backend.name]["audio_device"] == "a name typed in"
    box.set("MME : Speakers")
    dialog.pages.select(box.winfo_toplevel().nametowidget(dialog.pages.tabs()[4]))
    shot(app, "settings_audio_devices", dialog.window)
    dialog.look_again()  # the list button
    assert asked == [1, 1]
