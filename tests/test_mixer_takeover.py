from jamcoder.mixer_takeover import Takeover, values

KEY = ("bass", "vol")


def test_a_fader_elsewhere_moves_nothing_until_it_meets_the_host():
    take = Takeover()
    host = {KEY: 0.8}
    assert take.moves({KEY: 0.2}, {KEY: 0.3}, host) == []  # far below: the host keeps 0.8
    assert take.moves({KEY: 0.3}, {KEY: 0.78}, host) == [("bass", "vol", 0.78)]  # near: caught
    # the host still says 0.8 or 0.78 (the network): the fader keeps it
    assert take.moves({KEY: 0.78}, {KEY: 0.6}, {KEY: 0.78}) == [("bass", "vol", 0.6)]
    assert take.moves({KEY: 0.6}, {KEY: 0.5}, {KEY: 0.78}) == [("bass", "vol", 0.5)]


def test_going_past_the_host_catches_it_and_another_hand_lets_go():
    take = Takeover()
    assert take.moves({KEY: 0.2}, {KEY: 0.9}, {KEY: 0.5}) == [("bass", "vol", 0.9)]  # passed it
    # the host's own fader moved to 0.3: the guest's lets go until it meets 0.3
    assert take.moves({KEY: 0.9}, {KEY: 0.85}, {KEY: 0.3}) == []
    assert take.moves({KEY: 0.85}, {KEY: 0.31}, {KEY: 0.3}) == [("bass", "vol", 0.31)]


def test_the_values_of_a_mixer_event():
    payload = {
        "columns": [{"name": "bass", "vol": 0.5, "pan": -0.2}, {"name": "", "vol": 1}],
        "master": {"level": 0.9, "pan": 0.0},
    }
    assert values(payload) == {
        ("bass", "vol"): 0.5,
        ("bass", "pan"): -0.2,
        ("", "master"): 0.9,
        ("", "master_pan"): 0.0,
    }
    assert values(None) == {}
