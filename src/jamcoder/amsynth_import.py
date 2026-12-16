"""amsynth's banks as presets of `jc_amsyn` (no Tk). amsynth (Nick Dowell,
GPL-2+) keeps its sounds in text files, `<preset> <name> …` followed by
`<parameter> name value` lines with the values as its sliders hold them.
Its own laws (src/core/synth/Parameter.cpp, VoiceBoard.cpp) turn these into
seconds, ratios and amounts; the same is done here, so that a preset reads
as what it does: `aatk=0.13, fcut=3.4, lfohz=5.2`.

The banks are read where amsynth is installed and written into one's own
`presets/jc_amsyn.json`; JamCoder brings none of them. Portamento and the
keyboard modes (mono, legato) are left out: in Renardo each note is a synth
of its own.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import documents, sounds

SYNTH = "jc_amsyn"
BANK_DIRS = (
    Path("/usr/share/amsynth/banks"),
    Path("/usr/local/share/amsynth/banks"),
    Path.home() / ".amSynth.presets",
    Path.home() / ".local/share/amsynth/banks",
)
PLACEHOLDERS = {"new preset", "youpickwhich", ""}  # an empty place in a bank
CENTS_PER_DETUNE = 1200 * math.log2(1.25)  # osc2_detune: 1.25 ** value
# jc_amsyn's defaults (jc_amsyn.scd): a value equal to one is left out of a preset
DEFAULTS = {
    "o1wave": 2, "o1pw": 1, "o2wave": 2, "o2pw": 1, "o2oct": 0, "o2semi": 0, "o2det": 0,
    "osync": 0, "omix": 0, "oring": 0, "fcut": 64, "fres": 0, "fenv": 0, "ftype": 0,
    "fslope": 1, "fkey": 1, "aatk": 0.0005, "adec": 0.0005, "asus": 1, "arel": 0.0005,
    "fatk": 0.0005, "fdec": 0.0005, "fsus": 1, "frel": 0.0005, "lfohz": 0, "lfowave": 0,
    "lfopitch": 0, "lfoosc": 0, "lfofilt": 0, "lfoamp": 0, "crunch": 0, "mvol": 0.4489,
}  # fmt: skip
# amsynth's own defaults for what older banks do not name
RAW_DEFAULTS = {"filter_type": 0.0, "filter_slope": 1.0, "filter_kbd_track": 1.0,
                "freq_mod_osc": 0.0}  # fmt: skip


def banks(dirs=BANK_DIRS) -> list[Path]:
    """The bank files found, each folder's in order."""
    found = []
    for folder in dirs:
        try:
            found.extend(sorted(p for p in Path(folder).iterdir() if p.suffix == ".bank"))
        except OSError:
            continue
    return found


def parse(text: str) -> list[tuple[str, dict[str, float]]]:
    """[(name, {parameter: value})] of a bank's text, in its order."""
    out: list[tuple[str, dict[str, float]]] = []
    for line in text.splitlines():
        if line.startswith("<preset> <name>"):
            out.append((line[len("<preset> <name>") :].strip(), {}))
        elif line.startswith("<parameter>") and out:
            parts = line.split()
            if len(parts) == 3:
                try:
                    out[-1][1][parts[1]] = float(parts[2])
                except ValueError:
                    continue
    return out


def _time(raw: float) -> float:
    """An envelope time: amsynth's law, value ** 3 + 0.0005 seconds."""
    return max(raw, 0.0) ** 3 + 0.0005


