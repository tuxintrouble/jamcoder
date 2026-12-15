"""The keyboard in a real Renardo (pipe, no scsynth), played from two
virtual MIDI ports (ALSA, made with mido in Renardo's venv): both play, fx
reach the notes, a take keeps its beats, the arpeggiator keeps the grid.

Opt-in like the other Renardo tests (``pytest -m renardo``); skipped
without Renardo, mido or ALSA's virtual ports, and while a SuperCollider
runs on 57110 (the notes would sound in it).
"""

import os
import secrets
import subprocess
import time
from pathlib import Path

import pytest
from test_agent_server import Client

from jamcoder import recording
from jamcoder.backends.renardo import bootstrap_line, find_renardo, free_port
from jamcoder_agent import osc
from jamcoder_agent.controllers.roles import port_key

pytestmark = pytest.mark.renardo

RENARDO_PYTHON = Path.home() / ".local/share/pipx/venvs/renardo/bin/python"
SENDER = """
import sys, time, mido
ports = {k: mido.open_output(f"JC Test Keys {k}", virtual=True) for k in "AB"}
print("ready", flush=True)
for line in sys.stdin:
    t, port, kind, note = line.split()
    while time.time() < float(t):
        time.sleep(0.0005)
    kind, velocity = ("note_on", 100) if kind == "on" else ("note_off", 0)
    ports[port].send(mido.Message(kind, note=int(note), velocity=velocity))
"""


