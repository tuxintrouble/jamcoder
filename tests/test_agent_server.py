import signal
import socket
import time

import pytest

from jamcoder.backends.renardo import free_port
from jamcoder_agent import executor
from jamcoder_agent import protocol as p
from jamcoder_agent.server import AgentServer, clock_fields


class FakeRuntime:
    """Stands in for renardo_lib: runs code in a plain dict namespace."""

    def __init__(self):
        self.namespace = {}
        self.now = 0.0
        self.scheduled = []
        self.calls = []
        self.controller_state = None
        self.states = []
        self.status = None
        self.note_sink = None
        self.osc_sink = None
        self.learn = None

    def install_note_hook(self, sink):
        self.note_sink = sink

    def install_osc_tap(self, sink):
        self.osc_sink = sink

    def player_states(self):
        return self.states

    def muted_names(self):
        return []

    def server_status(self):
        return self.status

    def player_action(self, name, action):
        if name != "d1":
            raise LookupError(name)
        self.calls.append(("action", name, action))

    def set_attr(self, name, attr, value):
        self.calls.append(("attr", name, attr, value))

    def player_values(self, name, attrs):
        return {attr: 0.5 for attr in attrs}

    def set_value(self, target, value):
        self.calls.append(("value", target, value))

    def controller_learn(self, func, device=None):
        self.learn = func

    def controllers(self):
        return {} if self.controller_state is None else {"": self.controller_state}

    def controller_control(self, kind, strip, value, device=None):
        self.calls.append(("control", kind, strip, value))

    def controller_button(self, button, pressed, device=None):
        if button == "nope":
            raise KeyError(button)
        self.calls.append(("button", button, pressed))

    def info(self):
        return {"renardo_version": "fake", "python": "3", "bpm": 120.0}

    def clock(self):
        return {"now": self.now, "bpm": 120.0, "beats_per_bar": 4, "latency": 0.25}

    def players(self):
        return [{"name": "d1", "synth": "play", "playing": True, "line_number": None, "attrs": {}}]

    def synths(self):
        return [{"name": "pluck", "args": {"amp": 1}}]

    def samples(self):
        return {"x": {"description": "Bass drum", "files": [{"index": 0, "name": "a.wav"}]}}

    def scales(self):
        return {"major": [0, 2, 4, 5, 7, 9, 11]}

    def play_sample(self, char, index, pack=0):
        self.calls.append(("sample", char, index))

    def play_synth(self, name, args):
        self.calls.append(("synth", name, args))

    def attributes(self):
        return {"attributes": ["dur", "amp"], "effects": {"lpf": {"lpf": 0, "lpr": 1}}}

    def check(self, code):
        return executor.check_code(code)

    def execute(self, code):
        return executor.run_code(code, self.namespace)

    def execute_in_clock(self, code, beat=None):
        self.calls.append("execute_in_clock")
        return executor.run_code(code, self.namespace)

    def arrange(self, on, skip=0.0):
        self.calls.append(f"arrange {on} {skip}")

    def latency(self):
        return 0.25

    def schedule_next_bar(self, fn):
        self.scheduled.append(fn)
        return 4.0

    def stop_all(self):
        self.calls.append("stop_all")
        self.scheduled.clear()

    def panic(self):
        self.calls.append("panic")
        self.scheduled.clear()


class Client:
    def __init__(self, port, token="secret", events=()):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.buf = p.LineBuffer()
        self.inbox = []
        self.next_id = 1
        self.hello = self.request("hello", token=token)
        if self.hello is not None:
            self.request("subscribe", events=list(events))

    def send(self, type_, **fields):
        msg_id, self.next_id = self.next_id, self.next_id + 1
        self.sock.sendall(p.encode(p.request(msg_id, type_, **fields)))
        return msg_id

    def wait(self, match, timeout=2.0):
        deadline = time.time() + timeout
        while True:
            for i, message in enumerate(self.inbox):
                if match(message):
                    return self.inbox.pop(i)
            remaining = deadline - time.time()
            if remaining <= 0:
                return None
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(65536)
            except (TimeoutError, OSError):
                return None
            if not data:
                return None
            self.inbox += self.buf.feed(data)

    def result(self, msg_id, timeout=2.0):
        return self.wait(lambda m: m.get("id") == msg_id, timeout)

    def request(self, type_, **fields):
        return self.result(self.send(type_, **fields))

    def close(self):
        self.sock.close()


