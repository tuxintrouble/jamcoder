"""The agent-side APC mini mk2, without the device and without Renardo."""

import pytest
from helpers import Player, Var, fake_mido

from jamcoder_agent import controllers, protocol
from jamcoder_agent.controllers import apc_mini, jcmix, launch_grid, launchpad
from jamcoder_agent.protocol import FADER_UNITY, fader_gain


@pytest.fixture(autouse=True)
def own_mixer(monkeypatch):
    """Every test its own shared mixer (jcmix.shared), without Renardo."""
    monkeypatch.setattr(jcmix, "_shared", jcmix.Mix(var=Var))


@pytest.fixture
def apc(monkeypatch):
    heard = []
    monkeypatch.setattr(launch_grid, "_launch_hook", heard.append)
    sent = []
    device = apc_mini.ApcMini(auto_start=False, var=Var)
    device._send = lambda *message: sent.append(message)
    device.heard, device.sent = heard, sent
    yield device
    controllers.show(None)
    apc_mini.ApcMini._active = None


def test_connecting_darkens_every_pad_and_button_first(apc):
    apc._blank()
    pads = [m for m in apc.sent if m[0] == "note_on" and m[2] < 64]
    assert len(pads) == 64 and all(m[3] == 0 for m in pads)
    assert len(apc.sent) == 64 + apc.tracks + apc.scenes and apc.lit_buttons == {}


class MidiOut:
    def __init__(self):
        self.lit = {}

    def send(self, message):
        if message.type == "note_on":
            self.lit[message.note] = message.velocity


def test_quitting_puts_every_light_out_for_good(monkeypatch):
    fake_mido(monkeypatch)
    device = apc_mini.ApcMini(auto_start=False, var=Var)
    try:
        device._out = out = MidiOut()
        device.set_lights({(1, 1): ("playing", "green"), (2, 3): ("clip", "green")})
        assert sum(map(bool, out.lit.values())) == 2
        monkeypatch.setattr(controllers, "_devices", [object(), device])  # one without lights
        controllers.lights_out()
        assert len(out.lit) == 64 + device.tracks + device.scenes and not any(out.lit.values())
        device.set_lights({(3, 3): ("playing", "red")})  # the music's last events
        assert not any(out.lit.values())
    finally:
        controllers.show(None)
        apc_mini.ApcMini._active = None


def test_a_device_that_hangs_does_not_hold_up_the_end(monkeypatch):
    import threading
    import time

    class Hanging:
        def lights_out(self):
            hang.wait(5)

    hang = threading.Event()
    monkeypatch.setattr(controllers, "_devices", [Hanging()])
    begin = time.monotonic()
    controllers.lights_out(0.05)
    assert time.monotonic() - begin < 1
    hang.set()


def test_decode_numbers(apc):
    assert apc.decode("note_on", 0, 127) == ("pad", 1, 8, True)  # bottom left
    assert apc.decode("note_on", 63, 127) == ("pad", 8, 1, True)  # top right
    assert apc.decode("note_on", 9, 0) == ("pad", 2, 7, False)  # velocity 0: released
    assert apc.decode("note_off", 0x64, 0) == ("track", 1, False)
    assert apc.decode("note_on", 0x77, 127) == ("scene", 8, True)
    assert apc.decode("note_on", 0x7A, 127) == ("shift", True)
    assert apc.decode("control_change", 0x38, 127) == ("fader", 9, 1.0)
    assert apc.decode("control_change", 7, 1) is None
    assert apc.decode("pitchwheel", 0, 0) is None
    for column in range(1, 9):
        for row in range(1, 9):
            note = apc.pad(column, row)[1]
            assert apc.decode("note_on", note, 1)[1:3] == (column, row)


def test_presses_go_to_the_ide(apc):
    apc.press("pad 3 2")
    apc.press("pad 3 2", False)  # a release does nothing
    apc.press("scene 1")
    apc.press("track 2")
    assert apc.heard == [
        {"pad": [3, 2], "other": False, "device": "APC mini mk2"},
        {"scene": 1, "other": False, "device": "APC mini mk2"},
        {"track": 2, "other": False, "device": "APC mini mk2", "action": "stop"},
    ]


