"""Controls read in code (controllers/controls.py), with stand-ins for mido
and renardo_lib; other tests import the stand-ins from here."""

import importlib
import sys
import types

import pytest


class TimeVar:
    def __init__(self, values):
        self.values = list(values)

    def update(self, values):
        self.values = list(values)

    def now(self, time=None):
        return self.values[0]


class Player:
    def __init__(self, name):
        self.id = name
        self.isplaying = True
        self.stopping = False
        self.attr = {}

    def __rshift__(self, other):
        return self

    def stop(self, n=0):
        self.isplaying = False


class Clock:
    playing = []
    queue = types.SimpleNamespace(data=[])

    @staticmethod
    def now():
        return 0.0


@pytest.fixture
def controls(monkeypatch):
    runtime = types.ModuleType("renardo_lib.runtime")
    runtime.Player, runtime.Clock = Player, Clock
    timevar = types.ModuleType("renardo_lib.TimeVar")
    timevar.TimeVar = TimeVar
    stubs = {
        "mido": types.ModuleType("mido"),
        "renardo_lib": types.ModuleType("renardo_lib"),
        "renardo_lib.runtime": runtime,
        "renardo_lib.TimeVar": timevar,
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(sys.modules, "jamcoder_agent.controllers.controls", raising=False)
    return importlib.import_module("jamcoder_agent.controllers.controls")


def test_readings_follow_the_control_and_start_in_the_middle(controls):
    knob = controls.Control("jcmidi.cc", 21)
    cutoff = knob.f(100, 200)  # never moved: the middle
    assert cutoff.value == 150.0
    knob._set(1.0)
    assert cutoff.value == 200.0 and knob.i(0, 5).value == 5
    assert "jcmidi.cc" in repr(knob)


def test_on_change_does_not_stack_when_the_line_runs_again(controls):
    knob = controls.Control("jcmidi.cc", 21)
    calls = []

    def play_samples(value):
        calls.append(("named", value))

    first = knob.i(0, 5)
    first.on_change(play_samples)
    first.on_change(play_samples)  # the same line again
    second = knob.i(0, 5)  # the definition again: a new mapping

    def play_samples(value):  # noqa: F811 - defined again, as live code does
        calls.append(("new", value))

    second.on_change(play_samples)
    for _ in range(2):
        second.on_change(lambda value: calls.append(("lambda", value)))
    knob._set(1.0)
    assert sorted(calls) == [("lambda", 5), ("new", 5)]
    assert len(knob._watchers) == 1


def test_a_keyboards_knobs_are_controls(controls):
    from test_live_play import FakeVoice

    from jamcoder_agent.controllers import live_play

    kb = live_play.LivePlay("pluck", voice=FakeVoice(), connect=False, log="quiet")
    try:
        kb._on_midi(types.SimpleNamespace(type="control_change", control=7, value=127))
        amp = kb.volume.f(0, 2)  # moved before it was used: starts where it stands
        assert amp.value == 2.0 and kb.volume is kb.cc(7)
        kb._on_midi(types.SimpleNamespace(type="control_change", control=7, value=0))
        assert amp.value == 0.0
        assert kb.cc(74).f(100, 200).value == 150.0
        assert repr(kb.cc(74)) == "<jckey.cc[74] untouched>"
    finally:
        kb.close()


def test_a_control_listens_to_its_device_and_channel_only(controls):
    from jamcoder_agent.controllers.jcmidi import Learned

    learned = Learned()
    anywhere, nano_only, ch2 = learned.cc(21), learned.cc(21, "NANO"), learned.cc(21, ch=2)
    assert learned.cc(21, "nano") is nano_only and repr(nano_only).startswith(
        '<jcmidi.cc(21, "NANO")'
    )
    learned.feed(21, 1.0, ("Faderfox", "Faderfox EC4 20:0"), 1)
    assert (anywhere.raw, nano_only.raw, ch2.raw) == (1.0, None, None)
    learned.feed(21, 0.5, ("nanoKONTROL2", "nanoKONTROL2 _ CTRL 28:0"), 2)
    assert (anywhere.raw, nano_only.raw, ch2.raw) == (0.5, 0.5, 0.5)
    late = learned.cc(21, "faderfox")  # made after the value came: starts there
    assert late.raw == 1.0
    with pytest.raises(ValueError, match="1 to 16"):
        learned.cc(21, ch=17)


def test_every_reading_at_its_ends_and_untouched(controls):
    knob = controls.Control("jcmidi.cc", 21)
    untouched = {
        "amp": knob.amp(2), "pan": knob.pan(), "oct": knob.oct(), "deg": knob.deg(),
        "choice": knob.choice(["a", "b", "c"]), "on": knob.on(), "hz0": knob.hz(0, 8000),
    }  # fmt: skip
    assert {k: v.value for k, v in untouched.items()} == {
        "amp": 0.5, "pan": 0.0, "oct": 5, "deg": 0, "choice": "a", "on": False, "hz0": 400.0,
    }  # fmt: skip
    knob._set(0.0)
    assert [v.value for v in untouched.values()] == [0.0, -1.0, 3, -7, "a", False, 0.0]
    knob._set(1.0)
    assert [v.value for v in untouched.values()] == [2.0, 1.0, 7, 7, "c", True, 8000.0]
    knob._set(0.5)
    assert untouched["amp"].value == 0.5  # finer at low levels: half way is a quarter of 2
    assert untouched["choice"].value == "b" and untouched["on"].value is True
    with pytest.raises(ValueError, match="at least one"):
        knob.choice([])


def test_a_button_acts_on_its_press_and_release_only(controls):
    button = controls.Control("jcmidi.cc", 42)
    calls = []
    assert not button.acts()
    button.press(lambda: calls.append("down")).release(lambda: calls.append("up"))
    assert button.acts()
    for raw in (1.0, 0.8, 0.2, 0.0, 1.0):  # held is one press, the middle lets go
        button._set(raw)
    assert calls == ["down", "up", "down"]
    button.press(lambda: 1 / 0)  # a broken action is logged, the button lives on
    button._set(0.0)
    button._set(1.0)
    assert button.held


def test_a_toggled_button_switches_on_every_press(controls):
    button = controls.Control("jcmidi.note", 36).toggle()
    on = button.on()
    button._set(0.0)
    assert on.value is False  # let go before it was pressed: off
    button._set(1.0)
    button._set(0.0)
    assert on.value is True
    button._set(1.0)
    assert on.value is False


def test_a_button_mutes_solos_and_starts_a_player(controls, monkeypatch):
    class Player:
        def __init__(self):
            self.attr = {"amplify": 0.7}
            self.solos = []

        def __setattr__(self, name, value):
            if name == "amplify":
                self.attr["amplify"] = value
            else:
                object.__setattr__(self, name, value)

        def solo(self, on):
            self.solos.append(on)

    d1 = Player()
    mute = controls.Control("jcmidi.note", 37).mute(d1)
    mute._set(1.0)
    assert d1.attr["amplify"] == 0
    mute._set(0.0)
    mute._set(1.0)
    assert d1.attr["amplify"] == 0.7 and "mute" in mute.help

    controls.Control("jcmidi.note", 38).solo(d1)._set(1.0)
    assert d1.solos == [1]

    done = []

    class Strip:
        def toggle_now(self):
            done.append("now")

        def toggle_at_bar(self):
            done.append("bar")

        def stop_now(self):
            done.append("stop")

        def stop_at_bar(self):
            done.append("stop at bar")

    monkeypatch.setattr(controls, "_strip", lambda player: Strip())
    controls.Control("jcmidi.note", 39).start(d1)._set(1.0)
    controls.Control("jcmidi.note", 40).start(d1, bar=True)._set(1.0)
    controls.Control("jcmidi.note", 41).stop(d1, bar=True)._set(1.0)
    assert done == ["now", "bar", "stop at bar"]


def test_notes_reach_jcmidi_note_and_not_jcmidi_cc(controls):
    from jamcoder_agent.controllers.jcmidi import Learned, code_for

    learned = Learned()
    pad, knob = learned.note(36), learned.cc(36)
    presses = []
    pad.press(lambda: presses.append(1))
    learned.feed_note(36, True, ("MPD218",), 10)
    assert (pad.raw, knob.raw, presses) == (1.0, None, [1])
    learned.feed_note(36, False, ("MPD218",), 10)
    assert pad.raw == 0.0 and not pad.held
    assert learned.claimed(36) is False  # a note claims no CC
    learned.cc(42).press(print)
    assert learned.claimed(42)  # a button with an action is the code's
    assert code_for(36, "MPD", 10, "note") == 'jcmidi.note(36, "MPD", ch=10)'
    with pytest.raises(ValueError, match="0 to 127"):
        learned.note(128)
