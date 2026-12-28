"""Bouncing players into samples: the parts without Renardo."""

import math
import socket
import struct
import threading
import types
from fractions import Fraction
from pathlib import Path

import pytest

from jamcoder_agent import bounce
from jamcoder_agent.oscmsg import message, parse

NONALPHA = {"-": "hyphen", "&": "ampersand"}


def test_the_pack_is_next_to_the_recordings(tmp_path):
    assert bounce.pack_root({}, tmp_path) == tmp_path / "JamCoder" / "samples"
    (tmp_path / "Music").mkdir()
    assert bounce.pack_root({}, tmp_path) == tmp_path / "Music" / "JamCoder" / "samples"
    assert bounce.pack_root({"JAMCODER_SAMPLES": "/x/y"}, tmp_path) == Path("/x/y")


def test_a_character_goes_where_renardo_keeps_its_own():
    root = Path("/pack")
    assert bounce.folder_for("x", root, NONALPHA) == root / "x" / "lower"
    assert bounce.folder_for("X", root, NONALPHA) == root / "x" / "upper"
    assert bounce.folder_for("-", root, NONALPHA) == root / "_" / "hyphen"
    assert bounce.folder_for("loops", root, NONALPHA) == root / "loops"
    assert bounce.folder_for("loops/drums", root, NONALPHA) == root / "loops" / "drums"
    assert bounce.folder_for("/abs/where", root, NONALPHA) == Path("/abs/where")
    assert bounce.folder_for(None, root, NONALPHA) == root


def test_file_names():
    assert bounce.file_name("kick", []) == "kick.wav"
    assert bounce.file_name("kick.aiff", []) == "kick.aiff"
    assert bounce.file_name("../up/kick.wav", []) == "kick.wav"  # the name only
    assert bounce.file_name(None, ["p1", "d1"], 0).startswith("p1-d1-")


def test_samples_in_renardos_order(tmp_path):
    for name in ("b.wav", "a.WAV", "c.txt", "Placeholder.wav", "d.flac"):
        (tmp_path / name).write_bytes(b"")
    names = [Path(p).name for p in bounce.sound_files(tmp_path)]
    assert names == ["a.WAV", "b.wav", "d.flac"]
    assert bounce.sound_files(tmp_path / "none") == [] == bounce.sound_files(None)


def test_exact_frames_and_a_timed_bundle():
    assert bounce.frames_for(4, 120, 48000) == 96000
    assert bounce.frames_for(1, 130, 44100) == round(44100 * 60 / 130)
    data = bounce.bundle(1.5, message("/x", 1))
    assert data[:8] == b"#bundle\0"
    seconds, fraction = struct.unpack_from(">II", data, 8)
    assert seconds == 1 + bounce.NTP_OFFSET and fraction == 1 << 31
    assert parse(data[20:]) == ("/x", [1])


def test_the_tap_sits_at_the_tail_of_the_notes_group():
    note = [
        ["/g_new", 1005, 1, 1],
        ["/s_new", "pluck", 1007, 1, 1005, "bus", 12, "freq", 440.0],
        ["/s_new", "makeSound", 1008, 1, 1005, "bus", 12, "sus", 1.0],
    ]
    assert bounce.tap_args(note, 96) == [bounce.TAP, -1, 1, 1005, "bus", 12, "out", 96]
    assert bounce.tap_args(note[:2], 96) is None  # no makeSound: MIDI or so
    cued = [*note[:2], ["/s_new", "jamcoder_makesound_cue", 1008, 1, 1005, "bus", 12, "out", 2]]
    assert bounce.tap_args(cued, 96) == [bounce.TAP, -1, 1, 1005, "bus", 12, "out", 96]
    assert bounce.tap_args([], 96) is None


def test_players_out_of_groups_and_lists():
    p1, p2, p3 = object(), object(), object()
    group = types.SimpleNamespace(players=[p1, p2])
    assert bounce.players_in([group, [p3, p1]]) == [p1, p2, p3]


def status_reply(rate):
    tags = b",iiiiiffdd\0\0"
    return (
        b"/status.reply\0\0\0" + tags + struct.pack(">iiiiiffdd", 1, 0, 0, 2, 9, 1, 2, rate, rate)
    )


def test_the_server_tells_its_rate_and_syncs():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))

    def serve():
        for _ in range(2):
            data, sender = sock.recvfrom(1024)
            if data.startswith(b"/status"):
                sock.sendto(status_reply(48000.0), sender)
            else:
                sock.sendto(message("/synced", parse(data)[1][0]), sender)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    server = bounce.Server("127.0.0.1", sock.getsockname()[1])
    try:
        assert server.sample_rate() == 48000.0
        assert server.synced(1.0)
    finally:
        server.close()
        thread.join(1)
        sock.close()


