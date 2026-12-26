"""LivePlay with a stand-in voice; the real bundle path is checked by
scripts/live_play_check.py under Renardo's own Python."""

import types

import pytest

from jamcoder_agent import protocol
from jamcoder_agent.controllers import live_play as lp


class FakeVoice:
    def __init__(self):
        self.synth_name = None
        self.params = {}
        self.played = []
        self.released = []
        self.fades = []
        self.next_group = 1000
        self.now = 0.0  # the beat one hears, set by the test
        self.gates = set()  # synths the server has a gate variant of

    def beat(self):
        return self.now

    def bar_length(self):
        return 4.0

    def configure(self, synth, params, replace):
        if replace:
            self.params = {}
        self.synth_name = synth
        self.params.update(params)

    def play(self, note, gain, sus_beats=None, gate=False, at=0.0):
        self.next_group += 1
        self.played.append((note, round(gain, 3), sus_beats) + (("gate",) if gate else ()))
        return self.next_group

    def can_gate(self):
        return self.synth_name in self.gates

    def release(self, group, seconds=0.0):
        self.released.append(group)
        self.fades.append(seconds)


def msg(**kw):
    return types.SimpleNamespace(**kw)


@pytest.fixture
def kb():
    voice = FakeVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet", amp=0.8)
    yield k
    k.close()


def test_choose_port():
    names = [
        "Midi Through:Midi Through Port-0 14:0",
        "nanoKONTROL2:nanoKONTROL2 _ CTRL 24:0",
        "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 28:0",
    ]
    assert lp.choose_port(names).startswith("Keystation")
    assert lp.choose_port(names[:2]) is None
    assert lp.choose_port(names, "nanokontrol").startswith("nanoKONTROL2")
    assert lp.choose_port(names, "launchkey") is None
    # the settings store the full name; ALSA's numbers at its end change with every start
    stored = names[-1].rsplit(" ", 1)[0] + " 99:0"
    assert stored not in names and lp.choose_port(names, stored) == names[-1]
    assert lp.choose_port(["Midi Through", "Arturia"]) == "Arturia"


def test_velocity_and_freq():
    assert lp.velocity_gain(127, 1) == 1
    assert lp.velocity_gain(0, 0) == 1
    assert lp.velocity_gain(64, 0.5) == pytest.approx(0.5 + 0.5 * 64 / 127)
    assert lp.midi_to_freq(69) == 440
    assert lp.midi_to_freq(81) == pytest.approx(880)


def test_note_on_off_without_hold(kb):
    kb.hold = False  # the synth's own length
    kb._on_midi(msg(type="note_on", note=60, velocity=127))
    kb._on_midi(msg(type="note_off", note=60, velocity=0))
    assert kb._voice.played == [(60, 1.0, None)]
    assert kb._voice.released == []


def test_hold_releases_each_note(kb):
    assert kb.hold  # the default: a note lasts as long as its key
    kb.transpose = 12
    kb._on_midi(msg(type="note_on", note=60, velocity=127))
    kb._on_midi(msg(type="note_on", note=64, velocity=127))
    kb._on_midi(msg(type="note_on", note=60, velocity=0))  # running status note-off
    assert kb._voice.played[0] == (72, 1.0, None)  # pluck dies away: its own length
    assert kb._voice.released == [1001] and kb._voice.fades == [lp.RELEASE_SECONDS]
    kb.hold = False  # switched off while a key is down: that note still ends
    kb._on_midi(msg(type="note_off", note=64, velocity=0))
    assert kb._voice.released == [1001, 1002]
    kb.hold = True
    kb.note(67)
    kb.panic()  # at once, no fade
    assert kb._voice.released == [1001, 1002, 1003] and kb._voice.fades[-1] == 0.0


def test_held_keys_gate_stretch_or_die_away_by_synth(kb):
    voice = kb._voice
    kb.synth("strings")  # no gate variant, stretches cleanly: drawn out
    kb.note(60, 127)
    voice.gates.add("pads")
    kb.synth("pads")
    kb.note(62, 127)
    assert voice.played[-2] == (60, 1.0, kb.max_hold_beats)
    assert voice.played[-1] == (62, 1.0, None, "gate")
    kb.synth("bbass")  # a long sus opens its filter wide: its own length
    kb.note(63, 127)
    assert voice.played[-1] == (63, 1.0, None)
    kb.hold = False
    kb.note(64, 127)
    assert voice.played[-1] == (64, 1.0, None)  # without hold: never the gate


