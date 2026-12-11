from types import SimpleNamespace

from jamcoder_agent import smooth_time


def clock(bpm=120):
    calls = []
    c = SimpleNamespace(
        bpm=bpm, nudge=0.0, hard_nudge=0.0, bpm_start_time=1000.0, bpm_start_beat=8.0,
        get_bpm=lambda: 120.0,
    )  # fmt: skip
    c._TempoClock__run_block = lambda block, beat: calls.append((block, beat))
    return c, calls


def test_the_beat_is_reckoned_as_renardo_does_for_a_fixed_bpm():
    c, _ = clock()
    assert smooth_time.beat_now(c, now=1002.0) == 12.0  # 2 s at 120 bpm: 4 beats on
    c.hard_nudge = 0.5
    assert smooth_time.beat_now(c, now=1002.0) == 13.0
    c.bpm = object()  # a TimeVar: counted up by Renardo, left alone
    assert smooth_time.beat_now(c, now=1002.0) is None


def test_a_block_gets_a_beat_measured_right_before_its_stamp(monkeypatch):
    c, calls = clock()
    assert smooth_time.install(c, print)
    monkeypatch.setattr(smooth_time.time, "time", lambda: 1001.0)
    c._TempoClock__run_block("block", 9.5)  # measured before the thread started
    assert calls == [("block", 10.0)]


def test_a_failure_leaves_renardos_beat_and_is_reported_once(monkeypatch):
    c, calls = clock()
    errors = []
    smooth_time.install(c, errors.append)
    c.get_bpm = lambda: 1 / 0
    c._TempoClock__run_block("a", 9.5)
    c._TempoClock__run_block("b", 9.75)
    assert calls == [("a", 9.5), ("b", 9.75)] and len(errors) == 1


def test_a_clock_without_the_method_is_left_alone():
    assert smooth_time.install(SimpleNamespace(), print) is False
