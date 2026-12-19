"""RenardoRuntime against a stand-in for renardo_lib (the real one: `pytest -m renardo`)."""

import sys
import time
import types

import pytest

from jamcoder_agent.protocol import fader_gain


class Player:
    def __init__(self, name):
        self.__dict__["id"] = name
        self.__dict__["attr"] = {"amplify": [1]}

    def __setattr__(self, name, value):
        self.attr[name] = [value]  # like Renardo: a new pattern object each time


class Clock:
    meter = (4, 4)
    latency = 0.25

    def __init__(self):
        self.items, self.queue = [], []

    def now(self):
        return 1.0

    def next_bar(self):
        return 4.0

    def schedule(self, obj, beat=None):
        if obj not in self.items:
            self.items.append(obj)
        self.queue.append(obj)

    def future(self, dur, obj):
        self.schedule(obj, self.now() + dur)

    def clear(self):
        raise RuntimeError("a broken player")


@pytest.fixture
def runtime(monkeypatch):
    freed = []

    class FoxDotCode:
        namespace = {
            "Clock": Clock(),
            "Player": Player,
            "Server": types.SimpleNamespace(freeAllNodes=lambda: freed.append(1)),
        }

    main_lib = types.ModuleType("renardo_lib.Code.main_lib")
    main_lib.FoxDotCode, main_lib.clean = FoxDotCode, lambda code: code
    for name in ("renardo_lib", "renardo_lib.Code"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "renardo_lib.Code.main_lib", main_lib)
    from jamcoder_agent.runtime import RenardoRuntime

    runtime = RenardoRuntime()
    runtime.freed = freed
    return runtime


def test_scheduled_functions_leave_the_clocks_list_again(runtime):
    clock = runtime.namespace["Clock"]
    ran = []
    for n in range(3):
        runtime.schedule_next_bar(lambda n=n: ran.append((n, clock.now_flag)))
    assert len(clock.items) == 3
    for fn in clock.queue:
        fn()
    assert ran == [(0, True), (1, True), (2, True)] and clock.items == []
    assert clock.now_flag is False


def test_a_mute_outlasts_a_stop_and_a_new_amplify(runtime):
    p1 = runtime.namespace["p1"] = Player("p1")
    runtime.player_action("p1", "mute")
    assert runtime._is_muted("p1", p1) and p1.attr["amplify"] == [0]
    runtime.player_action("p1", "mute")
    assert not runtime._is_muted("p1", p1) and p1.attr["amplify"] != [0]

    runtime.player_action("p1", "mute")
    assert runtime.muted_names() == ["p1"]  # it does not play: its M stays lit
    p1.amplify = 0.7  # what a stop and a new start do (Player.reset), or a strip
    assert runtime._is_muted("p1", p1) and p1.attr["amplify"] == [0]  # still muted
    runtime.player_action("p1", "mute")  # unmuted: what came in meanwhile
    assert p1.attr["amplify"] != [0] and runtime.muted_names() == []

    for _ in range(2):  # as a saved mix says it: set, not switched
        runtime.player_action("p1", "mute_on")
        assert runtime.muted_names() == ["p1"]
    for _ in range(2):
        runtime.player_action("p1", "mute_off")
        assert runtime.muted_names() == []


def test_panic_frees_the_nodes_even_if_the_clock_fails(runtime):
    with pytest.raises(RuntimeError):
        runtime.panic()
    assert runtime.freed == [1]


def test_recording_goes_to_the_sound_server(runtime, tmp_path):
    calls = []

    class Server:
        def record(self, path):
            calls.append(("record", path))

        def stopRecording(self):  # noqa: N802  (Renardo's name)
            calls.append(("stop",))

    runtime.namespace["Server"] = Server()
    path = tmp_path / "rec" / "take.wav"
    started = runtime.record(str(path))
    assert started["recording"] and started["time"] > 0 and path.parent.is_dir()
    assert not runtime.record("")["recording"]
    assert calls == [("record", str(path)), ("stop",)]