@pytest.fixture(scope="module")
def keys():
    if find_renardo() is None or not RENARDO_PYTHON.exists():
        pytest.skip("needs Renardo")
    if osc.query_status("127.0.0.1", 57110) is not None:
        pytest.skip("a SuperCollider runs on 57110: the notes would sound in it")
    sender = subprocess.Popen(
        [RENARDO_PYTHON, "-c", SENDER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if sender.stdout.readline().strip() != "ready":
        sender.kill()
        pytest.skip("no virtual MIDI ports (mido with rtmidi, ALSA)")
    port, token = free_port(), secrets.token_hex(8)
    ren = subprocess.Popen([find_renardo(), "--pipe"], stdin=subprocess.PIPE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, text=True,
                           env={**os.environ, "JAMCODER_NO_SYNTHCHECK": "1"})  # fmt: skip
    ren.stdin.write(bootstrap_line(port, token) + "\n\n")
    ren.stdin.flush()
    client = None
    try:
        deadline = time.time() + 40
        while client is None and time.time() < deadline:
            try:
                client = Client(port, token=token)
            except OSError:
                time.sleep(0.2)
        assert client is not None, "agent did not come up"
        names = [p for p in client.request("midi_ports")["ports"] if "JC Test Keys" in str(p)]
        assert len(names) == 2, names
        client.request("midi_roles", roles={port_key(n): "keyboard" for n in names})
        client.request("exec", code="Clock.bpm = 120")
        client.request("subscribe", events=["osc"])
        time.sleep(2.0)  # the keyboard opens its ports
        client.request("exec", code="jckey.synth(pluck)")

        def send(at: float, port: str, kind: str, note: int) -> None:
            sender.stdin.write(f"{at} {port} {kind} {note}\n")
            sender.stdin.flush()

        yield client, send
    finally:
        if client is not None:
            client.close()
        ren.stdin.close()
        for proc in (ren, sender):
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


def sent(client, seconds: float) -> list[tuple[float, str]]:
    """(time sent, line) of what went to scsynth in the next `seconds`."""
    out, end = [], time.time() + seconds
    while time.time() < end:
        event = client.wait(lambda m: m.get("event") == "osc", timeout=0.2)
        if event:
            for item in event["items"]:
                heard = item["t"] + (item.get("ahead") or 0)
                out += [(heard, line) for line in item["lines"]]
    return out


def notes(lines) -> list[tuple[float, int]]:
    return [
        (t, int(line.split("midinote ")[1].split()[0]))
        for t, line in lines
        if line.startswith("/s_new pluck") and "midinote" in line
    ]


def test_two_keyboards_play_and_fx_reach_the_notes(keys):
    client, send = keys
    sent(client, 0.3)
    now = time.time() + 0.2
    send(now, "A", "on", 60)
    send(now + 0.2, "A", "off", 60)
    send(now + 0.4, "B", "on", 64)
    send(now + 0.6, "B", "off", 64)
    assert [n for _t, n in notes(sent(client, 1.4))] == [60, 64]
    assert client.request("keyboard_fx", fx="lpf=800, room=0.4")["ok"]
    send(time.time() + 0.2, "A", "on", 62)
    send(time.time() + 0.4, "A", "off", 62)
    lines = [line for _t, line in sent(client, 1.0)]
    client.request("keyboard_fx", fx="")
    assert any(line.startswith("/s_new lowPassFilter") and "lpf 800" in line for line in lines)
    assert any(line.startswith("/s_new reverb") and "room 0.4" in line for line in lines)


def clock(client, folder: Path) -> tuple[float, float, float, float]:
    path = folder / "clock.txt"
    client.request("exec", code=f"open({str(path)!r}, 'w').write(repr((Clock.bpm_start_time, "
                   "Clock.bpm_start_beat, float(Clock.bpm), float(Clock.latency))))")  # fmt: skip
    return eval(path.read_text())  # noqa: S307 - our own numbers


def test_a_take_keeps_its_beats_and_becomes_code_on_any_grid(keys, tmp_path):
    client, send = keys
    reply = client.request("keyboard_record", action="start", click=False)
    start_time, start_beat, bpm, latency = clock(client, tmp_path)
    beat = 60 / bpm

    def at(b: float) -> float:  # when beat b is heard
        return start_time + (b - start_beat) * beat + latency

    first = float(reply["start"])
    for offset, note, held in [(0, 60, 0.4), (1.03, 62, 0.4), (1.97, 64, 0.2), (2.52, 67, 1.2)]:
        send(at(first + offset), "A", "on", note)
        send(at(first + offset + held), "A", "off", note)
    while time.time() < at(first + 4.3):  # stopped in the second bar
        time.sleep(0.05)
    take = client.request("keyboard_record", action="stop")
    played = [(n["beat"], n["note"]) for n in take["notes"]]
    assert [n for _b, n in played] == [60, 62, 64, 67]
    for (beat, _n), wanted in zip(played, (0, 1.03, 1.97, 2.52), strict=True):
        assert abs(beat - wanted) < 0.03, played  # as played, within a few ms
    take = recording.trim({k: take[k] for k in ("notes", "bars", "beats_per_bar")})
    assert take["bars"] == 1  # the bar after the last note is no rest
    code = recording.to_code(take, "k1", "pluck", 0.25)
    assert "[0, 1, 2, 4]" in code and "dur=[1, 1, 1/2, 3/2]" in code
    assert "dur=1," in recording.to_code(take, "k1", "pluck", 1.0)


def test_the_arpeggiator_keeps_the_grid(keys, tmp_path):
    client, send = keys
    client.request(
        "keyboard_arp", settings={"on": True, "pattern": "up", "rate": "1/8", "octaves": 1}
    )
    start_time, start_beat, bpm, _latency = clock(client, tmp_path)
    sent(client, 0.2)
    now = time.time() + 0.2
    for note in (60, 64, 67):  # the sender goes in order: first the chord
        send(now, "A", "on", note)
    for note in (60, 64, 67):
        send(now + 2.0, "A", "off", note)
    played = notes(sent(client, 2.8))
    client.request("keyboard_arp", settings={"on": False})
    assert [n for _t, n in played[:6]] == [60, 64, 67, 60, 64, 67], played
    for heard, _note in played[1:]:  # the first may come at once, as struck
        b = (heard - start_time) * bpm / 60 + start_beat
        assert abs(b * 2 - round(b * 2)) / 2 < 0.02, b  # on an eighth
