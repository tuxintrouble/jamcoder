from jamcoder.mixer_panel import db_text, level_text


def test_volume_reads_as_code_and_in_db():
    assert db_text(1.0) == "0 dB"
    assert db_text(0.5) == "-6.0 dB"
    assert db_text(0) == "-∞ dB"
    assert db_text(0.1) == "-20.0 dB"
    assert level_text(0.5) == "0.50\n-6.0 dB"


def test_the_meter_climbs_in_db():
    from jamcoder.mixer_panel import ballistics, meter_colour, meter_unit

    assert meter_unit(0) == 0 and meter_unit(1.0) == 1.0 and meter_unit(2.0) == 1.0
    assert abs(meter_unit(0.001) - 0.0) < 1e-9  # -60 dB: the foot
    assert abs(meter_unit(0.5) - 0.775) < 0.01  # -6 dB: the top spread out
    assert meter_unit(0.06) < 0.3 < meter_unit(0.07)  # -24 dB at 0.3
    assert [meter_colour(meter_unit(v)) for v in (0.2, 0.6, 0.95)] == [
        "meter_ok",
        "meter_warn",
        "meter_clip",
    ]
    assert ballistics(0.8, 0.9, 0.05) == 0.9  # up at once
    assert abs(ballistics(0.8, 0.0, 0.2) - 0.7) < 1e-9  # down slowly