def test_the_sustain_pedal_keeps_let_go_keys_sounding(kb):
    kb._on_midi(msg(type="control_change", control=64, value=127))
    kb.key_down(60)
    kb.key_up(60)
    kb.key_down(62)
    kb.key_up(62)
    assert kb._voice.released == [] and kb.pedal
    kb._on_midi(msg(type="control_change", control=64, value=0))
    assert kb._voice.released == [1001, 1002] and not kb.pedal
    kb.key_down(64)
    kb.key_up(64)
    assert kb._voice.released == [1001, 1002, 1003]  # without the pedal: at once


def test_a_gate_note_is_the_same_bundle_with_the_variant():
    from jamcoder_agent.oscmsg import message, parse

    decoded = [
        "#bundle",
        0.0,
        ["/g_new", ",iii", 1005, 1, 1],
        ["/s_new", ",siiisisf", "pads", 1007, 1, 1005, "bus", 32, "amp", 1.0],
        ["/s_new", ",siiisisf", "makeSound", 1008, 1, 1005, "bus", 32, "sus", 0.5],
    ]
    data = lp.gate_bundle(decoded, "pads", "jamcoder_hold_pads")
    assert data[:16] == b"#bundle\0" + bytes(7) + b"\x01"  # at once
    first_size = int.from_bytes(data[16:20], "big")
    second = data[20 + first_size + 4 :]
    assert parse(data[20 : 20 + first_size]) == ("/g_new", [1005, 1, 1])
    address, args = parse(second)
    assert (address, args[0], args[-1]) == ("/s_new", "jamcoder_hold_pads", 1.0)
    assert isinstance(args[-1], float)  # amp 1.0 stays a float
    last = data[data.rindex(b"/s_new") :]
    assert parse(last)[1][-2:] == ["sus", lp.GATE_LIMIT_SECONDS / 8]  # not cut after 4 s
    assert lp.gate_off(1007) == lp.quietly(message("/n_set", 1007, "gate", 0))
    assert lp.QUIET in lp.gate_off(1007)  # a note that has ended already: no failure


def test_the_release_synth_follows_the_note():
    from jamcoder_agent.oscmsg import parse

    decoded = [
        "#bundle",
        0.0,
        ["/g_new", ",iii", 1005, 1, 1],
        ["/s_new", ",siiisisf", "startSound", 1006, 0, 1005, "bus", 32, "sus", 8.0],
        ["/s_new", ",siiisisf", "pads", 1007, 1, 1005, "bus", 32, "amp", 0.5],
        ["/s_new", ",siiisisf", "makeSound", 1008, 1, 1005, "bus", 32, "sus", 1.0],
    ]
    assert lp.note_nodes(decoded, "pads") == (1005, 1007, 32)
    assert lp.note_nodes(decoded, "pluck") == (1005, None, None)
    first = lp.release_packet(1007, 32, 0.2, with_def=True)
    assert first.startswith(b"/d_recv\0,bb\0") and b"/s_new" in first  # the first time
    packet = lp.release_packet(1007, 32, 0.2)
    assert packet.startswith(b"#bundle") and lp.QUIET in packet and b"/d_recv" not in packet
    assert lp.RELEASE_BYTES[:4] == b"SCgf" and lp.RELEASE_DEF.encode() in lp.RELEASE_BYTES
    start = packet[packet.index(b"/s_new") :]
    address, args = parse(start)
    assert address == "/s_new" and args[:4] == [lp.RELEASE_DEF, -1, 3, 1007]  # 3: after the synth
    assert args[4:7] == ["bus", 32, "rel"] and abs(args[7] - 0.2) < 1e-6


def test_all_notes_off_cc(kb):
    kb.note(60)
    kb._on_midi(msg(type="control_change", control=123, value=0))
    assert kb._voice.released == [1001]


