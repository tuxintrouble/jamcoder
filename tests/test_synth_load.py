"""What a synth costs the processor: measured offline, shown in three steps."""

import shutil

import pytest

from jamcoder import synth_check, synth_load


def test_three_steps_and_what_drives_them(tmp_path):
    assert [synth_load.dots(x) for x in (None, 0.0, 5.0, 40.0)] == ["", "●○○", "●●○", "●●●"]
    scd = tmp_path / "s.scd"
    scd.write_text("// GVerb was here\nosc = CombN.ar(FreeVerb.ar(osc));")
    assert synth_load.about(20.0, str(scd)) == "load: heavy (FreeVerb, delays)"
    assert synth_load.about(1.0, str(scd)) == "load: light"  # light: nothing to blame
    assert synth_load.about(None) == "" and synth_load.about(9.0, "/none") == "load: medium"


def test_sixteen_notes_sound_at_once(tmp_path):
    data = synth_load.score(tmp_path, "pluck")
    assert data.count(b"/s_new") == 16 and data.count(b"/d_load") == 1
    assert b"/s_new" not in synth_load.score(tmp_path, None)  # the empty render


def test_a_load_is_kept_also_one_that_could_not_be_measured(tmp_path, monkeypatch):
    monkeypatch.setattr(synth_check, "cache_path", lambda: tmp_path / "check.json")
    files = {}
    for name in "abc":
        (tmp_path / name).write_text(name)
        files[name] = str(tmp_path / name)
    Result = synth_check.Result
    results = {"a": Result("a", load=3.5, weighed=True), "b": Result("b", weighed=True),
               "c": Result("c")}  # fmt: skip
    synth_check.save_cache(files, "", results)
    assert synth_check.known(files, "") == results


@pytest.mark.skipif(not shutil.which("sclang"), reason="no SuperCollider")
def test_ones_own_synth_is_measured_by_the_check(tmp_path, monkeypatch):
    monkeypatch.setattr(synth_check, "cache_path", lambda: tmp_path / "check.json")
    scd = tmp_path / "s.scd"
    scd.write_text("SynthDef(\\jctload, { |bus=0, amp=1| ReplaceOut.ar(bus,"
                   " Mix.fill(60, { |i| SinOsc.ar(200 + i) })!2 * 0.01 * amp) }).add;")  # fmt: skip
    files = {"jctload": str(scd)}
    assert synth_check.check(files)["jctload"].load is None  # not asked for
    found = synth_check.check(files, weigh={"jctload"})["jctload"]  # known, but not weighed
    assert found.weighed and (found.load or 0) > 1
