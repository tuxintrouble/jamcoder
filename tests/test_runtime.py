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