def test_soft_keys_say_what_the_stop_buttons_do(apc):
    apc.press("shift")
    apc.press("scene 3")  # soft key: mute
    apc.press("scene 6")  # the APC's drum mode: its own
    apc.press("shift", False)
    apc.press("track 2")
    apc.press("shift")
    apc.press("scene 4")  # rec arm: a stop button arms its column
    apc.press("shift", False)
    apc.press("track 1")
    apc.press("pad 1 1")  # the IDE: a free pad of an armed column records
    apc.press("shift")
    apc.press("scene 8")  # stop all clips
    apc.press("shift", False)
    assert [{k: v for k, v in h.items() if k != "device"} for h in apc.heard] == [
        {"track": 2, "other": False, "action": "mute"},
        {"track": 1, "other": False, "action": "arm"},
        {"pad": [1, 1], "other": False},
        {"stop_all": True},
    ]


def test_the_buttons_light_what_they_do(apc):
    apc.set_buttons({"tracks": {"1": ["playing"], "2": ["muted"]}, "scenes": [2]})
    on = {m[2] for m in apc.sent if m[3] == 1}
    assert on == {100, 113}  # stop 1 (playing), scene 2 plays
    apc.press("shift")
    apc.press("scene 3")  # mute: the stop buttons show the muted columns
    lit = {n for (kind, n), v in apc.lit_buttons.items() if v and kind == "scene"}
    assert lit == {3}  # with shift held: the soft key chosen
    assert apc.lit_buttons[("track", 1)] == 1  # and the faders' mode (volume)
    apc.press("shift", False)
    assert {k for k, v in apc.lit_buttons.items() if v} == {("track", 2), ("scene", 2)}
    assert ("note_on", 0, 101, 1) in apc.sent


def test_faders_set_the_columns_volume(apc):
    d1, b1 = Player(), Player()
    apc.set_columns(["d1", "b1"], [d1, b1])
    assert "amplify" not in d1.attr  # the shared mixer's strips: nothing till moved
    apc.set_control("fader", 1, 0.5)  # nobody moved it yet: at once
    assert d1.attr["amplify"] is apc.amps[0] and apc.amps[0].value == fader_gain(0.5)
    assert apc.shared is jcmix.shared() and apc.shared.names[:2] == ["d1", "b1"]
    apc.set_control("fader", 9, 0.5)  # master: the output's, no column's amplify
    assert apc.shared.master_level == 0.5 and apc.amps[0].value == fader_gain(0.5)
    assert apc.snapshot()["faders"][:2] == [0.5, FADER_UNITY]  # b1: 0 dB
    assert apc.snapshot()["columns"][:3] == ["d1", "b1", ""]


def test_a_fader_catches_a_strip_the_view_moved(apc, monkeypatch):
    from jamcoder_agent.controllers import mapped

    heard = []
    monkeypatch.setattr(mapped, "_hook", heard.append)
    d1 = Player()
    apc.set_columns(["d1"], [d1])
    apc.set_control("fader", 1, 0.2)
    apc.shared.set(0, "vol", 0.8)  # the mixer view
    apc.set_control("fader", 1, 0.3)  # far from 0.8: not yet
    assert apc.amps[0].value == fader_gain(0.8) and heard == []
    apc.set_control("fader", 1, 0.81)  # caught, and it lights up on screen
    assert apc.amps[0].value == fader_gain(0.81)
    assert heard == [{"event": "pickup", "device": "APC mini mk2", "mode": "mixer",
                      "control": "fader", "slot": 1}]  # fmt: skip


