"""The MIDI monitor of the settings page (controllers/monitor.py), without mido."""

import types

from jamcoder_agent.controllers import monitor


def msg(kind, **fields):
    return types.SimpleNamespace(type=kind, channel=0, **fields)


def test_a_message_is_said_short():
    assert monitor.describe(msg("control_change", control=74, value=64)) == "cc 74 = 64"
    assert monitor.describe(msg("note_on", note=36, velocity=100)) == "note 36"
    assert monitor.describe(msg("note_on", note=36, velocity=0)) == "note 36 off"
    assert monitor.describe(msg("note_off", note=36, velocity=0)) == "note 36 off"
    ten = types.SimpleNamespace(type="note_on", channel=9, note=36, velocity=90)
    assert monitor.describe(ten) == "note 36 ch 10"  # the channel when it is not 1
    assert monitor.describe(msg("clock")) == ""  # nobody needs the clock


def test_an_input_reports_at_most_every_tenth_of_a_second(monkeypatch):
    sent = []
    now = [100.0]
    monkeypatch.setattr(monitor.time, "monotonic", lambda: now[0])
    watch = monitor.Monitor(lambda event, **fields: sent.append((event, fields)))
    name = "MiniLab3 MIDI 24:0"
    watch.heard(name, msg("control_change", control=1, value=10))
    watch.heard(name, msg("control_change", control=1, value=11))  # too soon: kept
    assert [f["text"] for _, f in sent] == ["cc 1 = 10"]
    assert sent[0][0] == "midi_heard" and sent[0][1]["port"] == "minilab3 midi"
    now[0] += 0.2
    watch._flush()  # the loop sends the last one
    assert sent[-1][1]["text"] == "cc 1 = 11"
    watch._flush()
    assert len(sent) == 2