def test_a_group_column_whose_line_has_not_run_gets_its_players(runtime):
    from test_apc_mini import Var

    from jamcoder_agent import controllers
    from jamcoder_agent.controllers import apc_mini, jcmix

    controllers.show(None)
    d1, d2 = Player("d1"), Player("d2")
    runtime.namespace.update(d1=d1, d2=d2)
    apc = apc_mini.ApcMini(auto_start=False, var=Var, mix=jcmix.Mix(var=Var))
    try:
        members = {"drums": ["d1", "d2"]}  # `drums = Group(d1, d2)  # [strip]`, not run
        runtime.launcher(["drums"], [], "APC mini mk2", members)
        amp = apc.amps[0]
        apc.set_control("fader", 1, 1.0)
        assert d1.attr["amplify"] == [amp] and d2.attr["amplify"] == [amp]
        stand_in = apc.mix[0].player
        runtime.launcher(["drums"], [], "APC mini mk2", members)
        assert apc.mix[0].player is stand_in  # the same: not bound again every tick
        apc.set_control("fader", 1, 0.5)
        assert amp.value == fader_gain(0.5)
        drums = types.SimpleNamespace(players=[d1, d2])  # the line ran: the real group
        runtime.namespace["drums"] = drums
        runtime.launcher(["drums"], [], "APC mini mk2", members)
        assert apc.mix[0].player is drums
    finally:
        apc.close()
        controllers.show(None)


def test_learn_listens_on_every_device_and_names_them(runtime, monkeypatch):
    from test_apc_mini import Var

    from jamcoder_agent import controllers
    from jamcoder_agent.controllers import apc_mini, launch_grid, views

    class Keyboard:
        def learn(self, func):
            self.func = func

    keyboard = Keyboard()
    monkeypatch.setattr(controllers, "active_keyboard", lambda: keyboard)
    controllers.show(None)
    apc = apc_mini.ApcMini(auto_start=False, var=Var, mixer=False)
    monkeypatch.setattr(launch_grid.GridController, "free", property(lambda self: "the faders"))
    try:
        heard = []
        runtime.controller_learn(lambda *found: heard.append(found))
        keyboard.func("cc", 7, "kb.cc(7)")  # the keyboard answers first
        apc.set_control("fader", 2, 0.5)  # the APC listens no more: it plays
        assert heard == [("cc", 7, "kb.cc(7)")] and apc.levels[1] == 0.5
        assert keyboard.func is None

        runtime.name_devices()
        assert runtime.namespace["jckey"] is views.jckey and "kb" not in runtime.namespace
        assert type(runtime.namespace["jcmidi"]).__name__ == "Learned"
        runtime.namespace["jckey"] = "the set's own"
        runtime.name_devices()
        assert runtime.namespace["jckey"] == "the set's own"  # never over the set's names
        assert runtime.namespace["apf"] == "the faders"
    finally:
        apc.close()
        controllers.show(None)


def test_a_synth_says_its_supercollider_file(runtime, tmp_path):
    scd = tmp_path / "pads.scd"
    scd.write_text("SynthDef(\\pads, {}).add;")
    runtime.namespace["SynthDefs"] = {
        "pads": types.SimpleNamespace(defaults={"amp": 1}, filename=str(scd)),
        "gone": types.SimpleNamespace(defaults={}, filename=str(tmp_path / "gone.scd")),
        "made": types.SimpleNamespace(defaults={}),  # in Python: no file
    }
    found = {s["name"]: s.get("file") for s in runtime.synths()}
    assert found == {"gone": None, "made": None, "pads": str(scd)}


