"""Where popups go near the screen edges (pure, no Tk)."""

from jamcoder.popups import fit_on_screen

SCREEN = (1920, 1080)


def test_stays_where_it_fits():
    assert fit_on_screen(100, 200, (300, 150), 180, SCREEN) == (100, 200)


def test_moves_left_at_the_right_edge():
    assert fit_on_screen(1800, 200, (300, 150), 180, SCREEN) == (1620, 200)


def test_goes_above_the_line_at_the_bottom():
    assert fit_on_screen(100, 1000, (300, 150), 980, SCREEN) == (100, 828)


def test_never_off_the_top_or_left():
    assert fit_on_screen(-20, 1000, (300, 1200), 980, SCREEN) == (0, 0)
