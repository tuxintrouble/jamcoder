import time
from types import SimpleNamespace

from jamcoder_agent import meters
from jamcoder_agent.protocol import fader_gain


def test_a_reply_gives_the_louder_channel():
    assert meters.level_of("/jc_level", [1999000, 3, 0.5, 0.2, 0.8, 0.1]) == (3, 0.8, 0.2)
    assert meters.level_of("/done", ["/notify"]) is None
    assert meters.level_of("/jc_level", [1, 2]) is None


def make(tmp_path):
    server = SimpleNamespace(max_busses=1024, addr="127.0.0.1", port=57110)
    clock = SimpleNamespace(server=server, playing=[])
    found = meters.Meters({"Clock": clock}, tmp_path)
    sent = []
    found._send_meter = lambda name: sent.append(name) or True
    return found, server, clock, sent


def test_each_player_gets_a_bus_pair_from_the_top_and_one_meter(tmp_path):
    found, server, _clock, sent = make(tmp_path)
    assert found._meter_for("d1") == 1022 and found._meter_for("b1") == 1020
    assert found._meter_for("d1") == 1022 and server.max_busses == 1020
    assert sent == ["d1", "b1"] and found.ids == {"d1": 0, "b1": 1}


def test_levels_are_taken_once_and_stopped_players_lose_their_meter(tmp_path):
    found, _server, clock, sent = make(tmp_path)
    found._meter_for("d1")
    found.levels = {"d1": [0.51234, 0.2]}
    assert found.take() == {"d1": [0.5123, 0.2]} and found.take() == {}
    freed = []
    found._send = freed.append
    clock.playing = [SimpleNamespace(id="b1")]
    found._free_stopped()
    assert "d1" not in found.made and len(freed) == 1
    found._meter_for("d1")  # it plays again: its meter again, on the same bus
    assert sent == ["d1", "d1"] and found.buses == {"d1": 1022}


def test_the_master_is_made_once_it_is_not_1_and_set_after(tmp_path):
    from jamcoder_agent.oscmsg import parse

    found, server, _clock, _sent = make(tmp_path)
    loaded, out = [], []
    server.loadSynthDef = loaded.append
    found._send = lambda data: out.append(parse(data))
    found._ready = True  # sclang has the defs
    found.set_master(1.0)
    assert out == []  # nothing to do: no synth for nothing
    found.set_master(0.5)
    addresses = [o[0] for o in out]
    assert addresses == ["/g_new", "/s_new", "/n_set"] and out[-1][1][-1] == 0.5
    assert out[1][1][:4] == [meters.MASTER, meters.MASTER_NODE, 0, meters.MASTER_GROUP]
    found.set_master(1.0)  # made: back to 1 is a value as any
    assert out[-1][0] == "/n_set" and len(out) == 4
    found.switch(True)  # the meters: one after the master too
    level, phase = out[-2:]
    assert level[1][:4] == [meters.METER, meters.MASTER_METER, 1, meters.MASTER_GROUP]
    assert phase[1][:4] == [meters.PHASE, meters.MASTER_PHASE, 1, meters.MASTER_GROUP]
    found._forget()  # a new server: made again a moment later
    assert not found._master_made and found._master_due
    assert "jamcoder_master" in meters.scd(1) and "ReplaceOut" in meters.scd(1)


def test_the_masters_pan_is_made_when_not_in_the_middle(tmp_path):
    from jamcoder_agent.oscmsg import parse

    found, server, _clock, _sent = make(tmp_path)
    out = []
    server.loadSynthDef = lambda *a: None
    found._send = lambda data: out.append(parse(data))
    found._ready = True
    found.set_master_pan(0.0)  # the middle: no synth for nothing
    assert out == []
    found.set_master_pan(-0.5)
    assert out[1][0] == "/s_new" and out[1][1][-2:] == ["pan", -0.5]
    found.set_master_pan(2)  # kept in range
    assert out[-1] == ("/n_set", [meters.MASTER_NODE, "pan", 1.0])
    assert "Balance2.ar" in meters.scd(1)


