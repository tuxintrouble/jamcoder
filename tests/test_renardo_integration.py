"""The agent inside a real `renardo --pipe` process (no SuperCollider needed).

Opt-in, because it starts Renardo with the user's startup file:

    .venv/bin/python -m pytest -m renardo
"""

import os
import secrets
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import pytest
from test_agent_server import Client

from jamcoder.backends.renardo import bootstrap_line, find_renardo, free_port

pytestmark = pytest.mark.renardo


PACK = tempfile.mkdtemp(prefix="jamcoder-pack-")  # bounce's sample pack, not the user's


@pytest.fixture(scope="module", autouse=True)
def no_supercollider_of_someone_else():
    """Renardo talks to whatever scsynth listens on 57110: a running one
    (a live session) would get the tests' notes and freeAllNodes."""
    from jamcoder_agent import osc

    if osc.query_status("127.0.0.1", 57110) is not None and not os.environ.get(
        "JAMCODER_TEST_WITH_SC"
    ):
        pytest.skip("a SuperCollider runs on 57110: the tests would play into it")


@pytest.fixture(scope="module")
def renardo():
    executable = find_renardo()
    if executable is None:
        pytest.skip("renardo not installed")
    port, token = free_port(), secrets.token_hex(8)
    proc = subprocess.Popen(
        [executable, "--pipe"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        # no SuperCollider of its own: leave a running one (the user's) alone
        env={**os.environ, "JAMCODER_NO_SYNTHCHECK": "1", "JAMCODER_SAMPLES": PACK},
    )
    # No need to wait for Renardo: the line sits in the pipe until it reads stdin.
    proc.stdin.write(bootstrap_line(port, token) + "\n\n")
    proc.stdin.flush()
    client = None
    deadline = time.time() + 40
    while client is None and time.time() < deadline and proc.poll() is None:
        try:
            client = Client(port, token=token)
        except OSError:
            time.sleep(0.2)
    if client is None:
        proc.kill()
        pytest.fail("agent did not come up:\n" + proc.stdout.read())
    yield client
    client.request("stop_all")
    client.close()
    proc.stdin.close()  # EOF ends handle_stdin()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_hello_reports_versions(renardo):
    assert renardo.hello["ok"] is True
    assert renardo.hello["renardo_version"]
    assert renardo.hello["bpm"] > 0


def test_players_start_and_stop(renardo):
    code = "d1 >> play('x-o-', amp=0)\n\np1 >> pluck([0, 2, 4], amp=0)"
    assert renardo.request("exec", code=code)["ok"] is True
    time.sleep(0.3)
    players = {x["name"]: x for x in renardo.request("players")["players"]}
    assert players["p1"]["synth"] == "pluck"
    assert players["p1"]["attrs"]["degree"] == "P[0, 2, 4]"
    assert renardo.request("stop_all")["ok"] is True
    assert renardo.request("players")["players"] == []


def test_error_line_and_source(renardo):
    error = renardo.request("exec", code="x = 1\nq1 >> nosuchsynth([0])")["error"]
    assert error["type"] == "NameError"
    assert error["line"] == 2
    assert "q1 >> nosuchsynth([0])" in error["traceback"]


def test_exit_does_not_stop_renardo(renardo):
    assert renardo.request("exec", code="exit()")["error"]["type"] == "SystemExit"
    assert renardo.request("exec", code="still_alive = 1")["ok"] is True


def test_exec_at_next_bar(renardo):
    renardo.request("exec", code="hits = []")
    msg_id = renardo.send("exec", code="hits.append(Clock.now())", quantize="bar")
    assert renardo.result(msg_id, timeout=4)["ok"] is True
    assert renardo.request("exec", code="assert abs(hits[0] % 4) < 0.25, hits")["ok"] is True
    # the block for the bar is not left in the clock's list (looked through for every note)
    check = "assert not [i for i in Clock.items if not isinstance(i, Player)], Clock.items"
    assert renardo.request("exec", code=check)["ok"] is True


def test_after_counts_the_longest_run_and_hands_over_on_the_bar(renardo):
    """after() in a block: runs of the longest player, the end on a bar line,
    `due` half a bar before, the target with `exec` `at` the end; without a
    target the players stop there."""
    try:
        renardo.request("subscribe", events=["after"])
        assert renardo.request("arrange", on=True)["ok"]  # by hand it would not count
        assert renardo.request("exec", code="Clock.bpm = 480\nhits = []")["ok"]
        block = "a1 >> pluck([0, 2, 4], dur=[1, 1/2], amp=0)\nafter(times=1, scene='verse')"
        assert renardo.result(renardo.send("exec", code=block, quantize="bar"), timeout=4)["ok"]
        is_after = lambda state: lambda m: m.get("event") == "after" and m["state"] == state  # noqa: E731
        planned = renardo.wait(is_after("set"), timeout=2)
        assert planned["run"] == 4.5 and planned["end"] - planned["start"] == 8  # 4.5: to the bar
        assert planned["start"] % 4 == 0 and planned["scene"] == "verse"
        due = renardo.wait(is_after("due"), timeout=4)
        assert due["beat"] == planned["end"]
        code = "hits.append(Clock.beat)"
        target = renardo.send("exec", code=code, quantize="bar", at=due["beat"])
        assert renardo.result(target, timeout=4)["ok"]
        on_time = f"assert len(hits) == 1 and abs(hits[0] - {due['beat']}) < 0.25, hits"
        reply = renardo.request("exec", code=on_time)
        assert reply["ok"], reply
        bars = "a3 >> pluck([0], dur=1/4, amp=0)\nafter(bars=2, scene='verse')"
        assert renardo.result(renardo.send("exec", code=bars, quantize="bar"), timeout=4)["ok"]
        counted = renardo.wait(lambda m: m.get("event") == "after" and m["players"] == ["a3"],
                               timeout=2)  # fmt: skip
        assert counted["run"] is None and counted["end"] - counted["start"] == 8  # 2 bars
        stop = "a2 >> pluck([0], dur=1, amp=0)\nafter(times=1)"
        assert renardo.result(renardo.send("exec", code=stop, quantize="bar"), timeout=4)["ok"]
        renardo.wait(is_after("stopped"), timeout=4)
        time.sleep(1)  # past the end
        assert renardo.request("exec", code="assert not a2.isplaying")["ok"]
        # nothing of ours is left in the clock's list (Renardo's tempo change may be)
        check = "assert not [i for i in Clock.items if getattr(i, '__name__', '') == 'run']"
        reply = renardo.request("exec", code=check)
        assert reply["ok"], reply
    finally:
        renardo.request("stop_all")
        renardo.request("exec", code="Clock.bpm = 120")


def test_clock_events(renardo):
    renardo.request("subscribe", events=["clock"])
    # the first one is where the clock stands when subscribing (often still
    # beat 0 of a clock that just started); from then on one per beat
    first = renardo.wait(lambda m: m.get("event") == "clock", timeout=2)
    second = renardo.wait(lambda m: m.get("event") == "clock", timeout=2)
    third = renardo.wait(lambda m: m.get("event") == "clock", timeout=2)
    renardo.request("subscribe", events=[])
    assert first["beats_per_bar"] == 4 and first["latency"] == 0.25
    total = lambda e: (e["bar"] - 1) * 4 + e["beat"]  # noqa: E731
    assert total(third) == total(second) + 1
    assert first["scale"] == "major" and first["scale_steps"] == [0, 2, 4, 5, 7, 9, 11]
    assert first["root"] == 0


def test_clock_events_carry_the_default_scale(renardo):
    code = 'Scale.default = Scale.minor\nRoot.default = "D"'
    assert renardo.request("exec", code=code)["ok"] is True
    renardo.request("subscribe", events=["clock"])
    event = renardo.wait(lambda m: m.get("event") == "clock", timeout=2)
    renardo.request("subscribe", events=[])
    renardo.request("exec", code='Scale.default = "major"\nRoot.default = 0')
    assert event["scale"] == "minor" and event["scale_steps"][:3] == [0, 2, 3]
    assert event["root"] == 2


def test_list_synths(renardo):
    synths = {s["name"]: s["args"] for s in renardo.request("list_synths")["synths"]}
    assert {"pluck", "pads", "play"} <= set(synths)
    assert not {"hydra", "video"} & set(synths)  # no sound (hydra.scd defines video)
    assert synths["pluck"]["amp"] == 1


def test_list_attributes(renardo):
    reply = renardo.request("list_attributes")
    assert {"dur", "oct", "amp", "sample"} <= set(reply["attributes"])
    assert reply["effects"]["lpf"] == {"lpf": 0, "lpr": 1}
    assert reply["effects"]["room"]["mix"] == 0.1
    names = set(reply["names"])  # Renardo's own: no players, no modules
    assert {"var", "rest", "Clock", "pads"} <= names and not names & {"p1", "nk", "math"}


def test_panic(renardo):
    assert renardo.request("panic")["ok"] is True


def test_the_beat_editors_hidden_player_plays_unseen(renardo):
    from jamcoder import app_beat
    from jamcoder import beat_edit as be

    class Backend:
        def execute(self, code):
            assert renardo.request("exec", code=code)["ok"] is True

    part = app_beat.BeatEditorPart()
    part.backend = Backend()
    part._beat_play(be.parse("x.o.", {"amp": [1, 0]}), 0.25)
    part._beat_play(be.parse("x-o-"), 0.25)  # again: the same player, changed
    assert renardo.request("players")["players"] == []  # hidden
    code = "assert _jcbeat.isplaying and _jcbeat.playstring == 'x-o-'"
    assert renardo.request("exec", code=code)["ok"] is True  # it plays, changed
    part._beat_stop()
    part._beat_stop()  # twice: no error
    renardo.request("stop_all")


def test_the_editors_preview_players_send_notes_and_no_other_hidden_one(renardo):
    """The playhead of the beat editor and the piano roll: their hidden
    players' notes come as events (with the event counter), the agent's
    own preview player's do not."""
    from jamcoder import app_piano
    from jamcoder import piano_edit as pe

    class Backend:
        capabilities = type("Capabilities", (), {"keyboard": False})()  # a new player: pluck

        def execute(self, code):
            assert renardo.request("exec", code=code)["ok"] is True

        def phase(self, player, origin, next_bar=False, on_done=None, join=False):
            answer = renardo.request("phase", player=player, origin=origin, next_bar=next_bar,
                                     join=join)  # fmt: skip
            assert answer["ok"] is True
            if on_done is not None:
                on_done(answer["origin"])

    part = app_piano.PianoRollPart()
    part.backend = Backend()
    roll = pe.parse(pe.find("p1 >> pluck([0, 2, 4], dur=1/4, amp=0)", 1))
    try:
        renardo.request("subscribe", events=["notes"])
        code = "_jcbeat = Player('_jcbeat')\n_jcbeat >> play('x-o-', dur=1/4, amp=0)"
        assert renardo.request("exec", code=code)["ok"] is True
        part._piano_play(roll)
        assert renardo.request("players")["players"] == []  # hidden all the same
        seen: dict[str, list[int]] = {}
        deadline = time.time() + 8
        while time.time() < deadline and not ({"_jcbeat", "_jcroll"} <= seen.keys()):
            event = renardo.wait(lambda m: m.get("event") == "notes", timeout=2)
            for item in (event or {}).get("items", []):
                seen.setdefault(item["player"], []).append(item["n"])
        assert {"_jcbeat", "_jcroll"} <= seen.keys(), seen
        assert all(not name.startswith("_") or name in ("_jcbeat", "_jcroll") for name in seen)
        assert seen["_jcroll"] == sorted(seen["_jcroll"])  # the counter goes up
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("exec", code="_jcbeat.stop(); _jcroll.stop()")
        renardo.request("stop_all")


def test_players_start_again_after_stop_all_and_panic(renardo):
    code = "d1 >> play('x-o-', amp=0)\n\np1 >> pluck([0, 2, 4], amp=0, dur=1/2)"
    assert renardo.request("exec", code=code)["ok"] is True
    for stop in ("stop_all", "panic"):
        assert renardo.request(stop)["ok"] is True
        assert renardo.request("players")["players"] == []
        assert sorted(renardo.request("restart_players")["players"]) == ["d1", "p1"]
        players = {x["name"]: x for x in renardo.request("players")["players"]}
        assert players["p1"]["synth"] == "pluck"
        assert players["p1"]["attrs"]["degree"] == "P[0, 2, 4]"
        assert players["p1"]["attrs"]["dur"] == "P[0.5]"
    assert renardo.request("restart_players")["players"] == []  # they play
    renardo.request("stop_all")


def test_a_frequency_from_zero_never_stops_the_player(renardo):
    """hz(0, 8000) once divided by zero in the clock and in the MIDI thread."""
    code = (
        "cut = jcmidi.cc(102).hz(0, 8000, default=0)\n"
        "k1 >> pluck([0, 2], lpf=cut)\n"
        "assert float(cut.now()) == 0"
    )
    try:
        reply = renardo.request("exec", code=code)
        assert reply["ok"] is True, reply
        moved = (
            "jcmidi.feed(102, 1.0)\n"
            "assert round(float(cut.now())) == 8000, cut.now()\n"
            "jcmidi.feed(102, 0.5)\n"
            "assert 20 < float(cut.now()) < 8000\n"
            "jcmidi.feed(102, 0.0)"
        )
        reply = renardo.request("exec", code=moved)
        assert reply["ok"] is True, reply
        broken = (
            "assert float(cut.now()) == 0\n"
            "bad = jcmidi.cc(103)._map(lambda r: 1 / 0, 0.5, 'bad')\n"
            "jcmidi.feed(103, 0.3)\n"
            "assert bad.now() == 0.5 and bad.value == 0.5"  # keeps its value, no exception
        )
        reply = renardo.request("exec", code=broken)
        assert reply["ok"] is True, reply
    finally:
        renardo.request("stop_all")


def test_a_mixer_strip_moves_its_player(renardo):
    """A strip needs nothing in the player's line: amplify and pan."""
    code = (
        "held = lambda player, name: list(player.attr.get(name, [None]))[0]\n"
        "k1 >> pluck([0, 2], amp=0.5)"
    )
    try:
        assert renardo.request("exec", code=code)["ok"] is True
        assert renardo.request("mixer_columns", columns=["k1"])["ok"] is True
        assert renardo.request("mixer_input", strip=1, kind="vol", value=0.25)["ok"] is True
        assert renardo.request("mixer_input", strip=1, kind="pan", value=1.0)["ok"] is True
        check = (
            "from jamcoder_agent.protocol import fader_gain\n"  # 0 dB below the top
            "got = float(held(k1, 'amplify').now())\n"
            "assert abs(got - fader_gain(0.25)) < 1e-6, got\n"
            "assert float(held(k1, 'pan').now()) == 1.0, held(k1, 'pan')"
        )
        reply = renardo.request("exec", code=check)
        assert reply["ok"] is True, reply
    finally:
        renardo.request("mixer_columns", columns=[])
        renardo.request("stop_all")


def test_notes_tell_what_was_sent(renardo):
    """Beat and parts: random values, nested steps, silence, a loop's file."""
    try:
        renardo.request("subscribe", events=["notes"])
        code = (
            "n1 >> pluck(PRand(8), dur=1/4, sus=1/2, oct=5, amp=0.01).every(4, 'reverse')\n"
            "d9 >> play('x [--]', dur=1, amp=0.01)\n"
            "l1 >> loop('foxdot', P[0, 2], dur=2, rate=-1, amp=0.01)"
        )
        assert renardo.request("exec", code=code)["ok"]
        items = []
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            items += renardo.wait(lambda m: m.get("event") == "notes", timeout=4)["items"]
            # notes of one beat may come in two messages: wait for every kind
            steps = {i["n"] % 3 for i in items if i["player"] == "d9"}
            if len(steps) == 3 and len([i for i in items if i["player"] == "l1"]) >= 2:
                break
        notes = [i for i in items if i["player"] == "n1"]
        assert len(notes) > 4 and len({i["parts"][0][2] for i in notes}) > 1
        for note in notes:  # the random value that was sent, on the beat it belongs to
            assert note["parts"] == [[0, 0.5, note["pitch"][0]]]
            assert abs(note["beat"] * 4 - round(note["beat"] * 4)) < 0.01
        drums = {i["n"] % 3: i["parts"] for i in items if i["player"] == "d9"}
        assert [p[2] for p in drums[0]] == ["x"] and drums[1] == []
        assert [p[0] for p in drums[2]] == [0, 0.5]
        loops = [i for i in items if i["player"] == "l1"]
        assert "foxdot" in loops[0]["file"] and loops[0]["parts"][0][1] == 2
        assert all(i["parts"][0][2][1] < 0 for i in loops)
    finally:
        renardo.request("stop_all")


def test_none_in_the_notes_sends_nothing(renardo):
    """What a recording writes for a silence: `None` sends no note, also
    when the lists are of other lengths (Players.py push_osc_to_server)."""
    try:
        renardo.request("subscribe", events=["notes"])
        code = "n2 >> pluck([None, 0, 2], dur=[1/4, 1/4], amp=0.01)"
        assert renardo.request("exec", code=code)["ok"]
        items = []
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(items) < 9:
            found = renardo.wait(lambda m: m.get("event") == "notes", timeout=4)["items"]
            items += [i for i in found if i["player"] == "n2"]
        assert len(items) >= 6
        for item in items:  # step n plays the n-th of [None, 0, 2]
            sent = [round(part[2]) for part in item["parts"]]
            assert sent == [[], [60], [64]][item["n"] % 3], item
    finally:
        renardo.request("stop_all")


def test_notes_players_and_actions(renardo):
    is_event = lambda name: lambda m: m.get("event") == name  # noqa: E731
    try:
        renardo.request("subscribe", events=["notes", "players"])
        renardo.inbox.clear()  # the last notes of the test before
        code = "n1 >> pluck([0, 2, (0, 4)], dur=1/4, sus=1/2, amp=0, oct=5); d9 >> play('x', amp=0)"
        assert renardo.request("exec", code=code)["ok"]
        first = renardo.wait(is_event("notes"), timeout=4)
        second = renardo.wait(is_event("notes"), timeout=2)
        third = renardo.wait(is_event("notes"), timeout=2)
        items = [i for e in (first, second, third) for i in e["items"]]
        notes = [i for i in items if i["player"] == "n1"]
        assert notes[0]["synth"] == "pluck" and first["latency"] == 0.25
        assert notes[1]["n"] == notes[0]["n"] + 1  # the event counter, one per note
        # pitch: Renardo's own formula, C major from C5 = MIDI 60; a chord gives several
        shapes = {tuple(i["pitch"]) for i in notes}
        assert shapes <= {(60.0,), (64.0,), (60.0, 67.0)} and len(shapes) >= 2
        beat = 60 / renardo.hello["bpm"]
        assert all(abs(i["sec"] - 0.5 * beat) < 0.01 for i in notes)  # sus=1/2 beat
        drums = [i for i in items if i["player"] == "d9"]
        assert drums and "pitch" not in drums[0] and drums[0]["sec"] > 0
        assert renardo.request("exec", code="d9.stop()")["ok"]

        def running(m):  # n1 alone, once d9 has gone
            return is_event("players")(m) and [p["name"] for p in m["players"]] == ["n1"]

        state = renardo.wait(running, timeout=2)["players"][0]
        assert (state["name"], state["muted"], state["solo"]) == ("n1", False, False)

        assert renardo.request("player_action", player="n1", action="mute")["ok"] is True
        assert renardo.wait(lambda m: running(m) and m["players"][0]["muted"], timeout=2)
        assert renardo.request("exec", code="assert n1.amplify == 0, n1.amplify")["ok"] is True
        assert renardo.request("player_action", player="n1", action="mute")["ok"] is True
        time.sleep(0.5)  # the player key follows with the next note
        assert renardo.request("exec", code="assert n1.amplify == 1, n1.amplify")["ok"] is True

        assert renardo.request("player_action", player="n1", action="solo")["ok"] is True
        assert renardo.wait(lambda m: running(m) and m["players"][0]["solo"], timeout=2)
        assert renardo.request("player_action", player="n1", action="solo")["ok"] is True

        assert renardo.request("set_attr", player="n1", attr="lpf", value=300)["ok"] is True
        time.sleep(0.5)
        assert renardo.request("exec", code="assert n1.lpf == 300, n1.lpf")["ok"] is True
        assert renardo.request("set_attr", player="nope", attr="lpf", value=1)["error"]["type"] == (
            "LookupError"
        )

        assert renardo.request("player_action", player="n1", action="stop")["ok"] is True
        stopped = renardo.wait(lambda m: is_event("players")(m) and not m["players"], timeout=2)
        assert stopped is not None
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("stop_all")


def test_slider_is_a_value_the_ide_can_move(renardo):
    code = 'cut = slider(2000, 200, 8000, _id="t1")\nfree = slider(5, 0, 9)'
    assert renardo.request("exec", code=code)["ok"] is True
    assert renardo.request("set_value", target="t1", value=350)["ok"] is True
    check = (
        "assert cut.now() == 350, cut.now()\n"
        "assert free.now() == 5\n"
        'again = slider(900, 200, 8000, _id="t1")\n'
        "assert again is cut and cut.now() == 900"
    )
    assert renardo.request("exec", code=check)["ok"] is True
    try:
        code = "s1 >> pluck([0], amp=0, lpf=cut)"
        assert renardo.request("exec", code=code)["ok"] is True
        assert renardo.request("set_value", target="t1", value=1234)["ok"] is True
        time.sleep(1.2)
        assert renardo.request("exec", code="assert s1.lpf == 1234, s1.lpf")["ok"] is True
    finally:
        renardo.request("stop_all")
    assert renardo.request("set_value", target="zz", value=1)["error"]["type"] == "KeyError"


def test_library_and_previews(renardo):
    samples = renardo.request("list_samples")["samples"]
    assert samples["x"]["description"] == "Bass drum" and len(samples) > 60
    for entry in samples["x"]["files"][:1]:  # present once the sample pack is downloaded
        assert entry["index"] == 0 and entry["path"].endswith(entry["name"])
    scales = renardo.request("list_scales")["scales"]
    assert scales["major"] == [0, 2, 4, 5, 7, 9, 11] and len(scales) > 30

    is_players = lambda m: m.get("event") == "players"  # noqa: E731
    try:
        renardo.request("subscribe", events=["players", "notes"])
        renardo.wait(is_players, timeout=1)
        assert renardo.request("play_sample", char="x", index=0)["ok"] is True
        assert renardo.request("play_synth", synth="pluck", args={"oct": 4, "amp": 0})["ok"] is True
        time.sleep(0.4)
        check = "assert (_ide_preview.synthdef, int(_ide_preview.oct)) == ('pluck', 4)"
        reply = renardo.request("exec", code=check)
        assert reply["ok"] is True, reply
        # the preview player stays out of the player list and the note events
        assert renardo.wait(lambda m: "_ide_preview" in str(m), timeout=1.5) is None
        assert renardo.request("exec", code="assert not _ide_preview.isplaying")["ok"] is True
        assert renardo.request("play_synth", synth="nosuch")["error"]["type"] == "LookupError"
        assert renardo.request("play_sample", char="xx", index=0)["error"]["type"] == "ValueError"
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("stop_all")


def test_inspect_patterns(renardo):
    def look(code, **fields):
        reply = renardo.request("inspect", code=code, **fields)
        assert reply["ok"] is True, reply
        return reply

    reply = look("P[0, 2, 4].stutter(2)", count=8)
    assert reply["values"] == [0, 0, 2, 2, 4, 4, 0, 0] and reply["length"] == 6
    assert reply["kind"] == "Pattern"
    assert look("[0, [1, 2], (3, 5)]", count=4)["values"] == [0, 1, [3, 5], 0]
    assert look("PDur(3, 8)", count=3)["values"] == [0.75, 0.75, 0.5]
    assert look("var([0, 3], 4)")["values"][:2] == [0, 3]
    rand = look("PRand([0, 1, 2])", count=5)
    assert len(rand["values"]) == 5 and set(rand["values"]) <= {0, 1, 2}
    assert look("3")["values"] == [3]
    assert look("'x-(o[--])'", count=6)["values"] == ["x", "-", "o", "x", "-", ["-", "-"]]
    assert look("linvar([0, 1], 8)")["dur"] == [8]
    assert renardo.request("inspect", code="nosuch + 1")["error"]["type"] == "NameError"
    assert renardo.request("inspect", code="d1 >> pluck()")["error"]["type"] == "ValueError"
    assert renardo.request("inspect", code="x = 1")["error"]["type"] == "SyntaxError"


def test_tutorials_and_examples_run(renardo):
    """Every card of every lesson is valid in a real Renardo."""
    from jamcoder import learn
    from jamcoder.backends.supercollider.language import TEMPLATE
    from jamcoder.blocks import find_block

    paths = [p for kind in ("tutorials", "examples", "synths") for _, p in learn.files(kind)]
    assert len(paths) >= 8
    # the synth tutorial plays the synth one makes with File > New synth: there
    # is no server to load it, but its name is there at once
    code = TEMPLATE.format(name="buzz")
    # no server: not loaded after a while, but never refused as Renardo's own
    reply = renardo.result(renardo.send("load_synth", name="buzz", code=code), timeout=20)
    assert "Renardo's own" not in str(reply), reply
    for path in sorted((Path(learn.__file__).parents[1] / "synth_files").glob("*.scd")):
        renardo.result(
            renardo.send("load_synth", name=path.stem, code=path.read_text()), timeout=20
        )
    try:
        for path in [*paths, learn.CHEATSHEET]:
            # never open the hardware here: no keyboard
            text = path.read_text().replace(
                "LivePlay(pluck", "LivePlay(pluck, connect=False"
            )  # nor a keyboard
            for device in ("ApcMini(", "LaunchpadMini(", "LaunchpadX(", "MyPads("):  # nor pads
                text = text.replace("= " + device, "= " + device + "auto_start=False, ")
            line, total = 1, text.count("\n") + 1
            while line <= total:
                block = find_block(text, line)
                if block is None:
                    line += 1
                    continue
                reply = renardo.request("exec", code=block.code)
                assert reply["ok"] is True, (path.name, block.first_line, reply)
                line = block.last_line + 1
    finally:
        renardo.request("exec", code="Scale.default = Scale.major; Root.default = 0")
        renardo.request("stop_all")


def test_backend_starts_real_renardo_and_ends_it(tmp_path):
    """The IDE side: launch, bootstrap, execute, shut down through the agent."""
    from test_renardo_backend import Inbox, run

    from jamcoder.backends.renardo import RenardoBackend
    from jamcoder.backends.renardo.launch import is_alive

    if find_renardo() is None:
        pytest.skip("renardo not installed")
    inbox = Inbox()
    backend = RenardoBackend(inbox.post, boot=False, state_dir=tmp_path)
    backend.start()
    try:
        assert inbox.wait_state("connected", timeout=40), inbox.log_text()
        assert run(backend, "d1 >> play('x-o-', amp=0)").ok is True
        error = run(backend, "x = 1\nq1 >> nosuchsynth([0])")
        assert (error.error_type, error.line) == ("NameError", 2)
        assert inbox.wait(lambda n, p: n == "clock")
        assert inbox.wait(lambda n, p: n == "notes" and p["items"][0]["player"] == "d1")
        assert inbox.wait(
            lambda n, p: n == "players" and p["players"] and p["players"][0]["name"] == "d1"
        )
        assert "lpf" in backend.language.effect_params()
        backend.mixer_columns(["d1"])
        assert inbox.wait(
            lambda n, p: n == "mixer" and [c["players"] for c in p["columns"]] == [["d1"]]
        )
        # Renardo's own output arrives as log lines (which ones depends on SuperCollider)
        assert inbox.wait(lambda n, p: n == "log" and "caw-agent" in p["text"])
    finally:
        pid = backend.pid
        started = time.time()
        backend.stop()
    assert not is_alive(pid)
    assert time.time() - started < 2.5  # clean exit through EOF
    assert "Quitting" in (tmp_path / "renardo.log").read_text()


def test_sample_folders_are_added_once(renardo, tmp_path):
    from jamcoder.backends.renardo.launch import sample_path_code

    code = sample_path_code([str(tmp_path)])
    assert renardo.request("exec", code=code)["ok"]
    assert renardo.request("exec", code=code)["ok"]  # again: no second entry
    reply = renardo.request("inspect", code=f"Samples._paths.count({str(tmp_path)!r})")
    assert reply["ok"] and reply["values"] == [1]


def test_osc_stream_shows_what_goes_to_supercollider(renardo):
    is_osc = lambda m: m.get("event") == "osc"  # noqa: E731
    try:
        renardo.request("subscribe", events=["osc"])
        assert renardo.request("exec", code="o1 >> pluck([0, 4], dur=1/2, amp=0.1)")["ok"]
        lines, ahead = [], []
        deadline = time.time() + 4
        while time.time() < deadline and not any(" o1" in x or "pluck" in x for x in lines):
            event = renardo.wait(is_osc, timeout=2)
            if event:
                lines += [line for item in event["items"] for line in item["lines"]]
                ahead += [item["ahead"] for item in event["items"] if item["ahead"]]
        assert any(line.startswith("/s_new pluck ") for line in lines), lines[:5]
        assert any(line.startswith("/g_new ") for line in lines)
        assert ahead and all(0 < a < 1 for a in ahead)  # the clock's lead
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("stop_all")


def test_jc_drums_parameters_reach_supercollider(renardo):
    """None of its names is one Renardo keeps for itself."""
    from jamcoder import sounds

    names = {"tune", "tail"}.union(*sounds.load(None)["jc_drum"].values())
    given = {name: 0.25 + i / 64 for i, name in enumerate(sorted(names))}
    code = (
        "from renardo_lib.SynthDefManagement.SimpleSynthDefs import LiveSynthDef\n"
        "jc_drum = LiveSynthDef('jc_drum')\n"
        f"o2 >> jc_drum([0], dur=1/2, amp=0.1, {', '.join(f'{k}={v}' for k, v in given.items())})"
    )
    try:
        renardo.request("subscribe", events=["osc"])
        reply = renardo.request("exec", code=code)
        assert reply["ok"], reply
        sent = ""
        deadline = time.time() + 4
        while time.time() < deadline and not sent:
            event = renardo.wait(lambda m: m.get("event") == "osc", timeout=2)
            lines = [x for item in (event or {}).get("items", ()) for x in item["lines"]]
            sent = next((x for x in lines if x.startswith("/s_new jc_drum ")), "")
        assert all(f" {name} " in sent for name in given), sent
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("stop_all")


def test_ide_keyboard_plays_at_once_and_reports_its_keys(renardo):
    is_event = lambda name: lambda m: m.get("event") == name  # noqa: E731
    fresh = "from live_play import LivePlay\nif LivePlay._active: LivePlay._active.close()"
    assert renardo.request("exec", code=fresh)["ok"]  # earlier tests may have made one
    try:
        renardo.request("subscribe", events=["keyboard", "osc"])
        renardo.inbox.clear()  # events of earlier tests must not match below
        # no release synth to a SuperCollider that is not ours (see the fixture)
        assert renardo.request("keyboard_hold", hold=True)["ok"] is True
        assert renardo.request("keyboard_hold", hold=False)["ok"] is True
        reply = renardo.request("keyboard_note", note=60, velocity=100, on=True)
        assert reply["ok"] is True, reply
        down = renardo.wait(lambda m: is_event("keyboard")(m) and m.get("pressed"), timeout=3)
        assert down["present"] and down["pressed"] == [60] and down["synth"] == "pluck"
        assert down["recent"][-1] == 60
        osc = renardo.wait(is_event("osc"), timeout=2)
        lines = [(i["ahead"], line) for i in osc["items"] for line in i["lines"]]
        played = [a for a, line in lines if line.startswith("/s_new pluck")]
        assert played and played[0] is None  # timestamp 0: now, no clock lead
        assert renardo.request("keyboard_synth", synth="blip")["ok"] is True
        assert renardo.request("keyboard_note", note=60, on=False)["ok"] is True
        up = renardo.wait(
            lambda m: is_event("keyboard")(m) and not m.get("pressed") and m["synth"] == "blip",
            timeout=3,
        )
        assert up["played"] == 1
    finally:
        renardo.request("exec", code="from live_play import LivePlay\nLivePlay._active.close()")
        renardo.request("subscribe", events=[])


def test_keyboard_recording_gives_code_renardo_plays(renardo):
    from jamcoder import recording

    fresh = "from live_play import LivePlay\nif LivePlay._active: LivePlay._active.close()"
    assert renardo.request("exec", code=fresh)["ok"]  # earlier tests may have made one

    is_keys = lambda m: m.get("event") == "keyboard"  # noqa: E731
    try:
        renardo.request("subscribe", events=["keyboard", "osc"])
        renardo.inbox.clear()  # events of earlier tests must not match below
        started = renardo.request("keyboard_record", action="start")  # with the click
        assert started["ok"] is True and started["beats_per_bar"] == 4.0, started
        renardo.request("keyboard_note", note=50, on=True)  # wakes the keyboard up
        renardo.request("keyboard_note", note=50, on=False)
        clicks = []

        def heard(m):  # the count-in's blips go out at once, like a key
            if m.get("event") == "osc":
                clicks.extend(
                    i["ahead"] for i in m["items"] for line in i["lines"] if "/s_new blip" in line
                )
            return is_keys(m) and m.get("recording") == "on"

        renardo.wait(heard, timeout=8)
        assert clicks and all(ahead is None for ahead in clicks)
        for note in (60, 64, 67):
            renardo.request("keyboard_note", note=note, velocity=110, on=True)
            time.sleep(0.15)
            renardo.request("keyboard_note", note=note, on=False)
        take = renardo.request("keyboard_record", action="stop")
        assert take["ok"] is True and take["bars"] >= 1
        assert [n["note"] for n in take["notes"]] == [60, 64, 67]  # not the count-in's 50
        assert all(0 <= n["beat"] < 4 * take["bars"] for n in take["notes"])
        code = recording.to_code(take, "k9", "pluck", 0.25)
        assert code.startswith("k9 >> pluck([") and "scale=Scale.major" in code  # C, E, G
        assert "2, 4]" in code or "(0, 2" in code or "(2, 4)" in code  # maybe after a rest
        reply = renardo.request("exec", code=code + "\nk9.amp = 0")
        assert reply["ok"] is True, reply
        exact = recording.to_code(take, "k8", "pluck", 0.0)  # "off": as played, to 1/48
        reply = renardo.request("exec", code=exact + "\nk8.amp = 0")
        assert reply["ok"] is True, (exact, reply)
        assert any(p["name"] == "k8" for p in renardo.request("players")["players"])
    finally:
        renardo.request("exec", code="from live_play import LivePlay\nLivePlay._active.close()")
        renardo.request("stop_all")
        renardo.request("subscribe", events=[])


def test_previews_one_after_another_sound_at_once(renardo):
    """A second preview while the first still plays used to wait for the old
    note's dur (or never sound, stopped first); a sample heard for the first
    time used to be silent while it loaded."""
    is_osc = lambda m: m.get("event") == "osc"  # noqa: E731
    try:
        renardo.request("subscribe", events=["osc"])
        renardo.inbox.clear()
        started = time.time()
        assert renardo.request("play_sample", char="x", index=0)["ok"] is True
        time.sleep(0.15)
        assert renardo.request("play_sample", char="o", index=1)["ok"] is True
        heard = []
        deadline = time.time() + 2
        while time.time() < deadline and len(heard) < 2:
            event = renardo.wait(is_osc, timeout=1)
            if event:
                heard += [
                    item["t"] for item in event["items"]
                    if any(line.startswith("/s_new play") for line in item["lines"])
                ]  # fmt: skip
        assert len(heard) >= 2, (heard, renardo.inbox[:3])
        assert heard[1] - started < 1.0  # not a bar later
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("stop_all")


def test_the_packs_samples_join_a_character_after_renardos(renardo):
    folder = Path(PACK) / "x" / "lower"
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / "zz_bounced.wav"), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(3)
        out.setframerate(48000)
        out.writeframes(b"\0" * 600)
    files = renardo.request("list_samples")["samples"]["x"]["files"]
    (ours,) = [f for f in files if f["path"] == str(folder / "zz_bounced.wav")]
    assert ours["own"] and ours["pack"] > 0
    in_pack = [f for f in files if f["pack"] == ours["pack"]]
    assert ours["index"] == len(in_pack) - 1  # each pack counts from 0
    assert not files[0]["own"]  # Renardo's own
    # (no getBufferFromSymbol here: it would load into a SuperCollider not ours)
    code = "Samples.getBufferFromSymbol.__module__ == 'jamcoder_agent.bounce'"
    assert renardo.request("inspect", code=code)["values"] == [True]
    reply = renardo.request("inspect", code=f"Samples._paths.count({PACK!r})")
    assert reply["values"] == [1]  # loop() looks in the pack
    assert renardo.request("inspect", code="callable(bounce)")["values"] == [True]


