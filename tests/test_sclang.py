"""Starting SuperCollider from JamCoder (backends/renardo/sclang.py)."""

import subprocess
import sys

from jamcoder.backends.renardo import sclang


def test_start_code_sets_the_device_then_starts_renardo_and_says_when_ready():
    code = sclang.start_code('Built-in "Output"')
    lines = code.splitlines()
    assert lines[1] == 'Server.default.options.device = "Built-in \\"Output\\"";'
    assert lines[2] == "Renardo.start;"
    assert sclang.READY in lines[3] and "doWhenBooted" in lines[3]
    assert "options.device" not in sclang.start_code("")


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
