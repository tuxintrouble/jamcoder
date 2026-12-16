"""DX7 voices for `jc_fmsyn` (no Tk). A DX7 cartridge is a SysEx file of 32
voices, 128 bytes each (Yamaha's packed format); a single voice comes as
155 bytes. The voices are kept as they are (hex in `<config>/dx7/voices.json`,
in the order imported, so a voice's number stays), and turned into a row of
numbers for SuperCollider: what does not depend on the note is worked out
here, after the DX7's laws as Dexed's engine (msfa) has them; `jc_fmsyn.scd`
does the rest (rate and level scaling by the note, the envelopes, the 32
algorithms). All rows go into one buffer on the server; a preset is the
voice's number in it, `dxv=17`.

The tables and laws follow msfa (Google, Apache License 2.0), the engine
of Dexed (GPL-3.0) and of the DX7's own description.

What is left out: velocity (Renardo has `amp`), the keyboard modes,
portamento; the loops of algorithms 4 and 6 are an operator's own feedback.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import documents

SYNTH = "jc_fmsyn"
STRIDE = 140  # numbers a voice has in the buffer (jc_fmsyn.scd reads them so)
OP_SIZE = 20
GLOBAL = 120  # where the voice's own numbers start, after the 6 operators'
BUFFER = 1023  # the server's buffer for the voices (jc_fmsyn's default `dxbuf`)
CARTRIDGE_DIRS = (
    Path("/usr/share/hexter"),  # hexter's: the DX7's and TX7's ROMs, FB-01's converted
    Path("/usr/local/share/hexter"),
    Path.home() / ".local/share/DigitalSuburban/Dexed/Cartridges",
    Path.home() / "Documents/DX7",
)

_LEVEL_LUT = (0, 5, 9, 13, 17, 20, 23, 25, 27, 29, 31, 33, 35, 37, 39, 41, 42, 43, 45, 46)
_AMS = (0.0, 4342338 / 2**24, 7171437 / 2**24, 1.0)
_PMS = (0, 10, 20, 33, 55, 92, 153, 255)
_PITCH_RATE = (
    1, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15,
    16, 16, 17, 18, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 30, 31, 33, 34, 36, 37, 38, 39,
    41, 42, 44, 46, 47, 49, 51, 53, 54, 56, 58, 60, 62, 64, 66, 68, 70, 72, 74, 76, 79, 82, 85,
    88, 91, 94, 98, 102, 106, 110, 115, 120, 125, 130, 135, 141, 147, 153, 159, 165, 171, 178,
    185, 193, 202, 211, 232, 243, 254, 255,
)  # fmt: skip
_PITCH_LEVEL = (
    -128, -116, -104, -95, -85, -76, -68, -61, -56, -52, -49, -46, -43, -41, -39, -37, -35, -33,
    -32, -31, -30, -29, -28, -27, -26, -25, -24, -23, -22, -21, -20, -19, -18, -17, -16, -15, -14,
    -13, -12, -11, -10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11,
    12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34,
    35, 38, 40, 43, 46, 49, 53, 58, 64, 71, 79, 90, 103, 116, 127,
)  # fmt: skip
_LFO_UNIT = 25190424  # msfa's LFO phase step per second for one speed unit, of 2**32


@dataclass
class Voice:
    name: str
    data: bytes  # the 128 bytes of the packed format
    bank: str = ""


def init_voice(name: str = "INIT VOICE", alg: int = 0, ol1: int = 99) -> bytes:
    """The DX7's INIT VOICE in the packed format: operator 1 at 99, the rest silent."""
    out = bytearray()
    for op in (6, 5, 4, 3, 2, 1):  # operator 6 first
        level = ol1 if op == 1 else 0
        out += bytes([99, 99, 99, 99, 99, 99, 99, 0, 39, 0, 0, 0, 7 << 3, 0, level, 1 << 1, 0])
    out += bytes([99, 99, 99, 99, 50, 50, 50, 50, alg, 8, 35, 0, 0, 0, 1 | (3 << 4), 24])
    out += name.ljust(10).encode()[:10]
    return bytes(out)


def scale_level(value: int) -> int:
    """The DX7's output level 0..99 as its 0..127 scale (msfa's ScaleOutLevel)."""
    value = max(0, min(99, int(value)))
    return _LEVEL_LUT[value] if value < 20 else 28 + value