def test_a_loop_take_hands_renardo_its_buffer_under_the_files_name(renardo):
    """What makes a take seamless: loop("rec/…") finds the placeholder file
    and takes the recording's buffer from Renardo's list, without loading."""
    code = f"""
from pathlib import Path
from types import SimpleNamespace
from jamcoder_agent import looper
path = Path({PACK!r}) / "rec" / "take9.wav"
looper.placeholder(path, 2, 48000)
num = Samples._getNextBufnum()
looper.Looper._register(Samples, path, num, 2)
found = Samples.loadBuffer("rec/take9")
seen = (found == num, Samples.getBuffer(found).channels)
sent = []
looper.Looper._free(SimpleNamespace(send=sent.append), Samples, num, 0.0)
looper.Looper._unregister(Samples, path)
gone = (str(path.absolute()) in Samples._fn_to_buf, Samples._buffers[num], path.exists())
"""
    assert renardo.request("exec", code=code)["ok"]
    for name, wanted in (("seen", [True, 2]), ("gone", [False, "None", False])):
        reply = renardo.request("inspect", code=name)  # a tuple shows as a pattern would
        assert reply["values"][: reply["length"]] == wanted
    answer = renardo.request("loop_record", action="start", bars=1, click=False)
    assert answer["ok"] and answer["sample"] == "rec/take1" and answer["beats"] == 4
    again = renardo.request("loop_record", action="start")
    assert not again["ok"] and "one at a time" in str(again)
    assert renardo.request("loop_record", action="cancel")["cancelled"] is True


