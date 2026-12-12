"""Any MIDI controller (controllers/midi_controller.py), with stand-ins for
mido and renardo_lib as in test_nanokontrol2.py."""

import importlib
import json
import sys
import types

import pytest
from test_nanokontrol2 import Clock, Player, TimeVar

from jamcoder_agent import controllers, protocol

APC_ONLY = {
    "kind",
    "faders",
    "shift",
    "columns",
    "layout",
    "auto",
    "bound",
    "mixer",
}  # launch_grid.py

REAL = "jamcoder_agent.controllers.midi_controller"


def msg(kind, number, value, channel=0):
    if kind == "cc":
        return types.SimpleNamespace(type="control_change", control=number, value=value,
                                     channel=channel)  # fmt: skip
    return types.SimpleNamespace(type=kind, note=number, velocity=value, channel=channel)


@pytest.fixture
def mc_module(monkeypatch, tmp_path):
    runtime = types.ModuleType("renardo_lib.runtime")
    runtime.Player, runtime.Clock = Player, Clock
    timevar = types.ModuleType("renardo_lib.TimeVar")
    timevar.TimeVar = TimeVar
    mido = types.ModuleType("mido")
    mido.get_input_names = lambda: ["Arturia MiniLab mkII:MIDI 1 20:0"]
    stubs = {
        "mido": mido,
        "renardo_lib": types.ModuleType("renardo_lib"),
        "renardo_lib.runtime": runtime,
        "renardo_lib.TimeVar": timevar,
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    for name in (REAL, "jamcoder_agent.controllers.nanokontrol2"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(controllers, "_shown", None)
    module = importlib.import_module(REAL)
    monkeypatch.setattr(module, "user_profiles", lambda: tmp_path / "mine")
    monkeypatch.setattr(module.MidiController, "_instances", {})
    Clock.playing = []
    yield module
    monkeypatch.delattr(controllers, "midi_controller", raising=False)
    monkeypatch.delattr(controllers, "nanokontrol2", raising=False)


def make(module, *args, **kwargs):
    return module.MidiController(*args, auto_start=False, log="quiet", **kwargs)


def test_knobs_and_pads_by_number_mapped_like_the_nanokontrol2(mc_module):
    mc = make(mc_module, "MiniLab")
    knobs = mc.knobs([74, 71])
    pads = mc.pads(range(36, 38), channel=10)
    lpf = knobs[1].hz(200, 8000)
    assert lpf.value == pytest.approx((200 * 8000) ** 0.5)  # untouched: the middle
    mc.message(msg("cc", 74, 127))
    assert lpf.value == pytest.approx(8000)
    mc.message(msg("cc", 71, 0))
    assert knobs[2].raw == 0.0
    hits = []
    pads[1].press(lambda: hits.append("down")).release(lambda: hits.append("up"))
    mc.message(msg("note_on", 36, 100, channel=9))
    mc.message(msg("note_on", 36, 0, channel=9))  # velocity 0 is a note off
    mc.message(msg("note_on", 37, 100, channel=0))  # another channel: not this pad
    assert hits == ["down", "up"] and pads[2].held is False
    assert mc.knobs() is knobs and mc["pads"] is pads
    assert mc.knobs([74, 71]) is knobs  # the line ran again: values and mappings stay
    with pytest.raises(KeyError, match="there are: knobs, pads"):
        mc["faders"]


def test_a_toggle_button_mutes_a_player_and_shows_it(mc_module):
    mc = make(mc_module, "MiniLab")
    buttons = mc.buttons([20], toggle=True)
    d1 = Player("d1")
    buttons[1].mute(d1)
    mc.press("buttons:1")
    mc.press("buttons:1", False)
    assert d1.amplify == 0 and buttons[1].lit
    mc.set_control("buttons", 1, 1.0)
    assert d1.amplify == 1 and not buttons[1].lit
    assert mc.snapshot()["groups"][0]["controls"][0]["text"] == "mute d1"


def test_snapshot_fits_the_controller_event(mc_module):
    mc = make(mc_module, "MiniLab")
    knobs = mc.knobs([74])
    mc.faders([7])
    l1 = Player("l1")
    l1.attr = {"lpf": knobs[1].f(0, 10)}
    Clock.playing = [l1]
    state = mc.snapshot()
    assert set(state) | {"present", "name"} | APC_ONLY == set(protocol.EVENTS["controller"])
    assert state["mode"] == "custom" and state["strips"] == []
    first = state["groups"][0]
    assert set(first) == set(protocol.ITEMS["groups"])
    assert set(first["controls"][0]) == set(protocol.ITEMS["widget"])
    assert first["controls"][0]["value"] == 0.5 and first["controls"][0]["untouched"]
    assert first["controls"][0]["text"] == "l1.lpf\n= 5.00"
    assert state["groups"][1]["controls"][0]["text"] == "faders[1]"
    assert controllers.shown() is mc
    json.dumps(state)


def test_learning_names_controls_and_makes_a_group(mc_module, capsys):
    mc = make(mc_module, "MiniLab")
    sys.modules["jamcoder_agent.controllers.nanokontrol2"]._log_state["level"] = 1
    mc.learn()
    mc.message(msg("cc", 74, 3))
    mc.message(msg("cc", 74, 9))  # the same knob again: said once
    assert capsys.readouterr().out.count("cc 74 (channel 1)") == 1
    mc.learn("pads", 2)
    mc.message(msg("note_on", 40, 90, channel=9))
    mc.message(msg("note_on", 41, 90, channel=9))
    out = capsys.readouterr().out
    assert "pads = mc.pads([40, 41], name='pads')" in out and "channel 10" in out
    assert mc["pads"].numbers == [40, 41]
    mc.message(msg("note_on", 40, 90, channel=9))
    assert mc["pads"][1].held  # learning is over: the pad plays


def test_profiles_saved_found_and_by_their_port(mc_module, tmp_path):
    mc = make(mc_module, "MiniLab")
    mc.knobs([74, 71])
    mc.pads([36], channel=10, toggle=True)
    path = mc.save("My MiniLab")
    from pathlib import Path

    data = json.loads(Path(path).read_text())
    assert path.endswith("my_minilab.json") and data["port"] == "MiniLab"
    assert data["groups"][1] == {"name": "pads", "type": "button", "note": [36],
                                 "channel": 10, "toggle": True}  # fmt: skip
    again = make(mc_module, profile="my minilab")
    assert again["knobs"].numbers == [74, 71] and again["pads"].toggle
    assert again.device == "My MiniLab" and "My MiniLab" in again.profiles()
    plugged = make(mc_module)  # nothing said: the device that is plugged in
    assert plugged.device == "My MiniLab"


def test_every_profile_that_comes_with_jamcoder_loads(mc_module):
    files = sorted(mc_module.BUILT_IN.glob("*.json"))
    assert files
    for path in files:
        data = mc_module.read_profile(path)
        assert data and data.get("name") and data.get("port"), path.name
        mc = make(mc_module, profile=data)
        assert len(mc.groups) == len(data["groups"]), path.name
        numbers = [(g.source, n, g.channel) for g in mc.groups.values() for n in g.numbers]
        assert len(numbers) == len(set(numbers)), f"{path.name}: a number twice"
