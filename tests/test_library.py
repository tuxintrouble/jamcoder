import math
import struct
import wave

from jamcoder import library
from jamcoder.library import Favorites


def write_wav(path, seconds=0.5, rate=8000, width=2, channels=1):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(width)
        audio.setframerate(rate)
        for n in range(frames):
            level = n / frames  # a tone that grows louder
            value = math.sin(n / 5) * level
            if width == 1:
                sample = struct.pack("B", int(128 + value * 127))
            elif width == 2:
                sample = struct.pack("<h", int(value * 32767))
            else:
                sample = int(value * 8388607).to_bytes(3, "little", signed=True)
            audio.writeframes(sample * channels)


def test_peaks_and_duration(tmp_path):
    for width, channels in ((2, 1), (1, 1), (3, 2)):
        path = tmp_path / f"tone{width}{channels}.wav"
        write_wav(path, width=width, channels=channels)
        values, seconds = library.peaks(path, bins=50)
        assert len(values) == 50 and abs(seconds - 0.5) < 0.01
        assert values[0] < 0.1 < values[25] < values[-1] <= 1.0
    assert library.peaks(tmp_path / "missing.wav") is None
    (tmp_path / "bad.wav").write_bytes(b"not a wav file")
    assert library.peaks(tmp_path / "bad.wav") is None
    assert library.duration_text(0.5) == "0.50 s" and library.duration_text(None) == ""


def test_filter_samples():
    samples = {
        "x": {"description": "Bass drum", "files": [{}, {}]},
        "X": {"description": "Heavy kick", "files": [{}]},
        "o": {"description": "Snare drum", "files": []},
    }
    assert library.filter_samples(samples, "") == [
        ("o", "Snare drum", 0, False),
        ("x", "Bass drum", 2, False),
        ("X", "Heavy kick", 1, False),
    ]
    assert [row[0] for row in library.filter_samples(samples, "drum")] == ["o", "x"]
    assert [row[0] for row in library.filter_samples(samples, "X")] == ["X"]  # the character
    assert [row[0] for row in library.filter_samples(samples, "", {"x"})] == ["x"]


def test_own_samples_and_loop_folders_are_found_quickly():
    samples = {
        "x": {"description": "Bass drum", "files": [{"name": "0_kick.wav"},
                                                    {"name": "p1-beat.wav", "own": True}]},
        "o": {"description": "Snare drum", "files": [{"name": "snare.wav"}]},
        "loops/": {"description": "/pack/loops", "own": True, "folder": True,
                   "files": [{"name": "groove.wav", "own": True, "loop": "loops/groove"}]},
        "_loop_/": {"description": "/renardo/_loop_", "files": [{"name": "amen.wav"}]},
    }  # fmt: skip
    rows = library.filter_samples(samples, "")
    assert [(r[0], r[3]) for r in rows] == [
        ("o", False), ("x", True), ("_loop_/", False), ("loops/", True)
    ]  # characters first, then the folders; own ones marked  # fmt: skip
    assert [r[0] for r in library.filter_samples(samples, "beat")] == ["x"]  # by a file's name
    assert [r[0] for r in library.filter_samples(samples, "groo")] == ["loops/"]
    assert [r[0] for r in library.filter_samples(samples, "loops")] == ["loops/"]
    assert [r[0] for r in library.filter_samples(samples, "g")] == []  # one letter: no names


def test_inserting_a_loop():
    assert library.insert_loop("", 0, "loops/groove", "l1 >> loop('x')\n") == (
        'l2 >> loop("loops/groove", dur=4)',
        33,
    )
    assert (
        library.insert_loop('l1 >> loop("old", dur=4)', 3, "new")[0] == 'l1 >> loop("new", dur=4)'
    )
    line, col = library.insert_loop("p1 >> ", 6, "a/b")
    assert line == 'p1 >> loop("a/b", dur=4)' and col == len(line)


def test_favorites_are_kept(tmp_path):
    path = tmp_path / "deep" / "favorites.json"
    favorites = Favorites(path)
    assert favorites.toggle("x", 2) is True and favorites.toggle("o", 0) is True
    assert favorites.toggle("o", 0) is False
    again = Favorites(path)
    assert again.has("x", 2) and not again.has("o", 0) and again.chars() == {"x"}
    path.write_text("broken")
    assert Favorites(path).items == set()


