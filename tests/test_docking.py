from jamcoder import docking


def test_code_then_choice_then_default():
    apc = {"kind": "apc_mini", "device": "APC mini mk2"}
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