def test_find_sample_finds_what_loop_plays(renardo):
    folder = Path(PACK) / "loops"
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / "beat7.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0" * 100)
    found = renardo.request("find_sample", name="loops/beat7")
    assert found["ok"] and found["path"] == str(folder / "beat7.wav")
    assert renardo.request("find_sample", name="loops/no_such_file_here")["path"] == ""


def test_the_loopers_live_monitor_is_a_hidden_audioin_player(renardo):
    # what runtime._live_monitor plays: Renardo takes it, the players do not list it
    code = (
        '_jc_live = Player("_jc_live")\n'
        "_jc_live >> audioin([0], dur=4, amp=0, channel=(1, 2), pan=(-1, 1), lpf=800, room=0.4)"
    )
    assert renardo.request("exec", code=code)["ok"] is True
    time.sleep(0.3)
    assert renardo.request("players")["players"] == []
    assert renardo.request("exec", code="print(_jc_live in Clock.playing)")["ok"] is True
    renardo.request("stop_all")


def test_a_loop_backwards_begins_where_its_slice_ends(renardo):
    # loop("x", 4, dur=2, tempo=120, rate=-1) with the clock at 140: from second 3 down to 2
    code = """
class _Metro:
    bpm = 140
    def beat_dur(self, n=1):
        return 60.0 / 140 * n
_t = Player("_t")
_t.__dict__.update(metro=_Metro(), synthdef="loop", event={"tempo": 120})
_m = _t.new_message_header({"degree": 4, "buf": 1, "sus": 2, "rate": -1, "bpm": 140})
assert Player._jc_loop_back and abs(_m["pos"] - 3.0) < 1e-6, _m
"""
    reply = renardo.request("exec", code=code)
    assert reply["ok"] is True, reply


