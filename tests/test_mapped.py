"""Devices from a mapping file (agent side), without the device and Renardo."""

import weakref

import pytest
from helpers import MixPlayer as Player
from helpers import Var, fake_mido
from test_controls import controls  # noqa: F401 - the fixture, with stand-ins for Renardo

from jamcoder_agent.controllers import device_files, jcmix, mapped, roles
from jamcoder_agent.protocol import FADER_UNITY

NANO = device_files.mapping(device_files.load(mapped.DEVICES / "korg_nanokontrol2.json"))


@pytest.fixture
def heard(monkeypatch):
    found = []
    monkeypatch.setattr(mapped, "_hook", found.append)
    monkeypatch.setattr(mapped, "_states", lambda: {"b1": {"muted": True}})
    return found


def nano(role="Mixer + Player"):
    mix = jcmix.Mix(var=Var)
    return mapped.MappedDevice("nanoKONTROL2", NANO, role, mix=mix, auto_start=False)


def test_the_mapping_is_found_by_port_and_says_what_each_number_is():
    assert mapped.mapping_for("nanoKONTROL2 nanoKONTROL2 _ CTR 20:0")["device"] == "nanoKONTROL2"
    assert mapped.mapping_for("Some Synth") is None
    meaning = mapped.meanings(NANO)
    assert meaning["player"][0] == ("fader", 1) and meaning["player"][23] == ("knob", 8)
    assert meaning["player"][32] == ("focus_start", 0)
    assert meaning["mixer"][49] == ("mute", 2) and meaning["nav"][46] == ("mode", 0)


def test_instrument_controls_go_to_the_ide_after_takeover(heard):
    device = nano()
    assert device.mode == "player"
    device.handle(0, 64)  # nothing to catch yet: at once
    assert heard[-1] == {
        "event": "instrument", "device": "nanoKONTROL2", "mode": "player",
        "control": "fader", "slot": 1, "value": 64 / 127,
    }  # fmt: skip
    device.instrument_page("b1", {"fader": [0.9, None], "knob": [0.1]})
    heard.clear()
    device.handle(0, 30)  # far from 0.9: not yet
    device.handle(0, 100)
    assert heard == []
    device.handle(0, 120)  # crossed 0.9 (114): caught, the screen lights it up
    assert heard[-2] == {
        "event": "pickup", "device": "nanoKONTROL2", "mode": "player", "control": "fader",
        "slot": 1,
    }  # fmt: skip
    assert heard[-1]["value"] == 120 / 127
    device.handle(0, 121)
    assert heard[-2]["event"] != "pickup"  # once only
    device.handle(1, 5)  # slot 2 stands for nothing: at once
    assert heard[-1]["slot"] == 2
    device.handle(32, 127)  # S1: the focused player
    assert heard[-1] == {
        "event": "nav", "device": "nanoKONTROL2", "action": "start", "mode": "player",
        "column": "b1",
    }  # fmt: skip


def test_cycle_switches_to_the_mixer_and_track_turns_its_banks(heard):
    device = nano()
    d1 = Player()
    device.mix.set_columns(["d1"], [d1])
    device.handle(46, 127)
    assert device.mode == "mixer" and [h["action"] for h in heard[-2:]] == ["mode", "bank"]
    device.handle(0, 127)  # vol 1.0 already: caught at once
    device.handle(0, 64)
    assert device.mix.strips[0].vol.value == 64 / 127 and d1.attr["amplify"] is not None
    device.handle(59, 127)  # track ▶: the next bank
    assert device.bank == 1
    device.handle(58, 127)
    device.handle(49, 127)  # M2: no column there
    navs = [h for h in heard if h["event"] == "nav" and h["action"] != "bank"]
    assert navs[-1]["action"] == "mode"
    device.handle(48, 127)  # M1: d1's mute, the IDE's way
    assert heard[-1]["action"] == "mute" and heard[-1]["column"] == "d1"


def test_lights_show_the_mode_and_the_strips(heard):
    device = nano()
    device.instrument_page("b1", {})
    lit = device.wanted_lights()
    assert lit[46] is True and lit[48] is True and lit[32] is True  # b1 plays, muted
    device.handle(46, 127)
    lit = device.wanted_lights()
    assert lit[46] is False and lit[32] is False


def test_quitting_puts_the_lights_out(heard, monkeypatch):
    fake_mido(monkeypatch)
    device, sent = nano(), []
    device._out = type("Out", (), {"send": lambda self, m: sent.append((m.control, m.value))})()
    device.instrument_page("b1", {})
    device._relight()
    assert (46, 127) in sent
    device.lights_out()
    last = dict(sent)
    assert last and not any(last.values())
    count = len(sent)
    device.lit = {}
    device._relight()
    assert not any(value for _, value in sent[count:])  # none goes on again