def pack_single(data: bytes) -> bytes:
    """A voice of 155 bytes (one-voice SysEx) in the 128-byte packed format."""
    out = bytearray(128)
    for op in range(6):
        s, d = data[op * 21 : op * 21 + 21], op * 17
        out[d : d + 11] = s[0:11]
        out[d + 11] = (s[11] & 3) | ((s[12] & 3) << 2)
        out[d + 12] = (s[13] & 7) | ((s[20] & 15) << 3)
        out[d + 13] = (s[14] & 3) | ((s[15] & 7) << 2)
        out[d + 14] = s[16]
        out[d + 15] = (s[17] & 1) | ((s[18] & 31) << 1)
        out[d + 16] = s[19]
    g = data[126:155]
    out[102:110] = g[0:8]
    out[110] = g[8] & 31
    out[111] = (g[9] & 7) | ((g[10] & 1) << 3)
    out[112:116] = g[11:15]
    out[116] = (g[15] & 1) | ((g[16] & 7) << 1) | ((g[17] & 7) << 4)
    out[117] = g[18]
    out[118:128] = g[19:29]
    return bytes(out)


def voice_name(data: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else " " for b in data[118:128]).strip()


def parse(blob: bytes, bank: str = "") -> list[Voice]:
    """The voices of a file: SysEx (cartridges of 32, single voices, one
    after the other), or packed voices without a SysEx frame, 128 bytes
    each (a cartridge's 4096; hexter's .dx7 banks). [] for anything else."""
    voices: list[bytes] = []
    if blob[:1] == b"\xf0":
        at = 0
        while at + 6 <= len(blob):
            if blob[at] != 0xF0 or blob[at + 1] != 0x43:
                at = blob.find(b"\xf0", at + 1)
                if at < 0:
                    break
                continue
            kind = blob[at + 3]
            if kind == 9 and at + 6 + 4096 <= len(blob):
                data = blob[at + 6 : at + 6 + 4096]
                voices += [data[i * 128 : i * 128 + 128] for i in range(32)]
                at += 6 + 4096 + 2
            elif kind == 0 and at + 6 + 155 <= len(blob):
                voices.append(pack_single(blob[at + 6 : at + 6 + 155]))
                at += 6 + 155 + 2
            else:
                at += 1
    elif blob and len(blob) % 128 == 0:
        voices = [blob[i : i + 128] for i in range(0, len(blob), 128)]
    return [Voice(voice_name(d), bytes(d), bank) for d in voices]


def _env_time_pitch(start: float, end: float, rate: int) -> float:
    return abs(end - start) * 21.3 / _PITCH_RATE[max(0, min(99, rate))]


def _lfo_delay(delay: int) -> tuple[float, float]:
    """(wait, ramp) in seconds before the LFO is there in full."""
    a = 99 - max(0, min(99, delay))
    if a == 99:
        return 0.0, 0.0
    a1 = (16 + (a & 15)) << (1 + (a >> 4))
    a2 = max(0x80, a1 & 0xFF80)
    return 2**31 / (_LFO_UNIT * a1), 2**31 / (_LFO_UNIT * a2)


def _lfo_hz(speed: int) -> float:
    rate = max(0, min(99, speed))
    sr = 1 if rate == 0 else (165 * rate) >> 6
    sr *= 11 if sr < 160 else 11 + ((sr - 160) >> 4)
    return _LFO_UNIT * sr / 2**32


