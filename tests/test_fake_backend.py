import time

from jamcoder.backends.fake import FakeBackend
from jamcoder_agent import protocol


def test_fake_execute_reports_syntax_error():
    posted = []
    fb = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fb.execute("d1 >> play(", first_line=5, on_done=lambda r: None)
    name, payload = posted[-1]
    assert name == "call" and payload["arg"].ok is False
    assert payload["arg"].error_type == "SyntaxError"


def test_fake_emits_notes_for_seen_players():
    fb = FakeBackend(lambda name, payload: None)
    assert [name for name, _ in fb.beat_events(0)] == ["clock"]
    fb.execute("d1 >> play('x-o-')\np1 >> pluck([0, 2])")
    events = dict(fb.beat_events(5))
    assert (events["clock"]["bar"], events["clock"]["beat"]) == (2, 1)
    assert [(i["player"], i["synth"]) for i in events["notes"]["items"]] == [
        ("d1", "play"),
        ("p1", "pluck"),
    ]
    fb.execute("p1.stop()")
    assert [i["player"] for i in dict(fb.beat_events(6))["notes"]["items"]] == ["d1"]
    fb.stop_all()
    assert "notes" not in dict(fb.beat_events(7))


def test_fake_players_actions_and_live_values():
    posted = []
    fb = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fb.execute("d1 >> play('x-o-')\np1 >> pluck([0, 2])")
    players = lambda: [p for n, p in posted if n == "players"][-1]["players"]  # noqa: E731
    assert [(p["name"], p["synth"], p["muted"]) for p in players()] == [
        ("d1", "play", False),
        ("p1", "pluck", False),
    ]
    fb.player_action("d1", "mute")
    fb.player_action("p1", "solo")
    assert [(p["muted"], p["solo"]) for p in players()] == [(True, False), (False, True)]
    fb.player_action("d1", "stop_at_bar")
    assert [p["name"] for p in players()] == ["p1"]
    fb.set_attr("p1", "lpf", 300)
    fb.set_value("s1_1", 0.5)
    assert fb.values == {("p1", "lpf"): 300, ("s1_1",): 0.5}
    fb.controller_learn(lambda found: None)
    assert posted[-1][1]["arg"] == {"kind": "knob", "number": 1}
    assert dict(fb.beat_events(3))["notes"]["items"][0]["n"] == 3


def test_the_fake_speaks_the_agents_protocol():
    """Every event of the fake has the fields the agent sends, no others, so
    the GUI offline sees what it sees with Renardo."""
    posted = []
    fake = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fake.arrange(True)
    fake.execute("p1 >> pluck()\nd1 >> play('x')\nafter(times=1, scene='drop')")
    fake.watch_osc(True)
    fake.watch_levels(True)
    fake.watch_picture("spectrum", frozenset({"p1"}))
    fake.watch_picture("scope", frozenset({"p1"}))
    fake._post_controller()
    fake.controller_button("cycle")  # the parameter pages
    fake.keyboard_note(60)
    fake.keyboard_record("start")
    fake.beat = lambda: 100.0
    fake.keyboard_note(62)
    fake.keyboard_note(62, on=False)
    fake.keyboard_record("stop")
    fake.loop_record("start", bars=1)
    fake._loop_beat(10_000)  # recording, last bar, done
    fake.players["b9"] = "bass"
    fake.bounce("start", players=["b9"], dur=4)
    fake.bounce_beat(10_000)  # waiting, done
    posted += fake.beat_events(3)
    fake.mixer_columns(["p1", "", "d1"])
    fake.stop_all()  # says so in the log
    events = [(name, payload) for name, payload in posted if name in protocol.EVENT_NAMES]
    seen = {name for name, _ in events}
    # no scsynth, no device: no grid controller, nothing with a mapping
    gone = {"server", "launch", "instrument", "nav", "pickup", "controller", "midi_heard"}
    gone |= {"synth_loaded", "table_loaded"}  # the synth folder, DX7 voices: with the engine
    assert seen == protocol.EVENT_NAMES - gone
    assert {name for name, _ in posted} - seen <= {"call", "status"}  # the IDE's own
    full = {"clock", "notes", "osc", "players", "recorded", "keyboard"}
    for name, payload in events:
        fields = set(protocol.EVENTS[name])
        assert set(payload) <= fields, name
        if name in full:
            optional = {"arp", "fixed"} if name == "recorded" else set()  # arpeggio, length
            assert set(payload) == fields - optional, name
        if name == "after":  # its players are names
            assert all(isinstance(n, str) for n in payload["players"])
            continue
        for item in payload.get("items") or payload.get("players") or []:
            assert set(item) <= set(protocol.ITEMS[name]), name


