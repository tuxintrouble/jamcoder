"""What JamCoder says about its own synths: the reference, the guides, the manual."""

import re
import sys
from pathlib import Path

import pytest

from jamcoder import learn, sounds
from jamcoder import player_params as pp
from jamcoder.backends.renardo.language import RenardoLanguage, load_synth_docs

ROOT = Path(__file__).parent.parent
FILES = sorted((ROOT / "src/jamcoder/synth_files").glob("jc_*.scd"))
DOCS = load_synth_docs()
# every synth has these; they are Renardo's, not explained here
COMMON = {"amp", "sus", "pan", "freq", "vib", "fmod", "rate", "bus", "blur", "beat_dur"}


def arguments(path: Path) -> dict[str, float]:
    head = re.search(r"\{\s*\|([^|]*)\|", path.read_text(encoding="utf-8")).group(1)
    return {k: float(v) for k, v in re.findall(r"(\w+)=([-\d.]+)", head)}


@pytest.fixture
def lang():
    language = RenardoLanguage()
    synths = [{"name": p.stem, "args": arguments(p)} for p in FILES]
    language.set_synths([*synths, {"name": "epiano", "args": {"amp": 1, "tone": 0.5}}])
    return language


def test_every_parameter_is_explained_as_the_synth_has_it():
    assert set(DOCS) == {p.stem for p in FILES}
    for path in FILES:
        own = {k: v for k, v in arguments(path).items() if k not in COMMON}
        docs = DOCS[path.stem]
        assert set(docs) == set(own), path.stem
        for name, entry in docs.items():
            lo, hi = entry["range"]
            assert float(entry["default"]) == own[name] and lo <= own[name] <= hi, name
            assert entry["doc"] and entry["type"] in ("float", "int", "Hz")


def test_drum_presets_are_within_the_ranges():
    presets = sounds.load(None)["jc_drum"]
    assert len(presets) >= 30
    for name, sound in presets.items():
        for key, value in sound.items():
            lo, hi = DOCS["jc_drum"][key]["range"]
            assert lo <= float(value) <= hi, (name, key)


def test_a_guide_for_each_names_every_parameter():
    assert {p.stem for _title, p in learn.files("synths")} == set(DOCS)
    for synth, docs in DOCS.items():
        text = learn.guide(synth).read_text(encoding="utf-8")
        assert text.startswith(f"# {synth} · ")
        missing = [n for n in docs if not re.search(rf"\b{n}\b", text)]
        assert not missing, (synth, missing)
    assert learn.guide("pluck") is None


def test_the_manuals_tables_are_current():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import make_synth_docs
    finally:
        sys.path.pop(0)
    text = make_synth_docs.MANUAL.read_text(encoding="utf-8")
    assert all(f"<!-- params {synth} -->" in text for synth in DOCS)
    assert make_synth_docs.filled(text) == text, "run scripts/make_synth_docs.py"


def test_help_while_writing(lang):
    about = "hcut: Hz · default 6000 · try 200–12000 · their filter"
    line = "d1 >> jc_drum([0], hcut=6000)"
    assert lang.hint(line, line.index("6000")) == about
    assert lang.help("hcut") == "jc_drum · " + about
    assert "guide: Help" in lang.help("jc_drum") and "guide" not in lang.help("epiano")
    found = lang.complete(["d1 >> jc_drum([0], hc"], 1, 21)
    assert [(i.label, i.detail) for i in found.items][0] == ("hcut", "Hz · their filter")
    assert lang.value_range(line, line.index("6000")) == (200.0, 12000.0, False)
    assert lang.learn_code("knob", 3, "hcut", "") == "jcmidi.cc(3).hz(200, 12000)"
    knob = lang._knob_macro("d1 >> jc_drum([0], hcut=:knob")
    assert knob.snippet == "jcmidi.cc(${1:21}).hz(200, 12000)"


def test_another_synths_parameter_of_the_same_name_is_not_meant(lang):
    line = "p1 >> epiano([0], tone=0.5)"
    assert lang.hint(line, line.index("0.5")) == "tone: default 0.5"
    assert lang.value_range(line, line.index("0.5")) is None
    assert lang.param("tone") == {} and lang.param("tone", "jc_drum")["type"] == "Hz"


def test_the_player_views_knobs_have_the_ranges(lang):
    def knob(synth: str, name: str, default: float) -> pp.Param:
        return pp.layout([[name, default]], [], lang.params_of(synth)).synth[0]

    tone = knob("jc_drum", "tone", 50)
    assert (tone.lo, tone.hi, tone.kind, tone.doc) == (20, 1000, "hz", "the drum's pitch")
    assert knob("jc_amsyn", "o1wave", 2).kind == "int"
    assert (knob("epiano", "tone", 0.5).hi, knob("jc_amsyn", "fenv", 0).lo) == (2, -16)