def test_lights_send_only_changes(apc):
    apc.set_lights({(1, 1): ("playing", ""), (2, 3): ("clip", "")})
    assert sorted(apc.sent) == [
        ("note_on", 1, apc.pad(2, 3)[1], 22),  # there, not playing: darker green, 25 %
        ("note_on", 6, apc.pad(1, 1)[1], 21),
    ]
    apc.sent.clear()
    apc.set_lights({(1, 1): ("playing", "blue")})  # colour changes, (2, 3) goes off
    assert sorted(apc.sent) == [
        ("note_on", 0, apc.pad(2, 3)[1], 0),
        ("note_on", 6, apc.pad(1, 1)[1], 45),
    ]
    apc.sent.clear()
    apc._handle(("shift", True))
    apc._handle(("shift", False))  # e.g. back from the APC's note mode: all lights again
    assert [m for m in apc.sent if m[2] < 64] == [("note_on", 6, apc.pad(1, 1)[1], 45)]


def test_snapshot_fits_the_protocol(apc):
    assert set(apc.snapshot()) <= set(protocol.EVENTS["controller"])
    assert controllers.shown() is apc
    assert set(protocol.EVENTS["launch"]) >= {"pad", "track", "scene", "other"}


def test_a_launchpad_is_a_few_lines(monkeypatch):
    heard = []
    monkeypatch.setattr(launch_grid, "_launch_hook", heard.append)
    lp = launchpad.LaunchpadMini(auto_start=False, var=Var)
    try:
        assert lp.decode("note_on", 11, 100) == ("pad", 1, 8, True)  # bottom left
        assert lp.decode("note_on", 88, 100) == ("pad", 8, 1, True)
        assert lp.decode("control_change", 91, 127) == ("track", 1, True)  # above the pads
        assert lp.decode("control_change", 89, 127) == ("scene", 1, True)
        assert lp.decode("control_change", 19, 127) == ("shift", True)
        assert lp.decode("control_change", 19, 0) == ("shift", False)
        lp._handle(lp.decode("control_change", 19, 127))
        lp._handle(lp.decode("note_on", 44, 1))
        assert heard == [
            {"pad": [4, 5], "other": True, "device": "Launchpad Mini MK3 (experimental)"}
        ]
        layout = lp.snapshot()["layout"]
        assert layout["scenes"] == 7 and layout["tracks_at"] == "top" and layout["faders"] == 0
        lp.set_columns(["d1"], [Player()])  # no faders: the volume stays the player's
        assert lp.snapshot()["faders"] == []
    finally:
        controllers.show(None)
        launchpad.LaunchpadMini._active = None


def test_own_class_in_live_code(monkeypatch):
    class Tiny(launch_grid.GridController):
        device, columns, rows, tracks, scenes = "tiny", 4, 2, 0, 0

        def pad(self, column, row):
            return ("note", 36 + (row - 1) * 4 + column - 1)

    tiny = Tiny(auto_start=False, var=Var)
    try:
        assert tiny.decode("note_on", 36, 1) == ("pad", 1, 1, True)
        assert tiny.decode("note_on", 43, 1) == ("pad", 4, 2, True)
        assert tiny.decode("note_on", 44, 1) is None
        sent = []
        tiny._send = lambda *m: sent.append(m)
        tiny.set_lights({(4, 2): ("playing", "red"), (5, 1): ("playing", "")})  # 5: no such column
        assert sent == [("note_on", 6, 43, 5)]
    finally:
        controllers.show(None)


def test_columns_bound_in_code(apc, monkeypatch):
    d1, d2, b1 = Player(), Player(), Player()

    class Group:
        def __init__(self, *players):
            self.__dict__["players"] = list(players)

    drums = Group(d1, d2)
    monkeypatch.setattr(controllers, "_namer", lambda thing: "drums" if thing is drums else "")
    apc[3].bind(drums)
    apc.set_control("fader", 3, 0.5)
    assert d1.attr["amplify"] is apc.amps[2] and d2.attr["amplify"] is apc.amps[2]
    apc.set_columns(["b1", "-", "drums"], [b1, None, None])  # the IDE knows no Group object
    apc.set_control("fader", 1, 0.5)
    assert apc.mix[2].player is drums and apc.shared.strips[2].player is drums
    assert b1.attr["amplify"] is apc.amps[0]
    state = apc.snapshot()
    assert state["bound"] == {"3": "drums"}
    apc.strips(b1)
    assert apc.snapshot()["bound"] == {"1": "", "3": "drums"}  # Player() has no id here
    apc[3].unbind()
    assert set(apc.bound) == {1}
    assert apc[9].number == 9  # column 1 of the second page
    with pytest.raises(IndexError):
        apc[33]  # four pages of eight