class FakeMessage:
    def __init__(self, address, *args):
        self.address, self.args = address, list(args)

    def values(self):
        return self.args

    def append(self, args):
        self.args.extend(args)


class FakeBundle(list):
    def values(self):
        return list(self)


def fake_renardo(tmp_path, monkeypatch):
    """A namespace with just what the bouncer touches."""
    osc3 = types.ModuleType("renardo_lib.OSC3")
    osc3.OSCMessage = FakeMessage
    monkeypatch.setitem(__import__("sys").modules, "renardo_lib.OSC3", osc3)

    class Player:
        def __init__(self, name):
            self.id = name

        def push_osc_to_server(self, packet, timestamp):
            return server.get_bundle("pluck", packet, timestamp)

    class Server:
        max_busses, addr, port = 1024, "127.0.0.1", 9

        def get_bundle(self, synth, packet, timestamp=0):
            return FakeBundle([
                FakeMessage("/g_new", 1005, 1, 1),
                FakeMessage("/s_new", "makeSound", 1008, 1, 1005, "bus", 12, "sus", 1.0),
            ])  # fmt: skip

        def loadSynthDef(self, path):
            loaded.append(path)

    class Samples:
        _paths = []
        _fn_to_buf = {}

        def getBufferFromSymbol(self, symbol, spack=0, index=0):
            return ("renardo", symbol, index)

        def _allocateAndLoad(self, path):
            return ("ours", path)

        def addAPath(self, path):
            self._paths.append(path)

    loaded = []
    server = Server()
    namespace = {"Player": Player, "Clock": types.SimpleNamespace(server=server),
                 "Samples": Samples()}  # fmt: skip
    bouncer = bounce.Bouncer(namespace, lambda *a: None, tmp_path / "cache", tmp_path / "pack")
    bouncer.renardo_files = lambda char: ["/renardo/x/lower/0_kick.wav"]
    return bouncer, namespace, loaded


def test_only_a_bounced_players_notes_get_the_tap(tmp_path, monkeypatch):
    bouncer, namespace, loaded = fake_renardo(tmp_path, monkeypatch)
    bouncer.install()
    assert loaded and Path(loaded[0]).read_text() == bounce.SCD
    p1, p2 = namespace["Player"]("p1"), namespace["Player"]("p2")
    bouncer.bus = 1022
    bouncer.tapping = {id(p1)}
    tapped = p1.push_osc_to_server({}, 0)
    assert tapped[-1].address == "/s_new" and tapped[-1].args[0] == bounce.TAP
    assert tapped[-1].args[-1] == 1022
    assert len(p2.push_osc_to_server({}, 0)) == 2  # the others as ever


def test_spack_plays_from_a_sample_pack_and_0_stays_renardos(tmp_path, monkeypatch):
    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    renardo = tmp_path / "renardo_samples"
    (renardo / "0_foxdot_default").mkdir(parents=True)
    extra = renardo / "2_extra" / "x" / "lower"
    extra.mkdir(parents=True)
    (extra / "b.wav").write_bytes(b"")
    (extra / "a.wav").write_bytes(b"")
    monkeypatch.setattr(bounce, "renardo_samples", lambda: renardo)
    said = []
    bouncer.log = lambda text, level: said.append(text)
    bouncer.nonalpha = NONALPHA
    bouncer._hook_samples()
    samples = namespace["Samples"]
    ours = tmp_path / "pack" / "x" / "lower"
    ours.mkdir(parents=True)
    (ours / "bounce.wav").write_bytes(b"")
    assert samples.getBufferFromSymbol("x", 0, 0) == ("renardo", "x", 0)  # Renardo's own way
    assert samples.getBufferFromSymbol("x", 1, 0) == ("ours", str(ours / "bounce.wav"))
    assert samples.getBufferFromSymbol("x", 2.0, 1) == ("ours", str(extra / "b.wav"))
    assert samples.getBufferFromSymbol("x", 2, 2)[1].endswith("a.wav")  # round again
    assert samples.getBufferFromSymbol("o", 1, 0) == ("renardo", "o", 0)  # none of its own
    assert samples.getBufferFromSymbol("x", 7, 0) == ("renardo", "x", 0)  # no such pack
    assert bouncer.files("x") == [
        (0, "/renardo/x/lower/0_kick.wav"),
        (1, str(ours / "bounce.wav")),
        (2, str(extra / "a.wav")),
        (2, str(extra / "b.wav")),
    ]
    assert samples._paths == [str(tmp_path / "pack")]  # loop() looks there too
    samples.getBufferFromSymbol("x", 0, 1)  # an old set: its file counted on after Renardo's
    samples.getBufferFromSymbol("x", 0, 1)
    assert said == ["x: sample=1 is past Renardo's 1 files; yours are spack=1, sample=0 and on"]