@pytest.fixture
def agent():
    runtime = FakeRuntime()
    server = AgentServer("127.0.0.1", free_port(), "secret", runtime=runtime)
    server.start()
    yield server
    server.stop()


def test_hello_requires_token(agent):
    assert Client(agent.port, token="wrong").hello is None
    hello = Client(agent.port).hello
    assert hello["ok"] is True
    assert hello["protocol_version"] == p.PROTOCOL_VERSION
    assert hello["renardo_version"] == "fake" and hello["bpm"] == 120.0
    from jamcoder_agent import stamp

    assert hello["code"] == stamp.LOADED and len(hello["code"]) == 12


def test_exec_ok_keeps_blank_lines(agent):
    client = Client(agent.port)
    assert client.request("exec", code="a = 1\n\nb = a + 1")["ok"] is True
    assert agent.runtime.namespace["b"] == 2


def test_exec_error_has_line_and_traceback(agent):
    reply = Client(agent.port).request("exec", code="x = 1\ny = nope")
    assert reply["ok"] is False
    assert reply["error"]["type"] == "NameError"
    assert reply["error"]["line"] == 2
    assert "nope" in reply["error"]["traceback"]


def test_slow_exec_does_not_block_other_requests(agent):
    client = Client(agent.port)
    slow = client.send("exec", code="import time; time.sleep(0.5)")
    assert client.request("stop_all")["ok"] is True
    assert agent.runtime.calls == ["stop_all"]
    assert client.result(slow)["ok"] is True


def test_exec_at_bar_runs_when_clock_calls_it(agent):
    client = Client(agent.port)
    msg_id = client.send("exec", code="z = 5", quantize="bar")
    assert client.result(msg_id, timeout=0.2) is None  # not yet
    assert "z" not in agent.runtime.namespace
    agent.runtime.scheduled.pop()()
    assert client.result(msg_id)["ok"] is True
    assert agent.runtime.namespace["z"] == 5


def test_exec_at_bar_reports_syntax_error_immediately(agent):
    reply = Client(agent.port).request("exec", code="def (:", quantize="bar")
    assert reply["error"]["type"] == "SyntaxError"
    assert agent.runtime.scheduled == []


def test_stop_all_cancels_scheduled_exec(agent):
    client = Client(agent.port)
    msg_id = client.send("exec", code="z = 5", quantize="bar")
    assert client.request("stop_all")["ok"] is True
    assert client.result(msg_id)["error"]["type"] == "Cancelled"


def test_one_block_waiting_for_the_bar_can_be_cancelled(agent):
    client = Client(agent.port)
    msg_id = client.send("exec", code="z = 5", quantize="bar")
    other = client.send("exec", code="y = 1", quantize="bar")
    assert client.request("cancel_exec", exec=msg_id)["cancelled"] is True
    assert client.result(msg_id)["error"]["type"] == "Cancelled"
    for run in agent.runtime.scheduled:  # the bar comes: only the other runs
        run()
    assert client.result(other)["ok"] is True
    assert "z" not in agent.runtime.namespace and agent.runtime.namespace["y"] == 1
    assert client.request("cancel_exec", exec=other)["cancelled"] is False  # too late


def test_panic_and_players(agent):
    client = Client(agent.port)
    assert client.request("panic")["ok"] is True
    assert agent.runtime.calls == ["panic"]
    assert client.request("players")["players"][0]["name"] == "d1"
    assert client.request("list_synths")["synths"][0]["name"] == "pluck"
    reply = client.request("list_attributes")
    assert (reply["attributes"], reply["effects"]) == (
        ["dur", "amp"],
        {"lpf": {"lpf": 0, "lpr": 1}},
    )


def test_unknown_request_and_runtime_failure_are_answered(agent):
    client = Client(agent.port)
    client.sock.sendall(p.encode({"id": 99, "type": "bogus"}))
    assert client.result(99)["error"]["type"] == "UnknownRequest"
    agent.runtime.players = lambda: 1 / 0
    assert client.request("players")["error"]["type"] == "ZeroDivisionError"


def test_clock_event_once_per_beat(agent):
    agent.runtime.now = 5.2  # bar 2, second beat
    client = Client(agent.port, events=["clock"])
    event = client.wait(lambda m: m.get("event") == "clock")
    assert (event["bar"], event["beat"], event["beats_per_bar"]) == (2, 1, 4)
    assert event["latency"] == 0.25
    assert client.wait(lambda m: m.get("event") == "clock", timeout=0.2) is None
    agent.runtime.now = 6.0
    assert client.wait(lambda m: m.get("event") == "clock")["beat"] == 2