def test_an_effect_says_the_file_renardo_wrote_for_it(runtime, tmp_path):
    scd = tmp_path / "MoogFF.scd"
    scd.write_text("SynthDef.new(\\MoogFF, {}).add;")
    Player.get_attributes = staticmethod(lambda: ["dur"])
    Player.get_fxs = staticmethod(lambda: [])
    runtime.namespace["effect_manager"] = {
        "mpf": types.SimpleNamespace(defaults={"mpf": 0}, filename=str(scd)),
        "vib": types.SimpleNamespace(defaults={"vib": 0}),
    }
    try:
        found = runtime.attributes()
    finally:
        del Player.get_attributes, Player.get_fxs
    assert found["effect_files"] == {"mpf": str(scd)}
    assert set(found["effects"]) == {"mpf", "vib"}


def test_once_plays_the_next_event_and_then_stops(runtime):
    class Played:
        """Player.__call__'s first lines: stop when the stop point has come."""

        def __init__(self, start):
            self.event_index, self.stopping, self.stop_point, self.sent = start, False, 0, []

        def call(self, now, dur):
            if self.stopping and now >= self.stop_point:
                return False
            self.sent.append(now)
            self.event_index += dur
            return True

    once = runtime.namespace["once"]
    p1 = Played(16.0)
    assert once(p1) is p1  # once(p1 >> play("x")) gives the player back
    assert p1.call(16.002, 4) and not p1.call(20.0, 4)  # a little late still plays
    assert p1.sent == [16.002]
    short = Played(8.0)
    once(short)
    assert short.call(8.0, 1 / 4) and not short.call(8.25, 1 / 4)
    group = types.SimpleNamespace(players=[Played(4.0), Played(4.0)])
    once(group)
    assert all(p.stopping and p.stop_point > 4.0 for p in group.players)
    once(object())  # no player: said, not raised


def test_once_of_a_stopped_player_says_so_and_leaves_it(runtime, capsys):
    stopped = types.SimpleNamespace(isplaying=False, stopping=False, name="s1")
    assert runtime.namespace["once"](stopped) is stopped
    assert stopped.stopping is False  # its patterns are reset: nothing to play
    assert "s1 has stopped; run it with its line" in capsys.readouterr().out


def _once_now_setup(runtime, monkeypatch):
    """The runtime's clock with a server, and a player that sends one note
    per event through server.get_bundle, as Player.push_osc_to_server does."""
    clock = runtime.namespace["Clock"]
    block = types.SimpleNamespace(time=12.5)
    clock.current_block, clock.solo = block, "anyone"
    clock.server = types.SimpleNamespace(get_bundle=lambda synth, msg, timestamp: (synth, msg))
    nodes = iter(range(100, 200))
    monkeypatch.setattr(
        runtime, "_hook_decode", lambda bundle, synth: (1, next(nodes), 7), raising=False
    )
    released = []
    monkeypatch.setattr(runtime, "_release", lambda notes: released.append(list(notes)))

    class Played:
        metro, event_index, stopping, stop_point = clock, 12.0, False, 0

        def __init__(self):
            self.sent = []

        def set_queue_block(self, block):
            self.queue_block = block

        def get_event(self):
            self.event = {"dur": 1}

        def send(self, timestamp, verbose):
            self.sent.append((timestamp, verbose, self.queue_block))
            clock.server.get_bundle("play1", {}, timestamp=timestamp)

    return clock, block, Played, released


def test_once_now_sends_one_event_at_the_next_tick_and_the_grid_call_stops(runtime, monkeypatch):
    clock, block, Played, released = _once_now_setup(runtime, monkeypatch)
    p1 = Played()
    runtime.namespace["once"](p1, now=True)
    assert len(clock.queue) == 1 and not p1.sent
    clock.queue.pop()()  # the clock's next tick
    ((stamp, verbose, queued),) = p1.sent
    assert queued is block and not verbose  # solo is someone else
    assert 0 < stamp - time.time() <= 0.05  # a pad: not Clock.latency ahead
    assert p1.stopping and p1.stop_point <= p1.event_index  # its call at the bar stops it
    assert not clock.items  # taken off the clock's list again