def test_synth_and_set(kb):
    proxy = types.SimpleNamespace(name="pads", kwargs={"sus": 4})
    kb.synth(proxy, room=0.6)
    assert kb._voice.synth_name == "pads"
    assert kb._voice.params == {"sus": 4, "room": 0.6}
    kb.set(lpf=800)
    assert kb._voice.synth_name == "pads" and kb._voice.params["lpf"] == 800


def test_stats_and_failure_does_not_raise(kb, capsys):
    kb.note(60)
    assert kb.stats()["notes"] == 1

    def boom(*a, **k):
        raise RuntimeError("server gone")

    kb._voice.play = boom
    kb.log = "normal"
    kb.note(61)  # must not raise
    assert "note failed" in capsys.readouterr().out


def test_new_instance_closes_old():
    a = lp.LivePlay("pluck", voice=FakeVoice(), connect=False, log="quiet")
    b = lp.LivePlay("pluck", voice=FakeVoice(), connect=False, log="quiet")
    assert lp.LivePlay._active is b
    b.close()
    assert lp.LivePlay._active is None and a is not b


def test_connect_without_mido(monkeypatch, kb):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "mido":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert kb.connect() is False


def test_recording_starts_at_the_next_bar_and_returns_whole_bars(kb):
    voice = kb._voice
    voice.now = 5.0  # in the second bar: the count-in runs to beat 8
    assert kb.record("start") == {"start": 8.0, "beats_per_bar": 4.0}
    kb.key_down(50)  # during the count-in: played, not recorded
    kb.key_up(50)
    assert kb.snapshot()["recording"] == "armed" and kb.snapshot()["recorded"] == 0
    assert set(kb.snapshot()) | {"present"} == set(protocol.EVENTS["keyboard"])
    voice.now = 7.4  # more than half a beat early: still the count-in
    kb.key_down(48)
    kb.key_up(48)
    voice.now = 7.65  # an eager first note, up to half a beat early (70 BPM: 0.25 s is 0.29)
    kb.key_down(60, 90)
    voice.now = 8.65
    kb.key_up(60)
    voice.now = 9.5
    kb.key_down(64, 127)
    kb.key_down(67, 127)
    voice.now = 10.0
    kb.key_up(64)
    assert kb.snapshot()["recording"] == "on"
    voice.now = 14.5  # 67 still down: it ends with the recording (past half the bar)
    take = kb.record("stop")
    assert take["bars"] == 2 and take["beats_per_bar"] == 4.0
    notes = [(n["beat"], n["note"], n["velocity"], round(n["length"], 3)) for n in take["notes"]]
    assert notes == [(0.0, 60, 90, 1.0), (1.5, 64, 127, 0.5), (1.5, 67, 127, 5.0)]
    assert kb.snapshot()["recording"] == "" and len(voice.played) == 5  # all were heard


def test_recording_close_to_the_bar_waits_one_more_and_can_be_cancelled(kb):
    kb._voice.now = 7.5  # half a beat before the bar: too little time to get ready
    assert kb.record("start")["start"] == 12.0
    kb.key_down(60)
    assert kb.record("cancel") == {} and kb.record("stop") == {}
    kb._voice.now = 0.0
    kb.record("start")
    kb._voice.now = 4.5  # nothing played: still one bar
    assert kb.record("stop") == {"notes": [], "bars": 1, "beats_per_bar": 4.0, "start": 4.0}


class RunningVoice(FakeVoice):
    """A clock that runs: 20 beats a second from beat 5."""

    def __init__(self):
        super().__init__()
        import time

        self._time, self._t0 = time, time.monotonic()

    def beat(self):
        return 5.0 + (self._time.monotonic() - self._t0) * 20

    def bpm(self):
        return 1200.0


def test_count_in_clicks_each_beat_up_to_the_start():
    import time

    voice, click = RunningVoice(), FakeVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    k._click = click
    try:
        assert k.record("start")["start"] == 8.0
        deadline = time.monotonic() + 3  # beats 6, 7 and 8: 0.15 s, more on a busy machine
        while len(click.played) < 3 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert [note for note, _, _ in click.played] == [79, 79, lp.CLICK_HIGH]
        assert voice.played == []  # the click has its own voice
        k.record("cancel")
        start = k.record("start", click=False)["start"]
        assert start > 8.0 and start % 4 == 0  # a bar after the cancelled one
        time.sleep(0.2)
        assert len(click.played) == 3  # no click when asked for none
    finally:
        k.close()