def test_launchpads_share_programmer_mode_and_novation_lights():

    lp = launchpad.LaunchpadX(auto_start=False, var=Var)
    try:
        sent = []
        lp.sysex = lambda *data: sent.append(data)
        lp.start_device()
        assert sent == [(0x00, 0x20, 0x29, 0x02, 0x0C, 0x0E, 0x01)]
        assert lp.light("playing", "blue") == (45, 0)  # lit
        assert lp.light("starting", "blue") == (45, 1)  # flashing
        assert lp.light("partly", "blue") == (45, 2)  # pulsing
        assert lp.light("clip", "blue") == (47, 0)  # there, not playing: darker
        assert lp.light("off") == (0, 0)
        assert "experimental" in lp.snapshot()["device"]
    finally:
        controllers.show(None)
        launchpad.LaunchpadX._active = None


def test_several_devices_by_name():

    controllers.show(None)
    apc = apc_mini.ApcMini(auto_start=False, var=Var)
    lp = launchpad.LaunchpadX(auto_start=False, var=Var)
    try:
        assert list(controllers.devices()) == ["APC mini mk2", "Launchpad X (experimental)"]
        assert controllers.shown() is lp and controllers.named(None) is lp
        assert controllers.named("APC mini mk2") is apc and controllers.named("nope") is None
        lp.close()
        assert list(controllers.devices()) == ["APC mini mk2"] and controllers.shown() is apc
        again = apc_mini.ApcMini(auto_start=False, var=Var)  # the line ran again
        assert controllers.devices() == {"APC mini mk2": again}
    finally:
        controllers.show(None)
        apc_mini.ApcMini._active = launchpad.LaunchpadX._active = None


def test_a_group_column_from_the_text_has_its_fader_and_the_master(apc):
    d1, d2, b1 = Player(), Player(), Player()

    class Group:  # as Renardo's: its players in __dict__["players"]
        def __init__(self, *players):
            self.__dict__["players"] = list(players)

    drums = Group(d1, d2)
    apc.set_columns(["b1", "drums"], [b1, drums])  # `drums = Group(d1, d2)  # [strip]`
    amp = apc.amps[1]
    apc.set_control("fader", 2, 0.5)
    assert d1.attr["amplify"] is amp and d2.attr["amplify"] is amp
    assert amp.value == fader_gain(0.5)
    apc.set_control("fader", 9, 0.25)  # master: the output's
    assert amp.value == fader_gain(0.5) and apc.shared.master_level == 0.25


def test_pages_of_eight_columns_and_rows(apc):
    players = [Player() for _ in range(10)]
    names = [f"p{i}" for i in range(10)]
    apc.set_columns(names, players)
    cells = {(1, 1): ("playing", ""), (10, 1): ("playing", "red"), (2, 12): ("clip", "")}
    apc.set_lights(cells)
    assert set(apc.lit) == {(1, 1)}  # page 1: columns 1-8, rows 1-8
    apc.press("shift")
    apc.press("track 8")  # ▶ (shift with the fourth button from the right)
    apc.press("shift", False)
    assert apc.offset == [8, 0] and set(apc.lit) == {(2, 1)}  # column 10 is the second here
    assert apc.heard == []  # turning a page is no launch
    apc.press("shift")
    apc.press("track 8")  # no columns past 16 in this set: stays
    apc.press("track 6")  # ▼ rows 9-16
    apc.press("shift", False)
    assert apc.offset == [8, 8] and apc.lit == {}  # column 10, row 12: nothing
    apc.press("shift")
    apc.press("track 7")  # ◀
    apc.press("shift", False)
    assert set(apc.lit) == {(2, 4)}  # column 2, row 12
    apc.press("pad 2 4")
    apc.press("track 3")
    apc.press("scene 4")
    assert [{k: v for k, v in h.items() if k != "device"} for h in apc.heard] == [
        {"pad": [2, 12], "other": False},
        {"track": 3, "other": False, "action": "stop"},
        {"scene": 12, "other": False},
    ]
    apc.press("shift")
    apc.press("track 5")  # ▲
    apc.press("track 8")  # ▶
    apc.press("pad 2 1")  # with shift: an event with other, on the page shown
    apc.press("shift", False)
    assert apc.offset == [8, 0] and apc.heard[-1]["pad"] == [10, 1] and apc.heard[-1]["other"]
    apc.set_control("fader", 2, 0.5)  # fader 2 is column 10 now
    assert apc.amps[9].value == fader_gain(0.5) and apc.amps[1].value != fader_gain(0.5)
    assert apc.snapshot()["faders"][1] == 0.5 and apc.snapshot()["offset"] == [8, 0]
    apc.set_control("fader", 9, 0.75)  # the master: every page, the output's
    assert apc.amps[9].value == fader_gain(0.5) and apc.shared.master_level == 0.75


