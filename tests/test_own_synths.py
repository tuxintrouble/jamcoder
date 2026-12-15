"""own_synths.py: one's own .scd synths, checked, written and loaded."""

from jamcoder_agent import own_synths

CODE = "SynthDef.new(\\fluffy, { |bus=0| ReplaceOut.ar(bus, In.ar(bus, 2)) }).add;"


def made(tmp_path, defs=None):
    return own_synths.OwnSynths({"SynthDefs": defs or {"pluck": object()}}, tmp_path, print)


def test_a_name_must_fit_and_not_be_renardos(tmp_path):
    synths = made(tmp_path)
    assert synths.check("fluffy", CODE) == ""
    assert "lower case" in synths.check("Fluffy", CODE)
    assert "called 'fluffy'" in synths.check("other", CODE)
    assert "Renardo's own" in synths.check("pluck", CODE.replace("fluffy", "pluck"))
    synths.names.add("pluck")  # ours already: loaded again
    assert synths.check("pluck", CODE.replace("fluffy", "pluck")) == ""


def test_a_bad_name_is_told_at_once(tmp_path):
    said = []
    made(tmp_path).load("other", CODE, lambda ok, text: said.append((ok, text)))
    assert said and said[0][0] is False


def test_the_folder_loads_each_scd(tmp_path, monkeypatch):
    folder = tmp_path / "synths"
    folder.mkdir()
    (folder / "fluffy.scd").write_text(CODE)
    (folder / "notes.txt").write_text("not a synth")
    synths = made(tmp_path / "cache")
    loaded = []
    monkeypatch.setattr(synths, "load", lambda name, code, done: loaded.append((name, code)))
    assert synths.load_folder(folder, lambda ok, text: None) == ["fluffy"]
    assert loaded == [("fluffy", CODE)]


def test_the_def_name():
    assert own_synths.def_name(CODE) == "fluffy"
    assert own_synths.def_name("SynthDef('x', {})") == "x"
    assert own_synths.def_name("1 + 1") is None


def test_its_questions_stay_out_of_the_log_while_it_loads():
    from jamcoder_agent import sclang_pipe

    synths = own_synths.OwnSynths({}, "/nonexistent", lambda exc: None)
    synths._quiet["quietone"] = 1
    sclang_pipe.QUIET_NAMES.add("quietone")
    line = "*** ERROR: SynthDef quietone not found"
    assert sclang_pipe.is_probe_line(line, False)
    synths._loud("quietone")
    assert not sclang_pipe.is_probe_line(line, False)
    assert synths._quiet == {}