def test_a_midi_player_reports_its_notes(renardo):
    """MidiOut goes to sclang, not scsynth; its notes light up all the same."""
    is_notes = lambda m: m.get("event") == "notes"  # noqa: E731
    try:
        renardo.request("subscribe", events=["notes"])
        assert renardo.request("exec", code="m7 >> MidiOut([0, 2], dur=1/4, channel=1)")["ok"]
        mine = []
        for _ in range(6):
            event = renardo.wait(is_notes, timeout=2)
            mine += [i for i in event["items"] if i["player"] == "m7"]
            if len(mine) >= 2:
                break
        assert mine and mine[0]["synth"] == "MidiOut"
        assert {tuple(i["pitch"]) for i in mine} <= {(60.0,), (64.0,)}  # C, E
    finally:
        renardo.request("exec", code="m7.stop()")


def test_midi_out_in_a_set_writes_its_file_and_a_start_keeps_it(renardo):
    assert isinstance(renardo.request("midi_ports")["ports"], list)
    assert renardo.request("exec", code="midi_out('midi through', amsynth=1)")["ok"]
    from jamcoder_agent.runtime import _cache

    path = _cache() / "jamcoder_midi_out.scd"
    code = path.read_text()
    assert 'var routes = [[1, "amsynth"]];' in code and 'var fallback = "midi through";' in code
    path.unlink()
    assert renardo.request("midi_out")["ok"]  # the IDE after a start: the set's routing again
    assert path.read_text() == code


