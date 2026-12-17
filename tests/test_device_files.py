import json

import pytest

from jamcoder_agent.controllers import device_files as df

SIXTEEN = {
    "device": "Fader Box",
    "port": "FaderBox",
    "columns": 16,
    "controls": {
        "knob": {"type": "knob", "cc": list(range(16, 32))},
        "fader": {"type": "fader", "cc": {"first": 0, "count": 16}},
        "s": {"type": "button", "note": {"first": 32, "count": 16}, "channel": 2},
        "transport": {"type": "button", "cc": [41, 42, 43]},
    },
    "mixer": {"fader": "fader", "pan": "knob"},
    "player": {"rows": ["knob", "fader"]},
    "nav": {"mode": {"cc": 46}, "track_next": 59},
    "focus": {"start": {"cc": 32}},
}


def test_a_device_with_16_columns_loads_with_its_rows_as_messages(tmp_path):
    path = tmp_path / "box.json"
    path.write_text(json.dumps(SIXTEEN))
    spec = df.load(path)
    assert spec["columns"] == 16 and spec["port"] == "FaderBox"
    assert spec["controls"]["fader"]["messages"][15] == ("cc", 15, 0)
    assert spec["controls"]["s"]["messages"][0] == ("note", 32, 1)  # channel 2
    assert spec["nav"] == {"mode": ("cc", 46, 0), "track_next": ("cc", 59, 0)}
    mapping = df.mapping(spec)
    assert mapping["columns"] == 16 and mapping["mixer"]["fader"] == list(range(16))
    assert mapping["player"] == {"knob": list(range(16, 32)), "fader": list(range(16))}
    assert mapping["focus"] == {"start": 32}


def test_mistakes_are_told_so_that_one_can_fix_them(tmp_path):
    def fails(change, words):
        data = json.loads(json.dumps(SIXTEEN))
        change(data)
        with pytest.raises(df.DeviceFileError, match=words):
            df.normalise(data, "box.json")

    fails(
        lambda d: d["controls"]["fader"].update(cc={"first": 0, "count": 15}),
        "has 15, columns says 16",
    )
    fails(lambda d: d["mixer"].update(fader="faders"), "no control row 'faders'")
    fails(lambda d: d["controls"]["knob"].update(type="slider"), "type is one of")
    fails(lambda d: d["controls"]["knob"].update(cc=[200]), "not 0 to 127")
    fails(lambda d: d.pop("device"), "give the device a name")
    fails(lambda d: d["nav"].update(jump=3), "jump is not one of")
    (tmp_path / "bad.json").write_text("{nope")
    with pytest.raises(df.DeviceFileError, match="bad.json: not JSON"):
        df.load(tmp_path / "bad.json")


def test_a_python_device_file_brings_its_own_functions(tmp_path):
    path = tmp_path / "grid.py"
    path.write_text(
        "DEVICE = {'device': 'Grid', 'columns': 4, 'controls': {\n"
        "    'f': {'type': 'fader', 'cc': {'first': 10, 'count': 4}}},\n"
        "    'mixer': {'fader': 'f'}}\n"
        "def light(state, colour=''):\n"
        "    return (127 if state == 'playing' else 0), 0\n"
    )
    spec = df.load(path)
    assert spec["columns"] == 4 and spec["functions"]["light"]("playing") == (127, 0)
    (tmp_path / "broken.py").write_text("DEVICE = {'device': 1/0}")
    with pytest.raises(df.DeviceFileError, match="broken.py: ZeroDivisionError"):
        df.load(tmp_path / "broken.py")


def test_own_files_win_and_broken_ones_are_said(tmp_path):
    with pytest.raises(df.DeviceFileError, match='say what it has: "controls"'):
        df.normalise({"device": "Empty"})
    mine, ours = tmp_path / "mine", tmp_path / "ours"
    mine.mkdir()
    ours.mkdir()
    (ours / "box.json").write_text(json.dumps(SIXTEEN))
    (mine / "box.json").write_text(json.dumps({**SIXTEEN, "about": "mine"}))
    (mine / "a_broken.json").write_text("{")
    said = []
    found = df.find("FaderBox MIDI 1 20:0", [mine, ours], said.append)
    assert found["about"] == "mine" and len(said) == 1 and "a_broken" in said[0]
    assert df.find("nothing", [mine, ours]) is None


def test_the_apc_mini_file_says_its_numbers():
    from jamcoder_agent.controllers import file_grid
    from jamcoder_agent.controllers.mapped import DEVICES

    Grid = file_grid.grid_class(df.load(DEVICES / "apc_mini_mk2.json"))
    made = Grid.__new__(Grid)
    assert made.pad(1, 8) == ("note", 0) and made.pad(8, 1) == ("note", 63)  # 0: bottom left
    assert made.track(1) == ("note", 100) and made.scene(8) == ("note", 119)
    assert made.fader(9) == ("cc", 56) and made.shift_button() == ("note", 122)
    assert (Grid.columns, Grid.rows, Grid.faders, Grid.master) == (8, 8, 9, True)
    assert Grid.free_name == "apf" and Grid.page_buttons[5] == "up"
    assert made.pad(9, 1) is None  # outside the grid


def test_launcher_mistakes_are_said_plainly(tmp_path):
    bad = {"device": "Pads", "launcher": {"rows": 2, "pads": {"note": [[1, 2]]}}}
    with pytest.raises(df.DeviceFileError, match="pads: 2 rows of 8"):
        df.normalise(bad)
    bad["launcher"] = {"rows": 1, "pads": {"note": {"first": 125}}}
    with pytest.raises(df.DeviceFileError, match="not 0 to 127"):
        df.normalise(bad)


