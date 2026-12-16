import json
import re
from pathlib import Path

from jamcoder import amsynth_import as am

BANK = """amSynth
<preset> <name> Synth Strings 1
<parameter> amp_attack 0.960411
<parameter> amp_decay 0.02
<parameter> amp_sustain 1
<parameter> amp_release 1
<parameter> osc1_waveform 2
<parameter> filter_cutoff 0.851124
<parameter> osc2_detune 0.011899
<parameter> osc2_range 1
<parameter> freq_mod_amount 0
<parameter> filter_mod_amount -1
<parameter> amp_mod_amount 0
<parameter> master_vol 0.67
<parameter> reverb_roomsize 0.5
<parameter> reverb_wet 0.3
<preset> <name> New Preset
<parameter> amp_attack 0
"""
SCD = Path(am.__file__).with_name("synth_files") / "jc_amsyn.scd"


def test_a_bank_is_read_in_its_order():
    found = am.parse(BANK)
    assert [name for name, _ in found] == ["Synth Strings 1", "New Preset"]
    assert found[0][1]["amp_attack"] == 0.960411


def test_amsynths_laws_give_seconds_ratios_and_amounts():
    values = am.convert(am.parse(BANK)[0][1])
    assert abs(values["aatk"] - (0.960411**3 + 0.0005)) < 1e-9  # seconds
    assert abs(values["fcut"] - 16**0.851124) < 1e-9  # times the note
    assert values["o2oct"] == 1
    assert abs(values["o2det"] - 0.011899 * am.CENTS_PER_DETUNE) < 1e-9  # cents
    assert values["lfopitch"] == 0  # freq_mod_amount 0: no vibrato
    assert values["lfofilt"] == 0 and values["lfoamp"] == 0.5
    assert values["room"] == 0.5 and values["mix"] == 0.3  # Renardo's reverb
    assert values["ftype"] == 0 and values["fslope"] == 1  # an old bank: amsynth's defaults


def test_a_preset_names_only_what_differs_from_jc_amsyns_defaults():
    sound = am.sound(am.parse(BANK)[0][1])
    assert "mvol" not in sound and "o1wave" not in sound  # the defaults
    assert sound["o2oct"] == "1" and sound["aatk"] == "0.8864"


def test_the_defaults_are_the_synths_own():
    code = SCD.read_text(encoding="utf-8")
    args = dict(re.findall(r"(\w+)=(-?[\d.]+)", code.split("var ")[0]))
    for key, value in am.DEFAULTS.items():
        assert float(args[key]) == value, key


def test_banks_go_into_ones_own_presets(tmp_path):
    bank = tmp_path / "banks" / "a.bank"
    bank.parent.mkdir()
    bank.write_text(BANK + BANK.replace("Synth Strings 1", "Other"), encoding="utf-8")
    second = tmp_path / "banks" / "b.bank"
    second.write_text(BANK.replace("amp_sustain 1", "amp_sustain 0.5"), encoding="utf-8")
    presets = tmp_path / "presets"
    presets.mkdir()
    (presets / "jc_amsyn.json").write_text('{"mine": {"amp": "0.5"}}', encoding="utf-8")
    path, count = am.write(presets, am.banks([bank.parent]))
    data = json.loads(path.read_text(encoding="utf-8"))
    # the placeholder goes, "Other" sounds as Strings 1 does, the same name
    # with another sound gets the bank's number; one's own stay
    assert count == 2
    assert list(data) == ["mine", "synth_strings_1", "synth_strings_1_2"]
