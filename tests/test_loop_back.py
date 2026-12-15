"""loop(…, tempo=…, rate=-1) backwards from the right place (loop_back.py)."""

import pytest

from jamcoder_agent import loop_back


class Metro:
    def __init__(self, bpm):
        self.bpm = bpm

    def beat_dur(self, n=1):
        return 60.0 / self.bpm * n


def renardo(pos, sus, rate, bpm, tempo):
    """Renardo's message for a loop note (Players.py, new_message_header)."""
    metro = Metro(bpm)
    factor = bpm / tempo if tempo else 1
    seconds = pos * factor * metro.beat_dur(1)
    if rate * factor < 0:
        seconds += metro.beat_dur(sus)
    return {"pos": seconds, "rate": rate * factor}, metro


@pytest.mark.parametrize("bpm", [90, 120, 140])
def test_a_slice_backwards_ends_where_it_begins_forwards(bpm):
    # beat 4 of a file at 120, 2 beats backwards: from second 3 of the file down to 2
    message, metro = renardo(4, 2, -1, bpm, 120)
    loop_back.fix(message, 2, 120, metro)
    assert message["pos"] == pytest.approx(3.0)
    heard = 2 * metro.beat_dur(1) * abs(message["rate"])  # file seconds it runs through
    assert message["pos"] - heard == pytest.approx(2.0)


def test_forwards_and_without_tempo_nothing_changes():
    message, metro = renardo(4, 2, 1, 140, 120)
    loop_back.fix(message, 2, 120, metro)
    assert message["pos"] == pytest.approx(2.0)
    message, metro = renardo(4, 2, -1, 140, 0)
    before = message["pos"]
    loop_back.fix(message, 2, None, metro)
    assert message["pos"] == before


def test_without_renardo_nothing_is_hooked():
    assert loop_back.install() is False