def convert(raw: dict[str, float]) -> dict[str, float]:
    """amsynth's slider values as jc_amsyn's arguments (and Renardo's room/mix)."""
    p = {**RAW_DEFAULTS, **raw}

    def get(name: str, default: float = 0.0) -> float:
        return float(p.get(name, default))

    values = {
        "o1wave": round(get("osc1_waveform", 2)),
        "o1pw": get("osc1_pulsewidth", 1),
        "o2wave": round(get("osc2_waveform", 2)),
        "o2pw": get("osc2_pulsewidth", 1),
        "o2oct": round(get("osc2_range")),
        "o2semi": round(get("osc2_pitch")),
        "o2det": get("osc2_detune") * CENTS_PER_DETUNE,
        "osync": round(get("osc2_sync")),
        "omix": get("osc_mix"),
        "oring": get("osc_mix_mode"),
        "fcut": 16 ** get("filter_cutoff", 1.5),
        "fres": get("filter_resonance"),
        "fenv": get("filter_env_amount"),
        "ftype": round(get("filter_type")),
        "fslope": round(get("filter_slope", 1)),
        "fkey": get("filter_kbd_track", 1),
        "aatk": _time(get("amp_attack")),
        "adec": _time(get("amp_decay")),
        "asus": get("amp_sustain", 1),
        "arel": _time(get("amp_release")),
        "fatk": _time(get("filter_attack")),
        "fdec": _time(get("filter_decay")),
        "fsus": get("filter_sustain", 1),
        "frel": _time(get("filter_release")),
        "lfohz": max(get("lfo_freq"), 0.0) ** 2,
        "lfowave": round(get("lfo_waveform")),
        "lfopitch": (max(get("freq_mod_amount"), 0.0) ** 3 - 1) / 2 + 0.5,
        "lfoosc": round(get("freq_mod_osc")),
        "lfofilt": (get("filter_mod_amount", -1) + 1) / 2,
        "lfoamp": (get("amp_mod_amount", -1) + 1) / 2,
        "crunch": get("distortion_crunch"),
        "mvol": max(get("master_vol", 0.67), 0.0) ** 2,
    }
    if get("reverb_wet") >= 0.01:
        values["room"] = get("reverb_roomsize")
        values["mix"] = get("reverb_wet")
    return values


def number(value: float) -> str:
    """Short and exact enough: 4 significant digits, no exponent."""
    if abs(value) < 1e-4:
        return "0"
    text = f"{value:.4g}"
    if "e" in text:
        text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text


def sound(raw: dict[str, float]) -> dict[str, str]:
    """A preset: the arguments that differ from jc_amsyn's defaults, as code."""
    out = {}
    for key, value in convert(raw).items():
        default = DEFAULTS.get(key)
        if default is not None and abs(value - default) < 1e-3 * max(1.0, abs(default)):
            continue
        out[key] = number(value)
    return out


def preset_name(name: str) -> str:
    """A name to write after the synth: `jc_amsyn:synth_strings_1`."""
    return re.sub(r"[^\w]+", "_", name.strip().lower()).strip("_") or "preset"


def presets(files: list[Path]) -> dict[str, dict[str, str]]:
    """{name: sound} of every bank, placeholders and repeats left out; a name
    that comes again with another sound gets the bank's number."""
    out: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for number_, path in enumerate(files, 1):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, raw in parse(text):
            if name.strip().lower() in PLACEHOLDERS:
                continue
            found = sound(raw)
            key = json.dumps(found, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            base = preset_name(name)
            label, n = base, number_
            while label in out:
                label, n = f"{base}_{n}", n + 1
            out[label] = found
    return out


def write(directory: Path, files: list[Path]) -> tuple[Path, int]:
    """amsynth's sounds into one's own jc_amsyn.json (one's own presets there
    stay, an imported one of the same name is replaced); those JamCoder
    brings already (amsynth's factory banks) are left out. The file and the
    number of presets imported."""
    path = Path(directory) / f"{SYNTH}.json"
    try:
        mine = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(mine, dict):
            mine = {}
    except (OSError, UnicodeDecodeError, ValueError):
        mine = {}
    brought = sounds.load(None).get(SYNTH, {})
    found = {k: s for k, s in presets(files).items() if brought.get(k) != s}
    mine.update(found)
    documents.write_file(path, json.dumps(mine, indent=1) + "\n")
    return path, len(found)
