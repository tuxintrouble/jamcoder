from jamcoder import docking


def test_code_then_choice_then_default():
    apc = {"kind": "grid", "device": "APC mini mk2"}
    nano = {"device": "nanoKONTROL2"}
    assert docking.docked(apc, {}) is False  # big: a window
    assert docking.docked(nano, {}) is True  # flat: docked
    assert docking.docked(apc, {"APC mini mk2": True}) is True  # the user's choice
    assert docking.docked({**apc, "dock": False}, {"APC mini mk2": True}) is False  # the code
    assert docking.docked({**nano, "dock": False}, None) is False
    assert docking.from_code({"dock": True}) and not docking.from_code(nano)


def test_keyboard():
    assert docking.docked({}, {}, docking.KEYBOARD) is False
    assert docking.docked({}, {"keyboard": True}, docking.KEYBOARD) is True
    assert docking.docked({"dock": True}, {"keyboard": False}, docking.KEYBOARD) is True
    assert docking.device_key({}) == "controller"


def test_a_kind_of_panel_is_docked_or_in_a_window_without_a_device():
    from jamcoder import docking
    from jamcoder_agent.controllers import apc_mini, launchpad

    # the devices a new choice for pad controllers replaces go by these names
    pads = docking.GROUP_DEVICES["pads"]
    assert apc_mini.ApcMini.device in pads and launchpad.LaunchpadX.device in pads
    assert launchpad.LaunchpadMini.device in pads
    # defaults: big panels in a window, flat ones docked
    assert docking.docked({"device": "APC mini mk2", "kind": "grid"}, {}) is False
    assert docking.docked({"device": "MiniLab", "groups": []}, {}) is True
    assert docking.docked({}, {}, docking.KEYBOARD) is False
    # the settings choose for the kind; a device's own choice (View > Arrange) goes
    chosen = docking.with_groups({"APC mini mk2": False, "x": 1}, {"pads": True, "keyboard": False})
    assert chosen == {"group:pads": True, "x": 1}
    assert docking.docked({"device": "my pads", "kind": "grid"}, chosen) is True
    assert (
        docking.docked({"device": "APC mini mk2", "kind": "grid", "dock": False}, chosen) is False
    )
    # View > Arrange afterwards: the device's choice wins again
    assert (
        docking.docked(
            {"device": "APC mini mk2", "kind": "grid"}, {**chosen, "APC mini mk2": False}
        )
        is False
    )