def test_the_jamcoder_pack_takes_the_next_number_renardo_leaves_free(tmp_path):
    renardo = tmp_path / "samples"
    for name in ("0_foxdot_default", "1_theirs", "2_more", "notes"):
        (renardo / name).mkdir(parents=True)
    (renardo / "3_file.txt").write_text("")
    packs, own = bounce.pack_folders(renardo, tmp_path / "pack")
    assert own == 3 and packs == {
        1: renardo / "1_theirs",
        2: renardo / "2_more",
        3: tmp_path / "pack",
    }
    assert bounce.pack_folders(None, tmp_path / "pack") == ({1: tmp_path / "pack"}, 1)


def test_loop_folders_for_the_browser(tmp_path):
    pack, renardo = tmp_path / "pack", tmp_path / "renardo_loops"
    for folder, name in ((pack / "loops", "groove.wav"), (pack / "loops" / "drums", "fill.wav"),
                         (pack / "x" / "lower", "kick.wav"), (pack, "top.wav"),
                         (renardo, "amen.wav")):  # fmt: skip
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"")
    found = bounce.loop_folders([(renardo, False), (pack, True)], skip=pack)
    assert list(found) == ["renardo_loops/", "pack/", "loops/", "loops/drums/"]  # not x/lower
    assert found["loops/drums/"]["files"][0]["loop"] == "loops/drums/fill"
    assert found["pack/"]["files"][0]["loop"] == "top"
    assert found["loops/"]["own"] and not found["renardo_loops/"]["files"][0]["own"]


def test_a_bounce_loads_the_defs_again_when_the_server_lost_them(tmp_path, monkeypatch):
    bouncer, _, loaded = fake_renardo(tmp_path, monkeypatch)

    class Probe:
        def __init__(self, known_after):
            self.asked, self.known_after = 0, known_after

        def has(self, name):
            assert name == bounce.RECORD  # not the tap: the meters load one of their own
            self.asked += 1
            return None if self.known_after is None else self.asked > self.known_after

    assert bouncer.defs_ready(Probe(0), sleep=lambda s: None) and not loaded
    assert bouncer.defs_ready(Probe(3), sleep=lambda s: None) and len(loaded) == 1
    assert not bouncer.defs_ready(Probe(10_000), sleep=lambda s: None) and len(loaded) == 2
    assert bouncer.defs_ready(Probe(None), sleep=lambda s: None) is None  # no server


