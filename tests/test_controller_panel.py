import pytest

from jamcoder.controller_panel import (
    FADER_H,
    KNOB_SIZE,
    device_text,
    fader_value,
    fader_y,
    knob_point,
)


def test_texts():
    assert device_text({"device": "APC mini mk2", "connected": True}) == "APC mini mk2: connected"
    assert device_text({"device": "APC mini mk2"}) == "APC mini mk2: on-screen only"


def test_knob_needle_points_up_in_the_middle():
    middle = KNOB_SIZE / 2
    assert knob_point(0.5) == pytest.approx((middle, 8))
    assert knob_point(None) == pytest.approx(knob_point(0.5))
    left, right = knob_point(0.0), knob_point(1.0)
    assert left[0] < middle < right[0] and left[1] == pytest.approx(right[1]) and left[1] > middle


def test_fader_position_round_trip():
    assert fader_y(0.0) == FADER_H - 10 and fader_y(1.0) == 10 and fader_y(None) == fader_y(0.0)
    for value in (0.0, 0.3, 1.0):
        assert fader_value(fader_y(value)) == pytest.approx(value)
    assert fader_value(-50) == 1.0 and fader_value(999) == 0.0
