import sys
import types

import pytest

from jamcoder_agent import controllers

NAMES = [
    "Midi Through:Midi Through Port-0 14:0",
    "nanoKONTROL2:nanoKONTROL2 _ CTRL 24:0",
    "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 28:0",
]


def test_part_of_a_name_finds_the_port():
    assert controllers.find_port(NAMES, "nanokontrol") == NAMES[1]
    assert controllers.find_port(NAMES, "Keystation") == NAMES[2]
    assert controllers.find_port(NAMES, "launchkey") is None
    assert controllers.find_port(NAMES, "") is None


def test_a_name_stored_with_old_numbers_still_finds_its_device():
    """The settings keep the full name. After a restart ALSA numbers the
    clients anew, so the stored name is no longer one of the ports."""
    stored = "nanoKONTROL2:nanoKONTROL2 _ CTRL 32:0"
    assert stored not in NAMES
    assert controllers.find_port(NAMES, stored) == NAMES[1]
    assert (
        controllers.find_port(NAMES, "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 20:0")
        == NAMES[2]
    )
    assert controllers.port_key(NAMES[1]) == "nanokontrol2:nanokontrol2 _ ctrl"
    assert controllers.port_key("MIDI 1") == "midi 1"  # a number that is part of the name stays


def test_the_exact_name_wins_over_a_twin():
    twins = ["Keys:Keys MIDI 1 20:0", "Keys:Keys MIDI 1 24:0"]
    assert controllers.find_port(twins, twins[1]) == twins[1]


def test_our_own_ports_are_no_devices(monkeypatch):
    """python-rtmidi opens a port for every reader, sclang's MIDIClient one
    for every device: none is a device to choose."""
    own = [
        "RtMidiIn Client:RtMidi input 140:0",
        "RtMidiOut Client:RtMidi output 131:0",
        "SuperCollider:in0 139:0",
        "SuperCollider:out3 139:15",
    ]
    # a virtual port of another program, made with rtmidi too, is a device
    other = "RtMidiOut Client:JC Test Keys 128:0"
    mido = types.SimpleNamespace(get_input_names=lambda: [*NAMES, *own, other])
    monkeypatch.setitem(sys.modules, "mido", mido)
    assert controllers.midi_ports() == [*NAMES, other]


class FakeMido:
    """mido as far as LivePlay uses it: a list of inputs and ports to open."""

    def __init__(self, names):
        self.names, self.opened, self.closed = list(names), [], []

    def get_input_names(self):
        return list(self.names)

    def open_input(self, name, callback=None):
        self.opened.append(name)
        return types.SimpleNamespace(close=lambda: self.closed.append(name))


@pytest.fixture
def plugged(monkeypatch):
    """The agent's controller package with a keyboard setting, a faked mido
    and no keyboard yet."""
    from jamcoder_agent.controllers import live_play

    mido = FakeMido(NAMES[:2])  # the keyboard is not plugged in
    monkeypatch.setitem(sys.modules, "mido", mido)
    monkeypatch.setattr(
        live_play,
        "RenardoVoice",
        lambda: types.SimpleNamespace(
            configure=lambda *a, **k: None, release=lambda group: None, synth_name="pluck"
        ),
    )
    monkeypatch.setattr(controllers, "keyboard_port", "")
    yield mido, live_play
    if live_play.LivePlay._active is not None:
        live_play.LivePlay._active.close()


def test_a_keyboard_from_the_settings_starts_when_it_is_plugged_in(plugged):
    mido, live_play = plugged
    controllers.plug_tick()
    assert live_play.LivePlay._active is None  # no setting: nothing is made, nothing listed
    controllers.set_keyboard_port("Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 16:0")
    controllers.plug_tick()
    assert live_play.LivePlay._active is None  # named, but not there yet
    mido.names = list(NAMES)  # plugged in, under another number than the stored one
    controllers.plug_tick()
    keyboard = live_play.LivePlay._active
    assert keyboard is not None and keyboard.port_name == NAMES[2] and mido.opened == [NAMES[2]]
    controllers.plug_tick()
    assert mido.opened == [NAMES[2]]  # once is enough


def test_a_running_keyboard_follows_its_device_out_and_in(plugged):
    mido, live_play = plugged
    mido.names = list(NAMES)
    keyboard = live_play.LivePlay("pluck", log="quiet")
    assert keyboard.port_name == NAMES[2]
    mido.names = NAMES[:2]  # pulled out
    controllers.plug_tick()
    assert keyboard.port_name is None and mido.closed == [NAMES[2]]
    replugged = NAMES[2].replace("28:0", "36:0")
    mido.names = [*NAMES[:2], replugged]
    controllers.plug_tick()
    assert keyboard.port_name == replugged
    keyboard.disconnect()  # the player's own wish stays
    controllers.plug_tick()
    assert keyboard.port_name is None


def test_a_keyboard_made_without_midi_stays_without(plugged):
    mido, live_play = plugged
    mido.names = list(NAMES)
    keyboard = live_play.LivePlay("pluck", connect=False, log="quiet")
    controllers.plug_tick()
    assert keyboard.port_name is None and mido.opened == []
