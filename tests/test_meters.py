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
    assert out[-1][0] == "/s_new" and out[-1][1][:4] == [
        meters.METER,
        meters.MASTER_METER,
        1,
        meters.MASTER_GROUP,
    ]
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
    assert [o[0] for o in out] == ["/g_new", "/s_new", "/n_set", "/s_new"]
    assert found._meter_for("d1") == 1022
    found.switch(False)  # the group was made: freed, nothing never made
    freed = [o[1][0] for o in out if o[0] == "/n_free"]
    assert freed == [meters.MASTER_METER, meters.GROUP]


def test_a_fader_has_6_db_above_as_written():
    from jamcoder_agent.protocol import FADER_UNITY, fader_unit

    assert fader_gain(FADER_UNITY) == 1.0 and abs(fader_gain(1.0) - 10 ** (6 / 20)) < 1e-9
    assert fader_gain(0) == 0 and fader_gain(0.5) < 1
    for unit in (0.0, 0.1, 0.25, 0.5, 0.8, 0.95, 1.0):
        assert abs(fader_unit(fader_gain(unit)) - unit) < 1e-9