def test_the_view_and_the_apc_move_the_master_through_the_mix():
    from test_jcmix import Var

    from jamcoder_agent.controllers import jcmix

    mix = jcmix.Mix(var=Var)
    heard = []
    mix.on_master = heard.append
    mix.master(1.4)
    assert heard == [fader_gain(1.0)] and mix.master_level == 1.0 and mix.gain == 1.0
    mix.on_master = lambda v: 1 / 0  # a broken output: the mix goes on
    mix.master(0.3)
    assert mix.master_level == 0.3


def test_a_learned_control_moves_the_master():
    from test_jcmix import Var

    from jamcoder_agent import runtime as rt
    from jamcoder_agent.controllers import jcmix

    class Control:
        def _set(self, raw):
            self.raw = raw

    knob = Control()
    found = rt.RenardoRuntime.__new__(rt.RenardoRuntime)
    found.namespace = {"knob": knob}
    found._mix = jcmix.Mix(var=Var)
    heard = []
    found._mix.on_master = heard.append
    found.master_source("knob")
    found.master_tick()
    assert heard == []  # not moved yet
    knob._set(0.25)
    found.master_tick()
    found.master_tick()
    assert heard == [fader_gain(0.25)]  # the place 0.25 of the fader: its volume
    assert found.mixer_master() == {"level": 0.25, "pan": 0.0, "source": "knob"}
    found.master_source("")
    knob._set(0.9)
    found.master_tick()
    assert heard == [fader_gain(0.25)] and found.mixer_master()["source"] == ""
    import pytest

    with pytest.raises(SyntaxError):
        found.master_source("kb.cc(")
    found.master_source("later")  # not there yet: looked for again, quietly
    assert found.mixer_master()["source"] == "later" and heard == [fader_gain(0.25)]
    found.namespace["later"] = knob
    found._master_look = 0.0
    found.master_tick()  # found; the next move counts
    knob._set(0.6)
    found.master_tick()
    assert heard == [fader_gain(0.25), fader_gain(0.6)]


def test_nothing_is_made_before_sclang_has_the_defs(tmp_path):
    from jamcoder_agent.oscmsg import parse

    server = SimpleNamespace(max_busses=1024, addr="127.0.0.1", port=57110)
    found = meters.Meters({"Clock": SimpleNamespace(server=server, playing=[])}, tmp_path)
    loaded, out = [], []
    server.loadSynthDef = loaded.append
    found._send = lambda data: out.append(parse(data))
    found.set_master(0.5)
    found.switch(True)
    assert found._meter_for("d1") is None  # the note goes without its tap
    assert loaded == [] and out == []  # the clock thread writes no file
    assert found._loaded and time.monotonic() - found._load_at >= meters.RELOAD_SECONDS
    found._load_defs()  # what the read loop does next
    assert len(loaded) == 1 and out == []  # the defs sent once, nothing made
    assert "/jc_ready" in meters.scd(1) and "sync" in meters.scd(1)
    found._ready = True  # what the read loop does on /jc_ready
    found.set_master(found.master)
    found._meter_master(found.enabled)
    assert [o[0] for o in out] == ["/g_new", "/s_new", "/n_set", "/s_new", "/s_new"]
    assert found._meter_for("d1") == 1022
    # an older agent's group goes first, quietly: mostly there is none
    assert [o[0] for o in out[5:9]] == ["/error", "/n_free", "/error", "/g_new"]
    out.clear()
    found.switch(False)  # the group was made: freed, nothing never made
    freed = [o[1][0] for o in out if o[0] == "/n_free"]
    assert freed == [meters.MASTER_METER, meters.MASTER_PHASE, meters.GROUP]


def test_a_fader_has_6_db_above_as_written():
    from jamcoder_agent.protocol import FADER_UNITY, fader_unit

    assert fader_gain(FADER_UNITY) == 1.0 and abs(fader_gain(1.0) - 10 ** (6 / 20)) < 1e-9
    assert fader_gain(0) == 0 and fader_gain(0.5) < 1
    for unit in (0.0, 0.1, 0.25, 0.5, 0.8, 0.95, 1.0):
        assert abs(fader_unit(fader_gain(unit)) - unit) < 1e-9


