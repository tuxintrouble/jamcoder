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


def test_fake_controller_mirrors_players_and_inputs():
    posted = []
    fb = FakeBackend(lambda name, payload: posted.append((name, payload)))
    assert fb.capabilities.controller
    fb.execute("d1 >> play('x-o-')\np1 >> pluck([0, 2])")
    state = dict(posted)["controller"]
    assert (state["mode"], state["bank"], len(state["strips"])) == ("mixer", 1, 8)
    assert [s["player"] for s in state["strips"][:3]] == ["d1", "p1", ""]

    fb.controller_control("fader", 2, 0.25)
    fb.controller_button("m2")
    fb.controller_button("s1")
    fb.controller_button("s1", pressed=False)  # releases change nothing
    strips = posted[-1][1]["strips"]
    assert strips[1]["fader"] == {
        "value": 0.25,
        "untouched": False,
        "text": "vol 0.25  mute",
        "linked": True,
    }
    assert (strips[0]["s"], strips[1]["m"], strips[1]["s"]) == (True, True, False)

    fb.controller_button("track_next")
    assert posted[-1][1]["bank"] == 2 and posted[-1][1]["strips"][0]["channel"] == 9
    fb.controller_button("cycle")
    fb.controller_button("track_prev")
    fb.controller_control("knob", 3, 2.0)  # clamped
    state = posted[-1][1]
    assert (state["mode"], state["page"], state["bank"]) == ("param", 4, 2)
    assert state["strips"][2]["knob"]["value"] == 1.0
    assert state["strips"][2]["knob"]["text"] == "nkp[27]\n–"
    assert state["strips"][0]["fader"]["untouched"] is True

    fb.controller_button("play")
    assert ("log", {"level": "normal", "text": "start all (offline)"}) in posted[-3:]


def test_fake_players_actions_and_live_values():
    posted = []
    fb = FakeBackend(lambda name, payload: posted.append((name, payload)))
    fb.execute("d1 >> play('x-o-')\np1 >> pluck([0, 2])")
    players = lambda: [p for n, p in posted if n == "players"][-1]["players"]  # noqa: E731
    assert [(p["name"], p["synth"], p["muted"]) for p in players()] == [
        ("d1", "play", False),
        ("p1", "pluck", False),
    ]
    assert [p for n, p in posted if n == "controller"][-1]["bindings"] == {"d1": 1, "p1": 2}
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
    fake.execute("p1 >> pluck()\nd1 >> play('x')")
    fake.watch_osc(True)
    fake._post_controller()
    fake.controller_button("cycle")  # the parameter pages
    fake.keyboard_note(60)
    fake.keyboard_record("start")
    fake.beat = lambda: 100.0
    fake.keyboard_note(62)
    fake.keyboard_note(62, on=False)
    fake.keyboard_record("stop")
    posted += fake.beat_events(3)
    fake.stop_all()  # says so in the log
    events = [(name, payload) for name, payload in posted if name in protocol.EVENT_NAMES]
    seen = {name for name, _ in events}
    assert seen == protocol.EVENT_NAMES - {"server", "launch"}  # no scsynth, no APC
    assert {name for name, _ in posted} - seen <= {"call", "status"}  # the IDE's own
    full = {"clock", "notes", "osc", "players", "recorded", "controller", "keyboard"}
    for name, payload in events:
        fields = set(protocol.EVENTS[name])
        assert set(payload) <= fields, name
        if name in full:  # the nanoKONTROL2's snapshot has all but the APC's fields
            apc_only = (
                {"kind", "faders", "shift", "columns", "layout"} if name == "controller" else set()
            )
            assert set(payload) == fields - apc_only, name
        for item in payload.get("items") or payload.get("players") or []:
            assert set(item) <= set(protocol.ITEMS[name]), name
        for strip in payload.get("strips", []):
            assert set(strip) == set(protocol.ITEMS["strips"])
            assert set(strip["knob"]) == set(strip["fader"]) == set(protocol.ITEMS["control"])


def test_staged_it_looks_like_a_session_with_its_devices():
    posted = []
    fake = FakeBackend(lambda kind, payload: posted.append((kind, payload)))
    fake.staged = True
    fake.start()
    try:
        status = next(p for k, p in posted if k == "status")
        assert (status["backend"], status["state"]) == ("renardo", "connected")
        nano = next(p for k, p in posted if k == "controller")
        assert nano["connected"] and nano["port"].startswith("nanoKONTROL2:")
    finally:
        fake.stop()