def row(data: bytes) -> list[float]:
    """The STRIDE numbers jc_fmsyn.scd reads for a voice (operators 1 to 6,
    then the voice's own)."""
    out = [0.0] * STRIDE

    def v(i: int, top: int = 99) -> int:
        return min(top, data[i] & 0x7F)

    for op in range(6):  # in the data operator 6 comes first
        s, o = (5 - op) * 17, op * OP_SIZE
        for i in range(4):
            out[o + i] = 64 * (scale_level(v(s + 4 + i)) >> 1)  # the level, its part
            out[o + 4 + i] = (v(s + i) * 41) >> 6  # the rate, before scaling by the note
        out[o + 8] = scale_level(v(s + 14))
        out[o + 9] = data[s + 12] & 7  # rate scaling
        out[o + 10] = v(s + 8)  # break point
        out[o + 11], out[o + 12] = v(s + 9), v(s + 10)  # left, right depth
        out[o + 13], out[o + 14] = data[s + 11] & 3, (data[s + 11] >> 2) & 3  # curves
        fixed = data[s + 15] & 1
        coarse, fine = (data[s + 15] >> 1) & 31, v(s + 16)
        out[o + 15] = fixed
        if fixed:
            out[o + 16] = 10 ** ((coarse & 3) + fine / 100)
        else:
            out[o + 16] = (coarse or 0.5) * (1 + fine / 100)
        out[o + 17] = min(14, (data[s + 12] >> 3) & 15) - 7  # detune
        out[o + 18] = _AMS[data[s + 13] & 3]
    g = GLOBAL
    out[g] = data[110] & 31  # algorithm 1..32 as 0..31
    out[g + 1] = data[111] & 7  # feedback
    out[g + 2] = _lfo_hz(v(112))
    out[g + 3] = min(5, (data[116] >> 1) & 7)  # LFO wave
    out[g + 4], out[g + 5] = _lfo_delay(v(113))
    out[g + 6] = (v(114) * 165) >> 7  # pitch mod depth, 0..127
    out[g + 7] = (v(115) * 165) >> 7  # amp mod depth
    out[g + 8] = _PMS[(data[116] >> 4) & 7]
    out[g + 9] = min(48, data[117] & 0x7F) - 24  # transpose, semitones
    levels = [_PITCH_LEVEL[v(106 + i)] / 32 for i in range(4)]  # octaves
    rates = [v(102 + i) for i in range(4)]
    out[g + 10 : g + 14] = levels
    starts = [levels[3], levels[0], levels[1], levels[2]]
    for i in range(4):
        out[g + 14 + i] = _env_time_pitch(starts[i], levels[i], rates[i])
    return out


# --- one's own voices ---------------------------------------------------------------------


def store_path(config_dir: Path) -> Path:
    return Path(config_dir) / "dx7" / "voices.json"


def load(config_dir: Path) -> list[Voice]:
    try:
        found = json.loads(store_path(config_dir).read_text(encoding="utf-8"))
        return [Voice(str(v["name"]), bytes.fromhex(v["data"]), str(v.get("bank") or ""))
                for v in found.get("voices", [])]  # fmt: skip
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def table(config_dir: Path) -> list[float]:
    """Every voice's row, one after the other: the buffer's contents."""
    out: list[float] = []
    for voice in load(config_dir):
        out.extend(row(voice.data))
    return out


def preset_name(name: str) -> str:
    return re.sub(r"[^\w]+", "_", name.strip().lower()).strip("_") or "voice"


def cartridges(dirs=CARTRIDGE_DIRS) -> list[Path]:
    """The .syx and .dx7 files in these folders and below."""
    found: list[Path] = []
    for folder in dirs:
        try:
            found.extend(
                sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in (".syx", ".dx7"))
            )
        except OSError:
            continue
    return found


def import_files(config_dir: Path, files: list[Path]) -> tuple[int, int]:
    """The voices of these files added to one's own (a voice that is there
    already is not added again) and made presets of jc_fmsyn, `dxv=<number>`.
    (voices added, voices in all)."""
    voices = load(config_dir)
    known = {v.data[:118] for v in voices}  # the sound, not the name
    added = 0
    for path in files:
        try:
            blob = path.read_bytes()
        except OSError:
            continue
        for voice in parse(blob, path.stem):
            if voice.data[:118] in known or not any(voice.data[:118]):
                continue
            known.add(voice.data[:118])
            voices.append(voice)
            added += 1
    store = store_path(config_dir)
    kept_voices = [{"name": v.name, "bank": v.bank, "data": v.data.hex()} for v in voices]
    documents.write_file(store, json.dumps({"voices": kept_voices}) + "\n")
    presets_file = Path(config_dir) / "presets" / f"{SYNTH}.json"
    try:
        mine = json.loads(presets_file.read_text(encoding="utf-8"))
        if not isinstance(mine, dict):
            mine = {}
    except (OSError, UnicodeDecodeError, ValueError):
        mine = {}
    taken = {k for k, sound in mine.items() if not (isinstance(sound, dict) and "dxv" in sound)}
    names: dict[str, dict[str, str]] = {}
    for number, voice in enumerate(voices):
        base = preset_name(voice.name)
        label, n = base, 2
        while label in names or label in taken:
            label, n = f"{base}_{n}", n + 1
        names[label] = {"dxv": str(number)}
    kept = {k: s for k, s in mine.items() if k in taken}
    documents.write_file(presets_file, json.dumps({**kept, **names}, indent=1) + "\n")
    return added, len(voices)