def test_the_fade_synth_counts_as_loaded_once_the_server_says_done():
    """A def sent while scsynth still boots is lost: it is sent again."""
    import socket
    import threading

    from jamcoder_agent.oscmsg import message

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(3.0)
    got = []

    def serve():
        while len(got) < 2:
            data, sender = sock.recvfrom(65536)
            got.append(data.split(b"\0", 1)[0].decode())
            if len(got) == 2:  # the first one is lost
                sock.sendto(message("/done", "/d_recv"), sender)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    voice = object.__new__(lp.RenardoVoice)
    voice.server = types.SimpleNamespace(addr="127.0.0.1", port=sock.getsockname()[1])
    voice._release_def = False
    voice._load_release()
    thread.join(2.0)
    sock.close()
    assert got == ["/d_recv", "/d_recv"]
    assert voice._release_def


def test_pitch_and_mod_wheel_reach_the_voice(kb):
    bends, mods = [], []
    kb._voice.bend, kb._voice.modulate = bends.append, mods.append
    kb._on_midi(msg(type="pitchwheel", pitch=8191))
    kb._on_midi(msg(type="pitchwheel", pitch=-8192))
    kb._on_midi(msg(type="pitchwheel", pitch=0))
    assert bends[0] == pytest.approx(2 ** (2 / 12), rel=1e-3)
    assert bends[1] == pytest.approx(2 ** (-2 / 12)) and bends[2] == 1.0
    kb.bend_range = 12
    kb.pitch_bend(1.0)
    assert bends[-1] == pytest.approx(2.0)
    kb._on_midi(msg(type="control_change", control=1, value=127))
    kb._on_midi(msg(type="control_change", control=1, value=0))
    assert mods == [1.0, 0.0]


def test_a_note_starts_bent_with_jamcoders_start_synth():
    from jamcoder_agent.oscmsg import message, parse

    def decoded(data):  # as decodeOSC gives a message: address, tags, args
        address, args = parse(data)
        tags = "," + "".join(
            "s" if isinstance(a, str) else "f" if isinstance(a, float) else "i" for a in args
        )
        return [address, tags, *args]

    start = ("startSound", 1002, 0, 1001, "bus", 8, "sus", 4.0, "rate", 261.6)
    synth = ("pluck", 1003, 1, 1001, "bus", 8, "amp", 1.0)
    end = ("makeSound", 1004, 1, 1001, "bus", 8, "sus", 0.5)
    messages = [message("/g_new", 1001, 1, 1)] + [
        message("/s_new", *m) for m in (start, synth, end)
    ]
    note = ["#bundle", 0, *map(decoded, messages)]
    data = lp.live_bundle(note, "pluck", None, ["jamcoder_bend", 1.5, "jamcoder_mod", 0.25])
    sent = [parse(part) for part in _parts(data)]
    assert sent[1][1][:1] == [lp.LIVE_START]
    assert sent[1][1][-4:] == ["jamcoder_bend", 1.5, "jamcoder_mod", 0.25]
    assert sent[2][1][0] == "pluck" and sent[3][1][-1] == 0.5  # the rest as Renardo built it


def _parts(data):
    import struct

    out, i = [], 16
    while i < len(data):
        (size,) = struct.unpack(">i", data[i : i + 4])
        out.append(data[i + 4 : i + 4 + size])
        i += 4 + size
    return out


def test_the_volume_fader_sets_how_loud_the_keyboard_plays(kb):
    voice = kb._voice
    kb.velocity = 0  # velocity aside
    kb.note(60)
    kb._on_midi(msg(type="control_change", control=7, value=127))
    kb.note(62)
    kb._on_midi(msg(type="control_change", control=7, value=64))
    kb.note(64)
    kb._on_midi(msg(type="control_change", control=7, value=0))
    kb.note(65)  # silent: no note at all, or one at amp 0
    kb.own_volume = False  # kb.volume steers something else
    kb.note(67)
    gains = [g for _, g, *_ in voice.played]
    assert gains[:3] == [1.0, 1.0, round((64 / 127) ** 2, 3)]
    assert gains[3] == 0.0 and gains[4] == 1.0