def test_a_cued_player_ends_in_the_cue_pair(renardo):
    assert renardo.request("cue", players=["c1"], on=True)["ok"] is True
    code = (
        "import jamcoder_agent.cue as cue\n"
        "found = cue.ACTIVE\n"
        "assert found.names == {'c1'}, found.names\n"
        "found.ready, sent = True, []\n"
        "found._send = sent.append\n"
        "with found.building('c1'):\n"
        "    msg, node = Clock.server.get_exit_node(0, 66, 10, {'sus': 1})\n"
        "assert cue.EXIT in str(msg) and node > 0, str(msg)\n"
        "msg, _ = Clock.server.get_exit_node(0, 66, 10, {'sus': 1})\n"
        "assert 'makeSound' in str(msg), str(msg)\n"
        "found.ready = False"
    )
    assert renardo.request("exec", code=code)["ok"] is True
    assert renardo.request("cue_stop")["stopped"] == ["c1"]
    assert renardo.request("exec", code="assert not cue.ACTIVE.names")["ok"] is True


def test_the_previews_stay_cued_after_they_stop(renardo):
    assert renardo.request("cue", players=["@preview"], on=True)["ok"] is True
    assert renardo.request("play_sample", char="x", index=0, pack=0)["ok"] is True
    assert renardo.request("stop_preview")["ok"] is True
    time.sleep(0.5)  # a few polls: tidy() leaves a source alone
    code = (
        "import jamcoder_agent.cue as cue\n"
        "assert cue.ACTIVE.cued(cue.PREVIEW) and '@preview' in cue.ACTIVE.names\n"
        "assert cue.PREVIEW in globals()"
    )
    assert renardo.request("exec", code=code)["ok"] is True
    assert renardo.request("cue", players=["@preview"], on=False)["ok"] is True
    assert renardo.request("exec", code="assert not cue.ACTIVE.names")["ok"] is True


