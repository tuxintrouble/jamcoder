from jamcoder import reveal


def test_commands_per_system(tmp_path):
    sample = tmp_path / "kick.wav"
    sample.write_bytes(b"x")
    have = {"dbus-send", "xdg-open"}.__contains__
    linux = reveal.commands(str(sample), "linux", lambda n: n if have(n) else None)
    assert linux[0][:3] == ["dbus-send", "--session", "--print-reply"]
    assert linux[0][-2:] == [f"array:string:{sample.as_uri()}", "string:"]  # the file, selected
    assert linux[1] == ["xdg-open", str(tmp_path)]  # else its folder
    assert reveal.commands(str(sample), "win32") == [["explorer", f"/select,{sample}"]]
    assert reveal.commands(str(sample), "darwin") == [["open", "-R", str(sample)]]
    assert reveal.commands(str(tmp_path), "darwin") == [["open", str(tmp_path)]]
    assert reveal.commands(str(sample), "linux", lambda n: None) == []


def test_a_missing_file_opens_its_folder_a_missing_folder_nothing(tmp_path):
    assert reveal.target(str(tmp_path / "gone.wav")) == (tmp_path / "gone.wav", tmp_path)
    assert reveal.target(str(tmp_path / "no" / "gone.wav")) is None
    assert reveal.target("") is None
    assert reveal.show(str(tmp_path / "no" / "gone.wav")) is False


def test_a_file_opens_in_its_program(tmp_path):
    synth = tmp_path / "pads.scd"
    synth.write_text("SynthDef(\\pads, {}).add;")
    have = {"xdg-open", "gio"}.__contains__
    assert reveal.open_commands(str(synth), "linux", lambda n: n if have(n) else None) == [
        ["xdg-open", str(synth)],
        ["gio", "open", str(synth)],
    ]
    assert reveal.open_commands(str(synth), "darwin") == [["open", str(synth)]]
    assert reveal.open_commands(str(synth), "win32") == [["cmd", "/c", "start", "", str(synth)]]
    assert reveal.open_commands(str(tmp_path / "gone.scd"), "linux") == []  # only a file
    assert reveal.open_file("") is False
