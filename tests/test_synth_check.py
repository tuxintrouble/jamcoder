import array
import shutil

import pytest

from jamcoder import synth_check as sc

SLOT = int(sc.SLOT * sc.RATE) * 2


def notes(*parts: list[float]) -> array.array:
    out = array.array("f")
    for part in parts:
        out.extend(part * (SLOT // len(part)))
    return out


def test_what_comes_out_is_judged():
    good = [0.5, -0.5]
    assert sc.analyse("ok", notes(good, good, good)).problems == []
    broken = sc.analyse("bad", notes(good, [0.1, float("nan")], good))
    assert broken.problems == ["nan"] and broken.detail.startswith("C4")
    assert sc.analyse("x", notes(good, [9.0, -9.0], good)).problems == ["loud"]
    assert sc.analyse("x", notes([0.4, 0.3], good, good)).problems == ["dc"]
    assert sc.analyse("x", notes([0.0], [0.0], [0.0])).problems == ["silent"]
    assert "silences the output" in broken.text()


def test_the_score_plays_three_notes_and_jc_fmsyn_gets_a_voice(tmp_path):
    data = sc.score(tmp_path, "pluck")
    assert data.count(b"/s_new") == 3 and data.count(b"/n_free") == 3
    assert b"/b_alloc" not in data and b"/b_setn" in sc.score(tmp_path, "jc_fmsyn")
    size = int.from_bytes(data[:4], "big")  # each bundle after its size
    assert data[4:12] == b"#bundle\0" and data[size + 8 : size + 16] == b"#bundle\0"


def test_results_are_kept_by_the_files_contents(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "cache_path", lambda: tmp_path / "check.json")
    synth = tmp_path / "s.scd"
    synth.write_text("SynthDef(\\s, {}).add;")
    files = {"s": str(synth)}
    sc.save_cache(files, "3.13", {"s": sc.Result("s", ["loud"], "C2: peak 9")})
    assert sc.known(files, "3.13")["s"].problems == ["loud"]
    assert sc.known(files, "3.14") == {}  # another SuperCollider: again
    synth.write_text("SynthDef(\\s, { 1 }).add;")
    assert sc.known(files, "3.13") == {}  # changed: again
    sc.forget(files)
    assert sc.load_cache() == {}


def test_a_long_list_builds_in_a_loop(tmp_path):
    script = sc.build_script({f"s{i}": f"/x/s{i}.scd" for i in range(300)}, tmp_path)
    assert script.count("executeFile") == 1  # sclang allows a block 256 literals
    assert script.rstrip().endswith("0.exit;")


@pytest.mark.skipif(not shutil.which("sclang"), reason="no SuperCollider")
def test_a_synth_that_gives_nan_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "cache_path", lambda: tmp_path / "check.json")
    good, bad = tmp_path / "good.scd", tmp_path / "bad.scd"
    good.write_text("SynthDef(\\jctgood, { |bus=0, freq=0, amp=1| freq = In.kr(bus, 1);"
                    " ReplaceOut.ar(bus, SinOsc.ar(freq!2) * 0.3 * amp) }).add;")  # fmt: skip
    bad.write_text("SynthDef(\\jctbad, { |bus=0| ReplaceOut.ar(bus, (DC.ar(0) / 0)!2) }).add;")
    found = sc.check({"jctgood": str(good), "jctbad": str(bad)})
    assert found["jctgood"].problems == [] and found["jctbad"].problems == ["nan"]