def test_an_own_synth_is_registered_as_renardos(renardo):
    code = "SynthDef.new(\\jcfluffy, { |bus=0| ReplaceOut.ar(bus, In.ar(bus, 2)) }).add;"
    # no server: it waits for the def, then says it is not loaded (with one: loaded)
    reply = renardo.result(renardo.send("load_synth", name="jcfluffy", code=code), timeout=20)
    assert reply["ok"] is True or "not loaded" in reply["error"]["message"]
    check = (
        "assert 'jcfluffy' in SynthDefs and SynthDefs['jcfluffy'] is jcfluffy\n"
        "assert jcfluffy.filename.endswith('own_synths/jcfluffy.scd')"
    )
    assert renardo.request("exec", code=check)["ok"] is True
    names = {s["name"]: s for s in renardo.request("list_synths")["synths"]}
    assert names["jcfluffy"]["params"][0][0] == "bus"
    reply = renardo.request("load_synth", name="pluck", code=code.replace("jcfluffy", "pluck"))
    assert "Renardo's own" in reply["error"]["message"]


def test_a_phase_counts_a_players_pattern_from_its_origin(renardo):
    """phase: the pattern's first event falls on origin + k * length, not on
    a multiple of its length from beat 0; 0 takes it out."""
    assert renardo.request("phase", player="q7", origin=4)["ok"] is True  # an empty player
    assert renardo.request("exec", code="q7 >> pluck([0, 1, 2], dur=4, amp=0)")["ok"]
    time.sleep(0.2)
    # event n of the 3 (4 beats each) falls on 4 + 12 k + 4 (n % 3), however far it ran
    check = "assert (q7.event_index - 4 - 4 * (q7.event_n % 3)) % 12 == 0, q7.event_index"
    result = renardo.request("exec", code=check)
    assert result["ok"] is True, result
    answer = renardo.request("phase", player="q8", origin=0, next_bar=True)
    assert answer["ok"] and answer["origin"] > 0 and answer["origin"] % 4 == 0  # the next bar
    assert renardo.request("phase", player="q7", origin=0)["ok"] is True
    assert renardo.request("exec", code="assert 'count' not in q7.__dict__\nq7.stop()")["ok"]
    # join: started at once, its next event in step, not at the next bar
    assert renardo.request("phase", player="q6", origin=4, join=True)["ok"] is True
    code = (
        "_b = Clock.now()\nq6 >> pluck([0, 1, 2, 3], dur=1, amp=0)\n"
        "assert _b <= q6.event_index < _b + 1.01, (_b, q6.event_index)\nq6.stop()"
    )
    result = renardo.request("exec", code=code)
    assert result["ok"] is True, result


