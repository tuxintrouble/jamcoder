import json

import pytest

from jamcoder import dx7

init_voice = dx7.init_voice


def cartridge(voices: list[bytes]) -> bytes:
    data = b"".join(voices) + init_voice() * (32 - len(voices))
    return bytes([0xF0, 0x43, 0x00, 0x09, 0x20, 0x00]) + data + bytes([0, 0xF7])


def test_a_cartridge_has_32_voices_with_their_names():
    voices = dx7.parse(cartridge([init_voice("E.PIANO 1")]), "rom1a")
    assert len(voices) == 32
    assert voices[0].name == "E.PIANO 1" and voices[0].bank == "rom1a"
    assert dx7.parse(b"\xf0\x43\x00\x09nonsense") == []


def test_the_init_voice_as_dxsyn_reads_it():
    row = dx7.row(init_voice())
    assert len(row) == dx7.STRIDE
    op1 = row[0:20]
    assert op1[8] == 127  # output level 99 on the 0..127 scale
    assert op1[0:3] == [64 * (127 >> 1)] * 3 and op1[3] == 0  # L1-L3 at 99, L4 at 0
    assert op1[4] == (99 * 41) >> 6  # rate 99
    assert op1[15] == 0 and op1[16] == 1.0 and op1[17] == 0  # ratio 1, no detune
    assert row[20 + 8] == 0  # operator 2 silent
    g = dx7.GLOBAL
    assert row[g] == 0 and row[g + 1] == 0  # algorithm 1, no feedback
    assert row[g + 2] == pytest.approx(5.8, abs=0.1)  # LFO speed 35
    assert row[g + 8] == 33 and row[g + 9] == 0  # pitch mod sens 3, no transpose
    assert row[g + 10 : g + 14] == [0, 0, 0, 0]  # the pitch envelope at 50: none


def test_the_laws_for_frequency_and_levels():
    assert [dx7.scale_level(x) for x in (0, 19, 20, 99)] == [0, 46, 48, 127]
    voice = bytearray(init_voice())
    voice[5 * 17 + 15] = 1 | (2 << 1)  # operator 1 fixed, coarse 2
    voice[5 * 17 + 16] = 50  # fine 50: 10 ** 2.5 Hz
    assert dx7.row(bytes(voice))[16] == pytest.approx(316.23, abs=0.01)
    voice[5 * 17 + 15] = 0  # ratio mode, coarse 0: half
    assert dx7.row(bytes(voice))[16] == pytest.approx(0.75)  # 0.5 * 1.5


def test_a_single_voice_sysex_is_packed():
    unpacked = bytearray(155)
    for op in range(6):
        unpacked[op * 21 + 16] = 70 + op  # output levels
        unpacked[op * 21 + 18] = 2  # coarse
        unpacked[op * 21 + 20] = 9  # detune
    unpacked[134] = 4  # algorithm 5
    unpacked[145:155] = b"BRASS   1 "
    blob = bytes([0xF0, 0x43, 0x00, 0x00, 0x01, 0x1B]) + bytes(unpacked) + bytes([0, 0xF7])
    (voice,) = dx7.parse(blob)
    assert voice.name == "BRASS   1" and voice.data[110] == 4
    assert voice.data[14] == 70 and (voice.data[15] >> 1) == 2 and (voice.data[12] >> 3) == 9


def test_cartridges_become_presets_of_jc_fmsyn(tmp_path):
    syx = tmp_path / "carts" / "a.syx"
    syx.parent.mkdir()
    syx.write_bytes(cartridge([init_voice("E.PIANO 1", alg=4), init_voice("E.PIANO 1", alg=7)]))
    presets = tmp_path / "presets"
    presets.mkdir()
    (presets / "jc_fmsyn.json").write_text(
        '{"mine": {"dxv": "0", "amp": "0.5"}, "x": {"amp": "1"}}'
    )
    added, count = dx7.import_files(tmp_path, dx7.cartridges([syx.parent]))
    assert (added, count) == (3, 3)  # the two pianos and one INIT VOICE (repeats once)
    data = json.loads((presets / "jc_fmsyn.json").read_text())
    assert data["e_piano_1"] == {"dxv": "0"} and data["e_piano_1_2"] == {"dxv": "1"}
    assert data["init_voice"] == {"dxv": "2"} and data["x"] == {"amp": "1"}
    assert dx7.import_files(tmp_path, [syx]) == (0, 3)  # nothing twice
    assert len(dx7.table(tmp_path)) == 3 * dx7.STRIDE


def test_hexters_banks_are_packed_voices_one_after_the_other():
    voices = dx7.parse(init_voice("BRASS   1") * 3 + init_voice("TUBA"), "dx7_roms")
    assert [v.name for v in voices] == ["BRASS   1"] * 3 + ["TUBA"]
    assert dx7.parse(b"\x01" * 100) == []


def test_sysex_dumps_one_after_the_other():
    blob = cartridge([init_voice("A")]) + cartridge([init_voice("B")])
    assert [v.name for v in dx7.parse(blob)][::32] == ["A", "B"]


def test_hexters_banks_are_fetched_checked_and_become_voices(tmp_path, monkeypatch):
    import hashlib

    banks = {"a.dx7": init_voice("BRASS   1", alg=3) * 2, "b.dx7": init_voice("TUBA", alg=9)}
    files = {name: hashlib.sha256(data).hexdigest() for name, data in banks.items()}
    monkeypatch.setattr(dx7, "HEXTER_FILES", files)
    monkeypatch.setattr(dx7, "HEXTER_INSTALLED", (tmp_path / "none",))
    asked, said = [], []

    def fetch(url):
        asked.append(url.rsplit("/", 1)[1])
        return banks[asked[-1]]

    assert not dx7.has_hexter(tmp_path)
    assert dx7.get_hexter(tmp_path, said.append, fetch)
    assert asked == ["a.dx7", "b.dx7"] and dx7.has_hexter(tmp_path)
    assert any("Yamaha" in line for line in said)  # the notice, before anything comes
    notice = (tmp_path / "presets" / "jc_fmsyn.LICENSE.txt").read_text()
    assert "hexter" in notice and "GNU General Public License" in notice
    presets = json.loads((tmp_path / "presets" / "jc_fmsyn.json").read_text())
    assert presets == {"brass_1": {"dxv": "0"}, "tuba": {"dxv": "1"}}


def test_a_file_not_as_expected_is_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(dx7, "HEXTER_FILES", {"a.dx7": "0" * 64})
    monkeypatch.setattr(dx7, "HEXTER_INSTALLED", ())
    said = []
    assert not dx7.get_hexter(tmp_path, said.append, lambda url: b"x" * 128)
    assert "not the file expected" in said[-1] and not dx7.has_hexter(tmp_path)


def test_amsynths_factory_banks_come_with_jamcoder():
    from pathlib import Path

    from jamcoder import sounds

    brought = sounds.load(None)["jc_amsyn"]
    assert len(brought) > 2000 and "birdz" in brought
    notice = Path(sounds.BUILTIN_DIR, "jc_amsyn.LICENSE.txt").read_text()
    assert "GPL-2.0-or-later" in notice