def test_no_events_without_subscription(agent):
    client = Client(agent.port, events=[])
    assert client.wait(lambda m: m.get("type") == "event", timeout=0.3) is None


def test_log_goes_to_ide_when_connected(agent, capsys):
    agent.log("before")
    assert "[caw-agent] before" in capsys.readouterr().out
    client = Client(agent.port, events=["log"])
    agent.log("hi", level="verbose")
    event = client.wait(lambda m: m.get("event") == "log")
    assert (event["text"], event["level"]) == ("hi", "verbose")
    assert capsys.readouterr().out == ""


def test_new_connection_replaces_old_one(agent):
    first = Client(agent.port)
    second = Client(agent.port)
    assert second.request("players")["ok"] is True
    assert first.request("players") is None  # closed by the agent
    second.close()
    time.sleep(0.1)
    assert Client(agent.port).hello["ok"] is True  # reconnect after a drop


def test_controller_event_only_on_change_and_again_for_a_new_connection(agent):
    is_controller = lambda m: m.get("event") == "controller"  # noqa: E731
    client = Client(agent.port, events=["controller"])
    assert client.wait(is_controller, timeout=0.3) is None  # no controller yet
    agent.runtime.controller_state = {"mode": "mixer", "bank": 1}
    event = client.wait(is_controller)
    assert (event["present"], event["mode"], event["bank"]) == (True, "mixer", 1)
    assert client.wait(is_controller, timeout=0.3) is None  # unchanged
    agent.runtime.controller_state = {"mode": "param", "bank": 1}
    assert client.wait(is_controller)["mode"] == "param"

    second = Client(agent.port, events=["controller"])
    assert second.wait(is_controller)["mode"] == "param"
    agent.runtime.controller_state = None
    assert second.wait(is_controller)["present"] is False


def test_controller_input(agent):
    client = Client(agent.port)
    assert client.request("controller_control", kind="fader", strip=3, value=0.5)["ok"] is True
    assert client.request("controller_button", button="s1", pressed=True)["ok"] is True
    assert agent.runtime.calls == [("control", "fader", 3, 0.5), ("button", "s1", True)]
    assert client.request("controller_button", button="nope")["error"]["type"] == "KeyError"
    assert client.request("controller_control", kind="knob")["error"]["type"] == "TypeError"


def test_notes_are_bundled_and_only_sent_when_subscribed(agent):
    is_notes = lambda m: m.get("event") == "notes"  # noqa: E731
    quiet = Client(agent.port)  # the default leaves notes out
    agent.runtime.note_sink({"player": "d1", "synth": "play", "n": 0})
    assert quiet.wait(is_notes, timeout=0.2) is None
    client = Client(agent.port, events=["notes"])
    for n in range(3):
        agent.runtime.note_sink({"player": "d1", "synth": "play", "n": n})
    event = client.wait(is_notes)
    assert [i["n"] for i in event["items"]] == [0, 1, 2] and event["latency"] == 0.25
    assert client.wait(is_notes, timeout=0.2) is None


class Message:
    def __init__(self, address, *values):
        self.address, self._values = address, list(values)

    def values(self):
        return self._values


class Bundle(Message):
    def __init__(self, timetag, *messages):
        super().__init__("", *messages)
        self.timetag = timetag


def test_osc_is_text_and_only_sent_when_subscribed(agent, monkeypatch):
    monkeypatch.setattr("jamcoder_agent.server.OSC_MAX", 2)
    is_osc = lambda m: m.get("event") == "osc"  # noqa: E731
    quiet = Client(agent.port)  # the default leaves osc out
    agent.runtime.osc_sink(Message("/n_free", 1001))
    assert quiet.wait(is_osc, timeout=0.3) is None
    client = Client(agent.port, events=["osc"])
    import time

    note = Bundle(
        time.time() + 0.25,
        Message("/g_new", 1001, 1, 1),
        Message("/s_new", "pluck", 1001, 0.1234567),
    )
    agent.runtime.osc_sink(note)
    agent.runtime.osc_sink(Message("/n_free", 1001))
    agent.runtime.osc_sink(Message("/n_free", 1002))  # one too many: counted
    event = client.wait(is_osc)
    first, second = event["items"]
    assert first["lines"] == ["/g_new 1001 1 1", "/s_new pluck 1001 0.1235"]
    assert 0.2 < first["ahead"] < 0.3 and second["ahead"] is None
    assert second["lines"] == ["/n_free 1001"] and event["dropped"] == 1


