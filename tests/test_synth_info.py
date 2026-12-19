"""The synth browser's data file: shape and vocabulary."""

import json
from pathlib import Path

import jamcoder.backends.renardo as renardo_backend

PATH = Path(renardo_backend.__file__).parent / "synth_info.json"

METHODS = {
    "Subtractive",
    "Oscillator",
    "Additive",
    "FM/PM",
    "AM/ring mod",
    "Wavetable/shaping",
    "Physical model",
    "Noise",
    "Chaotic/glitch",
    "Sample/percussive",
}
TYPES = {
    "method": str,
    "method2": str,
    "like": str,
    "certainty": str,
    "role": str,
    "build": str,
    "note": str,
    "loaded": bool,
    "plugins": bool,
    "keywords": list,
}


def load():
    return json.loads(PATH.read_text(encoding="utf-8"))


def test_loads_all_synths_sorted():
    info = load()
    assert len(info) == 194  # Renardo's 190, play, jc_amsyn, jc_drum and jc_fmsyn
    assert list(info) == sorted(info)


def test_entries_have_all_keys_with_right_types():
    for name, entry in load().items():
        assert set(entry) - {"load"} == set(TYPES), name
        assert isinstance(entry.get("load", 0.0), (int, float)), name  # none: not measurable
        for key, typ in TYPES.items():
            assert isinstance(entry[key], typ), (name, key)
        assert entry["build"], name
        assert 3 <= len(entry["keywords"]) <= 8, name
        assert all(isinstance(k, str) and k == k.lower() for k in entry["keywords"]), name


def test_vocabulary():
    info = load()
    for name, entry in info.items():
        assert entry["method"] in METHODS, name
        assert entry["method2"] in METHODS | {""}, name
        assert entry["certainty"] in {"sure", "likely", "vague", ""}, name
    assert len({e["role"] for e in info.values()}) <= 12