# --- hexter's banks: downloaded at first use (Help > Check setup) ---------------------

HEXTER_COMMIT = "1cf1bfea5962f7c9726e0cf809b762b3b2655225"
HEXTER_URL = f"https://raw.githubusercontent.com/smbolton/hexter/{HEXTER_COMMIT}/extra/{{name}}"
HEXTER_FILES = {  # name: sha256, as hexter's repository has them  # noqa: E501
    "dx7_roms.dx7": "45de6ef6f7e5044af18fd94da2f0de01d9847aae1d5bdeebc5055ee43f719cca",
    "tx7_roms.dx7": "c6aa8303efa4b327b5ab28938b987ce0a9564a56f3c01cb70695e837f8bdbf85",
    "fb01_roms_converted_12.dx7": "feacd6245ceb6e9a5bd63342341303f4f17391a28b818166de6ea4ba3f5d3e1d",  # noqa: E501
    "fb01_roms_converted_34.dx7": "0cfa9525b7a54c45b40412420125bb5d62381cb9d94dd2587e70e1b51f47cd9c",  # noqa: E501
    "fb01_roms_converted_5.dx7": "f26d76aeadde6cb8bb334b40ddea9c9edeb84a817f7d9a579b27352ac71cb598",
}
HEXTER_INSTALLED = (Path("/usr/share/hexter"), Path("/usr/local/share/hexter"))
HEXTER_NOTICE = """\
jc_fmsyn's voices from hexter: the factory sounds of Yamaha's DX7 and TX7 and
the FB-01's (converted), 426 sounds

They are downloaded from hexter's repository, not part of JamCoder:
https://github.com/smbolton/hexter (folder extra/, commit {commit})
hexter, a DX7 emulation, is written by Sean Bolton and licensed under the
GNU General Public License, version 2 or later; it brings these banks.
The sounds themselves are Yamaha's factory presets of the 1980s. hexter,
Dexed and Linux distributions such as Debian pass them on freely, but no
license of Yamaha's for them is known: use them for your own music, and do
not sell them as sounds of your own.

JamCoder keeps them in {folder}; the presets of jc_fmsyn are
jc_fmsyn.json beside this file. To take them away, delete both and the folder.
"""


def hexter_dir(config_dir: Path) -> Path:
    return Path(config_dir) / "dx7" / "hexter"


def has_hexter(config_dir: Path) -> bool:
    """hexter's banks are here (downloaded and imported)."""
    folder = hexter_dir(config_dir)
    return all((folder / name).is_file() for name in HEXTER_FILES)


def hexter_notice(config_dir: Path) -> str:
    return HEXTER_NOTICE.format(commit=HEXTER_COMMIT[:12], folder=hexter_dir(config_dir))


def get_hexter(config_dir: Path, say: Callable[[str], None] = print,
               fetch: Callable[[str], bytes] | None = None) -> bool:  # fmt: skip
    """hexter's banks downloaded (an installed hexter's taken if they are
    the same), checked, made voices of jc_fmsyn; the notice beside the presets.
    True if it went."""
    for line in hexter_notice(config_dir).splitlines():
        say(line)
    fetch = fetch or _fetch
    folder = hexter_dir(config_dir)
    got: list[Path] = []
    for name, digest in HEXTER_FILES.items():
        data = b""
        for local in (place / name for place in HEXTER_INSTALLED):
            try:
                data = local.read_bytes()
            except OSError:
                continue
            if hashlib.sha256(data).hexdigest() == digest:
                break
            data = b""
        if not data:
            say(f"downloading {name}")
            try:
                data = fetch(HEXTER_URL.format(name=name))
            except OSError as exc:
                say(f"{name}: {exc}")
                return False
        if hashlib.sha256(data).hexdigest() != digest:
            say(f"{name}: not the file expected, left out")
            return False
        path = folder / name
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError as exc:
            say(f"{name}: {exc}")
            return False
        got.append(path)
    added, count = import_files(config_dir, got)
    documents.write_file(Path(config_dir) / "presets" / f"{SYNTH}.LICENSE.txt",
                         hexter_notice(config_dir))  # fmt: skip
    say(f"jc_fmsyn: {added} new voices, {count} in all · p1 >> jc_fmsyn:brass_1")
    return True


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:  # noqa: S310 (a fixed https URL)
        return answer.read()
