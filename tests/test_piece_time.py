"""Bars and minutes of the piece (piece_time.py)."""

from jamcoder.piece_time import PieceTime, text

ON = {"muted": False, "solo": False}


def test_it_counts_from_the_first_player_and_from_the_last_change():
    now = [100.0]
    piece = PieceTime(lambda: now[0])
    zero = {"bars": 0, "seconds": 0, "since": 0}
    piece.tick({"bar": 5})
    piece.change()
    piece.tick({"bar": 9})
    assert piece.now() == zero  # nothing plays
    piece.players({"b1": ON}, [])
    now[0] += 65
    piece.tick({"bar": 17})
    assert piece.now() == {"bars": 8, "seconds": 65, "since": 8}
    piece.players({"b1": dict(ON, cued=True)}, [])  # no change
    assert piece.now()["since"] == 8
    piece.change()  # a block ran
    piece.tick({"bar": 19})
    assert piece.now()["since"] == 2
    for states in ({"b1": ON, "d1": ON}, {"b1": dict(ON, muted=True), "d1": ON},
                   {"b1": dict(ON, muted=True), "d1": dict(ON, solo=True)}):  # fmt: skip
        piece.tick({"bar": piece._bar + 1})
        assert piece.now()["since"] > 0
        piece.players(states, [])
        assert piece.now()["since"] == 0
    piece.players({}, ["b1"])  # all stopped
    assert piece.now() == zero
    piece.players({"b1": ON}, ["b1"])
    assert piece.now() == zero  # and from the start again


def test_a_clock_set_back_or_gone():
    piece = PieceTime(lambda: 0.0)
    piece.players({"b1": ON}, [])  # it plays before the first beat is heard
    piece.tick({"bar": 40})
    assert piece.now()["bars"] == 0 and piece.now()["since"] == 0
    piece.tick({"bar": 44})
    piece.tick({"bar": 1})  # Clock.set_time(0): it counts on
    assert piece.now()["bars"] == 4
    piece.tick({"bar": 3})
    assert piece.now() == {"bars": 6, "seconds": 0, "since": 6}
    piece.reset()
    assert piece.now()["bars"] == 0
    piece.tick({})  # no bar known


def test_the_text():
    assert text({"bars": 32, "seconds": 64, "since": 8}) == "32 bars  1:04  Δ 8"
    assert text({"bars": 1, "seconds": 3725, "since": 0}) == "1 bar  1:02:05  Δ 0"
    assert text({}) == "0 bars  0:00  Δ 0" and text({"bars": "x"}) == ""