def test_once_now_again_ends_what_the_player_still_sounds(runtime, monkeypatch):
    clock, block, Played, released = _once_now_setup(runtime, monkeypatch)
    s1, other = Played(), Played()
    once = runtime.namespace["once"]
    once(s1, now=True)
    clock.queue.pop()()
    once(other, now=True)
    clock.queue.pop()()
    once(s1, now=True)
    clock.queue.pop()()
    assert [note[:3] for note in released[-1]] == [(1, 100, 7)]  # s1's first, not other's
    once(s1, now=True, cut=False)
    clock.queue.pop()()
    assert len(released) == 3  # nothing more ended


def test_the_sample_list_counts_each_pack_from_0(runtime, monkeypatch):
    buffers = types.ModuleType("renardo_lib.SynthDefManagement.BufferManagement")
    buffers.DESCRIPTIONS = {"x": "Bass drum"}
    package = types.ModuleType("renardo_lib.SynthDefManagement")
    package.BufferManagement = buffers
    monkeypatch.setitem(sys.modules, "renardo_lib.SynthDefManagement", package)
    monkeypatch.setitem(sys.modules, "renardo_lib.SynthDefManagement.BufferManagement", buffers)
    runtime._bouncer = types.SimpleNamespace(
        files=lambda char: [(0, "/r/kick.wav"), (0, "/r/kick2.wav"), (1, "/own/hit.wav")]
    )
    monkeypatch.setattr(runtime, "_loop_folders", lambda: {})
    files = runtime.samples()["x"]["files"]
    assert [(f["pack"], f["index"], f["own"]) for f in files] == [
        (0, 0, False),
        (0, 1, False),
        (1, 0, True),
    ]


def test_a_synths_arguments_come_from_its_scd_file():
    from jamcoder_agent.runtime import scd_params

    code = "SynthDef.new(\\bass, {|amp=1, sus=1, freqs=[1, 2], cutoff=4000, input|\nvar x;"
    assert scd_params(code) == [
        ["amp", 1.0],
        ["sus", 1.0],
        ["freqs", None],
        ["cutoff", 4000.0],
        ["input", None],
    ]
    assert scd_params("no synth here") == []
    # no commas, as in Renardo's prophet.scd
    assert scd_params("SynthDef(\\p, {|bus = 0 freq=440 amp=1.0, x=#[1, 2] pan|") == [
        ["bus", 0.0],
        ["freq", 440.0],
        ["amp", 1.0],
        ["x", None],
        ["pan", None],
    ]


def test_player_values_say_what_a_var_or_a_pattern_is_now(runtime):
    class Var:  # a TimeVar: worked out at this beat
        def now(self):
            return 620.0

    class Playing(Player):
        def now(self, attr):
            return {"lpf": Var(), "room": (0.3, 0.6), "chop": "x"}[attr]

    p1 = Playing("p1")
    p1.__dict__["attr"].update({"lpf": [Var()], "room": [(0.3, 0.6)], "chop": ["x"]})
    runtime.namespace["p1"] = p1
    runtime.namespace["Player"] = Player
    values = runtime.player_values("p1", ["lpf", "room", "chop", "hpf"])
    assert values == {"lpf": 620.0, "room": 0.3, "chop": None, "hpf": None}