def test_presets(tmp_path):
    statement = "p1 >> pads([0, 2, 4], dur=4,\n           room=0.5)"
    assert library.preset_from_statement(statement) == (
        "pads",
        "([0, 2, 4], dur=4,\n           room=0.5)",
    )
    assert library.preset_from_statement("x = 1") is None
    library.save_preset(tmp_path, "pads", "wide room!", "([0], room=0.9)")
    library.save_preset(tmp_path, "pads", "", "([0], dur=8)")
    library.save_preset(tmp_path, "bass", "sub", "([0], oct=3)")
    assert library.load_presets(tmp_path) == {
        "bass": {"sub": "([0], oct=3)"},
        "pads": {"default": "([0], dur=8)", "wide_room_": "([0], room=0.9)"},
    }
    assert library.load_presets(tmp_path / "none") == {}


def test_piano_keys():
    keys = library.piano_keys()
    assert len(keys) == 13 and [k for k, black, _ in keys if black] == [1, 3, 6, 8, 10]
    assert [x for _, black, x in keys if not black] == [0, 1, 2, 3, 4, 5, 6, 7]
    assert keys[1][2] == 0.7  # C sharp sits between C and D


def test_insert_sample():
    line = 'd1 >> play("x-o-", amp=1)'
    assert library.insert_sample(line, 13, "k", 0) == ('d1 >> play("xk-o-", amp=1)', 14)
    assert library.insert_sample(line, 13, "k", 2) == ('d1 >> play("xk-o-", amp=1, sample=2)', 14)
    assert library.insert_sample('d1 >> play("x", sample=1)', 13, "k", 2)[0] == (
        'd1 >> play("xk", sample=1)'
    )
    assert library.insert_sample("", 0, "x", 3) == ("x", 1)


def test_settings_are_written_whole_and_a_broken_file_is_kept(tmp_path):
    library.save_settings(tmp_path, {"theme": "light"})
    assert library.load_settings(tmp_path) == {"theme": "light"}
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]  # no temp file left
    (tmp_path / "settings.json").write_text('{"theme": "li')
    assert library.load_settings(tmp_path) == {}
    assert (tmp_path / "settings.json.bad").read_text() == '{"theme": "li'
    assert not (tmp_path / "settings.json").exists()
    assert library.load_settings(tmp_path / "nowhere") == {}


def test_favourite_names_live_beside_the_samples(tmp_path):
    favorites = Favorites(tmp_path / "favorites.json")
    favorites.toggle("x", 2)
    favorites.toggle("loops/", 0)
    assert favorites.toggle_name("synth", "pads") and favorites.toggle_name("scale", "minor")
    assert favorites.names("synth") == {"pads"} and favorites.names("effect") == set()
    assert favorites.chars() == {"x", "loops/"}  # the names are no characters
    assert not favorites.toggle_name("synth", "pads")
    assert Favorites(tmp_path / "favorites.json").names("scale") == {"minor"}


def test_names_are_found_by_name_or_text():
    from jamcoder.library import filter_names

    rows = {"pads": "amp=1, sus=4", "pluck": "amp=1", "bass": "a low saw"}
    assert filter_names(rows, "") == ["pads", "pluck", "bass"]
    assert filter_names(rows, "P") == ["pads", "pluck"]
    assert filter_names(rows, "saw") == ["bass"]  # the description too
    assert filter_names(rows, "", only={"bass"}) == ["bass"]


def test_insert_sample_names_the_pack_of_another_pack():
    line = 'd1 >> play("x-o-", amp=1)'
    assert library.insert_sample(line, 13, "k", 0, 1)[0] == 'd1 >> play("xk-o-", amp=1, spack=1)'
    assert library.insert_sample(line, 13, "k", 2, 1)[0] == (
        'd1 >> play("xk-o-", amp=1, spack=1, sample=2)'
    )
    assert library.insert_sample('d1 >> play("x", spack=2)', 13, "k", 0, 1)[0] == (
        'd1 >> play("xk", spack=2)'  # what is there stays
    )
    assert library.sample_number(2) == "2" and library.sample_number(0, 1) == "1·0"


def test_favourite_samples_of_another_pack(tmp_path):
    favorites = library.Favorites(tmp_path / "fav.json")
    favorites.toggle("x", 0, 1)
    assert favorites.has("x", 0, 1) and not favorites.has("x", 0)
    assert favorites.chars() == {"x"}
