from jamcoder import docking


def test_keyboard():
    assert docking.docked({}, {}, docking.KEYBOARD) is False  # a window
    assert docking.docked({}, {"keyboard": True}, docking.KEYBOARD) is True  # the user's choice
    assert docking.docked({"dock": True}, {"keyboard": False}, docking.KEYBOARD) is True  # code
    assert docking.from_code({"dock": True}) and not docking.from_code({})
    assert docking.device_key({}) == "controller"


def test_the_settings_choose_for_the_keyboard():
    chosen = docking.with_groups({"keyboard": False, "x": 1}, {"keyboard": True})
    assert chosen == {"group:keyboard": True, "x": 1}  # the keyboard's own choice goes
    assert docking.docked({}, chosen, docking.KEYBOARD) is True
    assert docking.docked({}, {**chosen, "keyboard": False}, docking.KEYBOARD) is False
    assert list(docking.GROUPS) == ["keyboard"]