def test_an_earlier_preview_ends_where_the_next_is_heard(runtime, monkeypatch):
    """A loop played again in the sample editor: the last round fades out
    when the next one sounds (Clock.latency from now), not before."""
    from jamcoder_agent import runtime as module

    waits = []

    class Timer:
        def __init__(self, wait, func, args):
            waits.append(wait)
            self.daemon = False

        def start(self):
            pass

    monkeypatch.setattr(module.threading, "Timer", Timer)
    runtime._clock.server = types.SimpleNamespace(addr="127.0.0.1", port=57110)
    runtime._release_def_sent = True
    sent = []
    monkeypatch.setattr(runtime, "_send_server", lambda data, server: sent.append(data))
    runtime._preview_notes = [(1, 2, 3, time.time() - 1.0)]  # sounding for a second
    runtime._silence_previews(at=time.time() + 0.25)
    assert len(waits) == 1 and 0.2 < waits[0] <= 0.25 and sent == []
    runtime._preview_notes = [(1, 2, 3, time.time() - 1.0)]
    runtime._silence_previews()  # ■: at once
    assert len(sent) == 1


def test_the_arpeggiator_gets_settings_knobs_and_a_player(runtime, monkeypatch):
    from jamcoder_agent import controllers
    from jamcoder_agent.controllers.arpeggio import Arpeggiator

    arp = Arpeggiator(lambda *step: None, lambda: (0.0, 120.0), run=False)
    monkeypatch.setattr(controllers, "keyboard", lambda: types.SimpleNamespace(arp=arp))
    knob = types.SimpleNamespace(raw=0.0)
    runtime.namespace["knob"] = knob
    runtime.keyboard_arp({"pattern": "down", "rate": "1/8"}, {"gate": "knob"})
    assert arp.pattern == "down" and arp.rate == "1/8" and arp.controls["gate"] is knob
    assert arp.snapshot()["sources"] == {"gate": "knob"} and arp.gate == 0.05
    with pytest.raises(ValueError):
        runtime.keyboard_arp({}, {"rate": "Clock"})  # not a control
    runtime.keyboard_arp({}, {"gate": ""})
    assert arp.controls == {}
    runtime.namespace["a1"] = types.SimpleNamespace(event_index=16.0, isplaying=True)
    assert runtime.keyboard_arp({}, {}, "a1") == {"beat": 16.0}
    assert arp._until == 16.0
    assert runtime.keyboard_arp({}, {}, "nobody") == {}  # nothing took over: it stops


def test_the_looper_is_heard_through_its_effects_by_a_hidden_player():
    import types

    from jamcoder_agent.runtime import LIVE_PLAYER
    from jamcoder_agent.runtime import RenardoRuntime as Runtime

    played = []

    class Player:
        def __init__(self, name):
            self.name = name

        def __rshift__(self, sound):
            played.append(sound)
            clock.playing.append(self)

        def stop(self):
            clock.playing.remove(self)

    clock = types.SimpleNamespace(playing=[])
    audioin = lambda notes, **kw: ("audioin", notes, kw)  # noqa: E731
    host = types.SimpleNamespace(namespace={"Player": Player, "audioin": audioin}, _clock=clock)
    Runtime._live_monitor(host, True, 3, True, 0.5, "lpf=800, room=0.4")
    assert played[-1] == ("audioin", [0], {"dur": 4, "amp": 0.5, "channel": (3, 4),
                                          "pan": (-1, 1), "lpf": 800, "room": 0.4})  # fmt: skip
    assert host.namespace[LIVE_PLAYER].name.startswith("_")  # hidden from the players
    Runtime._live_monitor(host, False, 3, True, 0.5, "")
    assert clock.playing == []
    with pytest.raises(SyntaxError):
        Runtime._live_monitor(host, True, 1, False, 1.0, "lpf=800 room")