def test_a_role_with_a_mapping_makes_such_a_device(monkeypatch):
    monkeypatch.setattr(mapped.MappedDevice, "start", lambda self: None)
    monkeypatch.setattr(jcmix, "_shared", jcmix.Mix(var=Var))  # Renardo's TimeVar needs mido
    device = roles._make("Player", "nanoKONTROL2 MIDI 1")
    assert isinstance(device, mapped.MappedDevice) and device.modes == ["player"]
    device.close()
    with pytest.raises(LookupError):
        roles._make("Mixer", "Unknown Box")


def test_takeover_keeps_a_value_rounded_near_the_control_and_zero_counts():
    control = mapped.Takeover()
    assert control.move(0.5)
    control.aim(0.6)  # rounded to a whole step, near the control: still caught
    assert control.caught
    control.aim(0.0)  # another parameter at 0: catch it first
    assert not control.caught and not control.move(0.3)
    assert control.move(0.01)


def test_learning_writes_jcmidi_cc_and_a_learned_control_overrides_the_mapping(heard, monkeypatch):
    from jamcoder_agent.controllers import jcmidi as jcmidi_module

    learned = jcmidi_module.Learned()
    monkeypatch.setattr(jcmidi_module, "jcmidi", learned)
    monkeypatch.setattr(mapped, "devices", weakref.WeakSet())  # this one alone
    device = nano()
    found = []
    device.learn(lambda *what: found.append(what))
    device.handle(46, 127)  # the mode button navigates, it is not learned
    device.handle(16, 90)  # knob 1
    assert found == [("cc", 16, "jcmidi.cc(16)")] and heard[-1]["event"] == "nav"
    heard.clear()

    class Control:  # the nanoKONTROL2's (needs mido and Renardo)
        raw = None

        def _set(self, raw):
            self.raw = raw

    control = learned._controls[("cc", 16, "", 0)] = Control()
    control.acts = lambda: False
    control.live_mappings = lambda: ["jcmidi.cc(16).hz(200, 8000) in b1"]
    device.handle(16, 127)  # held by its parameter, whatever the mode
    assert heard == [] and control.raw == 1.0
    control.live_mappings = lambda: []  # the code changed: the device has it back
    device.handle(46, 127)  # back to the instrument mode
    device.handle(16, 0)
    assert heard[-1]["control"] == "knob" and control.raw == 0.0


def test_a_mode_set_without_a_word_back(heard):
    device = nano()
    d1, b1 = Player(), Player()
    device.mix.set_columns(["d1", "b1"], [d1, b1])
    device.set_mode("mixer")
    navs = [h for h in heard if h["event"] == "nav"]
    assert device.mode == "mixer" and [h["action"] for h in navs] == ["bank"]  # its width only
    assert navs[0]["width"] == 8 and navs[0]["column"] == "0"
    device.handle(1, 127)  # fader 2: strip 2, not the focused player
    device.handle(1, 64)
    assert device.mix.strips[1].vol.value == 64 / 127
    device.set_mode("player")
    assert device.mode == "player"
    only = nano("Player")
    only.set_mode("mixer")  # no mixer mode: stays
    assert only.mode == "player"


def test_the_player_view_learns_the_width_of_the_instrument_device(heard):
    device = nano()
    device.set_mode("mixer")
    device.set_mode("player")
    widths = [h for h in heard if h.get("action") == "width"]
    assert widths and widths[-1]["width"] == 8 and widths[-1]["mode"] == "player"


def test_learning_names_the_device_and_the_channel_where_they_are_needed(heard, monkeypatch):
    monkeypatch.setattr(mapped, "devices", weakref.WeakSet())
    device = nano()
    found = []

    def learn(number, channel=1):
        device.learn(lambda *what: found.append(what[2]))
        device.handle(number, 64, channel)
        return found[-1]

    assert learn(16) == "jcmidi.cc(16)"  # one device, channel 1: the number is enough
    assert learn(17, channel=3) == "jcmidi.cc(17, ch=3)"
    assert learn(16, channel=2) == "jcmidi.cc(16, ch=2)"  # 16 came on 1 and 2 now
    assert learn(16) == "jcmidi.cc(16, ch=1)"
    other = mapped.MappedDevice("Faderfox", {"device": "Faderfox"}, "Mixer", auto_start=False)
    assert learn(18) == 'jcmidi.cc(18, "nanoKONTROL2")'  # two devices: which one
    other.close()