def test_without_a_mixer_the_faders_are_free_and_learnable():
    apc = apc_mini.ApcMini(auto_start=False, var=Var, modes=["launcher"])  # no "mixer"
    try:
        assert apc.mixer is False and apc.snapshot()["mixer"] is False
        d1 = Player()
        apc.set_columns(["d1"], [d1])
        assert "amplify" not in d1.attr  # the column's fader leaves its volume alone
        heard = []
        apc.learn(lambda *found: heard.append(found))
        apc.set_control("fader", 3, 0.7)  # learned, not applied
        assert heard == [("fader", 3, "apf[3]")] and apc.levels[2] == 0.0
        apc.set_control("fader", 3, 0.7)
        apc.set_control("fader", 9, 0.2)  # the master too is free
        assert apc.levels[2] == 0.7 and apc.levels[8] == 0.2
        assert apc.mix[0].amp is not None and all(not s.controls for s in apc.mix)
    finally:
        apc.close()
        controllers.show(None)


def test_with_its_mixer_an_apc_does_not_learn(apc):
    apc.set_columns(["d1"], [Player()])
    heard = []
    apc.learn(heard.append)
    apc.set_control("fader", 1, 0.5)
    assert heard == [] and apc.levels[0] == 0.5


def test_shift_and_a_stop_button_choose_the_faders_mode(apc, monkeypatch):
    from jamcoder_agent.controllers import mapped

    told = []
    monkeypatch.setattr(mapped, "_hook", told.append)
    apc.modes = ["mixer", "player", "controls", "launcher"]
    assert apc.mode_buttons == {1: "mixer", 2: "pan", 3: "controls", 4: "player"}
    apc.press("shift")
    apc.press("track 3")  # fixed
    apc.press("shift", False)
    assert (
        apc.mode == "controls" and told[-1]["action"] == "mode" and told[-1]["mode"] == "controls"
    )
    apc.instrument_page("", {"fader": [0.5]}, mode="controls")
    told.clear()
    apc.set_control("fader", 1, 0.0)  # stands for 0.5: not yet
    apc.set_control("fader", 1, 0.6)  # crossed it: caught
    assert [(t["event"], t["mode"], t["slot"]) for t in told] == [
        ("pickup", "controls", 1),
        ("instrument", "controls", 1),
    ]
    apc.set_control("fader", 9, 0.4)  # the master stays the master
    assert apc.shared.master_level == 0.4
    apc.modes = ["launcher"]
    apc.press("shift")
    apc.press("track 1")  # mixer: not one of its modes now
    apc.press("shift", False)
    assert apc.mode == "controls" and apc.heard == []
    apc.set_mode("launcher")
    assert apc.mode == "launcher"


