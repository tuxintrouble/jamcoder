"""The agent-side nanoKONTROL2 module with stand-ins for mido and renardo_lib.

The real thing runs in `pytest -m renardo` (test_renardo_integration.py).
"""

import importlib
import sys
import types

import pytest

from jamcoder_agent import controllers, protocol

APC_ONLY = {"kind", "faders", "shift", "columns", "layout"}  # launch_grid.py

REAL = "jamcoder_agent.controllers.nanokontrol2"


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
def nk_module(monkeypatch):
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
    for name in (REAL, "nanokontrol2"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    monkeypatch.setattr(controllers, "hosted", True)
    controllers.install_aliases()
    controllers.install_aliases()  # idempotent
    assert sum(isinstance(f, controllers._AliasFinder) for f in sys.meta_path) == 1
    module = importlib.import_module("nanokontrol2")
    yield module
    monkeypatch.delattr(controllers, "nanokontrol2", raising=False)


def make(module, **options):
    return module.NanoKontrol2(auto_start=False, log="quiet", **options)


def test_old_import_name_gives_the_agent_module(nk_module):
    assert nk_module is sys.modules[REAL]
    assert controllers.active() is None
    nk = make(nk_module)
    assert controllers.active() is nk
    assert nk.gui is None  # inside the IDE the window stays closed


def test_snapshot_is_plain_data_with_1_based_numbers(nk_module):
    nk = make(nk_module, start_vol=0.7)
    d1 = Player("d1")
    nk[1].bind(d1)
    state = nk.snapshot()
    assert (state["mode"], state["page"], state["bank"], state["pages"]) == ("mixer", 1, 1, 4)
    # with `present`, exactly the fields of the `controller` event
    assert set(state) | {"present", "name"} | APC_ONLY == set(protocol.EVENTS["controller"])
    assert set(state["strips"][0]) == set(protocol.ITEMS["strips"])
    assert set(state["strips"][0]["knob"]) == set(protocol.ITEMS["control"])
    assert state["connected"] is False and state["buttons"]["play"] == "start all"
    first, second = state["strips"][:2]
    assert (first["channel"], first["player"], second["player"]) == (1, "d1", "")
    assert first["fader"] == {"value": 0.7, "untouched": False, "text": "vol 0.70", "linked": True}
    assert first["knob"]["value"] == 0.5 and first["knob"]["text"] == "pan +0.00"
    assert (first["s"], first["m"], first["r"]) == (False, False, False)
    import json

    json.dumps(state)


def test_input_by_name(nk_module):
    nk = make(nk_module)
    d1 = Player("d1")
    nk[1].bind(d1)
    nk.set_control("fader", 1, 0.25)
    nk.set_control("knob", 1, 1.0)
    assert (nk[1].vol.value, nk[1].amp.value, nk[1].pan.value) == (0.25, 0.25, 1.0)
    nk.press("m1")
    nk.press("m1", pressed=False)
    assert nk[1].mute.value is True and nk[1].amp.value == 0.0
    nk.press("s1")
    assert d1.isplaying is False

    nk.press("track_next")
    nk.press("cycle")
    nk.press("track_prev")
    nk.set_control("knob", 2, 0.5)
    lpf = nk.knobs[26].hz(200, 8000)
    assert nk.knobs[26].raw == 0.5 and lpf.value == pytest.approx(1264.9, abs=0.1)
    nk._texts_at = 0.0  # labels are refreshed at most every TEXT_INTERVAL
    state = nk.snapshot()
    assert (state["mode"], state["page"], state["bank"]) == ("param", 4, 2)
    assert state["strips"][0]["channel"] == 9  # S/M/R stay on the mixer bank
    assert state["strips"][1]["knob"]["value"] == 0.5
    assert state["strips"][1]["knob"]["text"] == "nkp[26]\n–"  # not attached to a player

    with pytest.raises(KeyError):
        nk.press("nope")
    with pytest.raises(ValueError):
        nk.set_control("knob", 9, 0.5)


def test_gui_argument_still_wins(nk_module, monkeypatch):
    started = []
    assert "tkinter" not in vars(nk_module)  # the window lives in a module of its own
    gui_module = importlib.import_module(nk_module.__name__ + "_gui")
    monkeypatch.setattr(gui_module.Gui, "start", lambda self: started.append(self))
    assert make(nk_module, gui=True).gui is not None and len(started) == 1
    monkeypatch.setattr(controllers, "hosted", False)
    assert make(nk_module).gui is not None  # outside the IDE: window as before
    assert make(nk_module, gui=False).gui is None


def test_learn_from_the_hardware_ignores_soft_takeover_and_changes_nothing(nk_module):
    nk = make(nk_module)
    nk[1].bind(Player("d1"))
    nk.set_control("fader", 1, 0.8)
    nk._release_all()  # as after a page switch: the fader must cross 0.8 first
    learned = []
    nk._learn = lambda kind, number: learned.append((kind, number))
    nk._handle_cc(nk.FADER_CCS[0], 10)  # far from 0.8
    assert learned == [("fader", 1)] and nk._learn is None
    assert nk[1].vol.value == 0.8  # learning did not move the volume


def test_on_change_does_not_stack_when_the_line_runs_again(nk_module):
    nk = make(nk_module)
    calls = []

    def play_samples(value):
        calls.append(("named", value))

    first = nk.knobs[1].i(0, 5)
    first.on_change(play_samples)
    first.on_change(play_samples)  # the same line again
    second = nk.knobs[1].i(0, 5)  # the definition again: a new mapping

    def play_samples(value):  # noqa: F811 - defined again, as live code does
        calls.append(("new", value))

    second.on_change(play_samples)
    for _ in range(2):
        second.on_change(lambda value: calls.append(("lambda", value)))
    nk.press("cycle")
    nk.set_control("knob", 1, 1.0)
    assert sorted(calls) == [("lambda", 5), ("new", 5)]
    assert len(nk.knobs[1]._watchers) == 1


class _Port:
    def __init__(self, fail, callback=None):
        if fail:
            raise OSError("busy")
        self.callback = callback

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _wait(cond, seconds=2.0):
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def midi(nk_module, monkeypatch, capsys):
    """A stand-in mido with one nanoKONTROL2 whose input can be made to fail."""
    state = types.SimpleNamespace(fail=False, opened=0)
    mido = nk_module.mido

    def open_input(name, callback=None):
        state.opened += 1
        state.port = _Port(state.fail, callback)
        return state.port

    monkeypatch.setattr(mido, "get_input_names", lambda: ["nanoKONTROL2 MIDI 1"], raising=False)
    monkeypatch.setattr(mido, "get_output_names", lambda: [], raising=False)
    monkeypatch.setattr(mido, "open_input", open_input, raising=False)
    return state


def test_connected_only_after_the_port_opened(nk_module, midi, capsys):
    midi.fail = True
    nk = make(nk_module)
    nk_module._log_state["level"] = 1
    nk.start()
    try:
        assert _wait(lambda: midi.opened >= 2, 4.0)
    finally:
        nk.stop()
    out = capsys.readouterr().out
    assert "connected" not in out.replace("not connected", "")
    assert out.count("MIDI port error") == 1  # not once per retry


def test_start_right_after_stop_reads_again(nk_module, midi):
    nk = make(nk_module)
    nk.start()
    assert _wait(lambda: nk.connected)
    nk.stop()
    nk.start()
    try:
        assert _wait(lambda: nk._thread.is_alive() and nk.connected)
        assert not nk._stop_event.is_set()
    finally:
        nk.stop()
    assert _wait(lambda: not nk._thread.is_alive())


def test_idle_survives_a_display_error(nk_module, midi, monkeypatch):
    monkeypatch.setattr(nk_module.mido, "get_input_names", lambda: [], raising=False)
    nk = make(nk_module)
    calls = []

    def broken():
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(nk, "_flush_prints", broken)
    nk.start()
    try:
        assert _wait(lambda: len(calls) >= 3)
        assert nk._thread.is_alive()
    finally:
        nk.stop()


def test_input_arrives_through_the_callback(nk_module, midi):
    nk = make(nk_module)
    nk[1].bind(Player("d1"))
    nk.start()
    try:
        assert _wait(lambda: nk.connected)
        msg = types.SimpleNamespace(type="control_change", control=0, value=0)
        midi.port.callback(msg)  # fader 1 down
        assert nk[1].vol.value == 0.0
        midi.port.callback(types.SimpleNamespace(type="note_on", control=None, value=0))
        midi.port.callback(types.SimpleNamespace(type="control_change", control=999, value=1))
        assert nk._thread.is_alive()
    finally:
        nk.stop()


def test_param_labels_from_one_pass_match_the_direct_search(nk_module, monkeypatch):
    nk = make(nk_module)
    lpf = nk.knobs[1].hz(200, 8000)
    room = nk.faders[1].f(0, 1)
    players = []
    for name in ("l1", "l2", "l3"):
        p = Player(name)
        p.attr = {"lpf": types.SimpleNamespace(data=[lpf, 2]), "room": room, "dur": 1}
        players.append(p)
    players[2].attr = {"dur": TimeVar([1, 2])}
    monkeypatch.setattr(Clock, "playing", players)
    expected = (nk.targets(lpf), nk.targets(room))  # without the index
    assert expected == (["l1.lpf", "l2.lpf"], ["l1.room", "l2.room"])
    nk.press("cycle")  # parameter mode
    nk._texts_at = 0.0
    state = nk.snapshot()
    assert state["mode"] == "param"
    knob, fader = state["strips"][0]["knob"], state["strips"][0]["fader"]
    assert knob["text"].startswith("l1.lpf, l2.lpf") and knob["linked"]
    assert fader["text"].startswith("l1.room, l2.room") and fader["linked"]
    assert nk._target_index is None  # only during the pass


def test_rec_records_the_keyboard_through_the_ide(nk_module, monkeypatch):
    nk = make(nk_module)
    assert nk.snapshot()["buttons"]["rec"] == "record keys"
    monkeypatch.setattr(controllers, "_record_hook", None)
    nk.press("rec")  # without the IDE: only a word in the console
    calls = []
    controllers.set_record_hook(lambda: calls.append("toggle"))
    try:
        nk.press("rec")
        nk.press("rec", pressed=False)
        assert calls == ["toggle"]
        assert nk.snapshot()["recording"] is False  # no LivePlay: nothing records
    finally:
        controllers.set_record_hook(None)
    assert callable(nk.tap_tempo)  # still there for nk.on_button("…", nk.tap_tempo)


class Group:
    def __init__(self, *players):
        self.__dict__["players"] = list(players)


def test_one_way_to_bind_groups_strips_and_auto(nk_module, monkeypatch):
    d1, d2, b1, p1 = Player("d1"), Player("d2"), Player("b1"), Player("p1")
    drums = Group(d1, d2)
    monkeypatch.setattr(controllers, "_namer", lambda thing: "drums" if thing is drums else "")
    nk = make(nk_module, auto=True)
    nk.strips(None, drums)  # channel 2 is the group; 1 stays for auto
    assert nk[2].playing and d1.amplify is nk[2].amp  # its fader: both
    assert d2.amplify is nk[2].amp
    nk[2].stop_now()
    assert not d1.isplaying and not d2.isplaying and not nk[2].playing
    nk.set_columns(["b1", "drums", "p1"], [b1, drums, p1])  # what the IDE's launcher has
    assert nk[1].player is b1 and nk[2].player is drums and nk[3].player is p1
    state = nk.snapshot()
    assert state["auto"] is True and state["bound"] == {"2": "drums"}
    assert state["strips"][1]["player"] == "drums"
    nk.set_columns(["p1"], [p1])  # b1 is gone from the text
    assert nk[1].player is p1 and nk[3].player is None and nk[2].player is drums
    plain = make(nk_module)  # without auto the IDE changes nothing
    plain.set_columns(["b1"], [b1])
    assert plain[1].player is None and plain.snapshot()["auto"] is False


def test_a_keyboards_knobs_map_like_the_nanokontrol2s(nk_module):
    from test_live_play import FakeVoice

    from jamcoder_agent.controllers import live_play

    kb = live_play.LivePlay("pluck", voice=FakeVoice(), connect=False, log="quiet")
    try:
        kb._on_midi(types.SimpleNamespace(type="control_change", control=7, value=127))
        amp = kb.volume.f(0, 2)  # moved before it was used: starts where it stands
        assert amp.value == 2.0 and kb.volume is kb.cc(7)
        kb._on_midi(types.SimpleNamespace(type="control_change", control=7, value=0))
        assert amp.value == 0.0
        cutoff = kb.cc(74).f(100, 200)  # never moved: the middle
        assert cutoff.value == 150.0
        assert repr(kb.cc(74)) == "<kb.cc[74] untouched>"
    finally:
        kb.close()


def test_without_a_mixer_every_knob_and_fader_is_free(nk_module):
    d1 = Player("d1")
    before = getattr(d1, "amplify", None)
    nk = make(nk_module, mixer=False, auto=True)
    try:
        assert nk.param_mode and nk.auto is False and nk.snapshot()["mixer"] is False
        nk.toggle_mode()  # CYCLE: stays in parameter mode
        assert nk.param_mode
        nk[1].bind(d1)  # S and R may start and stop it, the volume is not its
        assert getattr(d1, "amplify", None) is before
        nk.set_columns(["d1"], [d1])  # the launcher's columns: nothing to do
        assert nk[2].player is None
        cutoff = nk.faders[1].f(0, 10)
        nk.set_control("fader", 1, 1.0)
        assert cutoff.value == 10.0
    finally:
        nk.close()