def test_a_python_launcher_brings_its_own_lights(tmp_path):
    from jamcoder_agent.controllers import file_grid

    path = tmp_path / "pads.py"
    path.write_text(
        "DEVICE = {'device': 'Pads', 'columns': 4,\n"
        "          'launcher': {'rows': 4, 'pads': {'note': {'first': 36, 'row': 4}}}}\n"
        "def light(state, colour):\n"
        "    return (127 if state == 'playing' else 0, 0)\n"
    )
    Grid = file_grid.grid_class(df.load(path))
    made = Grid.__new__(Grid)
    assert made.light("playing") == (127, 0) and made.light("off") == (0, 0)
    assert made.pad(1, 1) == ("note", 36) and made.pad(2, 2) == ("note", 41)


def test_the_nanokontrol2_file_maps_its_numbers():
    from jamcoder_agent.controllers.mapped import DEVICES

    new = df.mapping(df.load(DEVICES / "korg_nanokontrol2.json"))
    assert new["player"] == {"knob": list(range(16, 24)), "fader": list(range(8))}
    assert new["mixer"]["start"] == list(range(32, 40)) and new["mixer"]["mute"][0] == 48
    assert new["focus"] == {"start": 32, "mute": 48, "start_at_bar": 64}
    assert new["nav"]["mode"] == 46 and new["lights"] == "cc" and new["columns"] == 8


@pytest.mark.parametrize("name, model", [("launchpad_x.py", 0x0C), ("launchpad_mini_mk3.py", 0x0D)])
def test_the_launchpad_files_start_programmer_mode(name, model):
    from jamcoder_agent.controllers import file_grid
    from jamcoder_agent.controllers.mapped import DEVICES

    Grid = file_grid.grid_class(df.load(DEVICES / name))
    made = Grid.__new__(Grid)
    assert made.pad(1, 8) == ("note", 11) and made.scene(7) == ("cc", 29)
    sent = []
    made.sysex = lambda *data: sent.append(data)
    made.start_device()
    assert sent == [(0x00, 0x20, 0x29, 0x02, model, 0x0E, 0x01)]


def test_a_file_with_only_controls_is_a_device_already(monkeypatch, tmp_path):
    from jamcoder_agent.controllers import mapped

    monkeypatch.setattr(mapped, "user_devices", lambda: tmp_path)
    (tmp_path / "box.json").write_text(
        json.dumps(
            {
                "device": "Fader Box",
                "port": "FaderBox",
                "columns": 16,
                "controls": {"fader": {"type": "fader", "cc": {"first": 0, "count": 16}}},
            }
        )
    )
    found = mapped.mapping_for("FaderBox:FaderBox MIDI 1 20:0")
    assert found["device"] == "Fader Box" and found["columns"] == 16
    assert "mixer" not in found and found["file"].endswith("box.json")


def test_notes_where_only_ccs_are_read_are_said_plainly():
    box = {
        "device": "Box",
        "columns": 2,
        "controls": {"b": {"type": "button", "note": [60, 61]}},
        "mixer": {"start": "b"},
    }
    with pytest.raises(df.DeviceFileError, match="mixer start: b sends notes; .* CCs only"):
        df.normalise(box)
    box.update(mixer={}, nav={"mode": {"note": 70}})
    with pytest.raises(df.DeviceFileError, match="nav mode sends a note"):
        df.normalise(box)


@pytest.mark.parametrize("name", ["my_controller.json", "fader_box_16.json"])
def test_the_example_device_files_load(name):
    from pathlib import Path

    spec = df.load(Path(__file__).parent.parent / "examples" / "devices" / name)
    assert df.mapping(spec)["mixer"]["start"]
    assert df.mapping(spec)["player"]  # the rows of Player, under their own key


def test_broken_files_are_said_and_skipped_never_raised(tmp_path, capsys):
    from jamcoder_agent.controllers import mapped

    def put(name, data):
        (tmp_path / name).write_text(data if isinstance(data, str) else json.dumps(data))

    put("a_not_json.json", "{")
    put("b_no_controls.json", {"device": "Box", "port": "FaderBox"})
    put("c_unknown_role.json", {**SIXTEEN, "mixer": {"volume": "fader"}})
    wheel = {**SIXTEEN["controls"], "x": {"type": "wheel", "cc": [1]}}
    put("d_unknown_kind.json", {**SIXTEEN, "controls": wheel})
    put("e_not_a_device.json", "[1, 2]")
    put("f_broken.py", "DEVICE = ")
    put("g_no_name.json", {**SIXTEEN, "device": ""})
    (tmp_path / "h_folder.json").mkdir()  # cannot be read
    said = []
    assert df.find("FaderBox MIDI 1 20:0", [tmp_path], said.append) is None
    assert len(said) == 8
    for words, text in zip(
        [
            "a_not_json.json: not JSON",
            'b_no_controls.json: say what it has: "controls"',
            "c_unknown_role.json: Fader Box: mixer: volume is not one of",
            "d_unknown_kind.json: Fader Box: control x: type is one of",
            "e_not_a_device.json: the file holds no device",
            "f_broken.py: SyntaxError",
            "g_no_name.json: give the device a name",
            "h_folder.json: ",
        ],
        said,
        strict=True,
    ):
        assert text.startswith(words)
    assert df.find("FaderBox", [tmp_path]) is None  # nobody to tell: still no exception
    assert df.files([tmp_path / "gone"]) == []
    assert mapped.mapping_for("FaderBox MIDI 1 20:0", [tmp_path]) is None
    assert capsys.readouterr().out.count("[devices] ") == 8
