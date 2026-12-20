"""Starting SuperCollider from JamCoder (backends/renardo/sclang.py)."""

import subprocess
import sys

from jamcoder.backends.renardo import sclang


def test_start_code_sets_the_device_then_starts_renardo_and_says_when_ready():
    code = sclang.start_code('Built-in "Output"')
    lines = code.splitlines()
    name = '"Built-in \\"Output\\""'
    # both, if it is an input too; else only the output (headphones on a Mac)
    assert lines[1] == (
        f"{{ if(ServerOptions.inDevices.includesEqual({name}))"
        f" {{ Server.default.options.device = {name} }}"
        f" {{ Server.default.options.outDevice = {name} }} }}"
        f".try {{ Server.default.options.device = {name} }};"
    )
    assert lines[2] == "Renardo.start;"
    assert sclang.READY in lines[3] and "doWhenBooted" in lines[3]
    assert "options.device" not in sclang.start_code("")


def test_start_code_with_an_input_of_its_own():
    lines = sclang.start_code("ASIO : Card", "MME : Mic").splitlines()
    assert lines[1:3] == [
        'Server.default.options.outDevice = "ASIO : Card";',
        'Server.default.options.inDevice = "MME : Mic";',
    ]
    only_in = sclang.start_code("", "Mic").splitlines()
    assert only_in[1] == 'Server.default.options.inDevice = "Mic";'
    assert "outDevice" not in "".join(only_in)
    same = sclang.start_code("Card", "Card")  # the same: as one device
    assert "options.inDevice =" not in same and "options.device =" in same


def test_the_device_list_is_read_from_sclangs_answer():
    text = """compiling class library...
jamcoder: out ASIO : Focusrite USB ASIO
jamcoder: out Windows WASAPI : Speakers (Realtek)
jamcoder: in ASIO : Focusrite USB ASIO
jamcoder: in Windows WASAPI : Microphone (Realtek)
jamcoder: devices end
"""
    devices = sclang.parse_devices(text)
    assert devices.outputs == ["ASIO : Focusrite USB ASIO", "Windows WASAPI : Speakers (Realtek)"]
    assert devices.names() == [*devices.outputs, "Windows WASAPI : Microphone (Realtek)"]
    assert devices.listed
    jack = sclang.parse_devices("jamcoder: no device list\njamcoder: devices end\n")
    assert jack == sclang.Devices([], [], listed=False)
    assert sclang.parse_devices("jamcoder: out Half\n") is None  # it did not get to its end


def test_list_devices_runs_sclang_with_the_question(tmp_path):
    fake = tmp_path / "sclang"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "code = open(sys.argv[1]).read()\n"
        "assert 'ServerOptions.outDevices' in code and '0.exit' in code\n"
        "print('jamcoder: out Speakers')\n"
        "print('jamcoder: devices end')\n"
    )
    fake.chmod(0o755)
    assert sclang.list_devices(str(fake)) == sclang.Devices(["Speakers"], [])
    assert sclang.list_devices(str(tmp_path / "missing")) is None


def test_find_sclang_from_the_settings_path_or_places(tmp_path, monkeypatch):
    exe = tmp_path / "sclang"
    exe.write_text("")
    assert sclang.find_sclang(f'"{exe}"') == str(exe)
    assert sclang.find_sclang(str(tmp_path / "nothing")) is None
    monkeypatch.setattr(sclang.shutil, "which", lambda name: None)
    monkeypatch.setattr(sclang, "places", lambda: [str(tmp_path / "no"), str(exe)])
    assert sclang.find_sclang() == str(exe)
    monkeypatch.setattr(sclang, "places", lambda: [])
    assert sclang.find_sclang() is None