def test_midi_out_sends_each_channel_to_its_output():
    from jamcoder_agent.runtime import midi_out_code, midi_routes

    assert midi_routes() == ("", [])  # SuperCollider's own, as Renardo
    assert midi_routes("scarlett", amsynth=0, helm=[1, 2]) == (
        "scarlett",
        [(0, "amsynth"), (1, "helm"), (2, "helm")],
    )
    for wrong in [{"amsynth": 16}, {"amsynth": "0"}, {"a": 0, "b": [1, 0]}]:
        with pytest.raises(ValueError):
            midi_routes(**wrong)
    with pytest.raises(ValueError):
        midi_routes("a", "b")
    code = midi_out_code("scar\\lett", [(0, 'am"synth'), (1, "helm")])
    assert 'var routes = [[0, "amsynth"], [1, "helm"]];' in code  # nothing to break sclang
    assert 'var fallback = "scarlett";' in code and "OSCdef(\\jamcoderMidi" in code
    assert 'var fallback = "";' in midi_out_code() and "MIDIOut(0)" in code
    # a muted player (amplify 0) gets velocity -1 from Renardo: no note goes out
    assert "clip(0, 127)" in code and "if (vel > 0" in code
    assert "latency_(0)" in code  # MIDIOut's 0.2 s would put MIDI behind the synths
    assert "if (held[key].notNil) { out.noteOff" in code  # a held pitch ends before it sounds again


def test_midi_out_in_a_set_reaches_sclang(tmp_path, monkeypatch):
    import jamcoder_agent.runtime as runtime
    from jamcoder_agent.runtime import RenardoRuntime as Runtime

    loaded = []
    host = types.SimpleNamespace(
        namespace={"Server": types.SimpleNamespace(loadSynthDef=loaded.append)},
        _midi_routes=("", []),
    )
    host.apply_midi_out = lambda: Runtime.apply_midi_out(host)
    monkeypatch.setattr(runtime, "_cache", lambda: tmp_path)
    Runtime.midi_out(host, amsynth=0)
    assert host._midi_routes == ("", [(0, "amsynth")])
    assert loaded == [str(tmp_path / "jamcoder_midi_out.scd")]
    assert '[0, "amsynth"]' in (tmp_path / "jamcoder_midi_out.scd").read_text()
    Runtime.apply_midi_out(host)  # after a start: the same routing again
    assert len(loaded) == 2 and '[0, "amsynth"]' in (tmp_path / "jamcoder_midi_out.scd").read_text()


def test_players_that_played_before_stop_all_start_again(runtime):
    class Proxy:
        def __init__(self, synth):
            self.synth = synth

    class Played:
        def __init__(self, name):
            self.__dict__.update(id=name, isplaying=False, got=[])

        def __rshift__(self, other):
            self.__dict__["isplaying"] = True
            self.got.append(other.synth)
            clock.playing.append(self)
            return self

    class Clearing(Clock):
        playing: list = []

        def clear(self):
            for player in self.playing:
                player.__dict__["isplaying"] = False
            self.playing = []

    clock = runtime.namespace["Clock"] = Clearing()
    runtime.namespace["Player"] = Played
    runtime._hook_given()
    runtime._hook_given()  # once is enough: no second wrapper
    p1, p2, _p = Played("p1"), Played("p2"), Played("_preview")
    runtime.namespace.update(p1=p1, p2=p2)
    p1 >> Proxy("pluck")
    p1 >> Proxy("bass")  # the last one counts
    p2 >> Proxy("pads")
    _p >> Proxy("blip")  # a player of the IDE's own: never noted
    runtime.stop_all()
    runtime.stop_all()  # nothing plays: the list stays
    assert runtime.restart_players() == ["p1", "p2"]
    assert p1.got == ["pluck", "bass", "bass"] and p2.got == ["pads", "pads"]
    assert runtime.restart_players() == []  # they play: left alone


def test_notes_of_hidden_players_stay_hidden_but_the_beat_editors(runtime):
    class Sending(Player):
        def send(self, *args, **kwargs):
            return "sent"

    runtime.namespace["Player"] = Sending
    notes = []
    runtime.install_note_hook(notes.append)
    for name in ("d1", "_ide_preview", "_jcbeat"):
        player = Sending(name)
        player.__dict__.update(synthdef="play1", event_n=3)
        assert player.send() == "sent"
    assert [n["player"] for n in notes] == ["d1", "_jcbeat"] and notes[1]["n"] == 3