def test_learn_names_the_keyboards_knob_and_leaves_the_sound(kb):
    heard = []
    kb.learn(lambda *found: heard.append(found))
    kb._on_midi(msg(type="control_change", control=64, value=127))  # the pedal: never
    kb._on_midi(msg(type="control_change", control=7, value=0))
    assert heard == [("cc", 7, "jckey.cc(7)")] and kb.level == 1.0  # the volume stayed
    kb._on_midi(msg(type="control_change", control=7, value=0))
    assert kb.level == 0.0 and len(heard) == 1


def test_more_keyboard_inputs_are_heard_too(kb, monkeypatch):
    import sys

    from jamcoder_agent import controllers

    opened, closed = [], []

    class Port:
        def __init__(self, name):
            self.name = name

        def close(self):
            closed.append(self.name)

    names = ["Keystation 24:0", "APC mini mk2 Control 32:0", "APC mini mk2 Notes 32:1"]
    fake = types.SimpleNamespace(
        get_input_names=lambda: names,
        open_input=lambda name, callback: opened.append(name) or Port(name),
    )
    monkeypatch.setitem(sys.modules, "mido", fake)
    monkeypatch.setattr(controllers, "keyboard_port", "keystation")
    monkeypatch.setattr(controllers, "keyboard_more", ["apc mini mk2 notes"])
    assert kb.connect()
    assert opened == ["Keystation 24:0", "APC mini mk2 Notes 32:1"]
    kb.replug(names[:2])  # the APC unplugged: its note port closes, the Keystation stays
    assert closed == ["APC mini mk2 Notes 32:1"] and kb.port_name == "Keystation 24:0"
    kb.replug(names)  # and back
    assert opened[-1] == "APC mini mk2 Notes 32:1"
    monkeypatch.setattr(controllers, "keyboard_more", [])
    kb.listen_more()  # the role taken away
    assert closed[-1] == "APC mini mk2 Notes 32:1" and not kb._more


def test_live_effects_come_on_top_of_the_synth_and_go_again():
    voice = FakeVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    try:
        k.synth("pluck", oct=4)
        k.set_fx(lpf=800, room=0.4)
        assert voice.params == {"oct": 4, "lpf": 800, "room": 0.4}
        k.synth("keys")  # another synth: the effects stay
        assert voice.synth_name == "keys" and voice.params["lpf"] == 800
        k.set_fx(room=0.2)  # lpf named no more: the synth's own again
        assert voice.params == {"room": 0.2}
        assert k.snapshot()["fx"] == {"room": 0.2}
    finally:
        k.close()


def test_a_late_stop_ends_on_the_bar_line_before():
    rec = {"start": 8.0, "bar": 4.0, "notes": [
        [8.0, 60, 100, 1.0],  # C on the one
        [14.0, 64, 100, 3.0],  # E held over the line at 16
        [15.95, 67, 100, 0.5],  # the next round's eager first note
        [16.5, 72, 100, 0.5],  # struck after the line
    ], "open": {}}  # fmt: skip
    got = lp.take(rec, 17.5)  # stopped 1.5 beats into bar 3: late
    assert got["bars"] == 2 and [n["note"] for n in got["notes"]] == [60, 64]
    assert got["notes"][1]["length"] == 2.0 and "fixed" not in got  # E ends on the line
    whole = lp.take(rec, 18.5)  # 2.5 beats in: that bar is meant, kept
    assert whole["bars"] == 3 and len(whole["notes"]) == 4
    assert lp.take({**rec, "notes": []}, 9.0)["bars"] == 1  # within the first bar: one


