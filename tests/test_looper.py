"""The agent's looper (live looping) without Renardo: a clock, scsynth and
Renardo's buffer list stand in."""

import time
import wave
from types import SimpleNamespace

import pytest

from jamcoder_agent import bounce, looper, synthcheck
from jamcoder_agent.oscmsg import parse

BPM = 600.0  # a beat is 0.1 s: a take of one bar lasts 0.4 s


def test_names_and_beats(tmp_path):
    assert looper.take_name(tmp_path) == "take1.wav"
    for name in ("take2.wav", "take10.flac", "other.wav", "takes3.wav"):
        (tmp_path / name).touch()
    assert looper.take_name(tmp_path) == "take11.wav"
    assert looper.take_name(tmp_path / "none") == "take1.wav"
    # with the count-in: the bar after the next bar line clicks, then the take
    assert looper.start_beat(13.0, 4.0) == 20.0  # bar 16 clicks, the take from 20
    assert looper.start_beat(15.9, 4.0) == 24.0  # too close to 16: that bar clicks
    # without: the bar line before the press (half a beat before a one: that one)
    assert looper.start_beat(13.0, 4.0, click=False) == 12.0
    assert looper.start_beat(15.4, 4.0, click=False) == 12.0
    assert looper.start_beat(15.6, 4.0, click=False) == 16.0
    root = tmp_path / "pack"
    assert looper.sample_name(root / "rec" / "take3.wav", root) == "rec/take3"
    assert looper.sample_name(tmp_path / "x.wav", root) == str(tmp_path / "x.wav")
    looper.placeholder(root / "rec" / "take3.wav", 2, 48000.0)
    with wave.open(str(root / "rec" / "take3.wav")) as made:
        assert (made.getnchannels(), made.getnframes(), made.getframerate()) == (2, 0, 48000)


class Scsynth:
    sent: list = []

    def __init__(self, host, port):
        pass

    def send(self, data):
        self.sent.append(data)

    def sample_rate(self):
        return 1000.0

    def synced(self, wait=2.0):
        return True

    def ask(self, data, wanted, wait):
        self.sent.append(data)
        return ["/done", "/b_write", 5]

    def close(self):
        pass