class FakePattern:
    """Like Renardo's Pattern: len() is the laced length, [i] the i-th value."""

    def __init__(self, *data):
        self.data = list(data)

    def __len__(self):
        inner = 1
        for item in self.data:
            if isinstance(item, FakePattern):
                inner = math.lcm(inner, len(item))
        return len(self.data) * inner

    def __getitem__(self, i):
        item = self.data[i % len(self.data)]
        return item[i // len(self.data)] if isinstance(item, FakePattern) else item


class FakeVar:
    def __init__(self, values, dur):
        self.values, self.dur = FakePattern(*values), FakePattern(*dur)


class FakeRandom:
    func, cache = None, {}


def test_how_long_a_player_takes_to_come_round():
    from fractions import Fraction

    cycle = bounce.player_cycle
    three = {"degree": FakePattern(0, 2, 4), "dur": FakePattern(0.25)}
    assert cycle(three) == Fraction(3, 4)  # Sebastian's bass: C E G in sixteenths
    assert cycle({"degree": FakePattern(0, 2, 4, 7), "dur": FakePattern(1, 0.5)}) == 3
    laced = {"degree": FakePattern(0, FakePattern(1, 2)), "dur": 0.5}  # 0 1 0 2
    assert cycle(laced) == 2
    assert cycle({"degree": FakePattern(0, 3), "dur": 4, "amp": FakePattern(1, 0.5, 0.5)}) == 24
    chords = {"degree": FakePattern(FakeVar([0, 3], [4])), "dur": 1}  # changes every 4 beats
    assert cycle(chords) == 8
    assert cycle({"degree": FakePattern(0), "dur": FakePattern(0.5), "x": FakeRandom()}) is None
    assert cycle({"dur": FakePattern(FakeVar([1, 2], [4]))}) is None  # dur that moves in time


def test_the_log_says_when_a_bounce_will_jump_at_its_seam():
    from fractions import Fraction

    hint = bounce.cycle_hint
    assert hint("p1", Fraction(3, 4), 4, 4) == (
        "bounce: p1 repeats every 0.75 beats, not in 4: dur=3 loops seamlessly,"
        " dur=12 with the bar too"
    )
    assert hint("p1", Fraction(2), 4, 4) == ""  # fits
    assert hint("p1", None, 4, 4) == ""  # cannot be said
    assert hint("d1, p1", Fraction(6), 4, 4).endswith(
        "dur=6 loops seamlessly, dur=12 with the bar too"
    )
    assert (
        hint("p1", Fraction(3), 4, 3)
        == "bounce: p1 repeats every 3 beats, not in 4: dur=3 loops seamlessly"
    )
    assert hint("p1", Fraction(97), 4, 4).endswith("the loop will jump at its seam")


def test_a_stopped_player_is_not_bounced(tmp_path, monkeypatch):
    """It would record silence over a good file."""
    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    p1, p2 = namespace["Player"]("p1"), namespace["Player"]("p2")
    p2.isplaying = False
    with pytest.raises(ValueError, match="p2 not playing"):
        bouncer(p1, p2, dur=4)
    assert not bouncer.busy


def test_tapped_notes_are_counted(tmp_path, monkeypatch):
    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    bouncer.install(load=False)
    p1 = namespace["Player"]("p1")
    bouncer.bus = 1022
    bouncer.tapping = {id(p1)}
    p1.push_osc_to_server({}, 0)
    p1.push_osc_to_server({}, 0)
    assert bouncer.taps == 2


def test_a_bounce_starts_where_its_loop_will_start():
    """loop(name, dur=8) plays on beats 8 divides: the bounce of p1 at beat
    1676 was a bar off."""
    assert bounce.start_beat(1676, 8) == 1680
    assert bounce.start_beat(1676, 4) == 1676
    assert bounce.start_beat(1677, 3) == 1677
    assert bounce.start_beat(1676, 1.5) == 1677
    assert bounce.start_beat(1676.5, 0.5) == 1676.5


def test_a_bounce_starts_on_a_bar_and_where_the_patterns_begin():
    assert bounce.start_beat(1677, 3, bar=4) == 1680  # 3 and the bar: every 12
    assert bounce.start_beat(1676, 4, bar=4, cycle=Fraction(8)) == 1680  # chord 1, not 3
    assert bounce.start_beat(1676, 4, bar=4, cycle=Fraction(3, 4)) == 1680  # 12 beats
    assert bounce.start_beat(1676, 4, bar=4, cycle=Fraction(64)) == 1676  # too long a wait


def test_the_fewest_bars_that_loop_seamlessly():
    from fractions import Fraction

    fits = bounce.fitting_dur
    assert fits(Fraction(3, 4), 4, 4) == 12.0  # three sixteenths: three bars
    assert fits(Fraction(2), 4, 4) == 4.0  # a bar at least
    assert fits(Fraction(8), 4, 4) == 8.0
    assert fits(Fraction(128), 4, 4) == 128.0  # up to SUGGEST_MAX: until they come round
    assert fits(None, 4) is None and fits(Fraction(257), 4) is None
    assert fits(Fraction(300), 4, 4, longest=Fraction(6)) == 12.0  # else the longest one
    assert fits(None, 4, 4, longest=Fraction(16)) == 16.0


def test_the_window_plans_a_bounce_by_the_players_names(tmp_path, monkeypatch):
    import types as _types

    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    namespace["Clock"].bar_length = lambda: 4
    p1, d1 = namespace["Player"]("p1"), namespace["Player"]("d1")
    p1.isplaying, p1.attr = True, {"degree": FakePattern(0, 2, 4), "dur": FakePattern(0.25)}
    d1.isplaying, d1.attr = False, {}
    namespace.update(p1=p1, d1=d1, x=_types.SimpleNamespace())
    plan = bouncer.plan(["p1", "d1"], dur=4, filename="bass", path="loops")
    assert plan["players"] == [{"name": "p1", "playing": True}, {"name": "d1", "playing": False}]
    assert plan["cycle"] == 0.75 and plan["fits"] == 12.0
    d1.attr = {"degree": FakePattern(0, 1), "dur": FakePattern(5)}  # stopped: what it played last
    assert bouncer.plan(["p1", "d1"], dur=4)["fits"] == 60.0  # 0.75 and 10 come round in 15 bars
    d1.synthdef = None  # as Renardo's Player before it ever played: its attributes are defaults
    assert bouncer.plan(["p1", "d1"], dur=4)["fits"] == 12.0
    assert plan["hint"].startswith("p1 repeats every 0.75 beats")
    assert plan["target"] == str(tmp_path / "pack" / "loops" / "bass.wav")
    assert not plan["exists"] and not plan["busy"]
    (tmp_path / "pack" / "loops").mkdir(parents=True)
    (tmp_path / "pack" / "loops" / "bass.wav").write_bytes(b"")
    assert bouncer.plan(["p1"], dur=12, filename="bass", path="loops")["exists"]
    assert bouncer.plan(["p1"], dur=12)["hint"] == ""  # it fits
    with pytest.raises(ValueError, match="no player x"):
        bouncer.start(["x"], 4)


def test_a_bounce_under_way_can_be_cancelled(tmp_path, monkeypatch):
    import time as _time

    bouncer, _, _ = fake_renardo(tmp_path, monkeypatch)
    told = []
    bouncer.emit = lambda event, **fields: told.append((event, fields))
    assert not bouncer.cancel()  # nothing under way
    bouncer.busy = True
    assert bouncer.cancel()
    began = _time.time()
    assert not bouncer._wait(began + 5)  # wakes at once, cancelled
    assert _time.time() - began < 1
    bouncer._tell("cancelled", path="/x.wav")
    assert told == [("bounce", {"state": "cancelled", "path": "/x.wav"})]


def test_a_stopped_player_is_bounced_from_a_hidden_copy_nobody_hears(tmp_path, monkeypatch):
    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    Player = namespace["Player"]
    Player.isplaying = False
    Player.stop = lambda self: setattr(self, "isplaying", False)
    namespace["Clock"].bar_length = lambda: 4
    p1 = namespace["p1"] = Player("p1")
    ran, silenced = [], []

    def run(code):
        ran.append(code)
        namespace["_jcb_p1"].isplaying = True  # as `>>` does

    bouncer.run_code = run
    bouncer.silence = lambda names, out: silenced.append((list(names), out)) or True
    bouncer._run = lambda *args: None  # no server: what the bounce plays is enough here
    with pytest.raises(ValueError, match="p1 not playing"):
        bouncer.start(["p1"], 4)  # no line to play
    path = bouncer.start(["p1"], 4, code={"p1": "p1 >> pluck([0])"})
    copy = namespace["_jcb_p1"]
    assert ran == ["_jcb_p1 >> pluck([0])"] and copy.isplaying and not p1.isplaying
    assert silenced == [(["_jcb_p1"], bouncer.silent_bus)] and bouncer.silent_bus == 1020
    assert bouncer.tapping == set() and bouncer.busy  # _run would tap from its bar
    assert Path(path).name.startswith("p1-")  # named after the player, not the copy
    bouncer._stop_started()  # as _run does at its end
    assert not copy.isplaying and silenced[-1] == (["_jcb_p1"], None) and not bouncer.labels


def test_a_copys_line():
    assert bounce.copy_line("p1 >> pluck([0])", "p1", "_jcb_p1") == "_jcb_p1 >> pluck([0])"
    assert bounce.copy_line("p11 >> pluck()", "p1", "_jcb_p1") is None


def test_a_playing_player_too_is_bounced_from_its_copy_when_asked(tmp_path, monkeypatch):
    bouncer, namespace, _ = fake_renardo(tmp_path, monkeypatch)
    Player = namespace["Player"]
    Player.isplaying = True
    Player.stop = lambda self: setattr(self, "isplaying", False)
    namespace["Clock"].bar_length = lambda: 4
    p1 = namespace["p1"] = Player("p1")
    ran = []
    bouncer.run_code = ran.append
    bouncer.silence = lambda names, out: True
    bouncer._run = lambda *args: None
    bouncer.start(["p1"], 4, code={"p1": "p1 >> pluck([0, 2])"}, copy=True)
    assert ran == ["_jcb_p1 >> pluck([0, 2])"] and p1.isplaying  # the one heard plays on
    bouncer._stop_started()
    assert p1.isplaying and not namespace["_jcb_p1"].isplaying


def test_the_recorder_writes_only_when_told_to():
    assert "|in = 0, buf = 0, run = 0|" in bounce.SCD and "run: run" in bounce.SCD
