"""RenardoRuntime against a stand-in for renardo_lib (the real one: `pytest -m renardo`)."""

import sys
import types

import pytest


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


def test_mute_is_over_when_the_player_got_a_new_amplify(runtime):
    p1 = runtime.namespace["p1"] = Player("p1")
    runtime.player_action("p1", "mute")
    assert runtime._is_muted("p1", p1) and p1.attr["amplify"] == [0]
    runtime.player_action("p1", "mute")
    assert not runtime._is_muted("p1", p1) and p1.attr["amplify"] != [0]

    runtime.player_action("p1", "mute")
    p1.amplify = 1  # what a stop and a new start do (Player.reset)
    assert not runtime._is_muted("p1", p1) and runtime._muted == {}
    runtime.player_action("p1", "mute")  # so one click mutes again
    assert p1.attr["amplify"] == [0]


def test_panic_frees_the_nodes_even_if_the_clock_fails(runtime):
    with pytest.raises(RuntimeError):
        runtime.panic()
    assert runtime.freed == [1]


def test_a_player_on_a_controller_channel_is_muted_there(runtime, monkeypatch):
    from jamcoder_agent import controllers

    p1 = runtime.namespace["p1"] = Player("p1")
    p2 = runtime.namespace["p2"] = Player("p2")
    channel = types.SimpleNamespace(player=p1, mute=types.SimpleNamespace(value=False))
    toggled = []

    class Nano:
        def channel_of(self, player):
            return channel if player is p1 else None

        def toggle_mute(self, ch):
            toggled.append(ch)
            ch.mute.value = not ch.mute.value

    monkeypatch.setattr(controllers, "active", lambda: Nano())
    runtime.player_action("p1", "mute")  # Ctrl+M: the channel's M, LED and panel along
    assert toggled == [channel] and channel.mute.value and p1.attr["amplify"] == [1]
    assert runtime._channel_muted(p1)
    channel.mute.value = False  # M on the device
    assert not runtime._channel_muted(p1)
    runtime.player_action("p2", "mute")  # not bound: muted through amplify as before
    assert runtime._is_muted("p2", p2) and toggled == [channel]
    monkeypatch.setattr(controllers, "active", lambda: 1 / 0)
    assert not runtime._channel_muted(p1)  # a broken controller hides nothing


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
    from jamcoder_agent.controllers import apc_mini

    controllers.show(None)
    d1, d2 = Player("d1"), Player("d2")
    runtime.namespace.update(d1=d1, d2=d2)
    apc = apc_mini.ApcMini(auto_start=False, var=Var)
    try:
        members = {"drums": ["d1", "d2"]}  # `drums = Group(d1, d2)  # [strip]`, not run
        runtime.launcher(["drums"], [], "APC mini mk2", members)
        amp = apc.amps[0]
        assert d1.attr["amplify"] == [amp] and d2.attr["amplify"] == [amp]
        stand_in = apc.mix[0].player
        runtime.launcher(["drums"], [], "APC mini mk2", members)
        assert apc.mix[0].player is stand_in  # the same: not bound again every tick
        apc.set_control("fader", 1, 0.5)
        assert amp.value == 0.5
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
    from jamcoder_agent.controllers import apc_mini, launch_grid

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

        runtime.namespace["kb"] = Player("kb")  # Renardo has a player for every two letters
        runtime.name_devices()
        assert runtime.namespace["kb"] is keyboard
        runtime.namespace["kb"] = "the set's own"
        runtime.name_devices()
        assert runtime.namespace["kb"] == "the set's own"  # never over the set's names
        playing = runtime.namespace["kb"] = Player("kb")
        runtime.namespace["Clock"].playing = [playing]
        runtime.name_devices()
        assert runtime.namespace["kb"] is playing  # a player that plays stays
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