def test_mixer_lights_show_the_banks_strips_and_only_changes_are_sent(heard, monkeypatch):
    class Playing(Player):
        isplaying = True

    class Stopping(Playing):
        stopping = True

    monkeypatch.setattr(mapped, "_states", lambda: {"b1": {"muted": True}})
    device = nano()
    device.mix.set_columns(["d1", "b1", "", "p1"], [Playing(), Stopping(), None, Player()])
    device.set_mode("mixer")
    lit = device.wanted_lights()
    assert lit[46] is False  # the mode button: off in the mixer
    assert [lit[n] for n in range(32, 40)] == [True, True] + [False] * 6  # S: what plays
    assert [lit[n] for n in range(48, 52)] == [False, True, False, False]  # M: b1 muted
    assert [lit[n] for n in range(64, 68)] == [False, True, False, False]  # R: b1 stops
    sent = []
    device._out = object()
    device._send = lambda number, value: sent.append((number, value))
    device.lit = {}
    device._relight()
    assert (32, 127) in sent and (49, 127) in sent and (65, 127) in sent and (36, 0) in sent
    sent.clear()
    device._relight()
    assert sent == []  # nothing changed: nothing sent
    device.handle(59, 127)  # the next bank: strips 9-16, nothing there
    device._relight()
    assert sorted(sent) == [(32, 0), (33, 0), (49, 0), (65, 0)]


SIXTEEN = {
    "device": "Fader Box",
    "columns": 16,
    "mixer": {"fader": list(range(16)), "start": list(range(32, 48))},
    "nav": {"track_prev": 58, "track_next": 59},
}


def test_a_device_with_16_columns_turns_banks_of_16(heard):
    mix = jcmix.Mix(var=Var)
    mix.set_columns([f"p{n}" for n in range(1, 33)], [Player() for _ in range(32)])
    box = mapped.MappedDevice("FaderBox", SIXTEEN, "Mixer", mix=mix, auto_start=False)
    assert box.mode == "mixer" and box.columns == 16
    box.handle(59, 127)
    assert box.bank == 1 and heard[-1] == {
        "event": "nav", "device": "Fader Box", "action": "bank", "mode": "mixer",
        "column": "16", "width": 16,
    }  # fmt: skip
    box.handle(15, 127)  # fader 16 of bank 2: strip 32, at 1.0 already, caught at once
    box.handle(15, 64)
    assert mix.strips[31].vol.value == 64 / 127 and mix.strips[15].vol.value == FADER_UNITY
    box.handle(58, 127)
    box.handle(58, 127)
    assert box.bank == 3  # 64 strips: four banks of 16, round
    box.handle(59, 127)
    assert box.bank == 0
    lit = box.wanted_lights()
    assert set(lit) == set(range(32, 48)) and not any(lit.values())  # nobody plays


def test_the_mode_button_goes_round_the_devices_modes(heard):
    device = mapped.MappedDevice(
        "nano", NANO, "Mixer + Player + Controls + Launcher", mix=None, auto_start=False
    )
    assert device.modes == ["mixer", "player", "controls", "launcher"]
    assert device.mode == "player"  # where a device starts, when it has it
    order = []
    for _ in range(4):
        device.handle(46, 127)
        order.append(device.mode)
    assert order == ["controls", "launcher", "mixer", "player"]
    assert [h["mode"] for h in heard if h.get("action") == "mode"] == order
    assert (
        mapped.modes_of("Controls + mixer") == ["mixer", "controls"] and mapped.modes_of("") == []
    )


def test_fixed_controls_go_to_the_ide_after_their_own_takeover(heard):
    device = mapped.MappedDevice("nano", NANO, "Player + Controls", mix=None, auto_start=False)
    device.set_mode("controls")
    device.instrument_page("", {"knob": [0.5], "fader": [None, 0.2]}, mode="controls")
    device.instrument_page("b1", {"knob": [0.9]})  # the player view's: not these
    heard.clear()
    device.handle(16, 0)  # knob 1 stands for 0.5: not yet
    device.handle(1, 127)  # fader 2 stands for 0.2: not yet
    assert heard == []
    device.handle(16, 64)  # caught
    assert [(h["event"], h.get("mode"), h.get("control"), h.get("slot")) for h in heard] == [
        ("pickup", "controls", "knob", 1),
        ("instrument", "controls", "knob", 1),
    ]
    device.handle(32, 127)  # a focus button: nothing in this mode
    assert heard[-1]["event"] == "instrument"
    lit = device.wanted_lights()
    assert lit[46] is True  # away from the mixer


