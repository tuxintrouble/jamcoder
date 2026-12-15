"""What each MIDI input is for (settings page devices) and the devices
JamCoder starts by itself."""

import pytest
from helpers import Var

from jamcoder_agent import controllers
from jamcoder_agent.controllers import apc_mini, launch_grid, roles

APC = "APC mini mk2:APC mini mk2 Control 24:0"
NANO = "nanoKONTROL2:nanoKONTROL2 nanoKONTROL2 _ CTRL 28:0"
KEYS = "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 16:0"


def test_a_port_suggests_its_role():
    assert roles.suggest(APC) == "Mixer + Launcher"
    assert roles.suggest(NANO) == "Mixer + Player + Controls"
    assert roles.suggest(KEYS) == "keyboard"
    assert roles.suggest("LPMiniMK3 MIDI 20:1") == "Launcher"
    assert roles.suggest("Midi Through:Midi Through Port-0 14:0") == ""
    assert roles.suggest("Some Synth 30:0") == ""


def test_stored_by_name_without_the_numbers_and_listed_for_the_page():
    stored = roles.clean({APC: "Launcher", KEYS: "", "Gone Device 9:0": "keyboard", NANO: "x"})
    assert stored == {roles.port_key(APC): "Launcher", "gone device": "keyboard"}
    rows = roles.rows(stored, [APC, KEYS])
    assert [(r[2], r[3], r[4]) for r in rows] == [
        ("Launcher", True, "Mixer + Launcher"),
        ("", True, "keyboard"),  # not used yet: only suggested
        ("keyboard", False, ""),  # chosen once, not plugged in now
    ]
    assert [r[1] for r in rows] == ["APC mini mk2", "Keystation Mini 32 MK3", "gone device"]
    two = roles.rows({}, ["Dev:Dev Port A 20:0", "Dev:Dev Port B 20:1"])
    assert [r[1] for r in two] == ["Dev:Dev Port A", "Dev:Dev Port B"]  # one device, two inputs


@pytest.fixture
def started(monkeypatch):
    made = []

    def make(role, port):
        device = apc_mini.ApcMini(port_name=port, auto_start=False, var=Var)
        made.append((role, port, device))
        return device

    controllers.show(None)  # what other tests left
    for device in list(controllers.devices().values()):
        device.close()
    monkeypatch.setattr(roles, "_make", make)
    monkeypatch.setattr(launch_grid, "_launch_hook", None)
    yield made
    controllers.set_roles({})
    roles.reset()
    controllers.show(None)
    apc_mini.ApcMini._active = None


def test_a_device_with_a_role_starts_once_it_is_plugged_in(started):
    controllers.set_roles({APC: "Launcher"})
    controllers.plug_tick([KEYS])
    assert started == []  # not plugged in
    controllers.plug_tick([KEYS, APC.replace("24:0", "32:0")])  # other numbers
    assert [(r, p) for r, p, _ in started] == [("Launcher", APC.replace("24:0", "32:0"))]
    controllers.plug_tick([APC])
    assert len(started) == 1  # once
    device = started[0][2]
    assert controllers.devices() == {"APC mini mk2": device}
    controllers.set_roles({})  # the role went: what JamCoder started closes
    assert controllers.devices() == {}


def test_a_device_the_code_made_stays(started):
    mine = apc_mini.ApcMini(auto_start=False, var=Var)  # the set's own
    controllers.set_roles({APC: "Launcher"})
    controllers.plug_tick([APC])
    assert started == [] and controllers.devices() == {"APC mini mk2": mine}
    mine.close()
    assert apc_mini.ApcMini._active is None


def test_code_takes_the_place_of_a_started_device(started):
    controllers.set_roles({APC: "Launcher"})
    controllers.plug_tick([APC])
    mine = apc_mini.ApcMini(auto_start=False, var=Var)  # the set runs later
    assert controllers.devices() == {"APC mini mk2": mine}
    controllers.set_roles({})  # not JamCoder's any more: it stays
    assert controllers.devices() == {"APC mini mk2": mine}
    mine.close()


def test_the_keyboard_role_sets_the_keyboard_port(monkeypatch):
    monkeypatch.setattr(controllers, "keyboard_port", "")
    controllers.set_roles({KEYS: "keyboard"})
    assert controllers.keyboard_port == roles.port_key(KEYS)
    controllers.set_roles({})
    assert controllers.keyboard_port == ""