@pytest.fixture
def made(tmp_path, monkeypatch):
    Scsynth.sent = []
    monkeypatch.setattr(bounce, "Server", Scsynth)
    monkeypatch.setattr(synthcheck, "Probe", lambda *args: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(looper.Looper, "_defs_ready", lambda self, probe: True)

    def register(samples, path, buf, channels):
        samples._fn_to_buf[str(path)] = SimpleNamespace(bufnum=buf, channels=channels)

    monkeypatch.setattr(looper.Looper, "_register", staticmethod(register))
    t0 = time.time()
    clock = SimpleNamespace(
        next_bar=lambda: (int(clock.now() // 4) + 1) * 4.0,
        server=SimpleNamespace(addr="127.0.0.1", port=57110),
        bar_length=lambda: 4.0,
        get_bpm=lambda: BPM,
        latency=0.0,
        now=lambda: (time.time() - t0) * BPM / 60.0,
        osc_message_time=time.time,
        beat_dur=lambda beats: beats * 60.0 / BPM,
    )
    numbers = iter(range(5, 100))
    samples = SimpleNamespace(_buffers={}, _fn_to_buf={}, _getNextBufnum=lambda: next(numbers))
    told = []
    found = looper.Looper(
        {"Clock": clock, "Samples": samples},
        lambda name, **fields: told.append((name, fields)),
        lambda text, level="normal": None,
        tmp_path / "cache",
        root=tmp_path / "pack",
        input=lambda channel, stereo: 100,  # the input's bus
    )
    return found, samples, told


def wait_for(found, seconds=5.0):
    deadline = time.monotonic() + seconds
    while found.take is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert found.take is None


def test_a_take_plays_from_its_buffer_before_the_file_is_written(made, tmp_path):
    found, samples, told = made
    answer = found.start(bars=1, channel=2, click=False)
    assert answer["sample"] == "rec/take1" and answer["beats"] == 4.0
    with pytest.raises(RuntimeError, match="one at a time"):
        found.start(bars=1)
    wait_for(found)
    assert [fields["state"] for _, fields in told] == ["armed", "recording", "last_bar", "done"]
    assert {name for name, _ in told} == {"loop_record"}
    armed = told[0][1]
    assert armed["start"] % 4 == 0 and armed["end"] == armed["start"] + 4
    path = tmp_path / "pack" / "rec" / "take1.wav"
    assert path.is_file()  # Renardo finds a file, and the buffer under its name
    assert samples._fn_to_buf[str(path)].bufnum == 5
    messages = [parse(m) or ("#bundle", []) for m in Scsynth.sent]
    assert ("/b_alloc", [5, 400, 1]) in messages  # 4 beats at 600 bpm, 1000 frames a second
    assert messages[-1][0] == "/b_write"
    record = Scsynth.sent[1]  # timed: a bundle, after the input, from its bus
    assert record.startswith(b"#bundle") and looper.MONO.encode() in record
    address, args = parse(record[20:])
    assert (address, args[:8]) == ("/s_new", [looper.MONO, looper.RECORD_NODE, 3,
                                              looper.INPUT_NODE, "in", 100, "buf", 5])  # fmt: skip
    # begun at the bar before rec: recording at once, from where that is in the take
    assert args[8] == "offset" and 0 <= args[9] < 400
    assert looper.take_name(path.parent) == "take2.wav"


def test_a_cancelled_take_leaves_nothing(made, tmp_path):
    found, samples, told = made
    found.start(bars=2)  # the count-in: it waits a bar
    deadline = time.monotonic() + 2
    while not told and time.monotonic() < deadline:
        time.sleep(0.01)
    assert found.cancel() is True
    wait_for(found)
    assert [fields["state"] for _, fields in told] == ["armed", "cancelled"]
    assert samples._fn_to_buf == {} and samples._buffers[5] is None
    assert not (tmp_path / "pack" / "rec" / "take1.wav").exists()
    assert ("/n_free", [looper.RECORD_NODE]) in [parse(m) for m in Scsynth.sent]
    assert found.cancel() is False  # nothing to cancel


def test_bad_takes_are_refused(made):
    found, _, _ = made
    with pytest.raises(ValueError, match="bars"):
        found.start(bars=looper.MAX_BARS + 1)
    with pytest.raises(ValueError, match="channel 1"):
        found.start(channel=0)


def test_a_free_take_ends_on_the_bar_nearest_its_stop(made, tmp_path):
    found, samples, told = made
    answer = found.start(bars=0, click=False)
    assert answer["beats"] == looper.FREE_BARS * 4
    deadline = time.monotonic() + 3
    while not any(f["state"] == "recording" for _, f in told) and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.5)  # into its second bar or so
    assert found.stop() is True
    stopped, start = found.take["stopped"], told[0][1]["start"]
    wait_for(found)
    states = [fields["state"] for _, fields in told]
    assert states == ["armed", "recording", "last_bar", "done"]
    last = told[2][1]
    assert last["end"] == max(round((stopped - start) / 4) * 4, 4) + start  # whole bars
    beats = last["end"] - last["start"]
    assert last["beats"] == beats and last["bar"] == 4.0
    path = tmp_path / "pack" / "rec" / "take1.wav"
    assert samples._fn_to_buf[str(path)].bufnum == 6  # a second buffer: exactly its length
    messages = [parse(m) for m in Scsynth.sent if not m.startswith(b"#bundle")]
    frames = round(beats * 60 / BPM * 1000)
    assert ("/b_alloc", [6, frames, 1]) in messages
    copy = next(args for address, args in messages if address == "/b_gen")
    assert copy[:5] == [6, "copy", 0, 5, 0] and 0 < copy[5] <= frames
    assert ("/b_free", [5]) in messages and ("/b_free", [6]) not in messages
    assert ("/b_write", 6) in [(a, args[0]) for a, args in messages]


def test_a_take_stopped_early_is_shorter(made, tmp_path):
    found, samples, told = made
    found.start(bars=8, click=False)
    deadline = time.monotonic() + 3
    while not any(f["state"] == "recording" for _, f in told) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert found.stop() is True
    wait_for(found)
    assert [f["state"] for _, f in told] == ["armed", "recording", "last_bar", "done"]
    assert told[2][1]["beats"] < 32
    assert samples._fn_to_buf[str(tmp_path / "pack" / "rec" / "take1.wav")].bufnum == 6


def parts(data):
    """The messages of an OSC bundle."""
    import struct

    out, at = [], 16
    while at < len(data):
        (size,) = struct.unpack(">i", data[at : at + 4])
        out.append(parse(data[at + 4 : at + 4 + size]))
        at += 4 + size
    return out


def test_the_ring_runs_with_the_input_and_goes_with_it(made):
    found, samples, told = made
    found.ring_on(1, False)
    deadline = time.monotonic() + 2
    while not found._ring and time.monotonic() < deadline:
        time.sleep(0.01)
    ring = found._ring
    assert ring == {"buf": 5, "frames": round(looper.RING_SECONDS * 1000), "rate": 1000.0}
    messages = [parse(m) for m in Scsynth.sent]
    assert ("/b_alloc", [5, ring["frames"], 2]) in messages
    assert ("/s_new", [looper.RING, looper.RING_NODE, 3, looper.INPUT_NODE, "in", 100,
                       "ring", 5, "phase", looper.RING_PHASE_BUS]) in messages  # fmt: skip
    found.ring_on(1, False)  # one ring only
    assert sum(1 for m in Scsynth.sent if looper.RING.encode() in m) == 1
    found.ring_off()
    assert found._ring is None and ("/n_free", [looper.RING_NODE]) in [
        parse(m) for m in Scsynth.sent
    ]
    assert samples._buffers[5] is not None  # its buffer: a little later


def test_a_take_without_count_in_has_its_start_from_the_ring(made):
    found, samples, told = made
    found._ring = {"buf": 50, "frames": 12000, "rate": 1000.0}
    time.sleep(0.25)  # into the bar: something to take from the ring
    found.start(bars=1, click=False)
    wait_for(found)
    bundle = next(m for m in Scsynth.sent if m.startswith(b"#bundle"))
    (_, record), (address, grab) = parts(bundle)
    skipped = record[9]
    assert address == "/s_new" and grab[:4] == [looper.GRAB_MONO, looper.GRAB_NODE, 3,
                                                looper.RING_NODE]  # fmt: skip
    assert grab[4:] == ["ring", 50, "phase", looper.RING_PHASE_BUS, "buf", 5,
                        "frames", skipped, "offset", 0]  # fmt: skip
    assert skipped > 0