def test_the_apcs_drum_mode_launches_no_clips(apc):
    from types import SimpleNamespace as Msg

    apc._message(Msg(type="note_on", note=0, velocity=100, channel=9))  # drum mode: channel 10
    assert apc.heard == []
    apc._message(Msg(type="note_on", note=0, velocity=100, channel=0))  # session view
    assert apc.heard and apc.heard[-1]["pad"] == [1, 8]


def test_pan_mode_moves_the_strips_pan(apc):
    d1 = Player()
    apc.set_columns(["d1"], [d1])
    apc.shared.set(0, "vol", 0.4)
    apc.press("shift")
    apc.press("track 2")  # pan
    apc.press("shift", False)
    assert apc.mode == "mixer" and apc.pan
    apc.set_control("fader", 1, 0.5)  # the middle: caught at once
    apc.set_control("fader", 1, 1.0)
    assert apc.shared.strips[0].pan.value == 1.0
    assert apc.shared.strips[0].vol.value == 0.4  # the volume stays
    level = apc.shared.master_level
    apc.set_control("fader", 9, 0.5)  # the master's fader: its pan, caught in the middle
    apc.set_control("fader", 9, 0.0)
    assert apc.shared.master_pan == -1.0 and apc.shared.master_level == level
    apc.press("shift")
    apc.press("track 1")  # volume again
    apc.press("shift", False)
    assert not apc.pan


def test_after_shift_the_lights_go_out_once_more(apc, monkeypatch):
    import time

    monkeypatch.setattr(apc, "RESEND_AFTER", 0.05)
    apc.set_lights({(1, 1): ("playing", "")})
    apc.press("shift")
    apc.press("scene 6")  # the APC's drum mode, and back: it clears its pads after
    apc.press("shift", False)
    apc.sent.clear()
    deadline = time.time() + 2
    while not apc.sent and time.time() < deadline:
        time.sleep(0.01)
    assert ("note_on", 6, apc.pad(1, 1)[1], 21) in apc.sent


def test_the_apcs_own_modes_are_told_and_left(apc):
    from types import SimpleNamespace as Msg

    logged, out = [], []
    apc._log = logged.append
    apc._send_sysex = out.append
    apc.set_lights({(1, 1): ("playing", "")})
    apc._message(Msg(type="sysex", data=(0x47, 0x7F, 0x4F, 0x62, 0, 1, 2)))  # drum mode
    assert "drum" in logged[-1] and out == [(0x47, 0x7F, 0x4F, 0x62, 0, 1, 0)]  # back, tried
    apc._message(Msg(type="sysex", data=(0x47, 0x7F, 0x4F, 0x62, 0, 1, 1)))  # note mode: kept,
    assert "note" in logged[-1] and len(out) == 1  # its pads play the keyboard (note port)
    apc.sent.clear()
    apc._message(Msg(type="sysex", data=(0x47, 0x7F, 0x4F, 0x62, 0, 1, 0)))  # clip mode again
    assert ("note_on", 6, apc.pad(1, 1)[1], 21) in apc.sent
    apc._message(Msg(type="sysex", data=(1, 2, 3)))  # anything else: only logged
    assert logged[-1] == "sysex 01 02 03"


def test_a_waiting_clip_is_as_bright_as_set(apc):
    apc.set_lights({(1, 1): ("clip", "")})
    note = apc.pad(1, 1)[1]
    assert apc.sent[-1] == ("note_on", 1, note, 22)  # dim: darker green, 25 %
    for level, light in [("dark", (0, 22)), ("medium", (0, 21)), ("bright", (1, 21))]:
        apc.set_dim(level)
        assert apc.sent[-1] == ("note_on", light[0], note, light[1])
    apc.set_dim("nonsense")  # stays
    assert apc.dim == "bright"


def test_the_arrows_move_a_column_if_asked(apc):
    apc.set_columns([f"p{n}" for n in range(1, 11)], [Player() for _ in range(10)])
    apc.set_step("column")
    apc.turn("right")
    assert apc.offset == [1, 0]
    apc.turn("right")
    apc.turn("right")  # ten columns: the last on the device from column 3 on
    assert apc.offset == [2, 0]
    apc.turn("left")
    assert apc.offset == [1, 0]