def test_players_and_server_events(agent, monkeypatch):
    monkeypatch.setattr("jamcoder_agent.server.SERVER_EVERY", 1)
    client = Client(agent.port, events=["players", "server"])
    first = client.wait(lambda m: m.get("event") == "players")
    assert first["players"] == []
    agent.runtime.states = [{"name": "d1", "synth": "play", "muted": False}]
    assert client.wait(lambda m: m.get("event") == "players")["players"][0]["name"] == "d1"
    assert client.wait(lambda m: m.get("event") == "players", timeout=0.5) is None  # unchanged
    assert client.wait(lambda m: m.get("event") == "server", timeout=0.3) is None  # no scsynth
    agent.runtime.status = {"avg_cpu": 3.5, "peak_cpu": 7.0, "synths": 12, "ugens": 80}
    assert client.wait(lambda m: m.get("event") == "server")["synths"] == 12


def test_player_action_and_live_values(agent):
    client = Client(agent.port)
    assert client.request("player_action", player="d1", action="mute")["ok"] is True
    assert client.request("set_attr", player="d1", attr="lpf", value=300)["ok"] is True
    assert client.request("set_value", target="s1_1", value=0.5)["ok"] is True
    assert agent.runtime.calls == [
        ("action", "d1", "mute"),
        ("attr", "d1", "lpf", 300),
        ("value", "s1_1", 0.5),
    ]
    assert client.request("player_action", player="zz", action="stop")["error"]["type"] == (
        "LookupError"
    )
    assert client.request("set_attr", player="d1", attr="lpf", value="x")["error"]["type"] == (
        "ProtocolError"
    )


def test_controller_learn_answers_when_a_control_moves(agent):
    client = Client(agent.port)
    first = client.send("controller_learn")
    assert client.result(first, timeout=0.2) is None  # waiting
    second = client.send("controller_learn")  # asking again replaces the first
    assert client.result(first)["error"]["type"] == "Cancelled"
    assert client.result(second, timeout=0.2) is None
    agent.runtime.learn("knob", 11)
    reply = client.result(second)
    assert (reply["ok"], reply["kind"], reply["number"]) == (True, "knob", 11)
    third = client.send("controller_learn")
    assert client.request("controller_learn", cancel=True)["ok"] is True
    assert client.result(third)["error"]["type"] == "Cancelled" and agent.runtime.learn is None


def test_library_requests(agent):
    client = Client(agent.port)
    assert client.request("list_samples")["samples"]["x"]["description"] == "Bass drum"
    assert client.request("list_scales")["scales"]["major"][:3] == [0, 2, 4]
    assert client.request("play_sample", char="x", index=2)["ok"] is True
    assert client.request("play_synth", synth="pluck", args={"oct": 4})["ok"] is True
    assert client.request("play_synth", synth="pluck", args="nonsense")["ok"] is True
    assert agent.runtime.calls == [
        ("sample", "x", 2),
        ("synth", "pluck", {"oct": 4}),
        ("synth", "pluck", None),
    ]


def test_clock_fields():
    state = {"now": 0.0, "bpm": 140.0, "beats_per_bar": 3, "latency": 0.25}
    assert clock_fields(state) == {
        "bpm": 140.0,
        "beat": 0,
        "bar": 1,
        "beats_per_bar": 3,
        "latency": 0.25,
    }
    assert clock_fields({**state, "now": 7.9})["bar"] == 3


def test_slow_inspect_does_not_block_stop_all(agent):
    import threading

    gate = threading.Event()
    agent.runtime.inspect = lambda code, count: (gate.wait(3), {"kind": "x", "values": []})[1]
    client = Client(agent.port)
    slow = client.send("inspect", code="P[:10**8]")
    assert client.request("stop_all")["ok"] is True  # answered while inspect still waits
    gate.set()
    assert client.result(slow)["kind"] == "x"


def test_block_for_the_bar_runs_without_the_sync_wait(agent):
    client = Client(agent.port)
    msg_id = client.send("exec", code="x = 1", quantize="bar")
    deadline = time.time() + 2
    while not agent.runtime.scheduled and time.time() < deadline:
        time.sleep(0.01)
    agent.runtime.scheduled.pop()()
    assert client.result(msg_id)["ok"] is True
    assert "execute_in_clock" in agent.runtime.calls