def test_the_bounce_window_plans_starts_and_hears_how_it_ends(renardo):
    """Without a SuperCollider of its own the bounce cannot record: it says so
    as a `bounce` event, and plan and cancel answer as the window needs."""
    is_bounce = lambda m: m.get("event") == "bounce"  # noqa: E731
    try:
        renardo.request("subscribe", events=["bounce"])
        assert renardo.request("exec", code="b7 >> pluck([0, 2, 4], dur=1/4)")["ok"]
        plan = renardo.request("bounce", action="plan", players=["b7", "zz"], dur=4,
                               filename="window_test", path="loops")  # fmt: skip
        assert plan["players"] == [{"name": "b7", "playing": True},
                                   {"name": "zz", "playing": False}]  # fmt: skip
        assert plan["cycle"] == 0.75 and plan["fits"] == 12.0
        assert plan["target"] == str(Path(PACK) / "loops" / "window_test.wav")
        assert not plan["exists"] and not plan["busy"]
        assert "dur=3 loops seamlessly" in plan["hint"]
        started = renardo.request("bounce", action="start", players=["b7"], dur=12,
                                  filename="window_test", path="loops")  # fmt: skip
        assert started["ok"] and started["path"].endswith("window_test.wav")
        event = renardo.wait(is_bounce, timeout=15)
        assert event["state"] == "failed" and event["reason"]
        assert not renardo.request("bounce", action="cancel")["cancelled"]  # it is over
        refused = renardo.request("bounce", action="start", players=["zz"], dur=4)
        assert not refused["ok"] and "zz not playing" in refused["error"]["message"]
        refused = renardo.request("bounce", action="start", players=["zz"], dur=4,
                                  code={"zz": "zz >> pluck([0])"})  # fmt: skip
        assert not refused["ok"]  # its copy would be heard: not without the engine's synths
        assert "synths are not ready" in refused["error"]["message"]
        assert not renardo.request("inspect", code="_jcb_zz.isplaying")["ok"]  # none made
        refused = renardo.request("bounce", action="start", players=["nope"], dur=4)
        assert not refused["ok"] and "no player nope" in refused["error"]["message"]
    finally:
        renardo.request("subscribe", events=[])
        renardo.request("exec", code="b7.stop()")
