"""The arpeggiator's steps and timing, with a clock the test sets."""

import math

import pytest

from jamcoder_agent.controllers import arpeggio as ar
from jamcoder_agent.controllers import live_play as lp
from jamcoder_agent.oscmsg import time_tag

C, E, G = 60, 64, 67


def test_the_patterns():
    keys = [(G, 90), (C, 100), (E, 80)]  # pressed in this order
    notes = lambda steps: [s[0] for s in steps]  # noqa: E731
    assert notes(ar.sequence(keys, "up")) == [(C,), (E,), (G,)]
    assert notes(ar.sequence(keys, "down")) == [(G,), (E,), (C,)]
    assert notes(ar.sequence(keys, "up-down")) == [(C,), (E,), (G,), (E,)]
    assert notes(ar.sequence(keys, "played")) == [(G,), (C,), (E,)]
    assert notes(ar.sequence(keys, "random")) == [(C,), (E,), (G,)]  # picked from
    assert ar.sequence(keys, "chord") == [((C, E, G), (100, 80, 90))]
    assert ar.sequence(keys, "up")[0] == ((C,), (100,))  # its velocity goes along


def test_octaves():
    keys = [(C, 100), (G, 100)]
    up = [s[0][0] for s in ar.sequence(keys, "up", 2)]
    assert up == [C, G, C + 12, G + 12]
    assert [s[0][0] for s in ar.sequence(keys, "up-down", 2)] == [C, G, C + 12, G + 12, C + 12, G]
    assert [s[0] for s in ar.sequence(keys, "chord", 2)] == [(C, G), (C + 12, G + 12)]
    assert ar.sequence([(C, 100)], "up-down") == [((C,), (100,))]
    assert ar.sequence([], "up") == []


def test_knobs():
    assert ar.rate_from(0.0) == "1/4"
    assert ar.rate_from(1.0) == "1/32"
    assert ar.gate_from(0.0) == ar.MIN_GATE and ar.gate_from(1.0) == 1.0


class Clock:
    def __init__(self):
        self.beat, self.bpm = 10.1, 120.0

    def __call__(self):
        return self.beat, self.bpm


@pytest.fixture
def arp():
    played = []
    clock = Clock()
    a = ar.Arpeggiator(lambda *step: played.append(step), clock, run=False)
    a.played, a.clock = played, clock
    a.set(on=True, rate="1/4", gate=0.5)
    yield a
    a.close()


def test_the_first_key_waits_for_the_next_step(arp):
    arp.clock.beat = 10.4
    arp.press(C, 100)
    arp._turn()
    assert arp.played == []  # beat 11 is the next step
    arp.clock.beat = 10.99
    arp._turn()
    notes, _, _, at, beat = arp.played[-1]
    assert notes == (C,) and beat == 11.0 and at > 0


def test_a_key_just_after_a_step_sounds_at_once(arp):
    arp.press(C, 100)
    arp.press(E, 90)
    assert arp._turn()
    notes, velocities, sus, at, beat = arp.played[-1]
    assert (notes, velocities, at, beat) == (
        (C,),
        (100,),
        0.0,
        10.0,
    )  # beat 10.1: just after step 10
    assert sus == 0.5
    arp.clock.beat = 10.99  # 5 ms before beat 11: it goes out, timed
    arp._turn()
    notes, _, _, at, beat = arp.played[-1]
    assert notes == (E,) and beat == 11.0 and at > 0
    assert arp.snapshot()["phase"] == 2 - 12  # step 2 of the sequence falls on grid step 12


def test_a_step_waits_until_it_is_near(arp):
    arp.press(C, 100)
    arp._turn()
    arp.clock.beat = 10.5  # beat 11 is 0.25 s away
    arp._turn()
    assert len(arp.played) == 1


def test_letting_go_stops_unless_latched(arp):
    arp.press(C, 100)
    arp.release(C)
    assert arp.steps() == []
    arp.set(latch=True)
    arp.press(C, 100)
    arp.press(E, 100)
    arp.release(C)
    arp.release(E)
    assert len(arp.steps()) == 2  # plays on
    arp.press(G, 100)  # a new chord replaces it
    assert arp.steps() == [((G,), (100,))]


def test_the_pedal_keeps_keys_let_go(arp):
    arp.press(C, 100)
    arp.sustain(True)
    arp.release(C)
    assert len(arp.steps()) == 1
    arp.sustain(False)
    assert arp.steps() == []


def test_swing_puts_every_second_step_later(arp):
    arp.set(swing=1.0)
    arp.press(C, 100)
    arp._turn()  # step 10, at once; the next is 11, odd: half a step later
    arp.clock.beat = 11.0
    arp._turn()
    assert len(arp.played) == 1  # 11.5 is 0.25 s away
    arp.clock.beat = 11.49
    arp._turn()
    assert arp.played[-1][4] == 11.0  # it stands for beat 11


def test_a_player_takes_over(arp):
    arp.press(C, 100)
    arp._turn()
    arp.hand_over(11.0)
    arp.clock.beat = 10.99
    arp._turn()
    assert len(arp.played) == 1 and arp.steps() == []
    assert arp.ignores(C)  # still down: silent until pressed again
    arp.press(C, 100)
    assert arp.steps() and not arp.ignores(C)


def test_fixed_velocity(arp):
    arp.set(velocity="controls")
    arp.press(C, 30)
    arp._turn()
    assert arp.played[-1][1] == (ar.FIXED_VELOCITY,)


def test_a_knob_moves_the_rate_when_it_moves(arp):
    class Knob:
        raw = 1.0

    arp.controls["rate"] = Knob()
    assert arp.snapshot()["rate"] == "1/32"
    arp.set(rate="1/8")  # chosen in the window: holds while the knob rests
    assert arp.snapshot()["rate"] == "1/8"
    Knob.raw = 0.0
    assert arp.snapshot()["rate"] == "1/4"


def test_a_late_step_is_skipped(arp):
    arp.press(C, 100)
    arp._turn()
    arp.clock.beat = 14.2  # the clock jumped
    arp._turn()
    arp.clock.beat = 14.99
    arp._turn()
    assert arp.played[-1][4] == 15.0


def test_time_tag():
    assert time_tag(0) == b"\0" * 7 + b"\1"
    tag = time_tag(1.5)
    assert int.from_bytes(tag[:4], "big") == 1 + 2208988800
    assert int.from_bytes(tag[4:], "big") == 2**31


class TimedVoice:
    synth_name = "pluck"

    def __init__(self):
        self.played = []

    def configure(self, *args, **kwargs):
        pass

    def play(self, note, gain, sus_beats=None, gate=False, at=0.0):
        self.played.append((note, sus_beats, at))

    def beat(self):
        return 3.0

    def bpm(self):
        return 120.0

    def bar_length(self):
        return 4.0


def test_live_play_records_the_arpeggio():
    voice = TimedVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    k.arp._run_thread = False
    try:
        k.arp.set(on=True, rate="1/8")
        k._rec = {"start": 0.0, "bar": 4.0, "notes": [], "open": {}}
        k.key_down(C, 100)
        assert voice.played == []  # the arpeggio plays it, on the grid
        k.arp._turn()
        k.arp._turn()
        assert voice.played[0][0] == C and math.isclose(voice.played[0][1], 0.25)
        take = lp.take(k._rec, 4.0)
        assert take["arp"] == {"rate": 0.5, "swing": 0.0}
        assert take["notes"][0]["length"] == 0.25
        assert k.snapshot()["arp"]["on"] is True
    finally:
        k.close()