def test_staged_it_looks_like_a_session_with_its_devices():
    posted = []
    fake = FakeBackend(lambda kind, payload: posted.append((kind, payload)))
    fake.staged = True
    fake.start()
    try:
        status = next(p for k, p in posted if k == "status")
        assert (status["backend"], status["state"]) == ("renardo", "connected")
        keyboard = next(p for k, p in posted if k == "keyboard")
        assert keyboard["connected"] and keyboard["port"].startswith("Keystation")
    finally:
        fake.stop()


def test_the_engine_starts_again_offline():
    posted = []
    fake = FakeBackend(lambda kind, payload: posted.append((kind, payload)), bpm=600)
    fake.start()
    assert fake.restart() is False  # it runs
    fake.stop()
    deadline = time.time() + 2
    while not fake.restart():  # the old clock ends within a beat
        assert time.time() < deadline
        time.sleep(0.02)
    posted.clear()
    time.sleep(0.25)
    fake.stop()
    assert any(kind == "clock" for kind, _ in posted)


def test_fake_restarts_the_players_of_before_the_stop():
    posted = []
    fb = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fb.execute("d1 >> play('x-o-')\np1 >> pluck([0, 2])")
    fb.panic()
    fb.stop_all()  # nothing plays: the list stays
    fb.restart_players(lambda names: None)
    assert sorted(fb.players) == ["d1", "p1"]
    assert sorted(posted[-1][1]["arg"]) == ["d1", "p1"]


def test_after_offline_counts_bars_and_hands_over():
    """As the agent (arrange.py), but offline a run is a bar."""
    from jamcoder.backends.fake import after_calls

    assert after_calls("d1 >> play('x')\nafter(2, 'a', player=d1)\nafter(bars=1)") == [
        {"times": 2, "scene": "a", "player": "d1", "bars": None},
        {"times": None, "scene": None, "player": None, "bars": 1},
    ]
    posted = []
    fake = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fake.beat = lambda: 1.0
    fake.execute("d1 >> play('x')\nafter(times=2, scene='drop')")
    assert not [n for n, _ in posted if n == "after"]  # by hand: not heeded
    fake.arrange(True)
    fake.execute("d1 >> play('x')\nafter(times=2, scene='drop')")
    [(_, set_)] = [(n, p) for n, p in posted if n == "after"]
    assert (set_["state"], set_["start"], set_["end"]) == ("set", 4.0, 12.0)
    assert set_["players"] == ["d1"]
    fake.run_planned(10.0)  # half a bar before the end: due
    due = [p for n, p in posted if n == "after"][-1]
    assert (due["state"], due["scene"], due["beat"]) == ("due", "drop", 12.0)
    fake.execute("k1 >> pluck()\nafter(times=1)")
    fake.stop_all()  # forgets what waits
    states = [p["state"] for n, p in posted if n == "after"]
    fake.run_planned(100.0)  # nothing fires
    assert states[-1] == "cancelled" and len(states) == len([n for n, _ in posted if n == "after"])


def test_a_fake_take_with_a_length_stops_by_itself():
    posted = []
    fake = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fake.beat = lambda: 1.0
    fake.keyboard_record("start", bars=1)
    fake.record_due(7.9)
    assert not [p for n, p in posted if n == "recorded"]
    fake.record_due(8.0)
    took = [p for n, p in posted if n == "recorded"]
    assert took and took[0]["bars"] == 1 and took[0]["fixed"] and fake._rec is None
