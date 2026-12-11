from jamcoder import panels


def test_panels_come_up_at_the_edge_and_go_after_a_moment():
    auto = panels.AutoHide(dwell=0.2, linger=0.6)
    assert auto.update(False, False, 0.0) is False
    assert auto.update(True, False, 1.0) is False  # just passing
    assert auto.update(False, False, 1.1) is False
    assert auto.update(True, False, 2.0) is False
    assert auto.update(True, False, 2.25) is True  # rested there
    assert auto.update(False, True, 3.0) is True  # over the panels
    assert auto.update(False, False, 3.1) is True  # left: not at once
    assert auto.update(False, True, 3.3) is True  # and back in time
    assert auto.update(False, False, 4.0) is True
    assert auto.update(False, False, 4.7) is False
    assert auto.update(True, False, 5.0) is False and auto.update(True, False, 5.3) is True
    assert auto.update(False, False, 6.0, held=True) is True  # typing in the console
    assert auto.update(False, False, 9.0, held=True) is True
    assert auto.update(False, False, 9.1) is True and auto.update(False, False, 9.8) is False
    auto.update(True, False, 10.0)
    auto.update(True, False, 10.5)
    auto.reset()
    assert auto.revealed is False


def test_console_height_stays_usable():
    assert panels.console_height(None) == panels.CONSOLE_HEIGHT
    assert panels.console_height("x") == panels.CONSOLE_HEIGHT
    assert panels.console_height(5) == panels.CONSOLE_MIN
    assert panels.console_height(300, total=700) == 300
    assert panels.console_height(900, total=700) == 620  # the editor keeps some room
    assert panels.console_height(300, total=100) == panels.CONSOLE_MIN


def test_console_side_and_width():
    # a first start: the console below, the OSC stream at the right
    assert panels.console_side(None) == "bottom" and panels.console_side("right") == "right"
    assert panels.console_side("left") == "bottom"
    assert panels.osc_side(None) == "right" and panels.osc_side("window") == "window"
    assert panels.console_height(None, 1200, panels.CONSOLE_WIDTH) == panels.CONSOLE_WIDTH
    assert panels.console_height(None, 300, panels.CONSOLE_WIDTH) == 220


def test_each_edge_hides_on_its_own():
    assert panels.auto_hide_from({}) == {"bottom": False, "right": False}
    assert panels.auto_hide_from({"auto_hide": True}) == {"bottom": True, "right": True}
    both = panels.auto_hide_from({"auto_hide": True, "auto_hide_right": False})
    assert both == {"bottom": True, "right": False}