def test_headless_linux_gets_qt_offscreen(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert sclang.build_env({})["QT_QPA_PLATFORM"] == "offscreen"
    assert "QT_QPA_PLATFORM" not in sclang.build_env({"DISPLAY": ":0"})


def test_known_problems_are_told_in_our_words():
    assert sclang.problem("ERROR: Class not defined.") == sclang.NO_CLASSES
    assert "57110" in sclang.problem("Exception in World_OpenUDP: bind: Address already in use")
    assert sclang.problem("compiling class library...") is None


def fake_sclang(tmp_path, script: str) -> subprocess.Popen:
    """A process that writes to the log as sclang would."""
    log = tmp_path / "sclang.log"
    log.write_text("")
    return subprocess.Popen([sys.executable, "-c", script.format(log=str(log))]), log


def test_wait_ready_reads_the_log_and_tells_problems_once(tmp_path):
    proc, log = fake_sclang(
        tmp_path,
        "import time\n"
        "f = open({log!r}, 'a')\n"
        "for line in ['compiling', 'ERROR: Class not defined.', 'Class not defined', "
        f"'{sclang.READY}']:\n"
        "    f.write(line + '\\n'); f.flush(); time.sleep(0.05)\n"
        "time.sleep(2)",
    )
    said = []
    try:
        assert sclang.wait_ready(log, proc, 5, lambda: False, said.append)
    finally:
        proc.kill()
    assert said == [f"sclang: {sclang.NO_CLASSES}"]


def test_no_sound_server_is_told_once_and_not_as_a_taken_device(tmp_path):
    proc, log = fake_sclang(
        tmp_path,
        "f = open({log!r}, 'a')\n"
        "f.write('jack server is not running or cannot be started\\n')\n"
        "f.write('could not initialize audio.\\n')\n"
        "f.write(\"Server 'localhost' exited with exit code 134.\\n\")\n",
    )
    said = []
    assert not sclang.wait_ready(log, proc, 5, lambda: False, said.append)
    assert said[0] == f"sclang: {sclang.NO_AUDIO}"
    assert len(said) == 2 and "ended during start" in said[1]


def test_two_sample_rates_on_a_mac_are_told_with_the_way_out(tmp_path):
    proc, log = fake_sclang(
        tmp_path,
        "f = open({log!r}, 'a')\n"
        "f.write('ERROR: Input sample rate is 16000, but output is 48000. Input device')\n"
        "f.write(' is in use - we will not try\\ncould not initialize audio.\\n')\n"
        "f.write(\"Server 'localhost' exited with exit code 0.\\n\")\n",
    )
    said = []
    assert not sclang.wait_ready(log, proc, 5, lambda: False, said.append)
    assert said[0] == f"sclang: {sclang.TWO_RATES}"
    assert len(said) == 2 and "ended during start" in said[1]


def test_sclang_gets_the_folder_with_pipewires_library(tmp_path):
    exe = tmp_path / "sclang"
    exe.write_text('#!/bin/sh\necho "path=$LD_LIBRARY_PATH"\n')
    exe.chmod(0o755)
    proc, log = sclang.launch(str(exe), tmp_path / "state", libraries="/pw/jack")
    proc.wait(5)
    assert "path=/pw/jack" in log.read_text()


def test_wait_ready_gives_up_when_sclang_ends(tmp_path):
    proc, log = fake_sclang(tmp_path, "import sys; sys.exit(3)")
    said = []
    assert not sclang.wait_ready(log, proc, 5, lambda: False, said.append)
    assert said == ["sclang: ended during start (code 3), see sclang.log"]


def test_running_is_remembered(tmp_path):
    sclang.Running(123, "/x/sclang.log").save(tmp_path)
    assert sclang.Running.load(tmp_path) == sclang.Running(123, "/x/sclang.log")
    sclang.Running.remove(tmp_path)
    assert sclang.Running.load(tmp_path) is None


def test_print_devices_says_what_supercollider_lists(monkeypatch):
    said = []
    monkeypatch.setattr(sclang, "find_sclang", lambda wanted="": "sclang")
    monkeypatch.setattr(sclang, "list_devices", lambda exe: sclang.Devices(["Speakers"], ["Mic"]))
    assert sclang.print_devices(said.append) == 0
    assert said == ["out  Speakers", "in   Mic"]
    monkeypatch.setattr(sclang, "list_devices", lambda exe: None)
    assert sclang.print_devices(said.append) == 1


def test_the_log_panel_leaves_out_the_agents_questions_and_the_loading():
    log = "\n".join([
        "Loading SynthDef from /x/tmp_code/sceffects/vibrato.scd",
        "FAILURE IN SERVER: /jamcoder_quiet Command not found",
        "*** ERROR: SynthDef buzz not found",
        "FAILURE IN SERVER /s_new SynthDef not found",
        "FAILURE IN SERVER: /jamcoder_loud Command not found",
        "*** ERROR: SynthDef played not found",  # a player's: news
        "FAILURE IN SERVER /s_new SynthDef not found",
        "late 0.000011742",
    ])  # fmt: skip
    shown = sclang.LogFilter()
    assert shown.lines(log).split("\n") == [
        "*** ERROR: SynthDef played not found",
        "FAILURE IN SERVER /s_new SynthDef not found",
        "late 0.000011742",
    ]
    # the closing marker lost: no more than a few lines stay out
    shown = sclang.LogFilter()
    lines = ["FAILURE IN SERVER: /jamcoder_quiet Command not found"] + [f"l{i}" for i in range(20)]
    assert shown.lines("\n".join(lines)).split("\n") == [f"l{i}" for i in range(8, 20)]


def test_the_agents_questions_carry_the_markers(monkeypatch):
    import socket

    from jamcoder_agent import synthcheck

    monkeypatch.setattr(synthcheck, "ANSWER_SECONDS", 0.05)

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server.settimeout(1)
    probe = synthcheck.Probe("127.0.0.1", server.getsockname()[1])
    try:
        probe.has("buzz")  # no answer: None, but the question went out
        data = server.recv(4096)
    finally:
        probe.close()
        server.close()
    assert data.startswith(b"#bundle")
    assert b"/jamcoder_quiet" in data and b"/s_new" in data and b"/jamcoder_loud" in data
    assert data.index(b"/jamcoder_quiet") < data.index(b"buzz") < data.index(b"/jamcoder_loud")


def test_the_log_panel_leaves_out_renardos_known_trouble_but_not_ones_own():
    conflict = [
        "ERROR: syntax error, unexpected BINOP, expecting end of file",
        "  in interpreted text",
        "  line 1 char 7:",
        "  <<<<<<< HEAD:renardo_lib/renardo_lib/osc/scsyndef/brass.scd",
        "  ^^^^^^^",
        "-----------------------------------",
        "ERROR: Command line parse failed",
    ]
    own = [
        "ERROR: syntax error, unexpected ';'",
        "  in interpreted text",
        "  line 11 char 52:",
        "-----------------------------------",
        "ERROR: Command line parse failed",
    ]
    deprecated = [
        "WARNING: Called from SynthDef:buildUgenGraph, method Meta_AudioIn:ar is deprecated"
        " and will be removed. Use Meta_SoundIn:ar instead.",
        "The definition of 'Meta_AudioIn:ar' is to be found here: '/usr/share/x.sc'",
    ]
    shown = sclang.LogFilter()
    text = "\n".join([*conflict, *deprecated, "ready", *own])
    assert shown.lines(text).split("\n") == ["ready", *own]
    # an error split over two reads of the file
    shown = sclang.LogFilter()
    assert shown.lines("\n".join(own[:2])) == ""
    assert shown.lines("\n".join(own[2:])).split("\n") == own
