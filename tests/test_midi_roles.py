"""What each MIDI input is for (settings page devices) and the devices
JamCoder starts by itself."""

import pytest

from jamcoder_agent import controllers
from jamcoder_agent.controllers import apc_mini, launch_grid, roles

APC = "APC mini mk2:APC mini mk2 Control 24:0"
NANO = "nanoKONTROL2:nanoKONTROL2 nanoKONTROL2 _ CTRL 28:0"
KEYS = "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 16:0"


class Var:
    def __init__(self, value):
        self.value = value


def test_a_port_suggests_its_role():
    assert roles.suggest(APC) == "APC mini"
    assert roles.suggest(NANO) == "nanoKONTROL2"
    assert roles.suggest(KEYS) == "keyboard"
    assert roles.suggest("LPMiniMK3 MIDI 20:1") == "Launchpad Mini"
    assert roles.suggest("Midi Through:Midi Through Port-0 14:0") == ""
    assert roles.suggest("Some Synth 30:0") == ""


def test_stored_by_name_without_the_numbers_and_listed_for_the_page():
    stored = roles.clean({APC: "APC mini", KEYS: "", "Gone Device 9:0": "keyboard", NANO: "x"})
    assert stored == {roles.port_key(APC): "APC mini", "gone device": "keyboard"}
    rows = roles.rows(stored, [APC, KEYS])
    assert [(r[2], r[3], r[4]) for r in rows] == [
        ("APC mini", True, "APC mini"),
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
    controllers.set_roles({APC: "APC mini"})
    controllers.plug_tick([KEYS])
    assert started == []  # not plugged in
    controllers.plug_tick([KEYS, APC.replace("24:0", "32:0")])  # other numbers
    assert [(r, p) for r, p, _ in started] == [("APC mini", APC.replace("24:0", "32:0"))]
    controllers.plug_tick([APC])
    assert len(started) == 1  # once
    device = started[0][2]
    assert controllers.devices() == {"APC mini mk2": device}
    controllers.set_roles({})  # the role went: what JamCoder started closes
    assert controllers.devices() == {}


def test_a_device_the_code_made_stays(started):
    mine = apc_mini.ApcMini(auto_start=False, var=Var)  # the set's own
    controllers.set_roles({APC: "APC mini"})
    controllers.plug_tick([APC])
    assert started == [] and controllers.devices() == {"APC mini mk2": mine}
    mine.close()
    assert apc_mini.ApcMini._active is None


def test_code_takes_the_place_of_a_started_device(started):
    controllers.set_roles({APC: "APC mini"})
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


def test_a_role_with_a_panel_is_docked_or_in_a_window():
    from jamcoder import docking
    from jamcoder_agent.controllers import launchpad

    # the keys are the names the devices go by in their states
    assert docking.ROLE_KEYS["APC mini"] == apc_mini.ApcMini.device
    assert docking.ROLE_KEYS["Launchpad X"] == launchpad.LaunchpadX.device
    assert docking.ROLE_KEYS["Launchpad Mini"] == launchpad.LaunchpadMini.device
    assert set(docking.ROLE_KEYS) == set(roles.ROLES) - {"", roles.CONTROLLER}
    assert docking.role_docked("nanoKONTROL2", {}) is True  # flat: docked
    assert docking.role_docked("APC mini", {}) is False  # big: a window
    assert docking.role_docked("keyboard", {"keyboard": True}) is True  # chosen
    assert docking.role_docked("controller", {}) is None  # no panel of its own here
    # the same as for the device's own state, once it is there
    assert docking.docked({"device": "APC mini mk2", "kind": "grid"}, {}) is False


def test_a_device_can_have_its_role_without_the_mixer(monkeypatch):
    from jamcoder import docking

    assert "APC mini (no mixer)" in roles.CHOICES and "nanoKONTROL2 (no mixer)" in roles.CHOICES
    assert "Launchpad X (no mixer)" not in roles.CHOICES  # no faders to free
    assert roles.split("APC mini (no mixer)") == ("APC mini", False)
    assert roles.split("APC mini") == ("APC mini", True)
    assert list(roles.clean({APC: "APC mini (no mixer)"}).values()) == ["APC mini (no mixer)"]
    assert docking.role_docked("APC mini (no mixer)", {}) is False  # its panel as ever
    made = []

    class Fake:
        def __init__(self, **how):
            made.append(how)

    monkeypatch.setattr(roles.importlib, "import_module", lambda name: Fake)
    monkeypatch.setattr(roles, "getattr", lambda module, name: Fake, raising=False)
    roles._make("APC mini (no mixer)", APC)
    roles._make("APC mini", APC)
    assert made == [
        {"port_name": APC, "auto": True, "mixer": False},
        {"port_name": APC, "auto": True},
    ]
    controllers.set_roles({APC: "APC mini (no mixer)"})
    assert controllers.mixes("APC mini") is False and controllers.mixes("nanoKONTROL2") is True
    controllers.set_roles({})