def test_in_the_launcher_mode_the_controls_mix_only_with_the_mixer(heard):
    alone = mapped.MappedDevice("nano", NANO, "Controls + Launcher", mix=None, auto_start=False)
    alone.set_mode("launcher")
    assert alone.mode == "launcher" and alone.acts() is None
    heard.clear()
    alone.handle(0, 64)
    assert heard == []
    both = mapped.MappedDevice("nano", NANO, "Mixer + Launcher", mix=None, auto_start=False)
    both.set_mode("launcher")
    assert both.acts() == "mixer"


def test_a_fast_knob_is_not_stopped_by_the_echo_of_its_own_moves(heard):
    """The IDE writes each move into the code and sends the page back: late,
    when the knob moves fast. The same page keeps a knob moved just now;
    another page is taken over as ever."""
    device = mapped.MappedDevice("nano", NANO, "Player + Controls", mix=None, auto_start=False)
    device.set_mode("controls")
    device.instrument_page("", {"knob": [0.5]}, mode="controls", page=1)
    device.handle(16, 64)  # caught at 0.5
    heard.clear()
    for value in (80, 100, 120):  # turned fast …
        device.handle(16, value)
    device.instrument_page("", {"knob": [80 / 127]}, mode="controls", page=1)  # … the echo of 80
    device.handle(16, 127)
    values = [round(h["value"] * 127) for h in heard if h["event"] == "instrument"]
    assert values == [80, 100, 120, 127]  # not stuck at the echo
    device.instrument_page("", {"knob": [0.1]}, mode="controls", page=2)  # another page
    heard.clear()
    device.handle(16, 120)
    assert heard == []  # far from page 2's value: not yet


def test_a_device_set_to_midi_feeds_jcmidi_only(heard, monkeypatch, controls):  # noqa: F811 - the fixture
    from jamcoder_agent.controllers import jcmidi as jcmidi_module

    learned = jcmidi_module.Learned()
    monkeypatch.setattr(jcmidi_module, "jcmidi", learned)
    monkeypatch.setattr(mapped, "devices", weakref.WeakSet())
    device = mapped.MappedDevice("MPD218", {"device": "MPD218"}, "", auto_start=False)
    assert device.acts() is None and device.modes == []
    pad, knob = learned.note(36), learned.cc(3)
    found = []
    device.learn(lambda *what: found.append(what))
    device.handle_note(36, True, 10)  # learning takes the first press
    assert found == [("note", 36, "jcmidi.note(36, ch=10)")] and pad.raw is None
    device.handle_note(36, True, 10)
    device.handle(3, 127)
    assert (pad.raw, knob.raw) == (1.0, 1.0)
    assert [e for e in heard if e["event"] in ("player", "pickup")] == []


def test_rec_on_the_nanokontrol2_records_the_keyboard_and_lights(heard, monkeypatch):
    device = nano()
    device.handle(45, 127)
    assert heard[-1]["event"] == "nav" and heard[-1]["action"] == "record"
    assert device.wanted_lights()[45] is False
    monkeypatch.setattr(mapped, "_keyboard_records", lambda: True)
    assert device.wanted_lights()[45] is True  # lit while it records


def test_a_device_tells_the_ide_its_mode_and_nothing_while_unplugged(heard):
    device = nano("Mixer + Player")
    device.tell_mode()
    device.connected = True
    device.tell_mode()
    told = [(e["action"], e["mode"], e["device"]) for e in heard if e["event"] == "nav"]
    assert told == [("device", "", "nanoKONTROL2"), ("device", "player", "nanoKONTROL2")]


def test_a_device_moves_a_strip_if_asked(heard):
    mix = jcmix.Mix(var=Var)
    mix.set_columns([f"p{n}" for n in range(1, 11)], [Player() for _ in range(10)])
    box = mapped.MappedDevice("FaderBox", SIXTEEN, "Mixer", mix=mix, auto_start=False)
    box.columns = 8
    box.set_steps({"mixer": "column"})
    box.handle(59, 127)
    assert box.first == 1 and heard[-1]["column"] == "1"


def test_the_roles_make_every_device_tell_its_mode(heard, monkeypatch):
    """An IDE that has just connected sends the roles: a device with controls
    (no pads, so not among the controllers) names its mode too."""
    from jamcoder_agent import controllers
    from jamcoder_agent.runtime import RenardoRuntime

    device = nano()
    device.connected = True
    monkeypatch.setattr(mapped, "devices", weakref.WeakSet([device]))
    monkeypatch.setattr(controllers, "set_roles", lambda roles: None)
    monkeypatch.setattr(controllers, "devices", dict)
    RenardoRuntime.midi_roles(None, {})
    assert [(e["action"], e["mode"]) for e in heard] == [("device", "player")]
