"""MidiOut end to end: Renardo (pipe, no scsynth) -> sclang with JamCoder's
handler -> ALSA's Midi Through, read back with mido from Renardo's venv.

Opt-in like the other Renardo tests (``pytest -m renardo``). Skipped without
sclang, Midi Through or mido, and while anything holds sclang's port 57120:
a running Renardo would get the notes and send them to a real device.
"""

import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
from test_agent_server import Client

from jamcoder.backends.renardo import bootstrap_line, find_renardo, free_port
from jamcoder_agent.runtime import midi_out_code

pytestmark = pytest.mark.renardo

RENARDO_PYTHON = Path.home() / ".local/share/pipx/venvs/renardo/bin/python"
LISTEN = """
import json, time, mido
name = next(n for n in mido.get_input_names() if n.startswith("Midi Through"))
with mido.open_input(name) as port:
    print("ready", flush=True)
    for msg in port:
        if msg.type in ("note_on", "note_off"):
            on = msg.type == "note_on" and msg.velocity > 0
            print(json.dumps([time.time(), on, msg.note, msg.velocity, msg.channel]), flush=True)
"""


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _lines(proc, into: list, parse=lambda x: x):
    def read():
        into.extend(parse(line.rstrip()) for line in proc.stdout)

    threading.Thread(target=read, daemon=True).start()


@pytest.fixture(scope="module")
def midi(tmp_path_factory):
    if shutil.which("sclang") is None or find_renardo() is None or not RENARDO_PYTHON.exists():
        pytest.skip("needs sclang and Renardo")
    if not _port_free(57120):
        pytest.skip("a sclang runs on 57120: the notes would go to its device")
    check = subprocess.run([RENARDO_PYTHON, "-c", "import mido; print(mido.get_input_names())"],
                           capture_output=True, text=True)  # fmt: skip
    if check.returncode or "Midi Through" not in check.stdout:
        pytest.skip("needs mido in Renardo's venv and ALSA's Midi Through")
    folder = tmp_path_factory.mktemp("midi")
    scd = folder / "handler.scd"
    scd.write_text(midi_out_code("Midi Through:Midi Through Port-0 14:0"))
    procs, said, heard = [], [], []
    sc = subprocess.Popen(["sclang", "-u", "57120", str(scd)], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True,
                          env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})  # fmt: skip
    procs.append(sc)
    _lines(sc, said)
    listen = subprocess.Popen([RENARDO_PYTHON, "-c", LISTEN], stdout=subprocess.PIPE, text=True)
    procs.append(listen)
    port, token = free_port(), secrets.token_hex(8)
    ren = subprocess.Popen([find_renardo(), "--pipe"], stdin=subprocess.PIPE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, text=True,
                           env={**os.environ, "JAMCODER_NO_SYNTHCHECK": "1"})  # fmt: skip
    procs.append(ren)
    try:
        assert listen.stdout.readline().strip() == "ready"
        _lines(listen, heard, json.loads)
        deadline = time.time() + 30
        while time.time() < deadline and not any("JamCoder MIDI out" in x for x in said):
            time.sleep(0.2)
        assert any("Midi Through" in x for x in said if "JamCoder MIDI out" in x), said[-5:]
        ren.stdin.write(bootstrap_line(port, token) + "\n\n")
        ren.stdin.flush()
        client = None
        deadline = time.time() + 40
        while client is None and time.time() < deadline:
            try:
                client = Client(port, token=token)
            except OSError:
                time.sleep(0.2)
        assert client is not None, "agent did not come up"
        client.request("exec", code="Clock.bpm = 120")
        yield client, heard, folder / "clock.json"
        client.close()
    finally:
        ren.stdin.close()
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


def play(midi, code: str, seconds: float = 3.0):
    """The notes heard while `code` plays, and Renardo's beat at a time."""
    client, heard, clock = midi
    heard.clear()
    assert client.request("exec", code=code)["ok"]
    time.sleep(seconds)
    client.request("exec", code=f"import json; open({str(clock)!r}, 'w').write(json.dumps("
                   "[Clock.bpm_start_time, Clock.bpm_start_beat, float(Clock.bpm)]))")  # fmt: skip
    client.request("stop_all")
    time.sleep(0.7)  # the last note's end
    start, start_beat, bpm = json.loads(clock.read_text())
    return list(heard), lambda t: (t - start) * bpm / 60 + start_beat


def test_notes_are_on_renardos_beat_with_velocity_channel_and_length(midi):
    heard, beat = play(
        midi, "m1 >> MidiOut([0, 2, 4, 7], dur=1/2, sus=1/4, amp=[1, 0.5, 0.25, 0.8], channel=3)"
    )
    ons = [h for h in heard if h[1]]
    assert len(ons) >= 4
    for t, _on, _note, _vel, channel in ons:
        off_grid = (beat(t) * 2 - round(beat(t) * 2)) / 2 * 0.5  # seconds from the nearest 1/2 beat
        assert abs(off_grid) < 0.015, off_grid  # not MIDIOut's own 0.2 s late
        assert channel == 3
    assert sorted({(n, v) for _t, _on, n, v, _c in ons}) == [
        (60, 127),
        (64, 63),
        (67, 31),
        (72, 101),
    ]
    for t, _on, note, _v, _c in ons[:-1]:
        end = next(h[0] for h in heard if not h[1] and h[2] == note and h[0] > t)
        assert abs(end - t - 0.125) < 0.015  # sus 1/4 of a beat at 120 bpm


def test_a_held_pitch_ends_before_it_sounds_again(midi):
    heard, _ = play(midi, "m2 >> MidiOut([(0, 4)], dur=1/2, channel=0)", 4)
    for note in (60, 67):  # degrees 0 and 4 of the major scale
        seq = [h[1] for h in heard if h[2] == note]
        assert seq[:6] == [True, False] * 3, seq  # never two ons in a row, never an end too many
        assert seq.count(True) == seq.count(False)


def test_a_muted_player_and_amp_0_send_nothing(midi):
    heard, _ = play(midi, "m1 >> MidiOut([0, 2], dur=1/2, amp=0)", 1.5)
    assert heard == []
    heard, _ = play(midi, "m1 >> MidiOut([0, 2], dur=1/2); m1.amplify = 0", 1.5)
    assert heard == []