def test_answer_that_cannot_be_encoded_still_answers(agent):
    client = Client(agent.port)
    agent.runtime.inspect = lambda code, count: {"kind": "\ud800", "values": []}
    reply = client.request("inspect", code="x")
    assert reply["ok"] is False and reply["error"]["type"] == "EncodeError"
    assert client.request("stop_all")["ok"] is True  # the connection lives on


def test_bad_line_is_answered_and_the_connection_stays(agent):
    client = Client(agent.port)
    client.sock.sendall(b"not json\n")
    assert client.result(0)["error"]["type"] == "ProtocolError"
    assert client.request("stop_all")["ok"] is True


def test_send_never_blocks_and_drops_events_first(agent):
    client = Client(agent.port)
    assert client.request("stop_all")["ok"] is True
    conn = agent._conn
    started = time.monotonic()
    for _ in range(5000):  # far more than a socket buffer takes while nobody reads
        agent.emit("log", level="normal", text="x" * 2000)
    agent.send(p.result_ok(4242))
    assert time.monotonic() - started < 1.0  # the caller was never held up
    assert agent._conn is conn
    assert client.result(4242, timeout=5)["ok"] is True  # results are never dropped


def test_clock_sleeps_until_just_before_the_beat():
    from jamcoder_agent.server import CLOCK_POLL_SECONDS, IDLE_POLL_SECONDS, clock_sleep

    assert clock_sleep({"now": 3.0, "bpm": 120.0}) == IDLE_POLL_SECONDS  # half a second to go
    assert clock_sleep({"now": 3.9, "bpm": 120.0}) == pytest.approx(0.03)
    assert clock_sleep({"now": 3.99, "bpm": 120.0}) == CLOCK_POLL_SECONDS
    assert clock_sleep({"now": 3.0, "bpm": None}) == CLOCK_POLL_SECONDS
    assert clock_sleep({}) == CLOCK_POLL_SECONDS


def test_an_event_per_controller_with_its_name(agent):
    is_controller = lambda m: m.get("event") == "controller"  # noqa: E731
    agent.runtime.controllers = lambda: dict(agent.runtime.devices)
    agent.runtime.devices = {"nanoKONTROL2": {"name": "nanoKONTROL2", "mode": "mixer"}}
    client = Client(agent.port, events=["controller"])
    assert client.wait(is_controller)["name"] == "nanoKONTROL2"
    agent.runtime.devices = {
        "nanoKONTROL2": {"name": "nanoKONTROL2", "mode": "mixer"},
        "APC mini mk2": {"name": "APC mini mk2", "kind": "grid"},
    }
    event = client.wait(is_controller)
    assert (event["name"], event["kind"]) == ("APC mini mk2", "grid")  # only what changed
    assert client.wait(is_controller, timeout=0.3) is None
    agent.runtime.devices = {"APC mini mk2": {"name": "APC mini mk2", "kind": "grid"}}
    gone = client.wait(is_controller)
    assert (gone["present"], gone["name"]) == (False, "nanoKONTROL2")


def test_player_values_for_the_knobs_that_follow(agent):
    client = Client(agent.port)
    answer = client.request("player_values", player="d1", attrs=["lpf", "room"])
    assert answer["ok"] is True and answer["values"] == {"lpf": 0.5, "room": 0.5}
    assert client.request("player_values", player="d1")["error"]["type"] == "ProtocolError"


def test_usr1_writes_every_threads_stack():
    """A hung Renardo: `kill -USR1` puts the stacks into its log."""
    import os
    import subprocess
    import sys

    code = (
        "import sys, time; sys.path.insert(0, 'src'); import jamcoder_agent as a;"
        " a._stacks_on_signal(); print('ready', flush=True); time.sleep(5)"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    assert proc.stdout.readline().strip() == "ready"
    os.kill(proc.pid, signal.SIGUSR1)
    time.sleep(0.2)
    proc.kill()
    _, err = proc.communicate()
    assert "most recent call first" in err


def test_shutdown_darkens_the_controllers_and_ends_in_any_case(monkeypatch):
    from jamcoder_agent import controllers

    asked = []

    def broken():
        asked.append(1)
        raise RuntimeError("no MIDI")

    monkeypatch.setattr(controllers, "lights_out", broken)
    server = AgentServer("127.0.0.1", 0, "secret", runtime=FakeRuntime())
    assert server.handle({"id": 1, "type": "shutdown"})["ok"] and asked