def test_a_role_is_the_modes_a_device_is_there_for():
    assert roles.modes("launcher + MIXER") == ["Mixer", "Launcher"]
    assert roles.join(["controls", "Mixer"]) == "Mixer + Controls"
    assert roles.kind("Controls") == "device" and roles.kind("keyboard") == "keyboard"
    assert roles.kind("x") == "" and roles.kind("") == ""
    assert roles.clean({APC: "launcher+mixer", NANO: "APC mini", KEYS: "midi"}) == {
        roles.port_key(APC): "Mixer + Launcher",
        roles.port_key(KEYS): "midi",
    }  # stored in one way; no such role: gone


def test_a_device_file_with_a_launcher_part_starts_as_launcher(monkeypatch):
    from jamcoder_agent.controllers import file_grid

    monkeypatch.setattr(launch_grid.GridController, "start", lambda self: None)
    made = lambda self, **how: launch_grid.GridController.__init__(self, var=Var, **how)  # noqa: E731
    monkeypatch.setattr(file_grid.FileGrid, "__init__", made)
    grid = roles._make("Launcher + Controls", APC)  # no mixer: free faders
    try:
        assert grid.device == "APC mini mk2" and grid.mixer is False
        assert grid.modes == ["controls", "launcher"] and grid.mode == "launcher"
        assert grid.pad(1, 8) == ("note", 0) and grid.free_name == "apf"
    finally:
        grid.close()
    from jamcoder_agent.controllers import jcmix, mapped

    monkeypatch.setattr(jcmix, "shared", lambda *args: None)  # no Renardo here
    monkeypatch.setattr(mapped.MappedDevice, "start", lambda self: None)
    nano = roles._make("Mixer + Controls", NANO)  # its device file has no pads: controls
    try:
        assert nano.modes == ["mixer", "controls"]
    finally:
        nano.close()
    with pytest.raises(LookupError, match="no device file"):
        roles._make("Launcher", KEYS)
    any_device = roles._make("midi", KEYS)  # MIDI: no file, its controls go to jcmidi
    try:
        assert any_device.modes == [] and any_device.acts() is None
        assert roles.kind("midi") == roles.MIDI and roles.label("midi") == "MIDI" == roles.label(
            roles.from_label("MIDI")
        )
    finally:
        any_device.close()


def test_a_saved_device_file_starts_its_device_anew(started, monkeypatch, tmp_path):
    import os

    from jamcoder_agent.controllers import mapped

    monkeypatch.setattr(mapped, "user_devices", lambda: tmp_path)
    controllers.set_roles({APC: "Launcher"})
    controllers.plug_tick([APC])
    controllers.plug_tick([APC])
    assert len(started) == 1  # nothing changed: once
    mine = tmp_path / "my_pads.json"
    mine.write_text('{"device": "Mine", "port": "nothing here", "controls": {}}')
    controllers.plug_tick([APC])
    assert len(started) == 2  # a file came: the device starts anew
    os.utime(mine, (1, 1))
    controllers.plug_tick([APC])
    assert len(started) == 3  # saved again
    roles._watch("other", "midi")  # a role that comes from no file
    assert "other" not in roles._watched
    controllers.set_roles({})  # the role went: nothing to watch
    assert roles._watched == {}


def test_a_device_with_controls_closes_when_its_role_changes(monkeypatch):
    """The nanoKONTROL2 given the mode Fixed: the device started before
    (without it) closes, or it would go on reading the port beside the new one."""
    from jamcoder_agent.controllers import jcmix, mapped

    monkeypatch.setattr(jcmix, "shared", lambda *args: None)  # no Renardo here
    monkeypatch.setattr(mapped.MappedDevice, "start", lambda self: None)
    key = controllers.port_key(NANO)
    try:
        controllers.set_roles({key: "Mixer + Player"})
        controllers.plug_tick([NANO])
        first = roles._started[key]
        assert first in mapped.devices and first.modes == ["mixer", "player"]
        controllers.set_roles({key: "Mixer + Player + Controls"})
        assert first not in mapped.devices and first._stop.is_set()
        controllers.plug_tick([NANO])
        second = roles._started[key]
        assert second is not first and second.modes == ["mixer", "player", "controls"]
        assert [d for d in mapped.devices if d.wanted == NANO] == [second]
    finally:
        controllers.set_roles({})
        roles.reset()


def test_a_second_keyboard_role_is_heard_too(monkeypatch):
    monkeypatch.setattr(controllers, "keyboard_port", "")
    monkeypatch.setattr(controllers, "keyboard_more", [])
    notes = "APC mini mk2:APC mini mk2 Notes 32:1"
    assert roles.suggest(notes) == "keyboard"
    controllers.set_roles({KEYS: "keyboard", notes: "keyboard"})
    assert controllers.keyboard_port == roles.port_key(KEYS)
    assert controllers.keyboard_more == [roles.port_key(notes)]
    controllers.set_roles({KEYS: "keyboard"})
    assert controllers.keyboard_more == []