def test_a_take_with_a_length_stops_by_itself(monkeypatch):
    voice = FakeVoice()
    voice.bpm = lambda: 6000.0  # a beat in 10 ms
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    sent = []
    from jamcoder_agent.controllers import mapped

    monkeypatch.setattr(mapped, "emit", lambda event, **fields: sent.append((event, fields)))
    voice.now = 1.0
    assert k.record("start", click=False, bars=2)["start"] == 4.0
    voice.now = 5.0
    k.key_down(62)
    voice.now = 12.5  # past the end at 12
    for _ in range(100):
        if sent:
            break
        import time

        time.sleep(0.01)
    assert sent and sent[0][0] == "recorded"
    fields = sent[0][1]
    assert fields["bars"] == 2 and fields["fixed"] and fields["notes"][0]["length"] == 7.0
    assert k.record("stop") == {}  # over already
    k.close()


def test_the_click_counts_in_or_goes_on_through_the_take():
    class Clock:
        now = 6.5

        def beat(self):
            return Clock.now

        def bpm(self):
            return 60000.0  # no real waiting

    class Voice:
        def __init__(self):
            self.played = []

        def play(self, note, gain):
            self.played.append(note)
            Clock.now = math.floor(Clock.now) + 1  # the beat it clicked on has come

    import math

    low, high = lp.CLICK_LOW, lp.CLICK_HIGH
    voice = Voice()
    lp.count_in(Clock(), voice, 8.0, 4.0, lambda: True)
    assert voice.played == [low, high]  # beats 7 and 8 (the one of the take)
    Clock.now, voice.played = 6.5, []
    lp.count_in(Clock(), voice, 8.0, 4.0, lambda: len(voice.played) < 6, through=True)
    assert voice.played == [low, high, low, low, low, high]  # on past the start: 9 … 12
    assert lp.clicks(True) == "count-in" and lp.clicks(False) == "off"
    assert lp.clicks("through") == "through" and lp.clicks("?") == "count-in"


def test_bridge_notes_loop_a_take_from_its_origin():
    notes = [{"beat": 0.0, "note": 60, "velocity": 100, "length": 1.0},
             {"beat": 2.0, "note": 62, "velocity": 90, "length": 0.5}]  # fmt: skip
    assert lp.bridge_notes(notes, 8.0, 4.0, 12.5, 18.0) == [
        (14.0, 62, 90, 0.5), (16.0, 60, 100, 1.0)]  # fmt: skip
    assert lp.bridge_notes(notes, 8.0, 4.0, 12.0, 12.0) == []


def test_a_looped_take_plays_on_from_its_end_until_its_player_takes_over():
    """The live voice plays the next round at once (Renardo starts the
    take's player a little later); from the handover the player plays."""
    import time

    voice = RunningVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    try:
        assert k.record("start", click="off", loop=True)["start"] == 8.0
        k._rec["notes"] = [(8.0, 60, 127, 1.0), (10.0, 62, 127, 1.0)]
        while voice.beat() < 12.2:  # stopped a little late: the take ends on 12
            time.sleep(0.01)
        assert k.record("stop")["bars"] == 1
        k.handover(16.0)  # its player plays from 16
        while voice.beat() < 21:
            time.sleep(0.02)
        assert [note for note, *_ in voice.played] == [62]  # 14 by the bridge
        k.record("start", click="off")  # no loop: no bridge
        k._rec["notes"] = [(voice.beat() + 0.1, 60, 127, 1.0)]
        k.record("stop")
        assert k._bridge is None
    finally:
        k.close()


def test_the_metronome_clicks_every_beat_until_off_and_a_take_adds_none():
    import time

    voice, click = RunningVoice(), FakeVoice()
    k = lp.LivePlay("pluck", voice=voice, connect=False, log="quiet")
    k._click = click
    try:
        assert k.metronome(True) == {"on": True}
        deadline = time.monotonic() + 2
        while len(click.played) < 4 and time.monotonic() < deadline:
            time.sleep(0.01)
        notes = [note for note, *_ in click.played[:4]]
        assert lp.CLICK_HIGH in notes and lp.CLICK_LOW in notes  # the one is higher
        k.record("start")  # its count-in would click on the same beats: it does not
        assert sum(t.name == "live-count-in" for t in __import__("threading").enumerate()) == 0
        k.record("cancel")
        assert k.metronome(False) == {"on": False}
        time.sleep(0.1)
        count = len(click.played)
        time.sleep(0.2)  # 4 beats
        assert len(click.played) == count
    finally:
        k.close()
