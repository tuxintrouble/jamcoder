import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from jamcoder.backends.renardo import RenardoBackend, exec_result
from jamcoder.backends.renardo.launch import (
    Session,
    bootstrap_line,
    build_command,
    build_env,
    is_alive,
)

FAKE = [sys.executable, str(Path(__file__).with_name("fake_renardo.py")), "--pipe"]


class Inbox:
    """Collects what the backend posts; runs `call` events like the GUI would."""

    def __init__(self):
        self.items = []

    def post(self, name, payload):
        if name == "call":
            payload["fn"](payload["arg"])
        self.items.append((name, payload))

    def wait(self, match, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for item in self.items:
                if match(*item):
                    return item
            time.sleep(0.02)
        return None

    def wait_state(self, state, timeout=10.0):
        return self.wait(lambda n, p: n == "status" and p.get("state") == state, timeout)

    def log_text(self):
        return "\n".join(p["text"] for n, p in self.items if n == "log")


@pytest.fixture
def make(tmp_path):
    backends = []

    def factory(extra=(), startup="", **kwargs):
        inbox = Inbox()
        backend = RenardoBackend(
            inbox.post, command=FAKE + list(extra), state_dir=tmp_path, boot=False, **kwargs
        )
        backend.startup = startup
        backends.append(backend)
        backend.start()
        return backend, inbox

    yield factory
    for backend in backends:
        backend.stop()
        if backend.pid and is_alive(backend.pid):
            psutil.Process(backend.pid).kill()


def run(backend, code, **kwargs):
    done = []
    backend.execute(code, on_done=done.append, **kwargs)
    deadline = time.time() + 5
    while not done and time.time() < deadline:
        time.sleep(0.01)
    return done[0]


def test_start_execute_and_clean_stop(make, tmp_path):
    backend, inbox = make()
    assert inbox.wait_state("starting")
    assert inbox.wait_state("connected")
    assert backend.info["renardo_version"]
    assert inbox.wait(lambda n, p: n == "synths" and p["synths"][0]["name"] == "pluck")
    assert backend.synths()[0]["name"] == "pluck"
    assert Session.load(tmp_path).pid == backend.pid

    assert run(backend, "a = 1\n\nprint('hello', a, flush=True)").ok is True
    assert inbox.wait(lambda n, p: n == "log" and "hello 1" in p["text"])
    assert inbox.wait(lambda n, p: n == "log" and "fake renardo ready" in p["text"])

    error = run(backend, "x = 1\ny = nope", first_line=10)
    assert (error.ok, error.error_type, error.line) == (False, "NameError", 2)
    assert "y = nope" in error.traceback

    assert run(backend, "z = 2", quantize="bar").ok is True
    assert inbox.wait(lambda n, p: n == "clock" and p["bar"] >= 1)

    backend.stop_all()
    assert inbox.wait(lambda n, p: n == "log" and "clock cleared" in p["text"])
    backend.panic()
    assert inbox.wait(lambda n, p: n == "log" and "nodes freed" in p["text"])

    pid = backend.pid
    started = time.time()
    backend.stop()
    assert not is_alive(pid)
    assert time.time() - started < 2.5  # left through EOF, not through the kill timeout
    assert "Quitting" in (tmp_path / "renardo.log").read_text()
    assert Session.load(tmp_path) is None


def test_execute_without_connection_reports_error(make):
    backend, inbox = make(["--die"])
    assert inbox.wait_state("failed")
    assert "exited during start (code 3)" in inbox.log_text()
    result = run(backend, "a = 1")
    assert (result.ok, result.error_type) == (False, "Disconnected")


def test_timeout_when_agent_never_starts(make):
    backend, inbox = make(["--deaf"], connect_timeout=0.6)
    assert inbox.wait_state("failed")
    assert "agent not reachable" in inbox.log_text()
    assert not is_alive(backend.pid)  # not left behind


def test_missing_executable_keeps_ide_usable(tmp_path):
    inbox = Inbox()
    backend = RenardoBackend(inbox.post, command=["/nonexistent/renardo"], state_dir=tmp_path)
    backend.start()
    assert inbox.wait_state("failed")
    assert "cannot start" in inbox.log_text()
    backend.stop()


def test_keep_runtime_then_reattach(make, tmp_path):
    first, inbox = make()
    assert inbox.wait_state("connected")
    assert run(first, "kept = 41").ok is True
    pid = first.pid
    first.stop(keep_runtime=True)
    time.sleep(0.3)
    assert is_alive(pid)  # still playing
    assert Session.load(tmp_path).pid == pid

    second, inbox2 = make()
    assert inbox2.wait_state("connected")
    assert second.pid == pid
    assert "reattached" in inbox2.log_text()
    assert run(second, "assert kept == 41").ok is True
    second.stop()
    assert not is_alive(pid)


def test_startup_code_runs_once_per_renardo(make):
    first, inbox = make(startup="started = globals().get('started', 0) + 1\n")
    assert inbox.wait(lambda n, p: n == "log" and "startup code run" in p["text"])
    assert run(first, "assert started == 1").ok is True
    first.stop(keep_runtime=True)
    time.sleep(0.3)

    second, inbox2 = make(startup="started += 1")  # attaches: Renardo has it already
    assert inbox2.wait_state("connected")
    assert run(second, "assert started == 1").ok is True
    assert "startup code" not in inbox2.log_text()


def test_startup_code_error_is_reported_with_its_line(make):
    backend, inbox = make(startup="x = 1\nundefined_name")
    found = inbox.wait(lambda n, p: n == "log" and p["text"].startswith("renardo: startup code"))
    assert found and "(line 2)" in found[1]["text"] and "NameError" in found[1]["text"]
    assert run(backend, "assert x == 1").ok is True  # Renardo goes on


def test_reconnects_after_connection_drop(make):
    backend, inbox = make()
    assert inbox.wait_state("connected")
    backend._client._sock.shutdown(2)  # simulate a broken connection
    assert inbox.wait_state("disconnected")
    deadline = time.time() + 5
    while not backend.connected and time.time() < deadline:
        time.sleep(0.02)
    assert run(backend, "b = 2").ok is True


def test_renardo_exit_is_reported(make):
    backend, inbox = make()
    assert inbox.wait_state("connected")
    psutil.Process(backend.pid).kill()
    assert inbox.wait_state("stopped")
    assert "renardo: exited" in inbox.log_text()


def test_stale_session_is_ignored(make, tmp_path):
    Session(pid=2**22 - 3, port=1, token="x", log=str(tmp_path / "old.log")).save(tmp_path)
    backend, inbox = make()
    assert inbox.wait_state("connected")
    assert "reattached" not in inbox.log_text()


def test_session_file_is_private(tmp_path):
    Session(1, 2, "secret", "log").save(tmp_path)
    assert (tmp_path / "session.json").stat().st_mode & 0o077 == 0


def test_command_and_env():
    assert build_command("renardo") == ["renardo", "--pipe"]
    env = build_env(True, {"SC3_PLUGINS": "0", "HOME": "/h"})
    assert env["SC3_PLUGINS"] == "1" and env["PYTHONUNBUFFERED"] == "1" and env["HOME"] == "/h"
    assert "SC3_PLUGINS" not in build_env(False, {"SC3_PLUGINS": "1"})


def test_bootstrap_with_keepalive_fd():
    line = bootstrap_line(5, "t", Path("/s"), keepalive_fd=7)
    compile(line, "bootstrap", "exec")
    assert line.endswith("jamcoder_agent.start(port=5, token='t', keepalive_fd=7)")


def test_exec_result_from_reply():
    assert exec_result({"ok": True}).ok is True
    result = exec_result({"ok": False, "error": {"type": "X", "message": "m", "line": 3}})
    assert (result.error_type, result.message, result.line) == ("X", "m", 3)


CRASHING_IDE = """
import os, sys, time
sys.path[:0] = [{src!r}, {tests!r}]
from jamcoder.backends.renardo import RenardoBackend
from test_renardo_backend import FAKE, Inbox, run
inbox = Inbox()
backend = RenardoBackend(inbox.post, command=FAKE, state_dir={state!r}, boot=False)
backend.start()
assert inbox.wait_state("connected")
assert run(backend, "survivor = 7").ok
os._exit(1)  # no cleanup at all, like a crash
"""


def test_renardo_survives_ide_crash_and_new_ide_reattaches(make, tmp_path):
    tests = Path(__file__).parent
    script = CRASHING_IDE.format(
        src=str(tests.parent / "src"), tests=str(tests), state=str(tmp_path)
    )
    import subprocess

    assert subprocess.run([sys.executable, "-c", script], timeout=30).returncode == 1
    pid = Session.load(tmp_path).pid
    time.sleep(0.5)
    assert is_alive(pid)

    backend, inbox = make()
    assert inbox.wait_state("connected")
    assert backend.pid == pid
    # Output written after the crash still arrives: the log is a file, not a pipe.
    assert run(backend, "print('survivor', survivor, flush=True)").ok is True
    assert inbox.wait(lambda n, p: n == "log" and "survivor 7" in p["text"])
    backend.stop()
    assert not is_alive(pid)


def test_no_boot_when_sclang_is_already_running(monkeypatch, tmp_path):
    """Renardo's --boot crashes next to a running sclang, so the IDE leaves it out."""
    import importlib

    import jamcoder.backends.renardo as backend_module

    launch_module = importlib.import_module("jamcoder.backends.renardo.launch")

    class Process:
        def __init__(self, name):
            self.info = {"name": name}

    monkeypatch.setattr(launch_module.psutil, "process_iter", lambda attrs: [Process("bash")])
    assert launch_module.sclang_running() is False
    monkeypatch.setattr(
        launch_module.psutil, "process_iter", lambda attrs: [Process(None), Process("sclang")]
    )
    assert launch_module.sclang_running() is True

    commands = []

    def fake_launch(command, *args):
        commands.append(command)
        raise OSError("not started in this test")

    monkeypatch.setattr(backend_module, "launch", fake_launch)
    logs = []
    backend = backend_module.RenardoBackend(
        lambda name, payload: logs.append(payload.get("text")),
        executable="/x/renardo",
        boot=True,
        state_dir=tmp_path,
    )
    monkeypatch.setattr(backend_module, "sclang_running", lambda: True)
    assert backend._launch() is False
    monkeypatch.setattr(backend_module, "sclang_running", lambda: False)
    booted = []
    monkeypatch.setattr(backend, "_boot_sclang", lambda: booted.append(1) or True)
    assert backend._launch() is False  # JamCoder boots it, Renardo gets no --boot
    assert commands == [["/x/renardo", "--pipe"]] * 2
    assert booted == [1]
    assert "renardo: sclang is already running, not booting another one" in logs


def test_launch_command_and_sample_folders():
    from jamcoder.backends.renardo.launch import build_command, sample_path_code

    assert build_command("/home/x/.local/bin/renardo") == ["/home/x/.local/bin/renardo", "--pipe"]
    # a python: Renardo as its module
    assert build_command("/opt/venv/bin/python3") == [
        "/opt/venv/bin/python3",
        "-m",
        "renardo",
        "--pipe",
    ]
    starter = r"C:\Users\x\AppData\Local\Python\pythoncore-3.15-64\Scripts\renardo.exe"
    assert build_command(starter) == [starter, "--pipe"]
    assert sample_path_code([]) == ""
    code = sample_path_code(["/a/loops", ""])
    assert code == "[Samples.addAPath(_p) for _p in ['/a/loops'] if _p not in Samples._paths]"


def test_backend_takes_settings_and_the_command_line_wins():
    from jamcoder.backends.base import option_values
    from jamcoder.backends.renardo import RenardoBackend

    backend = RenardoBackend(lambda *a: None, forced={"boot": False})
    backend.configure(
        {
            "executable": "/opt/py",
            "boot": True,
            "sample_folders": "/a",
        }
    )
    assert backend.executable == "/opt/py"
    assert backend.boot is False and backend.sample_folders == ["/a"]  # --no-boot wins
    backend.configure({})
    assert backend.sample_folders == []
    backend.configure({"executable": ' "C:\\Py\\renardo.exe" '})  # Explorer's "Copy as path"
    assert backend.executable == "C:\\Py\\renardo.exe"
    values = option_values(backend.options(), {"sample_folders": [" /a ", ""], "x": 1})
    assert values["sample_folders"] == ["/a"] and "x" not in values
    assert "boot" not in values and "arguments" not in values  # JamCoder boots, always
    assert values["startup"] == ""
    backend.configure({"startup": "\n\nfrom x import y\nif y:\n    y()  \n\n"})
    assert backend.startup == "from x import y\nif y:\n    y()"


def test_second_ide_leaves_the_runtime_of_the_first_alone(make):
    first, inbox = make()
    assert inbox.wait_state("connected")
    second, inbox2 = make()
    assert inbox2.wait_state("failed")
    assert "another JamCoder has it" in inbox2.log_text()
    second.stop()  # quitting the second one ends nothing
    time.sleep(0.3)
    assert is_alive(first.pid) and run(first, "still = 1").ok is True
    assert not any(n == "status" and p["state"] == "disconnected" for n, p in inbox.items)


def test_restart_leaves_one_log_tail_and_keeps_the_old_log(make, tmp_path):
    import threading

    backend, inbox = make()
    assert inbox.wait_state("connected")
    assert run(backend, "print('first run', flush=True)").ok
    assert inbox.wait(lambda n, p: n == "log" and "first run" in p["text"])
    psutil.Process(backend.pid).kill()
    assert inbox.wait_state("stopped")
    del inbox.items[:]
    # its watching thread tidies up a moment after "stopped": until then restart()
    # says no, and the app tries again (restart_engine), so the test does too
    deadline = time.time() + 5
    while not backend.restart():
        assert time.time() < deadline, "restart() still refused after 5 s"
        time.sleep(0.05)
    assert inbox.wait_state("connected")
    assert run(backend, "print('second run', flush=True)").ok
    assert inbox.wait(lambda n, p: n == "log" and "second run" in p["text"])
    time.sleep(0.3)
    assert sum(t.name == "renardo-log" for t in threading.enumerate()) == 1
    seen = [p["text"] for n, p in inbox.items if n == "log" and "second run" in p["text"]]
    assert len(seen) == 1  # no second tail repeating the lines
    assert "first run" in (tmp_path / "renardo.log.1").read_text()


def test_renardo_that_never_answers_is_ended_before_a_new_one_starts(make, tmp_path, monkeypatch):
    import subprocess

    import jamcoder.backends.renardo as module

    monkeypatch.setattr(module, "ATTACH_SECONDS", 0.5)
    deaf = subprocess.Popen(  # alive, called renardo, but with no agent listening
        [sys.executable, "-c", "import time; time.sleep(60)", "renardo"], start_new_session=True
    )
    try:
        Session(pid=deaf.pid, port=1, token="x", log=str(tmp_path / "old.log")).save(tmp_path)
        backend, inbox = make()
        assert inbox.wait_state("connected")
        assert backend.pid != deaf.pid and "does not answer, ending it" in inbox.log_text()
        assert deaf.wait(timeout=5) is not None
    finally:
        deaf.kill()


def test_failed_requests_are_reported_but_not_over_and_over(make):
    backend, inbox = make()
    assert inbox.wait_state("connected")
    for _ in range(5):
        backend.set_value("no-such-slider", 0.5)
    assert inbox.wait(lambda n, p: n == "log" and "no-such-slider" in p["text"]) is not None
    time.sleep(0.3)
    assert sum("no-such-slider" in p["text"] for n, p in inbox.items if n == "log") == 1


def test_cut_log_keeps_the_text_and_the_writer_goes_on_at_the_start(tmp_path):
    from jamcoder.backends.renardo.launch import cut_log

    log = tmp_path / "renardo.log"
    with open(log, "ab") as writer:  # as Renardo's stdout after launch()
        writer.write(b"x" * 100)
        writer.flush()
        assert not cut_log(log, 1000)
        assert cut_log(log, 50)
        writer.write(b"after\n")
        writer.flush()
    assert (tmp_path / "renardo.log.1").read_bytes() == b"x" * 100
    assert log.read_bytes() == b"after\n"  # no gap of zero bytes
    assert not cut_log(tmp_path / "missing.log", 10)


def test_midi_roles_are_kept_by_port_name():
    from jamcoder.backends.renardo import RenardoBackend

    backend = RenardoBackend(lambda *a: None)
    roles = {"nanoKONTROL2 28:0": "Mixer + Player", "APC mini mk2 24:0": "Launcher", "x": ""}
    backend.configure({"midi_roles": roles})
    assert backend.midi_roles == {"nanokontrol2": "Mixer + Player", "apc mini mk2": "Launcher"}


def test_audio_devices_come_from_supercollider_when_asked(tmp_path, monkeypatch):
    import jamcoder.backends.renardo as backend_module
    from jamcoder.backends.renardo import sclang

    monkeypatch.setattr(backend_module, "jack", lambda: False)
    backend = RenardoBackend(
        lambda name, payload: None, executable="/x/renardo", state_dir=tmp_path
    )
    options = {o.key: o for o in backend.options()}
    assert options["audio_device"].kind == "pick" and options["audio_device"].choices == ()
    assert options["audio_input"].page == "audio"
    asked = []
    found = sclang.Devices(["ASIO : Card", "MME : Speakers"], ["ASIO : Card", "MME : Mic"])
    monkeypatch.setattr(sclang, "find_sclang", lambda wanted="": "sclang.exe")
    monkeypatch.setattr(sclang, "list_devices", lambda exe: asked.append(exe) or found)
    backend.look_for_choices()
    backend._devices_thread.join(5)
    options = {o.key: o for o in backend.options()}
    assert asked == ["sclang.exe"]
    assert options["audio_device"].choices == ("ASIO : Card", "MME : Speakers")
    assert options["audio_input"].choices == ("ASIO : Card", "MME : Mic")
    backend.configure({"audio_device": " ASIO : Card ", "audio_input": "MME : Mic"})
    assert (backend.audio_device, backend.audio_input) == ("ASIO : Card", "MME : Mic")


def test_on_linux_jack_has_the_devices_and_nothing_is_asked(tmp_path, monkeypatch):
    import jamcoder.backends.renardo as backend_module
    from jamcoder.backends.renardo import sclang

    monkeypatch.setattr(backend_module, "jack", lambda: True)
    monkeypatch.setattr(sclang, "list_devices", lambda exe: pytest.fail("asked"))
    backend = RenardoBackend(
        lambda name, payload: None, executable="/x/renardo", state_dir=tmp_path
    )
    backend.look_for_choices()
    assert backend.audio_devices == sclang.Devices([], [], listed=False)
    keys = {o.key for o in backend.options()}
    assert "audio_device" not in keys and "audio_input" not in keys  # JACK connects it
    backend.configure({"audio_device": "an old card"})
    assert backend.audio_device == ""


def test_cue_settings_go_to_the_agent_and_to_pipewire(tmp_path, monkeypatch):
    import jamcoder.backends.renardo as backend_module
    from jamcoder import jack_ports
    from jamcoder.backends.renardo import cue_out, cue_volume

    assert (cue_out("5/6"), cue_out("x"), cue_volume("70%"), cue_volume("?")) == (4, 2, 0.7, 1.0)
    pair = jack_ports.Pair("alsa_output.usb-Card", "playback_FL", "playback_FR")
    monkeypatch.setattr(backend_module, "jack", lambda: True)
    monkeypatch.setattr(jack_ports, "list_pairs", lambda: [pair])
    linked = []
    monkeypatch.setattr(
        jack_ports, "connect", lambda out, label, what="cue": linked.append((out, label)) or "ok"
    )
    backend = RenardoBackend(
        lambda name, payload: None, executable="/x/renardo", state_dir=tmp_path
    )
    options = {o.key: o for o in backend.options()}
    assert options["cue_device"].choices == ("usb-Card FL/FR",)
    assert backend.capabilities.cue
    sent = []
    monkeypatch.setattr(type(backend._client), "connected", property(lambda self: True))
    monkeypatch.setattr(backend._client, "request", lambda kind, *a, **kw: sent.append((kind, kw)))
    backend.configure({"cue_channels": "5/6", "cue_volume": "50%", "cue_device": "usb-Card FL/FR"})
    for thread in threading.enumerate():
        if thread.name == "cue-device":
            thread.join(5)
    assert ("cue_config", {"out": 4, "volume": 0.5}) in sent
    assert linked == [(4, "usb-Card FL/FR")]
    # the main output changes card while it plays, and back to the desktop's
    assert options["out_device"].choices == ("usb-Card FL/FR",)
    monkeypatch.setattr(backend._stop, "wait", lambda seconds: False)
    for chosen in ("usb-Card FL/FR", ""):
        linked.clear()
        backend.configure({"out_device": chosen})
        for thread in threading.enumerate():
            if thread.name == "main-device":
                thread.join(5)
        assert linked == [(0, chosen)] * 2  # twice: SuperCollider may connect itself after us
    backend.cue(["d1"], None)
    backend.cue_stop()
    assert sent[-2:] == [("cue", {"players": ["d1"], "on": None}), ("cue_stop", {})]