def test_the_spectrum_goes_beside_the_meters():
    code = meters.scd(57)
    assert "jamcoder_spectrum" in code and "'/jc_spectrum'" in code
    reply = [5, 2, 1.0, 0.0, *[10 ** (-42 / 20)] * (meters.BANDS - 2)]
    assert meters.spectrum_of("/jc_spectrum", reply) == (2, [100, 0, *[50] * (meters.BANDS - 2)])
    assert meters.spectrum_of("/jc_level", reply) is None
    assert meters.spectrum_of("/jc_spectrum", [5, 2, 0.1]) is None


def test_taps_stay_while_anything_wants_them():
    found = meters.Meters({}, None)
    found._meter_master = lambda on: None
    found.switch(True)
    found.switch_picture("spectrum", frozenset({"d1"}))
    found.switch(False)
    assert found.enabled
    found.pictures["spectrum"]["d1"] = [1]
    assert found.take_pictures("spectrum") == {"d1": [1]} and found.take_pictures("spectrum") == {}
    found.switch_picture("spectrum", frozenset())
    assert not found.enabled


def test_only_the_players_asked_for_get_a_spectrum():
    found = meters.Meters({}, None)
    sent = []
    found._send = lambda data: sent.append(data)
    found.ids = {"d1": 0, "b1": 1, "p1": 2}
    found.names = {0: "d1", 1: "b1", 2: "p1"}
    found.buses = {"d1": 10, "b1": 12, "p1": 14}
    found.made = {"d1", "b1"}
    found._switched = lambda: None
    found.switch_picture("spectrum", frozenset({"d1", "p1"}))
    assert [meters.SPECTRUM.encode() in data for data in sent] == [True]  # p1: with its meter
    sent.clear()
    found.switch_picture("spectrum", frozenset({"b1"}))
    assert sorted(b"/n_free" in data for data in sent) == [False, True]
    found._hear((meters.SPECTRUM_REPLY, [5, 0, *[1.0] * meters.BANDS]), 0.0)  # d1's last one
    found._hear((meters.SPECTRUM_REPLY, [5, 1, *[1.0] * meters.BANDS]), 0.0)
    assert list(found.take_pictures("spectrum")) == ["b1"]

    class Player:
        id = "d1"

    found._meter_for = lambda name: sent.append(name)
    sent.clear()
    found._add_tap({}, Player)  # neither levels nor its spectrum: no tap
    assert sent == []


