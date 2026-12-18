"""The mixer without a device (agent side), without Renardo."""

import weakref

import pytest
from helpers import MixPlayer as Player
from helpers import Var

from jamcoder_agent import controllers, protocol
from jamcoder_agent.controllers import apc_mini, jcmix
from jamcoder_agent.protocol import FADER_UNITY, fader_gain


@pytest.fixture
def mix():
    found = jcmix.Mix(var=Var)
    yield found
    controllers.show(None)
    apc_mini.ApcMini._active = None


def test_a_strip_leaves_its_player_alone_until_it_moves(mix):
    d1, b1 = Player(), Player()
    mix.set_columns(["d1", "", "b1"], [d1, None, b1])
    assert "amplify" not in d1.attr  # bound, but not touched
    assert [c["name"] for c in mix.snapshot()] == ["d1", "b1"]
    assert mix.snapshot()[1]["strip"] == 3
    mix.set(0, "vol", 0.5)
    mix.set(0, "pan", -2)  # clamped
    assert d1.attr["amplify"] is mix.strips[0].amp and mix.strips[0].amp.value == fader_gain(0.5)
    assert d1.attr["pan"].value == -1.0 and "amplify" not in b1.attr
    first = mix.snapshot()[0]
    assert first["vol"] == 0.5 and first["device"] == ""
    assert set(first) == set(protocol.ITEMS["columns"])


def test_a_pad_controllers_faders_and_the_view_move_the_same_strips(mix):
    apc = apc_mini.ApcMini(auto_start=False, var=Var, mix=mix)
    apc._send = lambda *message: None
    d1 = Player()
    apc.set_columns(["d1"], [d1])  # its columns are the shared mixer's
    assert mix.names[0] == "d1"
    mix.set(0, "vol", 0.3)  # the view
    assert apc.levels[0] == 0.3 and d1.attr["amplify"] is mix.strips[0].amp
    assert mix.snapshot()[0]["device"] == ""  # no strip of its own that mixes


def test_a_new_column_starts_untouched(mix):
    d1, b1 = Player(), Player()
    mix.set_columns(["d1"], [d1])
    mix.set(0, "vol", 0.2)
    mix.set_columns(["b1"], [b1])
    assert not mix.strips[0].live and mix.snapshot()[0]["vol"] == FADER_UNITY
    assert mix.mixer_strips() == []


def test_a_strip_a_device_mixes_is_the_devices_and_presses_go_there(mix, monkeypatch):
    from jamcoder_agent.controllers import mixer

    monkeypatch.setattr(mixer, "_mixers", weakref.WeakSet())
    d1, b1 = Player(), Player()
    mix.set_columns(["d1", "b1"], [d1, b1])
    pressed = []

    class Device:  # a controller in a mixer role whose strip 1 mixes d1
        def __init__(self, controls=("amp", "pan")):
            self.strip = mixer.MixerStrip(0, var=Var, controls=controls)
            self.strip.player = d1
            self.strip.toggle_now = lambda: pressed.append(("device", "S"))
            self.strip.toggle_at_bar = lambda: pressed.append(("device", "R"))

        def mixer_strips(self):
            return [self.strip]

    class Broken:
        def mixer_strips(self):
            raise RuntimeError("unplugged")

    pan_only, broken = Device(controls=("pan",)), Broken()
    mixer.register(pan_only)  # does not set the volume: owns nothing
    mixer.register(broken)  # owns nothing, and asking it does not fail
    assert mix.owner(mix.strips[0]) is None
    device = Device()
    mixer.register(device)
    assert mix.owner(mix.strips[0]) is device.strip and mix.owner(mix.strips[1]) is None
    assert mix.owner(mix.strips[5]) is None  # unbound
    mix.set(0, "vol", 0.4)  # the view moves the device's strip, its own stays untouched
    assert device.strip.vol.value == 0.4 and not mix.strips[0].live
    assert "amplify" not in d1.attr
    assert mix.snapshot()[0]["device"] == device.strip.tag and mix.snapshot()[1]["device"] == ""
    mix.strips[1].toggle_now = lambda: pressed.append(("view", "S"))
    mix.press(0, "S")
    mix.press(0, "R")
    mix.press(1, "S")  # b1: no device mixes it, the view's strip
    mix.press(5, "S")  # nothing bound there
    mix.press(99, "S")  # no such strip
    mix.press(0, "X")  # no such button
    assert pressed == [("device", "S"), ("device", "R"), ("view", "S")]
    mix.strips[0].live = True
    assert mix.mixer_strips() == []  # a strip a device owns is not hooked twice


def test_a_player_keeps_its_level_when_its_column_moves(mix):
    b1, p1 = Player(), Player()
    mix.set_columns(["b1"], [b1])
    mix.set(0, "vol", 0.4)
    mix.set(0, "pan", 0.5)
    mix.set_columns(["p1", "b1"], [p1, b1])  # a player typed above it
    assert b1.attr["amplify"] is mix.strips[1].amp
    assert b1.attr["amplify"].value == fader_gain(0.4) and b1.attr["pan"].value == 0.5
    mix.set(0, "vol", 0.1)  # p1's fader moves p1 only
    assert b1.attr["amplify"].value == fader_gain(0.4)
    mix.set_columns(["p1"], [p1])  # gone from the text: as it was
    mix.set(0, "vol", 0.9)
    assert b1.attr["amplify"].value == fader_gain(0.4)
    mix.set_columns(["p1", "b1"], [p1, b1])
    assert mix.snapshot()[1]["vol"] == 0.4


def test_the_levels_of_a_set_come_by_name_also_before_the_column(mix):
    b1, p1 = Player(), Player()
    mix.set_columns(["b1"], [b1])
    mix.levels({"b1": (0.5, -0.2), "p1": (2, 0.0)})  # clamped
    assert b1.attr["amplify"].value == fader_gain(0.5) and b1.attr["pan"].value == -0.2
    mix.set_columns(["b1", "p1"], [b1, p1])
    assert p1.attr["amplify"].value == fader_gain(1.0)


def test_the_mix_line_runs_in_code():
    from jamcoder_agent.controllers.views import JcMix

    JcMix().levels(b1=-3, d1=(None, 0.3), mute=["d2"])
    with pytest.raises(ValueError):
        JcMix().levels(b1="loud")