def test_a_scope_sends_a_wave_as_high_as_it_goes():
    wave = [0.0, 0.1, 0.2, -0.05] * (meters.POINTS // 4)
    reply = [5, 3, *wave]
    number, values = meters.wave_of(meters.SCOPE_REPLY, reply)
    assert number == 3 and values[:4] == [0, 50, 100, -25] and len(values) == meters.POINTS
    assert set(meters.wave_of(meters.SCOPE_REPLY, [5, 3, *[0.0001] * meters.POINTS])[1]) == {0}
    assert meters.wave_of(meters.SCOPE_REPLY, [5, 3, 0.1]) is None

    found = meters.Meters({}, None)
    found.names, found._switched = {3: "b1"}, lambda: None
    found.switch_picture("scope", frozenset({"b1"}))
    found._hear((meters.SCOPE_REPLY, reply), 0.0)
    assert found.take_pictures("scope") == {"b1": values} and not found.take_pictures("spectrum")


def test_the_master_says_how_alike_left_and_right_are():
    def phase(*values):
        return meters.phase_of(meters.PHASE_REPLY, [5, -1, *values])

    assert phase(0.1, 0.1, 0.1) == 1 and phase(-0.1, 0.1, 0.1) == -1
    assert phase(0.0, 0.1, 0.0) == 0  # one side only
    assert abs(phase(-1e-9, 0.1, 1e-17)) < 0.01  # … the other almost silent
    assert phase(0.0, 0.0, 0.0) is None
    found = meters.Meters({}, None)
    found.levels = {"@master": [0.5, 0.25], "b1": [0.1, 0.1]}
    found._hear((meters.PHASE_REPLY, [5, -1, 0.05, 0.1, 0.1]), 0.0)
    assert found.take() == {"@master": [0.5, 0.25, 0.5], "b1": [0.1, 0.1]}


def test_a_sum_adds_its_players_up(tmp_path):
    from jamcoder_agent.oscmsg import parse

    found, _server, clock, _sent = make(tmp_path)
    out = []
    found._send = lambda data: out.append(parse(data))
    found._ready = True
    found.switch_picture("scope", frozenset({"d1+d2"}))
    assert found._tapped == {"d1+d2", "d1", "d2"} and "d1+d2" not in found.made
    assert found._meter_for("d1") is not None  # one plays: it is made
    group = meters.FIRST_SUM + found.ids["d1+d2"]
    made = [args for address, args in out if address == "/s_new" and args[3] == group]
    assert [a[0] for a in made] == [meters.TAP, meters.METER, meters.SCOPE]
    assert "d2" not in found.buses  # perhaps there is no such player
    found._meter_for("d2")  # … it comes in, once
    found._make_sums()
    taps = [args for address, args in out if address == "/s_new" and args[0] == meters.TAP]
    bus = found.buses["d1+d2"]
    assert [a[4:] for a in taps] == [
        ["bus", found.buses["d1"], "out", bus],
        ["bus", found.buses["d2"], "out", bus],
    ]
    assert [a[2] for a in [*taps, *made[1:]]] == [0, 0, 1, 1]  # taps at the head, then these
    out.clear()
    found.switch_picture("level", frozenset({"d1+d2"}))
    found.switch_picture("scope", frozenset())  # its meter stays, for the level
    assert out[-1][0] == "/n_free" and out[-1][1] == [meters.FIRST_SCOPE + found.ids["d1+d2"]]
    assert "d1+d2" in found.made and found.enabled
    clock.playing = [SimpleNamespace(id="d2")]
    found._free_stopped()
    assert found.made == {"d1+d2", "d2"}  # the other one plays
    clock.playing = []
    found._free_stopped()
    assert ("/n_free", [group]) in out and not found.made
    found._meter_for("d2")
    out.clear()
    found._levels = True
    found.switch_picture("level", frozenset())
    assert ("/n_free", [group]) in out and found.made == {"d2"}


def test_sums_nobody_wants_give_their_bus_back(tmp_path):
    found, server, _clock, _sent = make(tmp_path)
    found._send = lambda data: None
    found._ready = True
    found._meter_for("d1")
    before = server.max_busses
    for n in range(40):  # the group's line, edited again and again
        found.switch_picture("level", frozenset({f"d1+x{n}"}))
    assert server.max_busses == before - 2 and len(found.ids) == 2
    assert found.names[found.ids["d1+x39"]] == "d1+x39"
    # Renardo keeps half of its buses, whoever asks
    found.switch_picture("level", frozenset(f"d1+y{n}" for n in range(900)))
    assert server.max_busses >= 512


def test_forgotten_nodes_go_before_new_ones_come(tmp_path):
    from jamcoder_agent.oscmsg import parse

    found, _server, _clock, _sent = make(tmp_path)
    del found._send_meter
    out = []
    found._send = lambda data: out.append(parse(data))
    found._ready = True
    found.switch_picture("level", frozenset({"d1+d2"}))
    found._meter_for("d1")
    found._forget()  # no values for a while, the server may still be the same
    out.clear()
    found._ready = True
    found._meter_for("d1")
    assert out[1] == ("/n_free", [meters.GROUP]) and out[3][0] == "/g_new"
    assert [a[0] for k, a in out if k == "/s_new"].count(meters.TAP) == 1


def test_old_peaks_are_gone_when_the_meters_come_on():
    found = meters.Meters({}, None)
    found._switched = lambda: None
    found.levels = {"d1": [1.0, 0.5]}  # kept while only a picture was wanted
    found.switch(True)
    assert found.take() == {}
    found.levels = {"d1": [0.2, 0.1]}
    found.switch(True)
    assert found.take() == {"d1": [0.2, 0.1]}


def test_no_number_in_the_sound_is_silence():
    for bad in (float("nan"), float("inf")):
        wave = [5, 3, 0.5, *[bad] * (meters.POINTS - 1)]
        assert meters.wave_of(meters.SCOPE_REPLY, wave) == (3, [0] * meters.POINTS)
        bands = [5, 3, bad, *[1.0] * (meters.BANDS - 1)]
        assert meters.spectrum_of(meters.SPECTRUM_REPLY, bands)[1][:2] == [0, 100]
        assert meters.phase_of(meters.PHASE_REPLY, [5, -1, bad, bad, bad]) is None
